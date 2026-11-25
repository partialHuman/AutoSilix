"""Unit tests for M1.4c signoff report parsers (timing, power, physical metrics).

Organized explicitly into:
1. Primary Tests using Genuine M0.6 Baseline & Control Signoff Fixtures
2. Synthetic Negative, Multi-Clock, Context-Mismatch, and Edge-Case Tests
3. General Provenance, Determinism, Identity/Version, and Serialization Tests
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from autosilix.metrics.models import (
    MeasurementStatus,
    MetricCategory,
    MetricValue,
    RunMetricsManifest,
)
from autosilix.metrics.parsers import (
    BaseReportParser,
    OpenSTAFinishParser,
    OrfsSignoffJsonParser,
    TritonRouteLogParser,
    evaluate_power_consistency,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "metrics"
M06_GENUINE_DIR = FIXTURES_DIR / "m0_6_signoff"
SYNTHETIC_SIGNOFF_DIR = FIXTURES_DIR / "synthetic" / "signoff"

# Pinned cryptographic SHA-256 digests of genuine M0.6 evidence deliverables
GENUINE_HASHES = {
    "baseline_2p80_6_report.json": "2ac220076b11bd7bd09400abd41689c46dc552330693ddc63b8162bd7e3bf696",
    "baseline_2p80_6_finish.rpt": "70c0c781076411af24223ffc9122ef18d8a9282125236fd2d4ebc6a5d714e06b",
    "baseline_2p80_5_2_route.log": "b2146cf77801e2385e3269d0b09ebc22d24b9b3f55953f93d370e7367b7d7083",
    "control_2p80_6_report.json": "1e2119f956bbcb31f2a9d3a1058f5db86667363ed3e06a98da5d865918417a84",
    "control_2p80_6_finish.rpt": "33d1e4eb19708e2f1b3dc2cee4ace3a5951b64dd3119cf7068832e78ea5bb652",
    "control_2p80_5_2_route.log": "3397e9c4182a345a55132c93d14ebf69ee8141247211477c3142545e4acb131f",
}


# =============================================================================
# 1. Genuine M0.6 Baseline & Control Fixture Tests
# =============================================================================


def test_genuine_m06_fixture_sha256_integrity():
    """Verify genuine M0.6 fixtures match their archived SHA-256 digests."""
    for fname, expected in GENUINE_HASHES.items():
        path = M06_GENUINE_DIR / fname
        assert path.is_file(), f"Missing genuine M0.6 fixture: {path}"
        assert BaseReportParser.compute_sha256(path) == expected


def test_genuine_baseline_signoff_json_parsing():
    """Verify timing, power normalization, and physical metrics from genuine baseline_2p80_6_report.json."""
    parser = OrfsSignoffJsonParser()
    report_path = M06_GENUINE_DIR / "baseline_2p80_6_report.json"
    assert parser.can_parse(report_path) is True

    metrics = parser.parse(report_path, stage="finish")
    mmap = {m.name: m for m in metrics}

    # Timing
    assert mmap["wns"].value == pytest.approx(-0.0876859, rel=1e-6)
    assert mmap["wns"].unit == "ns"
    assert mmap["wns"].status == MeasurementStatus.TOOL_REPORTED
    assert mmap["tns"].value == pytest.approx(-0.0996383, rel=1e-6)
    assert mmap["setup_violation_count"].value == 3
    assert mmap["hold_violation_count"].value == 0

    # Dual Fmax semantics: reg2reg is TOOL_REPORTED (Hz -> MHz), effective is UNAVAILABLE without period
    m_reg2reg = mmap["fmax_reg2reg_mhz"]
    assert m_reg2reg.status == MeasurementStatus.TOOL_REPORTED
    assert m_reg2reg.unit == "MHz"
    assert m_reg2reg.value == pytest.approx(363.418, rel=1e-4)
    assert m_reg2reg.raw_value == pytest.approx(3.63418e8)
    assert m_reg2reg.raw_unit == "Hz"
    assert "excludes I/O virtual clocks" in (m_reg2reg.notes or "")

    assert mmap["clock_period"].status == MeasurementStatus.UNAVAILABLE
    assert mmap["clock_period"].value is None
    assert mmap["fmax_effective_mhz"].status == MeasurementStatus.UNAVAILABLE
    assert mmap["fmax_effective_mhz"].value is None

    # Power normalized to mW with raw Watts preserved
    assert mmap["total_power"].value == pytest.approx(2.85046, rel=1e-6)
    assert mmap["total_power"].unit == "mW"
    assert mmap["total_power"].raw_value == pytest.approx(0.00285046)
    assert mmap["total_power"].raw_unit == "W"
    assert mmap["internal_power"].value == pytest.approx(1.87122, rel=1e-6)
    assert mmap["switching_power"].value == pytest.approx(0.979244, rel=1e-6)
    assert mmap["leakage_power"].value == pytest.approx(1.73549e-6, rel=1e-6)

    assert parser.last_power_consistency is not None
    assert parser.last_power_consistency.status == "PASSED"
    assert "PASSED:" in (mmap["total_power"].validation_status or "")

    # Signoff physical & area metrics (distinct from synthesis)
    assert mmap["die_area"].value == 6404
    assert mmap["core_area"].value == pytest.approx(5885.64)
    assert mmap["stdcell_area"].value == pytest.approx(4227.8)
    assert mmap["stdcell_count"].value == 481
    assert mmap["sequential_cell_count"].value == 35
    assert mmap["core_utilization"].value == pytest.approx(71.8325, rel=1e-4)
    assert mmap["core_utilization"].unit == "%"
    assert mmap["core_utilization"].raw_unit == "ratio"

    # Derived buffer totals carry CALCULATED provenance
    m_buf_cnt = mmap["buffer_cell_count"]
    assert m_buf_cnt.status == MeasurementStatus.CALCULATED
    assert m_buf_cnt.value == 139  # 132 timing_repair + 7 clock_buffer
    assert len(m_buf_cnt.calculation_inputs or ()) == 2

    # Metrics absent from 6_report.json are explicitly UNAVAILABLE
    assert mmap["wire_length"].status == MeasurementStatus.UNAVAILABLE
    assert mmap["wire_length"].value is None
    assert mmap["drc_violations"].status == MeasurementStatus.UNAVAILABLE
    assert mmap["drc_violations"].value is None


def test_genuine_control_signoff_json_with_caller_period():
    """Verify control_2p80_6_report.json including effective Fmax when target period context supplied."""
    parser = OrfsSignoffJsonParser()
    report_path = M06_GENUINE_DIR / "control_2p80_6_report.json"

    metrics = parser.parse(report_path, stage="finish", clock_period_ns=2.80, clock_name="core_clock")
    mmap = {m.name: m for m in metrics}

    assert mmap["wns"].value == pytest.approx(0.0587814, rel=1e-6)
    assert mmap["tns"].value == 0
    assert mmap["setup_violation_count"].value == 0
    assert mmap["fmax_reg2reg_mhz"].value == pytest.approx(364.801, rel=1e-4)
    assert mmap["fmax_reg2reg_mhz"].status == MeasurementStatus.TOOL_REPORTED

    m_eff = mmap["fmax_effective_mhz"]
    assert m_eff.status == MeasurementStatus.CALCULATED
    assert m_eff.value == pytest.approx(364.8037, rel=1e-3)
    assert m_eff.calculation_formula == "1000.0 / (clock_period_ns - wns_ns)"
    assert m_eff.calculation_method == "sta_effective_fmax_v1.0"
    assert isinstance(m_eff.calculation_inputs, tuple)
    assert len(m_eff.calculation_inputs) == 2

    # Power
    assert mmap["total_power"].value == pytest.approx(2.1937, rel=1e-6)
    assert parser.last_power_consistency is not None
    assert parser.last_power_consistency.status == "PASSED"


def test_genuine_baseline_opensta_finish_rpt_parsing():
    """Verify timing and power extraction from genuine baseline_2p80_6_finish.rpt."""
    parser = OpenSTAFinishParser()
    rpt_path = M06_GENUINE_DIR / "baseline_2p80_6_finish.rpt"
    assert parser.can_parse(rpt_path) is True

    metrics = parser.parse(rpt_path, stage="finish")
    mmap = {m.name: m for m in metrics}

    assert mmap["clock_period"].value == pytest.approx(2.80)
    assert mmap["clock_period"].status == MeasurementStatus.TOOL_REPORTED
    assert mmap["wns"].value == pytest.approx(-0.0877, rel=1e-4)
    assert mmap["tns"].value == pytest.approx(-0.10, rel=1e-4)
    assert mmap["critical_path_delay"].value == pytest.approx(2.6177, rel=1e-4)
    assert mmap["setup_violation_count"].value == 3
    assert mmap["hold_violation_count"].value == 0
    assert mmap["max_slew_violation_count"].value == 0
    assert mmap["max_cap_violation_count"].value == 0

    # Virtual clock vclk_core_clock (period_min=0.00, fmax=inf) ignored for physical reg2reg
    m_r2r = mmap["fmax_reg2reg_mhz"]
    assert m_r2r.status == MeasurementStatus.TOOL_REPORTED
    assert m_r2r.value == pytest.approx(363.42)
    assert "core_clock" in (m_r2r.notes or "")

    # Calculated effective Fmax using extracted 2.80 ns period and -0.0877 ns WNS
    m_eff = mmap["fmax_effective_mhz"]
    assert m_eff.status == MeasurementStatus.CALCULATED
    assert m_eff.value == pytest.approx(346.2964, rel=1e-4)
    assert m_eff.calculation_inputs is not None
    assert m_eff.calculation_inputs[0].clock == "core_clock"
    assert m_eff.calculation_inputs[1].value == pytest.approx(-0.0877)

    # OpenSTA report_power normalized to mW and verified within ULP precision bound
    assert mmap["total_power"].value == pytest.approx(2.85)
    assert mmap["total_power"].unit == "mW"
    assert mmap["total_power"].raw_unit == "W"
    assert parser.last_power_consistency is not None
    assert parser.last_power_consistency.status == "PASSED"


def test_genuine_control_opensta_finish_rpt_parsing():
    """Verify timing-closed extraction from genuine control_2p80_6_finish.rpt."""
    parser = OpenSTAFinishParser()
    rpt_path = M06_GENUINE_DIR / "control_2p80_6_finish.rpt"

    metrics = parser.parse(rpt_path, stage="finish")
    mmap = {m.name: m for m in metrics}

    assert mmap["clock_period"].value == pytest.approx(2.80)
    assert mmap["wns"].value == pytest.approx(0.0588, rel=1e-4)
    assert mmap["tns"].value == 0.0
    assert mmap["setup_violation_count"].value == 0
    assert mmap["fmax_reg2reg_mhz"].value == pytest.approx(364.80)
    assert mmap["fmax_effective_mhz"].value == pytest.approx(364.8037, rel=1e-4)
    assert mmap["total_power"].value == pytest.approx(2.19)
    assert parser.last_power_consistency is not None
    assert parser.last_power_consistency.status == "PASSED"


def test_genuine_tritonroute_logs_baseline_and_control():
    """Verify post-completion routed wirelength, vias, DRC, and antenna extraction on genuine logs."""
    parser = TritonRouteLogParser()

    # Baseline 2.80 ns
    b_path = M06_GENUINE_DIR / "baseline_2p80_5_2_route.log"
    assert parser.can_parse(b_path) is True
    bm = {m.name: m for m in parser.parse(b_path, stage="route")}

    # Final wirelength is 7105 um (not intermediate iterations 7162, 7167, 7116)
    assert bm["wire_length"].value == 7105
    assert bm["wire_length"].unit == "um"
    assert bm["wire_length"].status == MeasurementStatus.TOOL_REPORTED
    assert bm["via_count"].value == 2439
    assert bm["route_drc_violations"].value == 0
    assert bm["route_drc_violations"].category == MetricCategory.DRC
    assert bm["antenna_violations"].value == 0
    assert bm["post_route_design_area"].value == 4228.0
    assert bm["post_route_utilization"].value == 72.0

    # Control 2.80 ns
    c_path = M06_GENUINE_DIR / "control_2p80_5_2_route.log"
    cm = {m.name: m for m in parser.parse(c_path, stage="route")}
    assert cm["wire_length"].value == 6540
    assert cm["via_count"].value == 2230
    assert cm["route_drc_violations"].value == 0
    assert cm["antenna_violations"].value == 0


# =============================================================================
# 2. Synthetic Negative, Multi-Clock, Context & Edge-Case Tests
# =============================================================================


def test_synthetic_signoff_json_non_finite_booleans_and_bounds():
    """[Synthetic] Verify Infinity, NaN, negative power, booleans, and out-of-range ratios yield INVALID."""
    parser = OrfsSignoffJsonParser()
    metrics = parser.parse(SYNTHETIC_SIGNOFF_DIR / "non_finite_6_report.json")
    mmap = {m.name: m for m in metrics}

    for invalid_name in (
        "wns",
        "tns",
        "setup_violation_count",
        "fmax_reg2reg_mhz",
        "internal_power",
        "switching_power",
        "leakage_power",
        "total_power",
        "core_utilization",
        "stdcell_utilization",
        "stdcell_count",
    ):
        assert mmap[invalid_name].status == MeasurementStatus.INVALID, f"{invalid_name} should be INVALID"
        assert mmap[invalid_name].value is None

    # Effective Fmax must be INVALID when WNS failed validation
    assert mmap["fmax_effective_mhz"].status == MeasurementStatus.INVALID


def test_synthetic_power_consistency_failure_and_partial_skip(tmp_path):
    """[Synthetic] Verify conditional power check FAILS on mismatch and SKIPS cleanly on missing parts."""
    parser = OrfsSignoffJsonParser()

    # 1. Power mismatch fixture -> total_power marked INVALID
    metrics = parser.parse(SYNTHETIC_SIGNOFF_DIR / "power_mismatch_6_report.json")
    mmap = {m.name: m for m in metrics}
    assert mmap["leakage_power"].value == 0.0  # reported 0.0 preserved as valid zero
    assert mmap["leakage_power"].status == MeasurementStatus.TOOL_REPORTED
    assert parser.last_power_consistency is not None
    assert parser.last_power_consistency.status == "FAILED"
    assert mmap["total_power"].status == MeasurementStatus.INVALID
    assert "FAILED:" in (mmap["total_power"].validation_status or "")

    # 2. Missing leakage_power -> check SKIPPED, available metrics stay TOOL_REPORTED
    partial_file = tmp_path / "partial_6_report.json"
    partial_file.write_text(
        json.dumps(
            {
                "finish__timing__setup__ws": 0.1,
                "finish__power__internal__total": 0.001,
                "finish__power__switching__total": 0.001,
                "finish__power__total": 0.002,
            }
        ),
        encoding="utf-8",
    )
    pmap = {m.name: m for m in parser.parse(partial_file)}
    assert parser.last_power_consistency is not None
    assert parser.last_power_consistency.status == "SKIPPED"
    assert pmap["total_power"].status == MeasurementStatus.TOOL_REPORTED
    assert pmap["total_power"].value == pytest.approx(2.0)
    assert pmap["leakage_power"].status == MeasurementStatus.UNAVAILABLE
    assert pmap["leakage_power"].value is None


def test_synthetic_power_unit_normalization_and_unsupported_units(tmp_path):
    """[Synthetic] Verify power scaling from W/mW/uW to mW and rejection of unsupported units."""
    parser = OrfsSignoffJsonParser()

    uw_file = tmp_path / "uw_6_report.json"
    uw_file.write_text(
        json.dumps(
            {
                "finish__power__internal__total": 1500.0,
                "finish__power__switching__total": 500.0,
                "finish__power__leakage__total": 0.0,
                "finish__power__total": 2000.0,
            }
        ),
        encoding="utf-8",
    )
    umap = {m.name: m for m in parser.parse(uw_file, power_unit_override="uW")}
    assert umap["total_power"].value == pytest.approx(2.0)
    assert umap["total_power"].unit == "mW"
    assert umap["total_power"].raw_value == 2000.0
    assert umap["total_power"].raw_unit == "uW"
    assert parser.last_power_consistency is not None
    assert parser.last_power_consistency.status == "PASSED"

    # Unsupported power unit -> INVALID, never silently converted
    bad_map = {m.name: m for m in parser.parse(uw_file, power_unit_override="Joules")}
    assert bad_map["total_power"].status == MeasurementStatus.INVALID
    assert "Unsupported power unit" in (bad_map["total_power"].notes or "")


def test_synthetic_power_consistency_context_mismatch_skips():
    """[Synthetic] Consistency check skips without false pass/fail if corners or scopes disagree."""
    m_tot = MetricValue("total_power", MetricCategory.POWER, 2.0, "mW", MeasurementStatus.TOOL_REPORTED, "finish", "a.json")
    m_int = MetricValue("internal_power", MetricCategory.POWER, 1.0, "mW", MeasurementStatus.TOOL_REPORTED, "finish", "a.json")
    m_sw = MetricValue("switching_power", MetricCategory.POWER, 0.5, "mW", MeasurementStatus.TOOL_REPORTED, "finish", "a.json")
    m_lk = MetricValue("leakage_power", MetricCategory.POWER, 0.5, "mW", MeasurementStatus.TOOL_REPORTED, "finish", "b.json")

    res = evaluate_power_consistency(
        {
            "total_power": m_tot,
            "internal_power": m_int,
            "switching_power": m_sw,
            "leakage_power": m_lk,
        },
        component_contexts={
            "total_power": ("typical", "signoff"),
            "internal_power": ("typical", "signoff"),
            "switching_power": ("typical", "signoff"),
            "leakage_power": ("worst_case", "signoff"),
        },
    )
    assert res.status == "SKIPPED"
    assert "mismatched context" in res.reason
    assert m_tot.status == MeasurementStatus.TOOL_REPORTED


def test_synthetic_opensta_multiclock_handling():
    """[Synthetic] Verify multi-clock extraction, disambiguation, and clock-mismatch validation."""
    parser = OpenSTAFinishParser()
    rpt = SYNTHETIC_SIGNOFF_DIR / "multiclock_6_finish.rpt"

    # Without clock_name, per-clock metrics emitted while primary fmax_reg2reg_mhz is UNAVAILABLE
    ambig_map = {m.name: m for m in parser.parse(rpt)}
    assert ambig_map["fmax_reg2reg_mhz:clk_fast"].value == pytest.approx(377.36)
    assert ambig_map["fmax_reg2reg_mhz:clk_slow"].value == pytest.approx(222.22)
    assert ambig_map["fmax_reg2reg_mhz"].status == MeasurementStatus.UNAVAILABLE

    # Explicit target clock matching worst path (clk_fast: 2.50 ns, WNS=-0.15 -> T_eff=2.65 ns)
    fast_map = {m.name: m for m in parser.parse(rpt, clock_name="clk_fast")}
    assert fast_map["clock_period"].value == pytest.approx(2.50)
    assert fast_map["fmax_reg2reg_mhz"].value == pytest.approx(377.36)
    assert fast_map["fmax_effective_mhz"].status == MeasurementStatus.CALCULATED
    assert fast_map["fmax_effective_mhz"].value == pytest.approx(1000.0 / 2.65, rel=1e-4)

    # Explicit corner mismatch -> fmax_effective_mhz marked INVALID
    mismatch_map = {m.name: m for m in parser.parse(rpt, clock_name="clk_fast", corner="tt", wns_corner="ff")}
    assert mismatch_map["fmax_effective_mhz"].status == MeasurementStatus.INVALID
    assert "Corner mismatch" in (mismatch_map["fmax_effective_mhz"].notes or "")

    # Explicit analysis scope mismatch -> fmax_effective_mhz marked INVALID
    scope_mismatch_map = {
        m.name: m
        for m in parser.parse(rpt, clock_name="clk_fast", analysis_scope="signoff", wns_analysis_scope="cts")
    }
    assert scope_mismatch_map["fmax_effective_mhz"].status == MeasurementStatus.INVALID
    assert "scope mismatch" in (scope_mismatch_map["fmax_effective_mhz"].notes or "").lower()

    clk_mismatch_map = {m.name: m for m in parser.parse(rpt, clock_name="clk_slow")}
    # Worst path in report belongs to clk_fast, creating a clock mismatch for clk_slow
    assert clk_mismatch_map["fmax_effective_mhz"].status == MeasurementStatus.INVALID
    assert "Clock mismatch" in (clk_mismatch_map["fmax_effective_mhz"].notes or "")


def test_synthetic_effective_fmax_invalid_period_and_missing_wns(tmp_path):
    """[Synthetic] Verify non-positive effective period -> INVALID and missing WNS -> UNAVAILABLE."""
    parser = OpenSTAFinishParser()

    # Non-positive effective period: period 2.0 ns, positive slack +2.50 ns -> T_eff = 2.0 - 2.5 = -0.5 ns -> INVALID
    neg_rpt = tmp_path / "neg_teff_6_finish.rpt"
    neg_rpt.write_text(
        """==========================================================================
