"""Real Docker-based ORFS synthesis smoke test for GCD on SKY130HD (M1.3c).

This integration test executes genuine synthesis using OpenROAD-flow-scripts
inside Docker (openroad/orfs:latest) for the reference GCD design on SKY130HD.

Strict execution gates:
- Gated by @pytest.mark.docker and AUTOSILIX_RUN_DOCKER_TESTS=1.
- Without opt-in, skips safely with zero Docker interaction.
- Never pulls, replaces, or mutates Docker images.
- Validates genuine OpenDB checkpoints, gate-level netlists, SDC constraints,
  execution logs, and cryptographic provenance. Rejects mock artifacts.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from autosilix.adapters.orfs import PINNED_ORFS_COMMIT, ORFSAdapter
from autosilix.artifacts import ArtifactManager
from autosilix.config import AutoSilixConfig, load_config
from autosilix.docker import get_docker_test_skip_reason
from autosilix.stages import StageState

skip_reason = get_docker_test_skip_reason()
requires_docker = pytest.mark.skipif(skip_reason is not None, reason=skip_reason or "")


def validate_synthesis_outputs(
    artifacts: ArtifactManager,
    config: AutoSilixConfig,
    require_genuine: bool = True,
) -> dict[str, Path]:
    """Validate that synthesis produced genuine deliverables, logs, and provenance.

    Raises AssertionError if any checkpoint is missing, truncated, or contains mock data.
    """
    platform = config.platform.name
    design = config.design.name
    variant = "base"

    res_dir = artifacts.run_dir / "results" / platform / design / variant
    log_dir = artifacts.run_dir / "logs" / platform / design / variant

    odb_path = res_dir / "1_synth.odb"
    netlist_path = res_dir / "1_2_yosys.v"
    sdc_path = res_dir / "1_synth.sdc"
    yosys_log = log_dir / "1_2_yosys.log"
    synth_log = log_dir / "1_synth.log"
    stage_log = artifacts.get_log_path("synthesis")
    prov_path = artifacts.run_dir / "provenance.json"

    # 1. OpenDB checkpoint validation
    assert odb_path.is_file(), f"Expected OpenDB checkpoint at {odb_path}"
    odb_bytes = odb_path.read_bytes()
    assert len(odb_bytes) > 0, "OpenDB file is empty"
    if require_genuine:
        assert not odb_bytes.startswith(b"Mock OpenDB"), (
            f"Expected genuine OpenDB checkpoint, found mock data in {odb_path}"
        )
        assert len(odb_bytes) >= 100_000, (
            f"Genuine OpenDB checkpoint for GCD should exceed 100KB, got {len(odb_bytes)} bytes"
        )
        # Verify presence of non-ASCII binary bytes typical of OpenDB binary serialization
        has_binary = any(b < 9 or (b > 13 and b < 32) or b > 126 for b in odb_bytes[:1024])
        assert has_binary, f"OpenDB checkpoint {odb_path} does not appear to be binary"

    # 2. Synthesized gate-level Verilog validation
    assert netlist_path.is_file(), f"Expected synthesized netlist at {netlist_path}"
    v_text = netlist_path.read_text(encoding="utf-8", errors="replace")
    assert len(v_text) > 0, "Netlist file is empty"
    if require_genuine:
        assert not v_text.startswith("// Mock netlist"), (
            f"Expected genuine netlist, found mock data in {netlist_path}"
        )
        assert len(v_text) >= 5_000, (
            f"Genuine synthesized netlist for GCD should exceed 5KB, got {len(v_text)} characters"
        )
        assert f"module {design}" in v_text, f"Module '{design}' declaration missing from netlist"
        # Must contain mapped sky130hd standard cells
        assert "sky130_fd_sc_hd__" in v_text, (
            f"Synthesized netlist does not contain SKY130 standard cells in {netlist_path}"
        )
        # Check standard I/O ports for GCD
        for port in ["clk", "req_val", "req_rdy", "resp_val", "resp_rdy"]:
            assert port in v_text, f"Expected port '{port}' missing from synthesized netlist"

    # 3. Propagated SDC constraint validation
    assert sdc_path.is_file(), f"Expected propagated SDC at {sdc_path}"
    sdc_text = sdc_path.read_text(encoding="utf-8", errors="replace")
    assert len(sdc_text) > 0, "SDC file is empty"
    if require_genuine:
        assert not sdc_text.startswith("# Mock propagated SDC"), (
            f"Expected genuine SDC, found mock data in {sdc_path}"
        )
        assert "create_clock" in sdc_text, "Missing create_clock command in SDC"
        assert "core_clock" in sdc_text, "Missing core_clock clock definition in SDC"
        assert "2.4" in sdc_text, "Missing clock period 2.40ns in SDC"
        # Clock latency correction check (M1.3a requirement)
        assert "set_clock_latency 0.2900" in sdc_text or "set_clock_latency 0.29" in sdc_text, (
            f"Configured clock latency (0.290ns) missing from SDC: {sdc_text}"
        )

    # 4. Synthesis log validation
    assert yosys_log.is_file(), f"Expected Yosys log at {yosys_log}"
    yosys_text = yosys_log.read_text(encoding="utf-8", errors="replace")
    assert synth_log.is_file(), f"Expected OpenROAD synth log at {synth_log}"
    synth_text = synth_log.read_text(encoding="utf-8", errors="replace")
    assert stage_log.is_file(), f"Expected stage execution log at {stage_log}"
    stage_text = stage_log.read_text(encoding="utf-8", errors="replace")

    if require_genuine:
        assert "Yosys 0.38 mock" not in yosys_text, "Found mock Yosys log"
        assert "OpenROAD mock synth" not in synth_text, "Found mock OpenROAD log"
        assert "[MOCK ORFS]" not in stage_text, "Found [MOCK ORFS] header in stage log"
        assert "Yosys" in yosys_text or "yosys" in yosys_text, "Yosys tool output missing from log"
        assert "OpenROAD" in synth_text or "openroad" in synth_text, "OpenROAD output missing from log"

    # 5. Provenance validation
    assert prov_path.is_file(), f"Expected provenance file at {prov_path}"
    with open(prov_path, encoding="utf-8") as f:
        prov = json.load(f)

    assert prov.get("stage") == "synthesis"
    assert prov.get("orfs_target") == "synth"
    assert prov.get("run_id") == artifacts.run_id
    assert prov.get("exit_code") == 0

    # Docker provenance
    docker_data = prov.get("docker", {})
    if require_genuine:
        assert docker_data.get("image") == "openroad/orfs:latest"
        assert docker_data.get("image_id", "").startswith("sha256:6810dbf0")
        assert docker_data.get("image_id") != "MOCK_IMAGE_ID"
        assert docker_data.get("repo_digest_status") == "UNVERIFIED", (
            "RepoDigest must be UNVERIFIED when no expected repo digest is provided"
        )
        assert docker_data.get("is_repo_digest_verified") is False
        assert docker_data.get("container_name", "").startswith("autosilix_synthesis_")
        state = docker_data.get("container_state", {})
        assert state.get("ExitCode") == 0
    else:
        assert docker_data.get("image_id") == "MOCK_IMAGE_ID"

    # ORFS submodule tracking
    assert prov.get("orfs", {}).get("pinned_commit") == PINNED_ORFS_COMMIT

    # Cryptographic input hashes
    hashes = prov.get("hashes", {})
    rtl_hashes = hashes.get("rtl_sources", {})
    for src in config.design.sources:
        p_src = Path(src)
        if p_src.is_file():
            assert str(src) in rtl_hashes, f"Missing RTL hash for {src}"
            assert len(rtl_hashes[str(src)]) == 64, f"Invalid SHA-256 hash for {src}"

    assert len(hashes.get("config_yaml_sha256", "")) == 64
    assert len(hashes.get("config_mk_sha256", "")) == 64
    assert len(hashes.get("constraint_sdc_sha256", "")) == 64

    # Unverified toolchain binaries (to be resolved in future milestones)
    tb = prov.get("toolchain_binaries", {})
    assert tb.get("yosys_version") == "UNVERIFIED"
    assert tb.get("openroad_version") == "UNVERIFIED"
    assert prov.get("platform", {}).get("tracking_commit") == "UNVERIFIED"

    return {
        "odb": odb_path,
        "netlist": netlist_path,
        "sdc": sdc_path,
        "yosys_log": yosys_log,
        "synth_log": synth_log,
        "stage_log": stage_log,
        "provenance": prov_path,
    }


@pytest.mark.docker
@requires_docker
def test_orfs_smoke_real_docker_synthesis(tmp_path: Path) -> None:
    """Execute real Docker-based synthesis for GCD on SKY130HD and validate all deliverables."""
    config_file = Path("configs/designs/gcd_sky130hd.yaml")
    assert config_file.is_file(), f"Target design config not found: {config_file}"
    config = load_config(config_file)

    # Use unique isolated run directory under tmp_path
    smoke_runs_dir = tmp_path / "smoke_runs"
    artifacts = ArtifactManager(
        design_name=config.design.name,
        base_runs_dir=smoke_runs_dir,
    )
    artifacts.initialize_run_dir()
    artifacts.snapshot_config(config.raw_dict)

    adapter = ORFSAdapter(stage_name="synthesis")

    # Execute genuine Docker synthesis flow
    result = adapter.execute(config=config, artifacts=artifacts, mock=False)

    # Validate execution outcome
    assert result.state == StageState.PASS, f"Synthesis failed with error: {result.error_summary}"
    assert result.exit_code == 0, f"Expected exit code 0, got {result.exit_code}"
    assert result.duration_seconds > 0, "Execution duration must be positive"

    # Validate all deliverables, netlist content, and provenance
    paths = validate_synthesis_outputs(artifacts, config, require_genuine=True)
    assert paths["odb"].stat().st_size > 100_000
    assert paths["netlist"].stat().st_size > 5_000


def test_orfs_smoke_validator_rejects_mock_execution(tmp_path: Path) -> None:
    """Verify that the validation suite strictly rejects mock artifacts and mock provenance."""
    config_file = Path("configs/designs/gcd_sky130hd.yaml")
    config = load_config(config_file)

    artifacts = ArtifactManager(
        design_name=config.design.name,
        base_runs_dir=tmp_path / "mock_runs",
    )
    artifacts.initialize_run_dir()
    artifacts.snapshot_config(config.raw_dict)

    adapter = ORFSAdapter(stage_name="synthesis")
    result = adapter.execute(config=config, artifacts=artifacts, mock=True)
    assert result.state == StageState.PASS

    # Calling validator with require_genuine=True MUST raise AssertionError
    with pytest.raises(AssertionError) as exc_info:
        validate_synthesis_outputs(artifacts, config, require_genuine=True)

    err_text = str(exc_info.value)
    # Confirm that rejection occurred because of mock data
    assert "mock" in err_text.lower() or "MOCK" in err_text or "exceed 100KB" in err_text


def test_orfs_smoke_safely_skipped_without_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify that without AUTOSILIX_RUN_DOCKER_TESTS=1, tests skip safely with zero Docker calls."""
    monkeypatch.delenv("AUTOSILIX_RUN_DOCKER_TESTS", raising=False)
    reason = get_docker_test_skip_reason()
    assert reason is not None
    assert "skipped by default" in reason
    assert "AUTOSILIX_RUN_DOCKER_TESTS=1" in reason
