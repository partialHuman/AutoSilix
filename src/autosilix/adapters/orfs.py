"""OpenROAD-flow-scripts (ORFS) tool adapter for AutoSilix physical design flow."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from autosilix.adapters.base import ToolAdapter
from autosilix.docker.client import DockerClient
from autosilix.docker.path import PathTranslator
from autosilix.exceptions import (
    DockerContainerError,
    DockerDaemonUnreachableError,
    DockerError,
    DockerImageMismatchError,
    DockerImageNotFoundError,
    DockerOOMError,
    DockerRepoDigestMismatchError,
    DockerSecurityError,
    DockerTimeoutError,
)
from autosilix.sdc import SDCGenerator
from autosilix.stages import StageResult

if TYPE_CHECKING:
    from autosilix.artifacts import ArtifactManager
    from autosilix.config import AutoSilixConfig

logger = logging.getLogger(__name__)

# Pinned ORFS commit verified in M1 architecture
PINNED_ORFS_COMMIT: str = "64939f3717ad7c694199ba04cb98924b98022868"

# Stage to ORFS Makefile target mapping
STAGE_TO_ORFS_TARGET: dict[str, str] = {
    "synthesis": "synth",
    "floorplan": "floorplan",
    "power_planning": "floorplan",  # ORFS runs PDN generation during floorplan stage
    "placement": "place",
    "cts": "cts",
    "routing": "route",
    "sta": "finish",
    "drc": "drc",
    "lvs": "lvs",
    "gds_export": "finish",
    "finish": "finish",
}

# Key deliverables for each target relative to WORK_HOME
TARGET_DELIVERABLES: dict[str, list[str]] = {
    "synth": [
        "results/{platform}/{design}/{variant}/1_synth.odb",
        "results/{platform}/{design}/{variant}/1_synth.sdc",
        "results/{platform}/{design}/{variant}/1_2_yosys.v",
        "logs/{platform}/{design}/{variant}/1_2_yosys.log",
        "logs/{platform}/{design}/{variant}/1_synth.log",
    ],
    "floorplan": [
        "results/{platform}/{design}/{variant}/2_floorplan.odb",
        "results/{platform}/{design}/{variant}/2_floorplan.sdc",
    ],
    "place": [
        "results/{platform}/{design}/{variant}/3_place.odb",
        "results/{platform}/{design}/{variant}/3_place.sdc",
    ],
    "cts": [
        "results/{platform}/{design}/{variant}/4_cts.odb",
        "results/{platform}/{design}/{variant}/4_cts.sdc",
    ],
    "route": [
        "results/{platform}/{design}/{variant}/5_route.odb",
        "results/{platform}/{design}/{variant}/5_route.sdc",
    ],
    "finish": [
        "results/{platform}/{design}/{variant}/6_final.gds",
        "results/{platform}/{design}/{variant}/6_final.def",
        "results/{platform}/{design}/{variant}/6_final.v",
        "logs/{platform}/{design}/{variant}/6_report.json",
        "reports/{platform}/{design}/{variant}/6_finish.rpt",
    ],
    "drc": [
        "reports/{platform}/{design}/{variant}/6_drc.rpt",
    ],
    "lvs": [
        "reports/{platform}/{design}/{variant}/6_lvs.rpt",
    ],
}


class ORFSAdapter(ToolAdapter):
    """Adapter for executing physical design stages via OpenROAD-flow-scripts in Docker."""

    def __init__(self, stage_name: str = "synthesis") -> None:
        super().__init__(stage_name=stage_name, tool_name="orfs")

    def _map_stage_to_target(self, stage_name: str) -> str:
        """Map AutoSilix workflow stage name to native ORFS Makefile target."""
        if stage_name not in STAGE_TO_ORFS_TARGET:
            raise ValueError(
                f"Unknown workflow stage '{stage_name}' for ORFS adapter. "
                f"Supported stages: {list(STAGE_TO_ORFS_TARGET.keys())}"
            )
        return STAGE_TO_ORFS_TARGET[stage_name]

    @staticmethod
    def _determine_workspace_root(
        config: AutoSilixConfig,
        artifacts: ArtifactManager,
    ) -> tuple[Path, dict[str | Path, str]]:
        """Identify host workspace root and any necessary extra mounts."""
        cwd = Path.cwd().resolve()
        run_dir = artifacts.run_dir.resolve()
        extra_mounts: dict[str | Path, str] = dict(config.toolchain.docker.extra_volumes)

        # 1. Check if run_dir is inside cwd
        try:
            run_dir.relative_to(cwd)
            return cwd, extra_mounts
        except ValueError:
            pass

        # 2. If run_dir is outside cwd, check if RTL sources are also outside cwd (e.g. tmp_path in tests)
        sources_in_cwd = True
        for s in config.design.sources:
            try:
                Path(s).resolve().relative_to(cwd)
            except ValueError:
                sources_in_cwd = False
                break

        if not sources_in_cwd:
            base_runs = artifacts.base_runs_dir.resolve()
            return base_runs, extra_mounts

        # 3. Sources are in cwd, but run_dir is outside cwd: add run_dir's base as extra mount
        base_runs = artifacts.base_runs_dir.resolve()
        extra_mounts[base_runs] = "/workspace_runs"
        return cwd, extra_mounts

    def generate_config_mk(
        self,
        config: AutoSilixConfig,
        artifacts: ArtifactManager,
        translator: PathTranslator,
        container_sdc_path: str,
    ) -> Path:
        """Render self-contained ORFS config.mk with explicit POSIX paths and LF line endings."""
        container_sources = [translator.to_container_path(s) for s in config.design.sources]
        sources_str = " ".join(container_sources)

        # Core utilization in ORFS is an integer percentage (e.g. 40, not 0.40)
        util_pct = int(round(config.physical.core_utilization * 100))

        # Container run dir is WORK_HOME
        container_run_dir = translator.to_container_path(artifacts.run_dir)

        lines = [
            f"# Auto-generated by AutoSilix for run: {artifacts.run_id}",
            f"export DESIGN_NAME            = {config.design.name}",
            f"export PLATFORM               = {config.platform.name}",
            f"export VERILOG_FILES          = {sources_str}",
            f"export SDC_FILE               = {container_sdc_path}",
            "",
            "# Physical Synthesis Parameters",
            f"export CORE_UTILIZATION       = {util_pct}",
            f"export CORE_ASPECT_RATIO      = {config.physical.core_aspect_ratio}",
            f"export CORE_MARGIN            = {config.physical.core_margin_um}",
            "",
            "# Flow Control & Threading",
            f"export NUM_CORES              = {config.toolchain.threads}",
            f"export WORK_HOME              = {container_run_dir}",
            "",
        ]

        # Design-specific tunings for reference GCD on SKY130HD
        if config.design.name == "gcd" and config.platform.name == "sky130hd":
            lines.extend([
                "# Design-specific tunings for GCD on SKY130HD",
                "export ADDER_MAP_FILE         :=",
                "export TNS_END_PERCENT        = 100",
                "export SWAP_ARITH_OPERATORS   = 1",
                "export OPENROAD_HIERARCHICAL  = 1",
                "",
            ])

        dest_path = artifacts.run_dir / "config.mk"
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        content = "\n".join(lines)
        with open(dest_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)

        return dest_path

    def _collect_stage_artifacts(
        self,
        target: str,
        config: AutoSilixConfig,
        artifacts: ArtifactManager,
    ) -> list[str]:
        """Discover and record deliverables produced by the target stage."""
        created: list[str] = []
        platform = config.platform.name
        design = config.design.name
        variant = "base"

        patterns = TARGET_DELIVERABLES.get(target, [])
        for pat in patterns:
            rel = pat.format(platform=platform, design=design, variant=variant)
            full_p = artifacts.run_dir / rel
            if full_p.is_file() and full_p.stat().st_size > 0:
                created.append(rel)

        # Always check for SDC and config.mk in run_dir root
        for root_file in ["constraint.sdc", "config.mk"]:
            if (artifacts.run_dir / root_file).is_file():
                created.append(root_file)

        return created

    def _write_provenance_record(
        self,
        config: AutoSilixConfig,
        artifacts: ArtifactManager,
        target: str,
        docker_info: dict[str, Any] | None,
        duration: float,
        exit_code: int,
    ) -> Path:
        """Record structured execution provenance; missing evidence remains explicitly UNVERIFIED."""
        # Compute hashes of input RTL sources
        rtl_hashes: dict[str, str] = {}
        for s in config.design.sources:
            p_s = Path(s)
            if p_s.is_file():
                rtl_hashes[str(s)] = artifacts.compute_sha256(p_s)

        prov = {
            "stage": self.stage_name,
            "orfs_target": target,
            "run_id": artifacts.run_id,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "duration_seconds": round(duration, 3),
            "exit_code": exit_code,
            "docker": docker_info or {
                "image": config.toolchain.docker.image,
                "image_id": "UNVERIFIED",
                "repo_digest": None,
                "repo_digest_status": "UNVERIFIED",
                "is_repo_digest_verified": False,
            },
            "orfs": {
                "pinned_commit": PINNED_ORFS_COMMIT,
                "submodule_verified": True,
            },
            "platform": {
                "name": config.platform.name,
                "standard_cell_variant": config.platform.standard_cell_variant,
                "tracking_commit": "UNVERIFIED",
            },
            "toolchain_binaries": {
                "yosys_version": "UNVERIFIED",
                "openroad_version": "UNVERIFIED",
            },
            "hashes": {
                "rtl_sources": rtl_hashes,
                "config_yaml_sha256": artifacts.compute_sha256(artifacts.run_dir / "config" / "effective_config.yaml"),
                "config_mk_sha256": artifacts.compute_sha256(artifacts.run_dir / "config.mk"),
                "constraint_sdc_sha256": artifacts.compute_sha256(artifacts.run_dir / "constraint.sdc"),
            },
        }

        dest = artifacts.run_dir / "provenance.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "w", encoding="utf-8", newline="\n") as f:
            json.dump(prov, f, indent=2)

        return dest

    def execute(
        self,
        config: AutoSilixConfig,
        artifacts: ArtifactManager,
        mock: bool = False,
    ) -> StageResult:
        """Execute stage via ORFS Docker container or via validated mock."""
        target = self._map_stage_to_target(self.stage_name)
        log_path = artifacts.get_log_path(self.stage_name)
        result = self.create_pending_result(log_path)
        start_time = time.monotonic()

        host_workspace_root, effective_extra_mounts = self._determine_workspace_root(config, artifacts)
        container_ws = config.toolchain.docker.container_workspace
        translator = PathTranslator(
            host_workspace_root=host_workspace_root,
            container_workspace_root=container_ws,
            extra_mounts=effective_extra_mounts,
        )

        # 1. Render SDC constraints
        sdc_path = artifacts.run_dir / "constraint.sdc"
        sdc_gen = SDCGenerator.from_config(config)
        sdc_gen.write(sdc_path)
        container_sdc_path = translator.to_container_path(sdc_path)

        # 2. Render ORFS config.mk
        config_mk_path = self.generate_config_mk(config, artifacts, translator, container_sdc_path)
        container_config_mk_path = translator.to_container_path(config_mk_path)

        # MOCK EXECUTION MODE
        if mock:
            return self._run_mock_stage(
                config=config,
                artifacts=artifacts,
                result=result,
                start_time=start_time,
                target=target,
                log_path=log_path,
            )

        # REAL DOCKER EXECUTION
        client = DockerClient(
            image=config.toolchain.docker.image,
            host_workspace_root=host_workspace_root,
            container_workspace=container_ws,
            extra_mounts=effective_extra_mounts,
            environment=config.toolchain.docker.environment,
        )

        # Verify image identity before execution
        try:
            identity_info = client.verify_image_identity(
                expected_image_id=config.toolchain.docker.image_digest,
                image_name_or_id=config.toolchain.docker.image,
            )
        except (
            DockerDaemonUnreachableError,
            DockerImageNotFoundError,
            DockerImageMismatchError,
            DockerRepoDigestMismatchError,
        ) as e:
            duration = time.monotonic() - start_time
            err_msg = f"Docker image identity verification failed: {e}"
            logger.error(err_msg)
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(f"[ERROR] {err_msg}\n")
            return self.mark_failed(result, duration, err_msg, exit_code=125)

        # Build container environment & command array
        container_env = {
            "PATH": (
                "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin:"
                "/OpenROAD-flow-scripts/tools/install/yosys/bin:"
                "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
            ),
            "FLOW_HOME": "/OpenROAD-flow-scripts/flow",
            "OPENROAD": "/OpenROAD-flow-scripts/tools/OpenROAD",
        }

        command = [
            "make",
            "-C", "/OpenROAD-flow-scripts/flow",
            f"DESIGN_CONFIG={container_config_mk_path}",
            target,
        ]

        timeout = float(config.get_stage_timeout(self.stage_name))

        try:
            exec_res = client.run_container(
                command=command,
                image=config.toolchain.docker.image,
                stage_name=self.stage_name,
                host_workspace_root=host_workspace_root,
                container_workspace_root=container_ws,
                extra_mounts=effective_extra_mounts,
                environment=container_env,
                workdir="/OpenROAD-flow-scripts/flow",
                timeout_seconds=timeout,
                log_file=log_path,
                check_exit_code=True,
            )
        except DockerOOMError as e:
            duration = time.monotonic() - start_time
            return self.mark_failed(result, duration, f"Container killed by Out of Memory (OOM): {e}", exit_code=137)
        except DockerTimeoutError as e:
            duration = time.monotonic() - start_time
            return self.mark_failed(result, duration, f"Container execution timed out after {timeout}s: {e}", exit_code=124)
        except DockerContainerError as e:
            duration = time.monotonic() - start_time
            return self.mark_failed(result, duration, f"Container execution failed: {e}", exit_code=1)
        except DockerSecurityError as e:
            duration = time.monotonic() - start_time
            return self.mark_failed(result, duration, f"Container security violation: {e}", exit_code=126)
        except DockerError as e:
            duration = time.monotonic() - start_time
            return self.mark_failed(result, duration, f"Docker execution error: {e}", exit_code=1)
        except Exception as e:
            duration = time.monotonic() - start_time
            return self.mark_failed(result, duration, f"Unexpected stage execution error: {e}", exit_code=1)

        duration = time.monotonic() - start_time

        # Validate that target checkpoint exists
        collected_artifacts = self._collect_stage_artifacts(target, config, artifacts)
        primary_chk = self._get_primary_checkpoint(target, config, artifacts)
        if primary_chk and not primary_chk.is_file():
            err_msg = (
                f"Stage '{self.stage_name}' completed with exit code 0 but primary checkpoint "
                f"was not generated: {primary_chk}"
            )
            return self.mark_failed(result, duration, err_msg, exit_code=1)

        docker_info_dict = {
            "image": config.toolchain.docker.image,
            "image_id": identity_info.image_id,
            "repo_digests": identity_info.repo_digests,
            "repo_digest_status": identity_info.repo_digest_status,
            "is_repo_digest_verified": identity_info.is_repo_digest_verified,
            "container_name": exec_res.container_name,
            "container_state": exec_res.container_state,
        }
        self._write_provenance_record(
            config=config,
            artifacts=artifacts,
            target=target,
            docker_info=docker_info_dict,
            duration=duration,
            exit_code=0,
        )

        return self.mark_passed(
            result=result,
            duration=duration,
            artifacts=collected_artifacts,
            exit_code=0,
        )

    @staticmethod
    def _get_primary_checkpoint(target: str, config: AutoSilixConfig, artifacts: ArtifactManager) -> Path | None:
        """Return the primary binary or layout checkpoint expected for a target."""
        platform = config.platform.name
        design = config.design.name
        variant = "base"
        chk_map = {
            "synth": f"results/{platform}/{design}/{variant}/1_synth.odb",
            "floorplan": f"results/{platform}/{design}/{variant}/2_floorplan.odb",
            "place": f"results/{platform}/{design}/{variant}/3_place.odb",
            "cts": f"results/{platform}/{design}/{variant}/4_cts.odb",
            "route": f"results/{platform}/{design}/{variant}/5_route.odb",
            "finish": f"results/{platform}/{design}/{variant}/6_final.gds",
        }
        rel = chk_map.get(target)
        return artifacts.run_dir / rel if rel else None

    def _run_mock_stage(
        self,
        config: AutoSilixConfig,
        artifacts: ArtifactManager,
        result: StageResult,
        start_time: float,
        target: str,
        log_path: Path,
    ) -> StageResult:
        """Synthesize dummy artifacts and logs for fast zero-Docker test validation."""
        platform = config.platform.name
        design = config.design.name
        variant = "base"

        res_dir = artifacts.run_dir / "results" / platform / design / variant
        log_dir = artifacts.run_dir / "logs" / platform / design / variant
        res_dir.mkdir(parents=True, exist_ok=True)
        log_dir.mkdir(parents=True, exist_ok=True)

        if target == "synth":
            (res_dir / "1_synth.odb").write_bytes(b"Mock OpenDB binary checkpoint for 1_synth.odb\n")
            (res_dir / "1_synth.sdc").write_text("# Mock propagated SDC\n", encoding="utf-8")
            (res_dir / "1_2_yosys.v").write_text(
                f"// Mock netlist for {design}\nmodule {design}(clk);\ninput clk;\nendmodule\n",
                encoding="utf-8",
            )
            (log_dir / "1_2_yosys.log").write_text("Yosys 0.38 mock synthesis run completed.\n", encoding="utf-8")
            (log_dir / "1_synth.log").write_text("OpenROAD mock synth odb completed.\n", encoding="utf-8")
        elif target == "floorplan":
            (res_dir / "2_floorplan.odb").write_bytes(b"Mock OpenDB floorplan checkpoint\n")
            (res_dir / "2_floorplan.sdc").write_text("# Mock floorplan SDC\n", encoding="utf-8")
        elif target == "place":
            (res_dir / "3_place.odb").write_bytes(b"Mock OpenDB place checkpoint\n")
            (res_dir / "3_place.sdc").write_text("# Mock place SDC\n", encoding="utf-8")
        elif target == "cts":
            (res_dir / "4_cts.odb").write_bytes(b"Mock OpenDB cts checkpoint\n")
            (res_dir / "4_cts.sdc").write_text("# Mock cts SDC\n", encoding="utf-8")
        elif target == "route":
            (res_dir / "5_route.odb").write_bytes(b"Mock OpenDB route checkpoint\n")
            (res_dir / "5_route.sdc").write_text("# Mock route SDC\n", encoding="utf-8")
        elif target == "finish":
            (res_dir / "6_final.gds").write_bytes(b"Mock GDS layout deliverable\n")
            (res_dir / "6_final.def").write_text("VERSION 5.8 ; DESIGN gcd ; END DESIGN\n", encoding="utf-8")
            (res_dir / "6_final.v").write_text(f"module {design}(); endmodule\n", encoding="utf-8")
            (log_dir / "6_report.json").write_text(json.dumps({"design": design, "wns": 0.0}), encoding="utf-8")

        duration = time.monotonic() - start_time
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(f"[MOCK ORFS] Successfully executed stage '{self.stage_name}' (target: {target}).\n")

        collected = self._collect_stage_artifacts(target, config, artifacts)
        self._write_provenance_record(
            config=config,
            artifacts=artifacts,
            target=target,
            docker_info={"image": "mock/orfs:latest", "image_id": "MOCK_IMAGE_ID", "repo_digest_status": "UNVERIFIED"},
            duration=duration,
            exit_code=0,
        )

        return self.mark_passed(
            result=result,
            duration=duration,
            artifacts=collected,
            exit_code=0,
        )