finish report_worst_slack
--------------------------------------------------------------------------
worst slack max 2.50
""",
        encoding="utf-8",
    )
    neg_map = {m.name: m for m in parser.parse(neg_rpt, clock_period_ns=2.0)}
    assert neg_map["wns"].value == pytest.approx(2.50)
    assert neg_map["fmax_effective_mhz"].status == MeasurementStatus.INVALID
    assert neg_map["fmax_effective_mhz"].value is None
    assert "non-positive" in (neg_map["fmax_effective_mhz"].notes or "").lower()

    # Zero target clock period -> INVALID
    zero_period_map = {m.name: m for m in parser.parse(neg_rpt, clock_period_ns=0.0)}
    assert zero_period_map["clock_period"].status == MeasurementStatus.INVALID
    assert zero_period_map["fmax_effective_mhz"].status == MeasurementStatus.INVALID

    # Missing WNS with valid clock period -> UNAVAILABLE (never zero)
    no_wns_rpt = tmp_path / "no_wns_6_finish.rpt"
    no_wns_rpt.write_text(
        """==========================================================================
finish report_clock_min_period
--------------------------------------------------------------------------
core_clock period_min = 2.50 fmax = 400.00
""",
        encoding="utf-8",
    )
    now_map = {m.name: m for m in parser.parse(no_wns_rpt, clock_period_ns=2.50)}
    assert now_map["wns"].status == MeasurementStatus.UNAVAILABLE
    assert now_map["wns"].value is None
    assert now_map["fmax_reg2reg_mhz"].value == pytest.approx(400.0)
    assert now_map["fmax_effective_mhz"].status == MeasurementStatus.UNAVAILABLE


def test_synthetic_tritonroute_incomplete_and_malformed():
    """[Synthetic] Incomplete detail routing emits UNAVAILABLE; malformed numbers emit INVALID."""
    parser = TritonRouteLogParser()

    inc_map = {m.name: m for m in parser.parse(SYNTHETIC_SIGNOFF_DIR / "incomplete_5_2_route.log")}
    assert inc_map["wire_length"].status == MeasurementStatus.UNAVAILABLE
    assert inc_map["wire_length"].value is None
    assert "never reached" in (inc_map["wire_length"].notes or "")
    assert inc_map["via_count"].status == MeasurementStatus.UNAVAILABLE
    assert inc_map["route_drc_violations"].status == MeasurementStatus.UNAVAILABLE
    assert inc_map["antenna_violations"].status == MeasurementStatus.UNAVAILABLE
    assert inc_map["post_route_design_area"].status == MeasurementStatus.UNAVAILABLE
    assert inc_map["post_route_utilization"].status == MeasurementStatus.UNAVAILABLE

    bad_map = {m.name: m for m in parser.parse(SYNTHETIC_SIGNOFF_DIR / "malformed_5_2_route.log")}
    assert bad_map["wire_length"].status == MeasurementStatus.INVALID
    assert bad_map["via_count"].status == MeasurementStatus.INVALID
    assert bad_map["route_drc_violations"].status == MeasurementStatus.INVALID
    assert bad_map["post_route_design_area"].status == MeasurementStatus.INVALID
    assert bad_map["post_route_utilization"].status == MeasurementStatus.INVALID


def test_synthetic_error_handling_missing_malformed_unsupported(tmp_path):
    """[Synthetic] Missing files raise FileNotFoundError; malformed/unsupported inputs raise ValueError."""
    for parser in (OrfsSignoffJsonParser(), OpenSTAFinishParser(), TritonRouteLogParser()):
        with pytest.raises(FileNotFoundError):
            parser.parse(tmp_path / "does_not_exist.txt")

    bad_json = tmp_path / "6_report.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed JSON"):
        OrfsSignoffJsonParser().parse(bad_json)

    wrong_json = tmp_path / "other.json"
    wrong_json.write_text('{"unrelated": 1}', encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported schema"):
        OrfsSignoffJsonParser().parse(wrong_json)

    bad_rpt = tmp_path / "6_finish.rpt"
    bad_rpt.write_text("arbitrary non-STA text", encoding="utf-8")
    with pytest.raises(ValueError, match="Unrecognized OpenSTA finish report"):
        OpenSTAFinishParser().parse(bad_rpt)

    bad_log = tmp_path / "5_2_route.log"
    bad_log.write_text("arbitrary non-route log", encoding="utf-8")
    with pytest.raises(ValueError, match="Unrecognized TritonRoute log"):
        TritonRouteLogParser().parse(bad_log)


# =============================================================================
# 3. General Provenance, Determinism, Identity/Version & Serialization Tests
# =============================================================================


def test_signoff_parsers_identity_determinism_and_manifest_serialization():
    """Verify parser identity/version, deterministic repeated parses, and RunMetricsManifest v2.0.0 roundtrip."""
    jp = OrfsSignoffJsonParser()
    fp = OpenSTAFinishParser()
    rp = TritonRouteLogParser()

    assert jp.PARSER_NAME == "autosilix.parsers.signoff.openroad_json"
    assert fp.PARSER_NAME == "autosilix.parsers.signoff.opensta_finish"
    assert rp.PARSER_NAME == "autosilix.parsers.signoff.tritonroute_log"
    assert jp.PARSER_VERSION == "1.0.0"
    assert fp.PARSER_VERSION == "1.0.0"
    assert rp.PARSER_VERSION == "1.0.0"

    r_json = jp.parse(M06_GENUINE_DIR / "baseline_2p80_6_report.json")
    r_json2 = jp.parse(M06_GENUINE_DIR / "baseline_2p80_6_report.json")
    assert len(r_json) == len(r_json2)
    for m1, m2 in zip(r_json, r_json2, strict=True):
        assert m1.name == m2.name
        assert m1.value == m2.value
        assert m1.status == m2.status
        assert m1.source_file_sha256 == m2.source_file_sha256

    r_rpt = fp.parse(M06_GENUINE_DIR / "baseline_2p80_6_finish.rpt")
    r_log = rp.parse(M06_GENUINE_DIR / "baseline_2p80_5_2_route.log")

    manifest = RunMetricsManifest(
        design_name="gcd",
        run_id="m06-baseline-2p80",
        platform="sky130hd",
        stage="finish",
    )
    for m in (*r_json, *r_rpt, *r_log):
        manifest.metrics[m.name] = m

    roundtrip = RunMetricsManifest.from_dict(json.loads(json.dumps(manifest.to_dict())))
    assert roundtrip.schema_version == "2.0.0"
    assert roundtrip.metrics["fmax_effective_mhz"].status == MeasurementStatus.CALCULATED
    assert roundtrip.metrics["wire_length"].value == 7105
    assert roundtrip.metrics["total_power"].unit == "mW"


# =============================================================================
# 4. M1.4c Targeted Remediation Regression Tests (R1 - R4)
# =============================================================================


def test_regression_r1_invalid_timing_provenance_preserved(tmp_path):
    """[R1 / F-01] Preserve INVALID for invalid timing inputs without masking as UNAVAILABLE."""
    jp = OrfsSignoffJsonParser()
    fp = OpenSTAFinishParser()

    # 1. Signoff JSON: Valid clock_period + INVALID WNS -> fmax_effective_mhz is INVALID; fmax_reg2reg_mhz independent
    invalid_wns_json = tmp_path / "invalid_wns_6_report.json"
    invalid_wns_json.write_text(
        json.dumps(
            {
                "finish__timing__setup__ws": float("nan"),
                "finish__timing__setup__tns": -0.1,
                "finish__timing__fmax__clock:core_clock": 3.5e8,
                "finish__design__instance__area": 1000.0,
            },
            allow_nan=True,
        ),
        encoding="utf-8",
    )
    j_inv = {m.name: m for m in jp.parse(invalid_wns_json, clock_period_ns=2.80)}
    assert j_inv["wns"].status == MeasurementStatus.INVALID
    assert j_inv["fmax_effective_mhz"].status == MeasurementStatus.INVALID
    assert j_inv["fmax_effective_mhz"].value is None
    assert j_inv["fmax_reg2reg_mhz"].status == MeasurementStatus.TOOL_REPORTED
    assert j_inv["fmax_reg2reg_mhz"].value == pytest.approx(350.0)

    # 2. Signoff JSON: Valid clock_period + absent WNS -> UNAVAILABLE
    absent_wns_json = tmp_path / "absent_wns_6_report.json"
    absent_wns_json.write_text(
        json.dumps(
            {
                "finish__timing__fmax__clock:core_clock": 3.5e8,
                "finish__design__instance__area": 1000.0,
            }
        ),
        encoding="utf-8",
    )
    j_abs = {m.name: m for m in jp.parse(absent_wns_json, clock_period_ns=2.80)}
    assert j_abs["wns"].status == MeasurementStatus.UNAVAILABLE
    assert j_abs["fmax_effective_mhz"].status == MeasurementStatus.UNAVAILABLE

    # 3. Signoff JSON: INVALID clock_period (<= 0) + valid WNS -> INVALID
    valid_wns_json = tmp_path / "valid_wns_6_report.json"
    valid_wns_json.write_text(
        json.dumps(
            {
                "finish__timing__setup__ws": -0.2,
                "finish__timing__fmax__clock:core_clock": 3.5e8,
            }
        ),
        encoding="utf-8",
    )
    j_bad_period = {m.name: m for m in jp.parse(valid_wns_json, clock_period_ns=-1.5)}
    assert j_bad_period["fmax_effective_mhz"].status == MeasurementStatus.INVALID
    assert j_bad_period["fmax_effective_mhz"].value is None

    # 4. Signoff JSON: Both period and WNS absent -> UNAVAILABLE
    j_both_abs = {m.name: m for m in jp.parse(absent_wns_json)}
    assert j_both_abs["fmax_effective_mhz"].status == MeasurementStatus.UNAVAILABLE

    # 5. OpenSTA finish report: Valid extracted period + INVALID WNS -> INVALID fmax_effective_mhz
    rpt_inv_wns = tmp_path / "invalid_wns_6_finish.rpt"
    rpt_inv_wns.write_text(
        """==========================================================================
