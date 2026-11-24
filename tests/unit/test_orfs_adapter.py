"""Unit tests for OpenROAD-flow-scripts (ORFS) tool adapter."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from autosilix.adapters import get_adapter_for_stage
from autosilix.adapters.orfs import (
    PINNED_ORFS_COMMIT,
    STAGE_TO_ORFS_TARGET,
    ORFSAdapter,
)
from autosilix.adapters.simulator import SimulatorAdapter
from autosilix.artifacts import ArtifactManager
from autosilix.config import (
    AutoSilixConfig,
    DesignConfig,
    DockerConfig,
    PlatformConfig,
    ProportionalIOConfig,
    TimingConfig,
    ToolchainConfig,
    VirtualClockConfig,
)
from autosilix.docker.client import (
    ContainerExecutionResult,
    DockerClient,
    DockerIdentityInfo,
)
from autosilix.docker.path import PathTranslator
from autosilix.exceptions import (
    DockerDaemonUnreachableError,
    DockerImageMismatchError,
    DockerOOMError,
    DockerTimeoutError,
)
from autosilix.stages import StageState


@pytest.fixture
def gcd_config(tmp_path: Path) -> AutoSilixConfig:
    """Fixture providing a verified AutoSilixConfig for the GCD benchmark on SKY130HD."""
    rtl_file = tmp_path / "gcd.v"
    rtl_file.write_text("module gcd(input clk); endmodule\n", encoding="utf-8")

    return AutoSilixConfig(
        schema_version="2.0",
        design=DesignConfig(
            name="gcd",
            top_module="gcd",
            sources=[str(rtl_file)],
        ),
        platform=PlatformConfig(
            name="sky130hd",
            standard_cell_variant="sky130_fd_sc_hd",
        ),
        timing=TimingConfig(
            clock_name="core_clock",
            clock_port="clk",
            clock_period_ns=2.40,
            clock_uncertainty_ns=0.05,
            clock_latency_ns=0.290,
            proportional_io=ProportionalIOConfig(enabled=True, input_delay_pct=0.20, output_delay_pct=0.20),
            virtual_clock=VirtualClockConfig(enabled=True, name="vclk_core_clock"),
        ),
        toolchain=ToolchainConfig(
            threads=8,
            docker=DockerConfig(
                image="openroad/orfs:latest",
                image_digest="sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347",
                container_workspace="/workspace",
            ),
        ),
    )


def test_orfs_adapter_stage_mapping() -> None:
    """Verify that all pipeline stages map correctly to native ORFS Makefile targets."""
    adapter = ORFSAdapter("synthesis")
    for stage, target in STAGE_TO_ORFS_TARGET.items():
        assert adapter._map_stage_to_target(stage) == target

    with pytest.raises(ValueError, match="Unknown workflow stage"):
        adapter._map_stage_to_target("invalid_stage_xyz")


def test_orfs_adapter_generate_config_mk(gcd_config: AutoSilixConfig, tmp_path: Path) -> None:
    """Verify generated config.mk syntax, variable translation, integer percentage, and LF endings."""
    mgr = ArtifactManager("gcd", "run_cfg_test", base_runs_dir=tmp_path)
    mgr.initialize_run_dir()

    translator = PathTranslator(
        host_workspace_root=tmp_path,
        container_workspace_root="/workspace",
    )
    adapter = ORFSAdapter("synthesis")
    config_mk = adapter.generate_config_mk(
        config=gcd_config,
        artifacts=mgr,
        translator=translator,
        container_sdc_path="/workspace/run_cfg_test/constraint.sdc",
    )

    assert config_mk.is_file()

    # Raw bytes check for LF line endings (zero CRLF)
    raw_bytes = config_mk.read_bytes()
    assert b"\r\n" not in raw_bytes, "Found CRLF line endings in config.mk!"
    assert b"\n" in raw_bytes

    text = config_mk.read_text(encoding="utf-8")
    assert "export DESIGN_NAME            = gcd" in text
    assert "export PLATFORM               = sky130hd" in text
    assert "export SDC_FILE               = /workspace/run_cfg_test/constraint.sdc" in text
    # Verify integer percentage (40 from 0.40)
    assert "export CORE_UTILIZATION       = 40" in text
    assert "export CORE_ASPECT_RATIO      = 1.0" in text
    assert "export CORE_MARGIN            = 10.0" in text
    assert "export NUM_CORES              = 8" in text
    assert "export WORK_HOME              = /workspace/gcd/run_cfg_test" in text

    # GCD on sky130hd tunings
    assert "export ADDER_MAP_FILE         :=" in text
    assert "export TNS_END_PERCENT        = 100" in text
    assert "export SWAP_ARITH_OPERATORS   = 1" in text
    assert "export OPENROAD_HIERARCHICAL  = 1" in text


def test_orfs_adapter_mock_execution(gcd_config: AutoSilixConfig, tmp_path: Path) -> None:
    """Verify mock execution creates all expected synthesis checkpoints, logs, and provenance."""
    mgr = ArtifactManager("gcd", "run_mock_test", base_runs_dir=tmp_path)
    mgr.initialize_run_dir()

    adapter = ORFSAdapter("synthesis")
    res = adapter.execute(config=gcd_config, artifacts=mgr, mock=True)

    assert res.state == StageState.PASS
    assert res.exit_code == 0
    assert res.duration_seconds >= 0.0

    # Verify generated deliverables on disk
    base_dir = mgr.run_dir / "results" / "sky130hd" / "gcd" / "base"
    assert (base_dir / "1_synth.odb").is_file()
    assert (base_dir / "1_synth.sdc").is_file()
    assert (base_dir / "1_2_yosys.v").is_file()

    # Verify logs
    log_dir = mgr.run_dir / "logs" / "sky130hd" / "gcd" / "base"
    assert (log_dir / "1_2_yosys.log").is_file()
    assert (log_dir / "1_synth.log").is_file()
    assert (mgr.run_dir / "logs" / "synthesis.log").is_file()

    # Verify provenance
    prov_file = mgr.run_dir / "provenance.json"
    assert prov_file.is_file()
    data = json.loads(prov_file.read_text(encoding="utf-8"))
    assert data["stage"] == "synthesis"
    assert data["orfs_target"] == "synth"
    assert data["orfs"]["pinned_commit"] == PINNED_ORFS_COMMIT
    assert data["platform"]["name"] == "sky130hd"
    assert data["platform"]["tracking_commit"] == "UNVERIFIED"
    assert "hashes" in data
    assert data["hashes"]["config_mk_sha256"] != ""
    assert data["hashes"]["constraint_sdc_sha256"] != ""


def test_orfs_adapter_docker_command_construction(gcd_config: AutoSilixConfig, tmp_path: Path) -> None:
    """Verify Docker command array, environment variables, and argument security."""
    mgr = ArtifactManager("gcd", "run_cmd_test", base_runs_dir=tmp_path)
    mgr.initialize_run_dir()

    adapter = ORFSAdapter("synthesis")

    mock_client = MagicMock(spec=DockerClient)
    mock_identity = DockerIdentityInfo(
        image_id="sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347",
        repo_digests=[],
        repo_tags=["openroad/orfs:latest"],
        repo_digest_status="UNVERIFIED",
    )
    mock_client.verify_image_identity.return_value = mock_identity

    mock_exec_res = ContainerExecutionResult(
        exit_code=0,
        classification="SUCCESS",
        stdout="Synth completed successfully\n",
        container_name="autosilix_synthesis_abc12345",
    )
    mock_client.run_container.return_value = mock_exec_res

    # Pre-populate expected primary checkpoint so checkpoint existence check passes
    chk_file = mgr.run_dir / "results" / "sky130hd" / "gcd" / "base" / "1_synth.odb"
    chk_file.parent.mkdir(parents=True, exist_ok=True)
    chk_file.write_bytes(b"Simulated 1_synth.odb\n")

    with patch("autosilix.adapters.orfs.DockerClient", return_value=mock_client):
        res = adapter.execute(config=gcd_config, artifacts=mgr, mock=False)

    assert res.state == StageState.PASS
    assert res.exit_code == 0

    # Verify verify_image_identity called with exact argument names
    mock_client.verify_image_identity.assert_called_once_with(
        expected_image_id=gcd_config.toolchain.docker.image_digest,
        image_name_or_id=gcd_config.toolchain.docker.image,
    )

    # Verify run_container called with exact arguments
    mock_client.run_container.assert_called_once()
    _, kwargs = mock_client.run_container.call_args

    command = kwargs["command"]
    assert command[0] == "make"
    assert command[1] == "-C"
    assert command[2] == "/OpenROAD-flow-scripts/flow"
    assert command[3].startswith("DESIGN_CONFIG=")
    assert command[4] == "synth"

    env = kwargs["environment"]
    assert "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin" in env["PATH"]
    assert "/OpenROAD-flow-scripts/tools/install/yosys/bin" in env["PATH"]
    assert env["FLOW_HOME"] == "/OpenROAD-flow-scripts/flow"
    assert env["OPENROAD"] == "/OpenROAD-flow-scripts/tools/OpenROAD"
    assert kwargs["workdir"] == "/OpenROAD-flow-scripts/flow"


def test_orfs_adapter_error_handling_oom(gcd_config: AutoSilixConfig, tmp_path: Path) -> None:
    """Verify DockerOOMError is mapped cleanly to FAIL with exit code 137."""
    mgr = ArtifactManager("gcd", "run_oom_test", base_runs_dir=tmp_path)
    mgr.initialize_run_dir()
    adapter = ORFSAdapter("synthesis")

    mock_client = MagicMock(spec=DockerClient)
    mock_client.verify_image_identity.return_value = DockerIdentityInfo(image_id="sha256:6810dbf0...")
    mock_client.run_container.side_effect = DockerOOMError("Container killed by OOM (exit code 137)")

    with patch("autosilix.adapters.orfs.DockerClient", return_value=mock_client):
        res = adapter.execute(config=gcd_config, artifacts=mgr, mock=False)

    assert res.state == StageState.FAIL
    assert res.exit_code == 137
    assert "Out of Memory" in (res.error_summary or "")


def test_orfs_adapter_error_handling_timeout(gcd_config: AutoSilixConfig, tmp_path: Path) -> None:
    """Verify DockerTimeoutError is mapped cleanly to FAIL with exit code 124."""
    mgr = ArtifactManager("gcd", "run_timeout_test", base_runs_dir=tmp_path)
    mgr.initialize_run_dir()
    adapter = ORFSAdapter("synthesis")

    mock_client = MagicMock(spec=DockerClient)
    mock_client.verify_image_identity.return_value = DockerIdentityInfo(image_id="sha256:6810dbf0...")
    mock_client.run_container.side_effect = DockerTimeoutError("Timed out after 300s")

    with patch("autosilix.adapters.orfs.DockerClient", return_value=mock_client):
        res = adapter.execute(config=gcd_config, artifacts=mgr, mock=False)

    assert res.state == StageState.FAIL
    assert res.exit_code == 124
    assert "timed out" in (res.error_summary or "")


def test_orfs_adapter_error_handling_identity_mismatch(gcd_config: AutoSilixConfig, tmp_path: Path) -> None:
    """Verify DockerImageMismatchError is mapped cleanly to FAIL with exit code 125."""
    mgr = ArtifactManager("gcd", "run_mismatch_test", base_runs_dir=tmp_path)
    mgr.initialize_run_dir()
    adapter = ORFSAdapter("synthesis")

    mock_client = MagicMock(spec=DockerClient)
    mock_client.verify_image_identity.side_effect = DockerImageMismatchError("Image ID mismatch")

    with patch("autosilix.adapters.orfs.DockerClient", return_value=mock_client):
        res = adapter.execute(config=gcd_config, artifacts=mgr, mock=False)

    assert res.state == StageState.FAIL
    assert res.exit_code == 125
    assert "identity verification failed" in (res.error_summary or "")


def test_orfs_adapter_error_handling_daemon_unreachable(gcd_config: AutoSilixConfig, tmp_path: Path) -> None:
    """Verify DockerDaemonUnreachableError is mapped cleanly to FAIL with exit code 125."""
    mgr = ArtifactManager("gcd", "run_daemon_test", base_runs_dir=tmp_path)
    mgr.initialize_run_dir()
    adapter = ORFSAdapter("synthesis")

    mock_client = MagicMock(spec=DockerClient)
    mock_client.verify_image_identity.side_effect = DockerDaemonUnreachableError("Daemon unreachable")

    with patch("autosilix.adapters.orfs.DockerClient", return_value=mock_client):
        res = adapter.execute(config=gcd_config, artifacts=mgr, mock=False)

    assert res.state == StageState.FAIL
    assert res.exit_code == 125
    assert "identity verification failed" in (res.error_summary or "")


def test_orfs_adapter_missing_checkpoint_fails(gcd_config: AutoSilixConfig, tmp_path: Path) -> None:
    """Verify that if make exits 0 but primary checkpoint is absent, stage fails."""
    mgr = ArtifactManager("gcd", "run_missing_chk_test", base_runs_dir=tmp_path)
    mgr.initialize_run_dir()
    adapter = ORFSAdapter("synthesis")

    mock_client = MagicMock(spec=DockerClient)
    mock_client.verify_image_identity.return_value = DockerIdentityInfo(image_id="sha256:6810dbf0...")
    mock_client.run_container.return_value = ContainerExecutionResult(
        exit_code=0, classification="SUCCESS", stdout="OK", container_name="test_cnt"
    )

    with patch("autosilix.adapters.orfs.DockerClient", return_value=mock_client):
        res = adapter.execute(config=gcd_config, artifacts=mgr, mock=False)

    assert res.state == StageState.FAIL
    assert res.exit_code == 1
    assert "primary checkpoint was not generated" in (res.error_summary or "")


def test_get_adapter_for_stage_orfs_backend() -> None:
    """Verify get_adapter_for_stage returns ORFSAdapter when backend='orfs' is requested."""
    synth_adapter = get_adapter_for_stage("synthesis", backend="orfs")
    assert isinstance(synth_adapter, ORFSAdapter)
    assert synth_adapter.stage_name == "synthesis"

    floorplan_adapter = get_adapter_for_stage("floorplan", backend="orfs")
    assert isinstance(floorplan_adapter, ORFSAdapter)
    assert floorplan_adapter.stage_name == "floorplan"

    route_adapter = get_adapter_for_stage("routing", backend="orfs")
    assert isinstance(route_adapter, ORFSAdapter)
    assert route_adapter.stage_name == "routing"

    # rtl_simulation remains SimulatorAdapter even under ORFS backend
    sim_adapter = get_adapter_for_stage("rtl_simulation", backend="orfs")
    assert isinstance(sim_adapter, SimulatorAdapter)
