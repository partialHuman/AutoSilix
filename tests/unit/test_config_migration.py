"""Unit tests for configuration migration matrix (MIG-01 through MIG-09)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
import yaml

from autosilix.config import ConfigManager, load_config
from autosilix.exceptions import ValidationError


@pytest.fixture
def repo_root() -> Path:
    """Locate the repository root directory."""
    return Path(__file__).resolve().parent.parent.parent


@pytest.fixture
def dummy_rtl(tmp_path: Path) -> Path:
    """Create a temporary dummy RTL file for tests."""
    rtl = tmp_path / "dummy.v"
    rtl.write_text("module dummy(input clk, output reg q); always @(posedge clk) q <= ~q; endmodule\n", encoding="utf-8")
    return rtl


def test_mig_01_sequence_detector_yaml(repo_root: Path) -> None:
    """MIG-01: In-memory migration of real existing sequence_detector.yaml."""
    cfg_path = repo_root / "configs" / "designs" / "sequence_detector.yaml"
    assert cfg_path.is_file(), f"File missing: {cfg_path}"

    # Read original file content to verify non-mutation later
    orig_content = cfg_path.read_text(encoding="utf-8")

    cfg = ConfigManager.load(cfg_path, workspace_root=repo_root)

    # Assert upgraded schema version in memory
    assert cfg.schema_version == "2.0"
    assert cfg.design.name == "sequence_detector"
    assert cfg.design.top_module == "sequence_detector"
    assert len(cfg.design.sources) >= 1
    assert Path(cfg.design.sources[0]).is_file()

    # Assert timing parameters migrated correctly
    assert cfg.timing.clock_period_ns == 10.0
    assert cfg.timing.clock_port == "clk"
    assert cfg.timing.clock_uncertainty_ns == 0.25

    # Assert physical parameters migrated correctly
    assert cfg.physical.core_utilization == 0.35
    assert cfg.physical.core_aspect_ratio == 1.0
    assert cfg.physical.core_margin_um == 10.0

    # Assert backward-compatible accessors
    assert cfg.constraints.clock_period == 10.0
    assert cfg.pdk.name == "sky130"

    # Crucial assertion: file on disk was NOT mutated
    after_content = cfg_path.read_text(encoding="utf-8")
    assert orig_content == after_content, "Migration mutated configuration file on disk!"


def test_mig_02_omitted_optional_fields(tmp_path: Path, dummy_rtl: Path) -> None:
    """MIG-02: Injection of platform, physical, and toolchain defaults when optional fields are omitted."""
    cfg_file = tmp_path / "minimal.yaml"
    data = {
        "design_name": "minimal_top",
        "sources": [str(dummy_rtl)],
        "clock_period": 5.0,
    }
    cfg_file.write_text(yaml.safe_dump(data), encoding="utf-8")

    cfg = ConfigManager.load(cfg_file)

    assert cfg.schema_version == "2.0"
    assert cfg.design.name == "minimal_top"
    assert cfg.design.top_module == "minimal_top"
    assert cfg.timing.clock_period_ns == 5.0

    # Default platform
    assert cfg.platform.name == "sky130hd"
    assert cfg.platform.standard_cell_variant == "sky130_fd_sc_hd"

    # Default physical
    assert cfg.physical.core_utilization == 0.35
    assert cfg.physical.core_margin_um == 10.0

    # Default toolchain
    assert cfg.toolchain.threads == 8
    assert cfg.toolchain.timeout_seconds == 3600


def test_mig_03_explicit_legacy_defaults(tmp_path: Path, dummy_rtl: Path) -> None:
    """MIG-03: Preservation of explicit legacy settings without alteration."""
    cfg_file = tmp_path / "explicit_defaults.yaml"
    data = {
        "design_name": "custom_design",
        "top_module": "custom_top",
        "sources": [str(dummy_rtl)],
        "clock_period": 3.25,
        "clock_port": "custom_clk",
        "target_density": 0.55,
        "pdk": "asap7",
    }
    cfg_file.write_text(yaml.safe_dump(data), encoding="utf-8")

    cfg = ConfigManager.load(cfg_file)

    assert cfg.design.name == "custom_design"
    assert cfg.design.top_module == "custom_top"
    assert cfg.timing.clock_period_ns == 3.25
    assert cfg.timing.clock_port == "custom_clk"
    assert cfg.physical.core_utilization == 0.55
    assert cfg.platform.name == "asap7"


def test_mig_04_invalid_legacy_configuration(tmp_path: Path, dummy_rtl: Path) -> None:
    """MIG-04: Fast failure on invalid legacy configuration (e.g. non-positive clock period)."""
    # 1. Missing sources
    cfg_no_sources = tmp_path / "no_sources.yaml"
    cfg_no_sources.write_text(
        yaml.safe_dump({"design_name": "test", "clock_period": 10.0}),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        ConfigManager.load(cfg_no_sources)

    # 2. Non-positive clock period
    cfg_bad_period = tmp_path / "bad_period.yaml"
    cfg_bad_period.write_text(
        yaml.safe_dump({
            "design_name": "test",
            "sources": [str(dummy_rtl)],
            "clock_period": -5.0,
        }),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        ConfigManager.load(cfg_bad_period)


def test_mig_05_unknown_configuration_fields(tmp_path: Path, dummy_rtl: Path, caplog: pytest.LogCaptureFixture) -> None:
    """MIG-05: Emits warning and preserves unknown fields under extra_fields without dropping data."""
    cfg_file = tmp_path / "unknown_fields.yaml"
    data = {
        "design_name": "test_unknown",
        "sources": [str(dummy_rtl)],
        "clock_period": 4.0,
        "experimental_custom_hook": "run_opt.py",
        "custom_parameter": 42,
    }
    cfg_file.write_text(yaml.safe_dump(data), encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        cfg = ConfigManager.load(cfg_file)

    # Check that warning was logged
    assert "experimental_custom_hook" in caplog.text or "custom_parameter" in caplog.text

    # Check that unknown fields are preserved in extra_fields
    assert cfg.extra_fields.get("experimental_custom_hook") == "run_opt.py"
    assert cfg.extra_fields.get("custom_parameter") == 42


def test_mig_06_missing_schema_version(tmp_path: Path, dummy_rtl: Path) -> None:
    """MIG-06: Version auto-detection when schema_version key is absent."""
    cfg_file = tmp_path / "no_version.yaml"
    data = {
        "design_name": "legacy_inferred",
        "sources": [str(dummy_rtl)],
        "clock_period": 2.5,
    }
    cfg_file.write_text(yaml.safe_dump(data), encoding="utf-8")

    cfg = ConfigManager.load(cfg_file)
    assert cfg.schema_version == "2.0"
    assert cfg.design.name == "legacy_inferred"


def test_mig_07_explicit_v1_version(tmp_path: Path, dummy_rtl: Path) -> None:
    """MIG-07: In-memory migration of explicit schema_version: '1.0'."""
    cfg_file = tmp_path / "explicit_v1.yaml"
    data = {
        "schema_version": "1.0",
        "design": {
            "name": "explicit_v1_design",
            "top_module": "explicit_v1_design",
            "rtl_files": [str(dummy_rtl)],
        },
        "pdk": {"name": "sky130hd"},
        "flow": {"stages": ["synthesis"]},
        "constraints": {"clock_period": 8.0},
    }
    cfg_file.write_text(yaml.safe_dump(data), encoding="utf-8")

    cfg = ConfigManager.load(cfg_file)
    assert cfg.schema_version == "2.0"
    assert cfg.design.name == "explicit_v1_design"
    assert cfg.timing.clock_period_ns == 8.0


def test_mig_08_explicit_v2_version(tmp_path: Path, dummy_rtl: Path) -> None:
    """MIG-08: Direct loading of schema_version: '2.0' without migration overhead."""
    cfg_file = tmp_path / "valid_v2.yaml"
    data = {
        "schema_version": "2.0",
        "design": {
            "name": "gcd_v2",
            "top_module": "gcd",
            "sources": [str(dummy_rtl)],
        },
        "platform": {
            "name": "sky130hd",
            "standard_cell_variant": "sky130_fd_sc_hd",
        },
        "timing": {
            "clock_name": "core_clock",
            "clock_port": "clk",
            "clock_period_ns": 2.40,
            "clock_uncertainty_ns": 0.05,
            "proportional_io": {
                "enabled": True,
                "input_delay_pct": 0.20,
                "output_delay_pct": 0.20,
            },
            "virtual_clock": {
                "enabled": True,
                "name": "vclk_core_clock",
            },
        },
        "physical": {
            "core_utilization": 0.40,
            "core_aspect_ratio": 1.0,
            "core_margin_um": 10.0,
        },
        "toolchain": {
            "backend": "orfs",
            "execution_mode": "docker",
            "threads": 8,
            "timeout_seconds": 3600,
        },
    }
    cfg_file.write_text(yaml.safe_dump(data), encoding="utf-8")

    cfg = load_config(cfg_file)
    assert cfg.schema_version == "2.0"
    assert cfg.design.name == "gcd_v2"
    assert cfg.timing.clock_period_ns == 2.40
    assert cfg.timing.proportional_io.input_delay_pct == 0.20
    assert cfg.physical.core_utilization == 0.40
    assert cfg.toolchain.backend.value == "orfs"


def test_mig_09_unsupported_future_version(tmp_path: Path, dummy_rtl: Path) -> None:
    """MIG-09: Rejection of future unsupported schema versions (e.g., '3.0')."""
    cfg_file = tmp_path / "future_v3.yaml"
    data = {
        "schema_version": "3.0",
        "design_name": "future_top",
        "sources": [str(dummy_rtl)],
        "clock_period": 1.0,
    }
    cfg_file.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(ValidationError, match="Unsupported schema version '3.0'"):
        ConfigManager.load(cfg_file)
