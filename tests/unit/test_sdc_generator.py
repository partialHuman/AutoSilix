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
from autosilix.exceptions import ValidationError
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


def test_sdc_clock_latency_configured(
    sample_timing_config: TimingConfig,
    sample_design_config: DesignConfig,
) -> None:
    """Verify set_clock_latency is emitted for core and virtual clocks when clock_latency_ns is configured."""
    sample_timing_config.clock_latency_ns = 0.290
    gen = SDCGenerator(timing=sample_timing_config, design=sample_design_config)
    sdc_text = gen.generate()

    assert "# Clock Latency Definition" in sdc_text
    assert "set_clock_latency 0.2900 [get_clocks core_clock]" in sdc_text
    assert "set_clock_latency 0.2900 [get_clocks vclk_core_clock]" in sdc_text


def test_sdc_clock_latency_omitted(
    sample_timing_config: TimingConfig,
    sample_design_config: DesignConfig,
) -> None:
    """Verify set_clock_latency is completely omitted when clock_latency_ns is None (default)."""
    assert sample_timing_config.clock_latency_ns is None
    gen = SDCGenerator(timing=sample_timing_config, design=sample_design_config)
    sdc_text = gen.generate()

    assert "set_clock_latency" not in sdc_text
    assert "Clock Latency Definition" not in sdc_text


def test_sdc_clock_latency_validation(sample_design_config: DesignConfig) -> None:
    """Verify that negative clock_latency_ns raises ValidationError."""
    with pytest.raises(ValidationError, match="clock_latency_ns must be non-negative"):
        TimingConfig(
            clock_name="core_clock",
            clock_port="clk",
            clock_period_ns=2.40,
            clock_latency_ns=-0.290,
        )


def test_sdc_reference_m05_comparison(sample_design_config: DesignConfig) -> None:
    """Verify generated SDC with 0.290 ns latency matches M0.5/M0.6 reference constraint parameters."""
    cfg = TimingConfig(
        clock_name="core_clock",
        clock_port="clk",
        clock_period_ns=2.40,
        clock_uncertainty_ns=0.05,
        clock_latency_ns=0.290,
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
    gen = SDCGenerator(timing=cfg, design=sample_design_config)
    sdc_text = gen.generate()

    # Core clock and uncertainty
    assert "create_clock [get_ports clk] -name core_clock -period 2.4000" in sdc_text
    assert "set_clock_uncertainty 0.0500 [get_clocks core_clock]" in sdc_text

    # Virtual clock
    assert "create_clock -name vclk_core_clock -period 2.4000" in sdc_text

    # Latencies matching M0.5 reference (0.290 ns)
    assert "set_clock_latency 0.2900 [get_clocks core_clock]" in sdc_text
    assert "set_clock_latency 0.2900 [get_clocks vclk_core_clock]" in sdc_text

    # Proportional delays (2.40 * 0.20 = 0.4800)
    assert "set clk_io_pct 0.2000" in sdc_text
    assert "set_input_delay [expr 2.4000 * $clk_io_pct] -clock vclk_core_clock $all_inputs_wo_clk" in sdc_text
    assert "set_output_delay [expr 2.4000 * $clk_io_pct] -clock vclk_core_clock [all_outputs]" in sdc_text


def test_sdc_clock_latency_without_virtual_clock(
    sample_timing_config: TimingConfig,
    sample_design_config: DesignConfig,
) -> None:
    """Verify that when virtual clock is disabled, latency is only set on core clock."""
    sample_timing_config.clock_latency_ns = 0.150
    sample_timing_config.virtual_clock.enabled = False
    gen = SDCGenerator(timing=sample_timing_config, design=sample_design_config)
    sdc_text = gen.generate()

    assert "set_clock_latency 0.1500 [get_clocks core_clock]" in sdc_text
    assert "set_clock_latency 0.1500 [get_clocks vclk_core_clock]" not in sdc_text