finish report_clock_min_period
--------------------------------------------------------------------------
core_clock period_min = 2.50 fmax = 400.00
==========================================================================
finish report_worst_slack
--------------------------------------------------------------------------
worst slack max NaN
""",
        encoding="utf-8",
    )
    f_inv = {m.name: m for m in fp.parse(rpt_inv_wns, clock_period_ns=2.80)}
    assert f_inv["wns"].status == MeasurementStatus.INVALID
    assert f_inv["fmax_effective_mhz"].status == MeasurementStatus.INVALID
    assert f_inv["fmax_reg2reg_mhz"].status == MeasurementStatus.TOOL_REPORTED
    assert f_inv["fmax_reg2reg_mhz"].value == pytest.approx(400.0)

    # 6. OpenSTA finish report: valid inputs with incompatible timing context -> INVALID
    rpt_compat_check = tmp_path / "compat_check_6_finish.rpt"
    rpt_compat_check.write_text(
        """==========================================================================
finish report_clock_min_period
--------------------------------------------------------------------------
core_clock period_min = 2.50 fmax = 400.00
==========================================================================
finish report_worst_slack
--------------------------------------------------------------------------
worst slack max -0.10
""",
        encoding="utf-8",
    )
    m_incompat = {
        m.name: m
        for m in fp.parse(
            rpt_compat_check,
            clock_period_ns=2.80,
            corner="tt_025C_1v80",
            wns_corner="ss_100C_1v60",
        )
    }["fmax_effective_mhz"]
    assert m_incompat.status == MeasurementStatus.INVALID


def test_regression_r2_tritonroute_completion_gating(tmp_path):
    """[R2 / F-02] Gate all post-route metrics on explicit detail-routing completion."""
    parser = TritonRouteLogParser()

    # Case 1 & 3 & 6: Complete log with multiple iterations, final DRC=0, distinct antenna=3
    complete_log = tmp_path / "complete_multi_5_2_route.log"
    complete_log.write_text(
        """OpenROAD v2.0
