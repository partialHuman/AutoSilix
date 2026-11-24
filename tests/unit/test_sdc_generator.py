"""Unit tests for standardized Synopsys Design Constraints (SDC) generator."""

from __future__ import annotations

from pathlib import Path

import pytest

from autosilix.config import (
    AutoSilixConfig,
    DesignConfig,
    PlatformConfig,
    ProportionalIOConfig,
    TimingConfig,
    VirtualClockConfig,
)
from autosilix.sdc import SDCGenerator


@pytest.fixture
def sample_timing_config() -> TimingConfig:
    return TimingConfig(
        clock_name="core_clock",
        clock_port="clk",
        clock_period_ns=2.40,
        clock_uncertainty_ns=0.05,
        proportional_io=ProportionalIOConfig(
            enabled=True,
            input_delay_pct=0.20,
            output_delay_pct=0.20,
        ),
        virtual_clock=VirtualClockConfig(
            enabled=True,
            name="vclk_core_clock",
        ),
    )


@pytest.fixture
def sample_design_config() -> DesignConfig:
    return DesignConfig(
        name="gcd",
        top_module="gcd",
        sources=["rtl/gcd.v"],
    )


def test_sdc_generation_syntax(sample_timing_config: TimingConfig, sample_design_config: DesignConfig) -> None:
    """Validate exact SDC constraint command syntax and parameter rendering."""
    gen = SDCGenerator(timing=sample_timing_config, design=sample_design_config)
    sdc_text = gen.generate()

    assert "current_design gcd" in sdc_text
    assert "create_clock [get_ports clk] -name core_clock -period 2.4000" in sdc_text
    assert "set_clock_uncertainty 0.0500 [get_clocks core_clock]" in sdc_text
    assert "create_clock -name vclk_core_clock -period 2.4000" in sdc_text
    assert "set clk_io_pct 0.2000" in sdc_text
    assert "set all_inputs_wo_clk [remove_from_collection [all_inputs] $clk_port]" in sdc_text
    assert "set_input_delay [expr 2.4000 * $clk_io_pct] -clock vclk_core_clock $all_inputs_wo_clk" in sdc_text
    assert "set_output_delay [expr 2.4000 * $clk_io_pct] -clock vclk_core_clock [all_outputs]" in sdc_text


def test_sdc_from_config(sample_timing_config: TimingConfig, sample_design_config: DesignConfig) -> None:
    """Validate SDC generation from root AutoSilixConfig."""
    cfg = AutoSilixConfig(
        schema_version="2.0",
        design=sample_design_config,
        platform=PlatformConfig(name="sky130hd"),
        timing=sample_timing_config,
    )
    gen = SDCGenerator.from_config(cfg)
    sdc_text = gen.generate()

    assert "current_design gcd" in sdc_text
    assert "create_clock [get_ports clk] -name core_clock -period 2.4000" in sdc_text


def test_sdc_explicit_lf_line_endings(
    tmp_path: Path,
    sample_timing_config: TimingConfig,
    sample_design_config: DesignConfig,
) -> None:
    """Verify generated SDC file written to disk uses explicit LF line endings with zero CRLF."""
    gen = SDCGenerator(timing=sample_timing_config, design=sample_design_config)
    target_file = tmp_path / "out" / "constraint.sdc"

    written_path = gen.write(target_file)
    assert written_path.is_file()

    # Read as raw bytes to inspect line endings
    raw_bytes = target_file.read_bytes()
    assert b"\r\n" not in raw_bytes, "Found Windows CRLF line endings in SDC file!"
    assert b"\n" in raw_bytes, "Missing LF line endings in SDC file!"


def test_sdc_custom_sdc_override(
    tmp_path: Path,
    sample_timing_config: TimingConfig,
    sample_design_config: DesignConfig,
) -> None:
    """Verify that when custom_sdc_path is specified, its content overrides auto-generation."""
    custom_sdc = tmp_path / "custom.sdc"
    custom_sdc.write_text("# Custom handcrafted SDC\ncreate_clock -period 1.5 [get_ports clk]\n", encoding="utf-8")

    sample_timing_config.custom_sdc_path = str(custom_sdc)
    gen = SDCGenerator(timing=sample_timing_config, design=sample_design_config)
    sdc_text = gen.generate()

    assert "# Custom handcrafted SDC" in sdc_text
    assert "create_clock -period 1.5 [get_ports clk]" in sdc_text
    assert "current_design gcd" not in sdc_text


def test_sdc_disabled_proportional_io(
    sample_timing_config: TimingConfig,
    sample_design_config: DesignConfig,
) -> None:
    """Verify SDC rendering when proportional I/O delays are disabled."""
    sample_timing_config.proportional_io.enabled = False
    gen = SDCGenerator(timing=sample_timing_config, design=sample_design_config)
    sdc_text = gen.generate()

    assert "set clk_io_pct" not in sdc_text
    assert "set_input_delay 0.0 -clock vclk_core_clock $all_inputs_wo_clk" in sdc_text
    assert "set_output_delay 0.0 -clock vclk_core_clock [all_outputs]" in sdc_text