[INFO DRT-0194] Start detail routing.
[INFO DRT-0195] Start 0th optimization iteration.
[INFO DRT-0199]   Number of violations = 50.
Total wire length = 7500 um.
Total number of vias = 2600.
[INFO DRT-0195] Start 1st optimization iteration.
[INFO DRT-0199]   Number of violations = 12.
Total wire length = 7200 um.
Total number of vias = 2400.
[INFO DRT-0195] Start 2nd optimization iteration.
[INFO DRT-0199]   Number of violations = 0.
[INFO DRT-0198] Complete detail routing.
Total wire length = 7100 um.
Total number of vias = 2300.
[INFO GRT-0012] Found 3 antenna violations.
Design area 4200 um^2 72% utilization.
""",
        encoding="utf-8",
    )
    cm = {m.name: m for m in parser.parse(complete_log)}
    assert cm["wire_length"].status == MeasurementStatus.TOOL_REPORTED
    assert cm["wire_length"].value == 7100
    assert cm["via_count"].status == MeasurementStatus.TOOL_REPORTED
    assert cm["via_count"].value == 2300
    assert cm["route_drc_violations"].status == MeasurementStatus.TOOL_REPORTED
    assert cm["route_drc_violations"].value == 0
    assert cm["antenna_violations"].status == MeasurementStatus.TOOL_REPORTED
    assert cm["antenna_violations"].value == 3
    assert cm["post_route_design_area"].status == MeasurementStatus.TOOL_REPORTED
    assert cm["post_route_design_area"].value == pytest.approx(4200.0)
    assert cm["post_route_utilization"].status == MeasurementStatus.TOOL_REPORTED
    assert cm["post_route_utilization"].value == pytest.approx(72.0)

    # Case 2 & 5: Incomplete / truncated log with intermediate metrics must NEVER emit TOOL_REPORTED
    aborted_log = tmp_path / "aborted_5_2_route.log"
    aborted_log.write_text(
        """OpenROAD v2.0
[INFO DRT-0194] Start detail routing.
[INFO DRT-0195] Start 0th optimization iteration.
[INFO DRT-0199]   Number of violations = 42.
Total wire length = 8000 um.
Total number of vias = 3000.
[INFO GRT-0012] Found 5 antenna violations.
Design area 4500 um^2 75% utilization.
""",
        encoding="utf-8",
    )
    am = {m.name: m for m in parser.parse(aborted_log)}
    for name in (
        "wire_length",
        "via_count",
        "route_drc_violations",
        "antenna_violations",
        "post_route_design_area",
        "post_route_utilization",
    ):
        assert am[name].status == MeasurementStatus.UNAVAILABLE, f"{name} must be UNAVAILABLE on incomplete route"
        assert am[name].value is None

    # Case 4: Completion marker present, but DRT-0199 summary missing -> route_drc_violations UNAVAILABLE
    no_drc_log = tmp_path / "no_drc_complete_5_2_route.log"
    no_drc_log.write_text(
        """OpenROAD v2.0
[INFO DRT-0194] Start detail routing.
[INFO DRT-0198] Complete detail routing.
Total wire length = 7000 um.
Total number of vias = 2200.
""",
        encoding="utf-8",
    )
    ndm = {m.name: m for m in parser.parse(no_drc_log)}
    assert ndm["wire_length"].status == MeasurementStatus.TOOL_REPORTED
    assert ndm["route_drc_violations"].status == MeasurementStatus.UNAVAILABLE

    # Case 7: Exact aborted-log example from final verification (completion phrase in [ERROR DRT-9999])
    misleading_err_log = tmp_path / "misleading_error_5_2_route.log"
    misleading_err_log.write_text(
        """OpenROAD v2.0
[INFO DRT-0194] Start detail routing.
[INFO DRT-0195] Start 0th optimization iteration.
[INFO DRT-0199]   Number of violations = 88.
Total wire length = 7500 um.
Total number of vias = 2600.
[ERROR DRT-9999] Aborted before Complete detail routing.
""",
        encoding="utf-8",
    )
    mem = {m.name: m for m in parser.parse(misleading_err_log)}
    for name in (
        "wire_length",
        "via_count",
        "route_drc_violations",
        "antenna_violations",
        "post_route_design_area",
        "post_route_utilization",
    ):
        assert mem[name].status == MeasurementStatus.UNAVAILABLE, f"{name} must reject error-embedded completion phrase"
        assert mem[name].value is None

    # Case 8: Completion phrase embedded in warning and non-completion diagnostic lines
    for tag, line in (
        ("warning", "[WARNING DRT-0198] Did not reach Complete detail routing."),
        ("diagnostic", "[INFO DRT-0150] Diagnostic note: stopped prior to Complete detail routing."),
    ):
        emb_log = tmp_path / f"embedded_{tag}_5_2_route.log"
        emb_log.write_text(
            f"""OpenROAD v2.0
[INFO DRT-0194] Start detail routing.
[INFO DRT-0199]   Number of violations = 17.
Total wire length = 7123 um.
Total number of vias = 2401.
[INFO GRT-0012] Found 2 antenna violations.
Design area 4100 um^2 70% utilization.
{line}
""",
            encoding="utf-8",
        )
        em = {m.name: m for m in parser.parse(emb_log)}
        for name in (
            "wire_length",
            "via_count",
            "route_drc_violations",
            "antenna_violations",
            "post_route_design_area",
            "post_route_utilization",
        ):
            assert em[name].status == MeasurementStatus.UNAVAILABLE, f"{name} must be UNAVAILABLE for {tag} line"
            assert em[name].value is None


def test_regression_r3_power_consistency_strict_context_and_provenance(tmp_path):
    """[R3 / F-03] Enforce strict 4-component presence, matching source/stage, and non-empty corner/scope."""
    full_ctx = {
        "total_power": ("default", "signoff"),
        "internal_power": ("default", "signoff"),
        "switching_power": ("default", "signoff"),
        "leakage_power": ("default", "signoff"),
    }

    def _mk(name: str, val: float | None, *, status=MeasurementStatus.TOOL_REPORTED, stage="finish", src="a.json", raw=None):
        return MetricValue(
            name=name,
            category=MetricCategory.POWER,
            value=val,
            unit="mW",
            status=status,
            stage=stage,
            source_file=src,
            raw_value=raw,
            raw_unit="mW" if raw is not None else None,
            notes="Unavailable in test" if status == MeasurementStatus.UNAVAILABLE else None,
        )

    base = {
        "total_power": _mk("total_power", 2.0),
        "internal_power": _mk("internal_power", 1.0),
        "switching_power": _mk("switching_power", 0.6),
        "leakage_power": _mk("leakage_power", 0.4),
    }

    # 1 & 9: Complete compatible contexts & exact agreement -> PASSED
    res_ok = evaluate_power_consistency(base, component_contexts=full_ctx)
    assert res_ok.status == "PASSED"

    # 2: component_contexts=None -> SKIPPED (no silent assumption of compatibility)
    assert evaluate_power_consistency(base, component_contexts=None).status == "SKIPPED"

    # 3: Missing key or None/empty corner/scope -> SKIPPED
    partial_ctx = {k: v for k, v in full_ctx.items() if k != "leakage_power"}
    assert evaluate_power_consistency(base, component_contexts=partial_ctx).status == "SKIPPED"
    empty_corner_ctx = {**full_ctx, "leakage_power": (None, "signoff")}
    assert evaluate_power_consistency(base, component_contexts=empty_corner_ctx).status == "SKIPPED"
    empty_scope_ctx = {**full_ctx, "switching_power": ("default", "")}
    assert evaluate_power_consistency(base, component_contexts=empty_scope_ctx).status == "SKIPPED"

    # 4: Different source_file -> SKIPPED
    diff_src = {**base, "leakage_power": _mk("leakage_power", 0.4, src="b.json")}
    assert evaluate_power_consistency(diff_src, component_contexts=full_ctx).status == "SKIPPED"

    # 5: Different stage -> SKIPPED
    diff_stage = {**base, "internal_power": _mk("internal_power", 1.0, stage="route")}
    assert evaluate_power_consistency(diff_stage, component_contexts=full_ctx).status == "SKIPPED"

    # 6: Different corner -> SKIPPED
    diff_corner = {**full_ctx, "leakage_power": ("ss_100C_1v60", "signoff")}
    assert evaluate_power_consistency(base, component_contexts=diff_corner).status == "SKIPPED"

    # 7: Different analysis scope -> SKIPPED
    diff_scope = {**full_ctx, "total_power": ("default", "cts")}
    assert evaluate_power_consistency(base, component_contexts=diff_scope).status == "SKIPPED"

    # 8a: Missing/UNAVAILABLE one component -> SKIPPED without invalidating others
    one_unavail = {
        **base,
        "leakage_power": _mk("leakage_power", None, status=MeasurementStatus.UNAVAILABLE),
    }
    assert evaluate_power_consistency(one_unavail, component_contexts=full_ctx).status == "SKIPPED"
    assert one_unavail["total_power"].status == MeasurementStatus.TOOL_REPORTED

    # 8b: All missing -> UNAVAILABLE
    all_unavail = {k: _mk(k, None, status=MeasurementStatus.UNAVAILABLE) for k in base}
    assert evaluate_power_consistency(all_unavail, component_contexts=full_ctx).status == "UNAVAILABLE"

    # 10: Tolerance agreement within bound -> PASSED
    tol_ok = {
        "total_power": _mk("total_power", 2.0004, raw="2.0004"),
        "internal_power": _mk("internal_power", 1.0, raw="1.0000"),
        "switching_power": _mk("switching_power", 0.6, raw="0.6000"),
        "leakage_power": _mk("leakage_power", 0.4, raw="0.4000"),
    }
    assert evaluate_power_consistency(tol_ok, component_contexts=full_ctx).status == "PASSED"

    # 11: Beyond tolerance -> FAILED + OrfsSignoffJsonParser invalidates total_power
    beyond_tol = {**base, "total_power": _mk("total_power", 2.5)}
    assert evaluate_power_consistency(beyond_tol, component_contexts=full_ctx).status == "FAILED"

    bad_power_json = tmp_path / "bad_power_6_report.json"
    bad_power_json.write_text(
        json.dumps(
            {
                "finish__power__total": 0.0025,
                "finish__power__internal__total": 0.0010,
                "finish__power__switching__total": 0.0006,
                "finish__power__leakage__total": 0.0004,
            }
        ),
        encoding="utf-8",
    )
    jp = OrfsSignoffJsonParser()
    pmap = {m.name: m for m in jp.parse(bad_power_json)}
    assert jp.last_power_consistency is not None
    assert jp.last_power_consistency.status == "FAILED"
    assert pmap["total_power"].status == MeasurementStatus.INVALID


def test_regression_r4_signoff_json_corner_regex_preserves_underscores(tmp_path):
    """[R4 / F-04] Preserve underscore-containing corner names while stopping before '__' delimiter."""
    jp = OrfsSignoffJsonParser()

    # Case 1 & 4: Full corner 'tt_025C_1v80' across multiple keys (never truncated to 'tt')
    tt_json = tmp_path / "tt_corner_6_report.json"
    tt_json.write_text(
        json.dumps(
            {
                "finish__design_powergrid__voltage__worst__net:VDD__corner:tt_025C_1v80": 1.80,
                "finish__design_powergrid__drop__worst__net:VDD__corner:tt_025C_1v80": 0.0002,
                "finish__timing__setup__ws": -0.05,
                "finish__timing__fmax__clock:core_clock": 3.5e8,
            }
        ),
        encoding="utf-8",
    )
    tt_map = {m.name: m for m in jp.parse(tt_json, clock_period_ns=2.80)}
    assert "tt_025C_1v80" in (tt_map["wns"].notes or "")
    fmax_eff = tt_map["fmax_effective_mhz"]
    assert fmax_eff.status == MeasurementStatus.CALCULATED
    assert fmax_eff.calculation_inputs is not None
    assert all(ci.corner == "tt_025C_1v80" for ci in fmax_eff.calculation_inputs)

    # Case 2: Corner followed by another '__' field stops before '__extra_suffix'
    suffix_json = tmp_path / "suffix_corner_6_report.json"
    suffix_json.write_text(
        json.dumps(
            {
                "finish__design_powergrid__voltage__worst__net:VDD__corner:ss_100C_1v60__extra_suffix": 1.59,
                "finish__timing__setup__ws": -0.1,
            }
        ),
        encoding="utf-8",
    )
    s_map = {m.name: m for m in jp.parse(suffix_json)}
    assert "ss_100C_1v60" in (s_map["wns"].notes or "")
    assert "extra_suffix" not in (s_map["wns"].notes or "")

    # Case 3: Genuine M0.6 'default' corner still detected cleanly
    g_map = {m.name: m for m in jp.parse(M06_GENUINE_DIR / "baseline_2p80_6_report.json")}
    assert "default" in (g_map["wns"].notes or "")
