"""Unit and adversarial tests for M1.4d.2 MetricsNormalizer and lexical token precision (B-04, F-11, A-02)."""

from __future__ import annotations

import math
import shutil
import sys
from pathlib import Path

import pytest

from autosilix.exceptions import ValidationError
from autosilix.metrics.definitions import (
    AnalysisScope,
    CanonicalStage,
    CornerIdentity,
    CornerKind,
    LexicalTokenKey,
    MetricDefinitionRegistry,
    MetricObservation,
    ReportRole,
)
from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue
from autosilix.metrics.normalizer import (
    MetricsNormalizer,
    derive_source_half_ulp,
    make_json_pointer,
)
from autosilix.metrics.parsers.finish_rpt import OpenSTAFinishParser
from autosilix.metrics.parsers.route_log import TritonRouteLogParser
from autosilix.metrics.parsers.signoff_json import OrfsSignoffJsonParser
from autosilix.metrics.parsers.synth_json import OrfsSynthJsonParser
from autosilix.metrics.parsers.yosys_log import YosysLogParser

_SHA_A = "a" * 64
_SHA_B = "b" * 64
_REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_obs(
    name: str,
    value: float | int | str | None,
    unit: str | None,
    *,
    category: MetricCategory = MetricCategory.TIMING,
    status: MeasurementStatus = MeasurementStatus.TOOL_REPORTED,
    stage: CanonicalStage = CanonicalStage.FINISH,
    role: ReportRole = ReportRole.SIGNOFF_JSON,
    scope: AnalysisScope = AnalysisScope.SIGNOFF,
    corner: CornerIdentity | None = None,
    raw_value: object = None,
    raw_unit: str | None = None,
    source_file: str = "reports/finish/6_report.json",
    sha256: str = _SHA_A,
    source_key: str | None = None,
    source_json_pointer: str | None = None,
) -> MetricObservation:
    if status == MeasurementStatus.UNAVAILABLE:
        mv = MetricValue.create_unavailable(
            name=name,
            category=category,
            unit=unit,
            stage=stage.value,
            source_file=source_file,
            source_file_sha256=sha256,
            reason="metric not produced at stage",
        )
    elif status == MeasurementStatus.INVALID:
        mv = MetricValue(
            name=name,
            category=category,
            value=None,
            unit=unit,
            status=MeasurementStatus.INVALID,
            stage=stage.value,
            source_file=source_file,
            source_file_sha256=sha256,
            raw_value=raw_value if raw_value is not None else value,
            raw_unit=raw_unit if raw_unit is not None else unit,
            notes="pre-existing invalid metric",
            validation_status="FAILED: pre-existing invalid metric",
        )
    else:
        mv = MetricValue(
            name=name,
            category=category,
            value=value,
            unit=unit,
            status=status,
            stage=stage.value,
            source_file=source_file,
            source_file_sha256=sha256,
            source_key=source_key,
            raw_value=raw_value,
            raw_unit=raw_unit,
        )
    return MetricObservation(
        observation_id=f"obs:{name}:{role.value}:{stage.value}",
        metric_name=name,
        metric=mv,
        canonical_stage=stage,
        report_role=role,
        analysis_scope=scope,
        corner=corner or CornerIdentity("typical", CornerKind.SINGLE),
        parser_name="test.parser",
        source_json_pointer=source_json_pointer,
    )


def test_unit_scaling_across_all_canonical_families_and_idempotency() -> None:
    """Normalize power, frequency, time, area, length, utilization, counts and verify exact idempotency."""
    norm = MetricsNormalizer(MetricDefinitionRegistry())

    cases = [
        ("total_power", 0.0028505, "W", MetricCategory.POWER, 2.8505, "mW"),
        ("internal_power", 2126.5, "uW", MetricCategory.POWER, 2.1265, "mW"),
        ("leakage_power", 300.0, "nW", MetricCategory.POWER, 0.0003, "mW"),
        ("fmax_reg2reg_mhz", 3.63418e8, "Hz", MetricCategory.TIMING, 363.418, "MHz"),
        ("fmax_reg2reg_mhz:core_clock", 0.5, "GHz", MetricCategory.TIMING, 500.0, "MHz"),
        ("wns", 1.5e-9, "s", MetricCategory.TIMING, 1.5, "ns"),
        ("clock_period", 2800.0, "ps", MetricCategory.TIMING, 2.8, "ns"),
        ("core_utilization", 0.7183, "ratio", MetricCategory.PHYSICAL, 71.83, "%"),
        ("stdcell_area", 2.31347e-3, "mm^2", MetricCategory.AREA, 2313.47, "um^2"),
        ("wire_length", 14.258, "mm", MetricCategory.PHYSICAL, 14258.0, "um"),
        ("stdcell_count", 222, "count", MetricCategory.AREA, 222, "count"),
    ]
    for name, val, unit, cat, exp_val, exp_unit in cases:
        obs = _make_obs(
            name,
            val,
            unit,
            category=cat,
            stage=CanonicalStage.SYNTHESIS if name == "stdcell_count" else CanonicalStage.FINISH,
        )
        first, diags1 = norm.normalize_observation(obs)
        assert diags1 == ()
        assert first.metric.unit == exp_unit
        if isinstance(exp_val, float):
            assert first.metric.value == pytest.approx(exp_val, rel=1e-12, abs=1e-12)
        else:
            assert first.metric.value == exp_val and isinstance(first.metric.value, int)

        # Raw provenance & observation attribution preserved across normalization
        assert first.canonical_stage == obs.canonical_stage
        assert first.report_role == obs.report_role
        assert first.analysis_scope == obs.analysis_scope
        assert first.corner == obs.corner
        assert first.metric.raw_value == val
        assert first.metric.raw_unit == unit

        # Idempotent on second normalization keyed by (value, unit)
        second, diags2 = norm.normalize_observation(first)
        assert diags2 == ()
        assert second == first

    # Negative zero normalized deterministically
    neg_zero = _make_obs("tns", -0.0, "ns")
    nz_norm, _ = norm.normalize_observation(neg_zero)
    assert nz_norm.metric.value == 0.0
    assert math.copysign(1.0, float(nz_norm.metric.value)) > 0


def test_lexical_token_key_disambiguation_and_float_fallback_rejection() -> None:
    """B-04: Disambiguate duplicate nested JSON keys by exact RFC 6901 pointer; reject float guessing."""
    catalog = MetricDefinitionRegistry()
    norm = MetricsNormalizer(catalog)

    ptr_outer = make_json_pointer("outer") + make_json_pointer("ws")
    ptr_inner = make_json_pointer("inner") + make_json_pointer("ws")
    lexical_map = {
        LexicalTokenKey(_SHA_A, "reports/6_report.json", ptr_outer): "1.00",
        LexicalTokenKey(_SHA_A, "reports/6_report.json", ptr_inner): "-0.0877",
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/finish__timing__fmax__clock:core_clock"): "3.63418e+08",
    }

    obs_outer = _make_obs(
        "wns",
        1.0,
        "ns",
        raw_value=1.0,  # pre-rounded float; must use lexical_tokens via ptr_outer
        raw_unit="ns",
        source_file="reports/6_report.json",
        source_key="ws",
        source_json_pointer=ptr_outer,
    )
    obs_inner = _make_obs(
        "wns",
        -0.0877,
        "ns",
        raw_value=-0.0877,
        raw_unit="ns",
        source_file="reports/6_report.json",
        source_key="ws",
        source_json_pointer=ptr_inner,
    )
    # Give distinct observation IDs so batch lexical_half_ulps keeps both separately
    obs_outer = MetricObservation(
        observation_id="obs_outer_ws",
        metric_name=obs_outer.metric_name,
        metric=obs_outer.metric,
        canonical_stage=obs_outer.canonical_stage,
        report_role=obs_outer.report_role,
        analysis_scope=obs_outer.analysis_scope,
        corner=obs_outer.corner,
        parser_name=obs_outer.parser_name,
        source_json_pointer=obs_outer.source_json_pointer,
    )
    obs_inner = MetricObservation(
        observation_id="obs_inner_ws",
        metric_name=obs_inner.metric_name,
        metric=obs_inner.metric,
        canonical_stage=obs_inner.canonical_stage,
        report_role=obs_inner.report_role,
        analysis_scope=obs_inner.analysis_scope,
        corner=obs_inner.corner,
        parser_name=obs_inner.parser_name,
        source_json_pointer=obs_inner.source_json_pointer,
    )
    obs_fmax = _make_obs(
        "fmax_reg2reg_mhz",
        363.418,
        "MHz",
        raw_value=363418000.0,
        raw_unit="Hz",
        source_file="reports/6_report.json",
        source_key="finish__timing__fmax__clock:core_clock",
        source_json_pointer="/finish__timing__fmax__clock:core_clock",
    )

    batch = norm.normalize_observations((obs_outer, obs_inner, obs_fmax), lexical_tokens=lexical_map)
    assert batch.diagnostics == ()
    assert batch.lexical_half_ulps["obs_outer_ws"] == pytest.approx(0.005)
    assert batch.lexical_half_ulps["obs_inner_ws"] == pytest.approx(0.00005)
    assert batch.lexical_half_ulps[obs_fmax.observation_id] == pytest.approx(0.0005)

    # Pre-rounded float without lexical_tokens entry returns None (never str(float)!)
    assert (
        derive_source_half_ulp(
            obs_outer.metric,
            definition=catalog.get("wns"),
            lexical_tokens=None,
        )
        is None
    )

    # Mismatched SHA-256, canonical path, or unmatched pointer NEVER falls back to /outer/ws
    assert (
        derive_source_half_ulp(
            obs_outer.metric,
            definition=catalog.get("wns"),
            lexical_tokens=lexical_map,
            canonical_source_path="reports/other_report.json",
            source_json_pointer=ptr_outer,
        )
        is None
    )
    assert (
        derive_source_half_ulp(
            MetricValue(
                name="wns",
                category=MetricCategory.TIMING,
                value=1.0,
                unit="ns",
                status=MeasurementStatus.TOOL_REPORTED,
                stage="finish",
                source_file="reports/6_report.json",
                source_file_sha256=_SHA_B,
                raw_value=1.0,
                raw_unit="ns",
            ),
            definition=catalog.get("wns"),
            lexical_tokens=lexical_map,
            source_json_pointer=ptr_outer,
        )
        is None
    )
    assert (
        derive_source_half_ulp(
            obs_outer.metric,
            definition=catalog.get("wns"),
            lexical_tokens=lexical_map,
            source_json_pointer="/missing/ws",
        )
        is None
    )

    # Trailing zeros, explicit signed string tokens, exact integers, and UNRESOLVED metrics
    mv_str_trail = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=1.0,
        unit="ns",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_finish.rpt",
        raw_value="+1.000",
        raw_unit="ns",
    )
    assert derive_source_half_ulp(mv_str_trail, definition=catalog.get("wns")) == pytest.approx(0.0005)
    mv_cnt = MetricValue(
        name="setup_violation_count",
        category=MetricCategory.TIMING,
        value=3,
        unit="count",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
    )
    assert derive_source_half_ulp(mv_cnt, definition=catalog.get("setup_violation_count")) == 0.0
    mv_skew = MetricValue(
        name="clock_skew_setup",
        category=MetricCategory.TIMING,
        value=-0.01,
        unit="ns",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_finish.rpt",
        raw_value="-0.01",
        raw_unit="ns",
    )
    assert derive_source_half_ulp(mv_skew, definition=catalog.get("clock_skew_setup")) is None


def test_unknown_unavailable_invalid_and_adversarial_batch_preservation() -> None:
    """Preserve unknown metrics, UNAVAILABLE/INVALID statuses, and narrow batch error handling without drops."""
    norm = MetricsNormalizer(MetricDefinitionRegistry())

    obs_unknown = _make_obs("custom_metric_x", 42.5, "custom_u", source_file="custom.rpt")
    obs_unavail = _make_obs("wns", None, "ns", status=MeasurementStatus.UNAVAILABLE)
    obs_invalid = _make_obs("tns", None, "ns", status=MeasurementStatus.INVALID, raw_value="bad")
    obs_bool_bad = _make_obs("wns", True, "ns", source_file="bad_bool.json")
    obs_bad_unit = _make_obs("total_power", 1.5, "ns", category=MetricCategory.POWER, source_file="bad_unit.json")
    obs_nonint_float = _make_obs("stdcell_count", 12.5, "count", category=MetricCategory.AREA, source_file="bad_int.json")
    obs_nan = _make_obs("wns", float("nan"), "ns", source_file="bad_nan.json")
    obs_valid = _make_obs("stdcell_area", 2313.47, "um^2", category=MetricCategory.AREA, stage=CanonicalStage.SYNTHESIS)

    batch = norm.normalize_observations(
        (obs_unknown, obs_unavail, obs_invalid, obs_bool_bad, obs_bad_unit, obs_nonint_float, obs_nan, obs_valid)
    )
    assert len(batch.observations) == 8

    # Unknown preserved verbatim + warning diagnostic
    assert batch.observations[0] == obs_unknown
    assert any(d.code == "NORM-UNKNOWN-METRIC-01" and d.metric_name == "custom_metric_x" for d in batch.diagnostics)

    # UNAVAILABLE & INVALID preserved without mutation or silent zeros
    assert batch.observations[1].metric.status == MeasurementStatus.UNAVAILABLE
    assert batch.observations[1].metric.value is None
    assert batch.observations[2].metric.status == MeasurementStatus.INVALID
    assert batch.observations[2].metric.value is None

    # Adversarial invalid items become INVALID with diagnostics, leaving batch & obs_valid intact
    for idx in (3, 4, 5, 6):
        assert batch.observations[idx].metric.status == MeasurementStatus.INVALID
        assert batch.observations[idx].metric.value is None
    assert len([d for d in batch.diagnostics if d.severity == "ERROR"]) == 4
    assert batch.observations[7].metric.value == 2313.47
    assert batch.observations[7].canonical_stage == CanonicalStage.SYNTHESIS


def test_mapping_key_mismatch_permissive_vs_strict_definitions() -> None:
    """F-11: Preserve mismatched key + warn in permissive mode; raise ValidationError in strict mode."""
    mv_wns = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=-100.0,
        unit="ps",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
    )
    mv_unknown = MetricValue(
        name="extra_custom",
        category=MetricCategory.FLOW,
        value=1,
        unit="count",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
    )

    permissive = MetricsNormalizer(MetricDefinitionRegistry(), strict_definitions=False)
    res_perm = permissive.normalize_mapping({"aliased_wns": mv_wns, "extra_custom": mv_unknown})
    assert "aliased_wns" in res_perm.metrics
    assert res_perm.metrics["aliased_wns"].value == pytest.approx(-0.1)
    assert res_perm.metrics["aliased_wns"].unit == "ns"
    assert res_perm.metrics["extra_custom"] == mv_unknown
    assert any(d.code == "NORM-KEY-MISMATCH-01" and d.dict_key == "aliased_wns" for d in res_perm.diagnostics)
    assert any(d.code == "NORM-UNKNOWN-METRIC-01" and d.dict_key == "extra_custom" for d in res_perm.diagnostics)

    strict = MetricsNormalizer(MetricDefinitionRegistry(), strict_definitions=True)
    with pytest.raises(ValidationError, match="does not match MetricValue.name"):
        strict.normalize_mapping({"aliased_wns": mv_wns})

    # Matching key passes cleanly under strict_definitions=True and stays idempotent
    res_strict = strict.normalize_mapping({"wns": mv_wns})
    assert res_strict.diagnostics == ()
    assert res_strict.metrics["wns"].value == pytest.approx(-0.1)
    assert strict.normalize_mapping(res_strict.metrics).metrics["wns"] == res_strict.metrics["wns"]


def test_genuine_m13c_and_m06_fixtures_normalize_idempotently_in_tmp_path(tmp_path: Path) -> None:
    """R-02 isolation: Normalize genuine parser outputs copied into tmp_path with zero diagnostics."""
    synth_dir = tmp_path / "m1_3c_synth"
    signoff_dir = tmp_path / "m0_6_signoff"
    shutil.copytree(_REPO_ROOT / "tests" / "fixtures" / "metrics" / "m1_3c_synth", synth_dir)
    shutil.copytree(_REPO_ROOT / "tests" / "fixtures" / "metrics" / "m0_6_signoff", signoff_dir)

    raw_obs: list[MetricObservation] = []
    sources = [
        (OrfsSynthJsonParser().parse(synth_dir / "1_synth.json", relative_to=tmp_path), CanonicalStage.SYNTHESIS, ReportRole.SYNTH_JSON, AnalysisScope.SYNTHESIS_NETLIST),
        (YosysLogParser().parse(synth_dir / "synth_stat.txt", relative_to=tmp_path), CanonicalStage.SYNTHESIS, ReportRole.YOSYS_STAT, AnalysisScope.SYNTHESIS_NETLIST),
        (OrfsSignoffJsonParser().parse(signoff_dir / "baseline_2p80_6_report.json", relative_to=tmp_path, clock_period_ns=2.8), CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, AnalysisScope.SIGNOFF),
        (OpenSTAFinishParser().parse(signoff_dir / "baseline_2p80_6_finish.rpt", relative_to=tmp_path), CanonicalStage.FINISH, ReportRole.FINISH_STA_RPT, AnalysisScope.SIGNOFF),
        (TritonRouteLogParser().parse(signoff_dir / "baseline_2p80_5_2_route.log", relative_to=tmp_path), CanonicalStage.ROUTING, ReportRole.DETAIL_ROUTE_LOG, AnalysisScope.DETAILED_ROUTE),
    ]
    for idx_src, (mvs, stage, role, scope) in enumerate(sources):
        for idx_mv, mv in enumerate(mvs):
            raw_obs.append(
                MetricObservation(
                    observation_id=f"{idx_src}:{idx_mv}:{mv.name}",
                    metric_name=mv.name,
                    metric=mv,
                    canonical_stage=stage,
                    report_role=role,
                    analysis_scope=scope,
                    corner=CornerIdentity("default", CornerKind.DEFAULT),
                    parser_name=mv.parser_identity,
                    source_json_pointer=make_json_pointer(mv.source_key) if role in (ReportRole.SYNTH_JSON, ReportRole.SIGNOFF_JSON) and mv.source_key else None,
                )
            )

    norm = MetricsNormalizer(MetricDefinitionRegistry())
    pass1 = norm.normalize_observations(raw_obs)
    assert pass1.diagnostics == ()
    assert len(pass1.observations) == len(raw_obs)

    pass2 = norm.normalize_observations(pass1.observations)
    assert pass2.diagnostics == ()
    assert pass2.observations == pass1.observations


@pytest.mark.parametrize(
    ("token", "unit", "raw_unit"),
    [
        ("1e500", "ns", "ns"),
        ("1e99999999", "ns", "ns"),
        ("1e" + "9" * 5000, "ns", "ns"),
        ("1e-500", "ns", "ns"),
        ("1e-325", "ns", "ns"),
        ("1e-322", "ns", "ns"),
        ("1e-320", "ps", "ps"),
        ("0." + "0" * 400 + "1", "ns", "ns"),
        ("1e308", "s", "s"),
    ],
)
def test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow(
    token: str,
    unit: str,
    raw_unit: str,
) -> None:
    """CP1 F-01 / CP3: Extreme lexical exponents and underflowing floor values yield None without OverflowError or ValueError."""
    catalog = MetricDefinitionRegistry()
    wns_defn = catalog.get("wns")
    assert wns_defn is not None

    mv = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=-1.0,
        unit=unit,
        raw_value=token,
        raw_unit=raw_unit,
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
        source_file_sha256=_SHA_A,
    )
    assert derive_source_half_ulp(mv, definition=wns_defn) is None


def test_derive_source_half_ulp_preserves_normal_scientific_and_trailing_zeros() -> None:
    """CP1 F-01: Ordinary scientific notation and trailing-zero decimals preserve exact half-ULP."""
    catalog = MetricDefinitionRegistry()
    wns_defn = catalog.get("wns")
    assert wns_defn is not None

    mv_sci = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=-0.0123,
        unit="ns",
        raw_value="-1.23e-2",
        raw_unit="ns",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
    )
    mv_trailing = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=-0.087,
        unit="ns",
        raw_value="-0.0870",
        raw_unit="ns",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
    )
    mv_scaled = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=-12.3,
        unit="ns",
        raw_value="-1.23e1",
        raw_unit="ps",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
    )
    assert derive_source_half_ulp(mv_sci, definition=wns_defn) == pytest.approx(5e-5)
    assert derive_source_half_ulp(mv_trailing, definition=wns_defn) == pytest.approx(5e-5)
    assert derive_source_half_ulp(mv_scaled, definition=wns_defn) == pytest.approx(5e-5)


def test_batch_with_extreme_lexical_token_retains_all_observations() -> None:
    """CP1 F-01: Extreme lexical token must not abort batch normalization or drop valid observations."""
    obs_extreme = _make_obs(
        "wns",
        -1.0,
        "ns",
        raw_value="1e500",
        raw_unit="ns",
        source_file="reports/6_report.json",
        source_key="extreme_wns",
        source_json_pointer="/extreme_wns",
    )
    obs_valid = _make_obs(
        "tns",
        -250.0,
        "ps",
        raw_value="-250.0",
        raw_unit="ps",
        source_file="reports/6_report.json",
        source_key="valid_tns",
        source_json_pointer="/valid_tns",
    )
    obs_extreme = MetricObservation(
        observation_id="obs_extreme_exp",
        metric_name=obs_extreme.metric_name,
        metric=obs_extreme.metric,
        canonical_stage=obs_extreme.canonical_stage,
        report_role=obs_extreme.report_role,
        analysis_scope=obs_extreme.analysis_scope,
        corner=obs_extreme.corner,
        parser_name=obs_extreme.parser_name,
        source_json_pointer=obs_extreme.source_json_pointer,
    )
    obs_valid = MetricObservation(
        observation_id="obs_valid_tns",
        metric_name=obs_valid.metric_name,
        metric=obs_valid.metric,
        canonical_stage=obs_valid.canonical_stage,
        report_role=obs_valid.report_role,
        analysis_scope=obs_valid.analysis_scope,
        corner=obs_valid.corner,
        parser_name=obs_valid.parser_name,
        source_json_pointer=obs_valid.source_json_pointer,
    )

    lexical_map = {
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/extreme_wns"): "1e99999999",
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/valid_tns"): "-250.0",
    }
    norm = MetricsNormalizer(MetricDefinitionRegistry())
    batch = norm.normalize_observations((obs_extreme, obs_valid), lexical_tokens=lexical_map)

    assert len(batch.observations) == 2
    assert batch.lexical_half_ulps["obs_extreme_exp"] is None
    assert batch.lexical_half_ulps["obs_valid_tns"] == pytest.approx(0.00005)
    assert batch.observations[1].metric.value == pytest.approx(-0.25)
    assert batch.observations[1].metric.unit == "ns"


def test_strict_definitions_rejects_unknown_metrics_in_observation_and_mapping() -> None:
    """CP1 F-02: strict_definitions=True raises ValidationError on unknown metrics; False preserves + warns."""
    obs_unknown = _make_obs(
        "unregistered_metric_z",
        42.0,
        "ns",
        category=MetricCategory.FLOW,
        source_file="reports/6_report.json",
    )
    obs_unknown_unavail = _make_obs(
        "unregistered_metric_unavail",
        None,
        "ns",
        category=MetricCategory.FLOW,
        status=MeasurementStatus.UNAVAILABLE,
        source_file="reports/6_report.json",
    )
    obs_registered = _make_obs(
        "wns",
        -150.0,
        "ps",
        source_file="reports/6_report.json",
    )
    mv_unknown = MetricValue(
        name="unregistered_metric_z",
        category=MetricCategory.FLOW,
        value=42.0,
        unit="ns",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
    )
    mv_unknown_unavail = MetricValue.create_unavailable(
        name="unregistered_metric_unavail",
        category=MetricCategory.FLOW,
        unit="ns",
        stage="finish",
        source_file="reports/6_report.json",
    )
    mv_registered = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=-150.0,
        unit="ps",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
    )

    permissive = MetricsNormalizer(MetricDefinitionRegistry(), strict_definitions=False)
    perm_obs, perm_diags = permissive.normalize_observation(obs_unknown)
    assert perm_obs == obs_unknown
    assert any(d.code == "NORM-UNKNOWN-METRIC-01" and d.metric_name == "unregistered_metric_z" for d in perm_diags)

    perm_map = permissive.normalize_mapping({"unregistered_metric_z": mv_unknown})
    assert perm_map.metrics["unregistered_metric_z"] == mv_unknown
    assert any(
        d.code == "NORM-UNKNOWN-METRIC-01"
        and d.metric_name == "unregistered_metric_z"
        and d.dict_key == "unregistered_metric_z"
        for d in perm_map.diagnostics
    )

    strict = MetricsNormalizer(MetricDefinitionRegistry(), strict_definitions=True)
    with pytest.raises(ValidationError, match="strict_definitions=True"):
        strict.normalize_observation(obs_unknown)
    with pytest.raises(ValidationError, match="strict_definitions=True"):
        strict.normalize_observation(obs_unknown_unavail)
    with pytest.raises(ValidationError, match="strict_definitions=True"):
        strict.normalize_observations((obs_registered, obs_unknown))
    with pytest.raises(ValidationError, match="strict_definitions=True"):
        strict.normalize_mapping({"unregistered_metric_z": mv_unknown})
    with pytest.raises(ValidationError, match="strict_definitions=True"):
        strict.normalize_mapping({"unregistered_metric_unavail": mv_unknown_unavail})
    with pytest.raises(ValidationError, match="strict_definitions=True"):
        permissive.normalize_mapping({"unregistered_metric_z": mv_unknown}, strict_definitions=True)

    # Registered metrics continue normalizing cleanly under strict_definitions=True
    strict_obs, strict_diags = strict.normalize_observation(obs_registered)
    assert strict_diags == ()
    assert strict_obs.metric.value == pytest.approx(-0.15)
    assert strict_obs.metric.unit == "ns"

    strict_map = strict.normalize_mapping({"wns": mv_registered})
    assert strict_map.diagnostics == ()
    assert strict_map.metrics["wns"].value == pytest.approx(-0.15)
    assert strict_map.metrics["wns"].unit == "ns"


def test_derive_source_half_ulp_preserves_recoverable_subnormal_intermediate_after_unit_scaling() -> None:
    """CP2 CP1-F01: Recoverable subnormal raw intermediate preserves canonical half-ULP when unit scaling restores normal range."""
    catalog = MetricDefinitionRegistry()
    wns_defn = catalog.get("wns")
    assert wns_defn is not None

    mv_recoverable = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=0.0,
        unit="s",
        raw_value="1e-308",
        raw_unit="s",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
        source_file_sha256=_SHA_A,
    )
    half_ulp = derive_source_half_ulp(mv_recoverable, definition=wns_defn)
    assert half_ulp is not None
    assert math.isfinite(half_ulp)
    assert half_ulp == pytest.approx(5e-300, rel=1e-12)

    # Representable subnormal canonical result after s -> ns 1e9 scaling is accepted.
    mv_subnormal = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=0.0,
        unit="s",
        raw_value="1e-318",
        raw_unit="s",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
        source_file_sha256=_SHA_A,
    )
    subnormal_half_ulp = derive_source_half_ulp(mv_subnormal, definition=wns_defn)
    assert subnormal_half_ulp is not None
    assert 0.0 < subnormal_half_ulp < sys.float_info.min
    assert subnormal_half_ulp == pytest.approx(5e-310, rel=1e-12)

    # Genuinely unrepresentable canonical results (even after s -> ns 1e9 scaling) still return None.
    for unrepresentable_token in ("1e-335", "1e-500"):
        mv_unrep = MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=0.0,
            unit="s",
            raw_value=unrepresentable_token,
            raw_unit="s",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256=_SHA_A,
        )
        assert derive_source_half_ulp(mv_unrep, definition=wns_defn) is None


def test_batch_preserves_recoverable_subnormal_intermediate_alongside_valid_and_unresolvable() -> None:
    """CP2 CP1-F01: Batch retains all observations and populates recoverable, unresolvable, and normal half-ULPs."""
    obs_recoverable = MetricObservation(
        observation_id="obs_subnormal_s_to_ns",
        metric_name="wns",
        metric=MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=0.0,
            unit="s",
            raw_value=1e-308,
            raw_unit="s",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256=_SHA_A,
            source_key="rec_wns",
        ),
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.SIGNOFF_JSON,
        analysis_scope=AnalysisScope.SIGNOFF,
        corner=CornerIdentity("default", CornerKind.DEFAULT),
        parser_name="orfs_signoff_json",
        source_json_pointer="/rec_wns",
    )
    obs_unrep = MetricObservation(
        observation_id="obs_unrep_s_to_ns",
        metric_name="wns",
        metric=MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=0.0,
            unit="s",
            raw_value=0.0,
            raw_unit="s",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256=_SHA_A,
            source_key="unrep_wns",
        ),
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.SIGNOFF_JSON,
        analysis_scope=AnalysisScope.SIGNOFF,
        corner=CornerIdentity("default", CornerKind.DEFAULT),
        parser_name="orfs_signoff_json",
        source_json_pointer="/unrep_wns",
    )
    obs_normal = MetricObservation(
        observation_id="obs_normal_tns",
        metric_name="tns",
        metric=MetricValue(
            name="tns",
            category=MetricCategory.TIMING,
            value=-125.0,
            unit="ps",
            raw_value=-125.0,
            raw_unit="ps",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256=_SHA_A,
            source_key="normal_tns",
        ),
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.SIGNOFF_JSON,
        analysis_scope=AnalysisScope.SIGNOFF,
        corner=CornerIdentity("default", CornerKind.DEFAULT),
        parser_name="orfs_signoff_json",
        source_json_pointer="/normal_tns",
    )

    lexical_map = {
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/rec_wns"): "1e-308",
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/unrep_wns"): "1e-500",
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/normal_tns"): "-125.0",
    }

    norm = MetricsNormalizer(MetricDefinitionRegistry())
    batch = norm.normalize_observations((obs_recoverable, obs_unrep, obs_normal), lexical_tokens=lexical_map)

    assert len(batch.observations) == 3
    assert [o.observation_id for o in batch.observations] == [
        "obs_subnormal_s_to_ns",
        "obs_unrep_s_to_ns",
        "obs_normal_tns",
    ]
    assert batch.diagnostics == ()
    assert batch.lexical_half_ulps["obs_subnormal_s_to_ns"] == pytest.approx(5e-300, rel=1e-12)
    assert batch.lexical_half_ulps["obs_unrep_s_to_ns"] is None
    assert batch.lexical_half_ulps["obs_normal_tns"] == pytest.approx(0.00005)
    assert batch.observations[2].metric.value == pytest.approx(-0.125)
    assert batch.observations[2].metric.unit == "ns"


@pytest.mark.parametrize(
    ("token", "raw_unit", "expected_half_ulp", "expect_subnormal"),
    [
        ("1e-308", "s", 5e-300, False),
        ("1e-318", "s", 5e-310, True),
        ("1e-308", "ns", 5e-309, True),
        ("1e-307", "ps", 5e-311, True),
        ("1e-500", "s", None, False),
        ("1e500", "ns", None, False),
        ("1e-500", "ns", None, False),
        ("-1.23e-2", "ns", 5e-5, False),
        ("-0.0870", "ns", 5e-5, False),
    ],
)
def test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow(
    token: str,
    raw_unit: str,
    expected_half_ulp: float | None,
    expect_subnormal: bool,
) -> None:
    """CP3 CP2-F01: Accept normal and reliably representable subnormal canonical half-ULPs; reject underflow/overflow."""
    catalog = MetricDefinitionRegistry()
    wns_defn = catalog.get("wns")
    assert wns_defn is not None

    mv = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=0.0,
        unit=raw_unit,
        raw_value=token,
        raw_unit=raw_unit,
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
        source_file_sha256=_SHA_A,
    )
    actual = derive_source_half_ulp(mv, definition=wns_defn)
    if expected_half_ulp is None:
        assert actual is None
    else:
        assert actual is not None
        assert math.isfinite(actual)
        assert actual > 0.0
        if expect_subnormal:
            assert actual < sys.float_info.min
        else:
            assert actual >= sys.float_info.min
        assert actual == pytest.approx(expected_half_ulp, rel=1e-12)


def test_batch_preserves_normal_subnormal_and_underflow_observations() -> None:
    """CP3 CP2-F01: Batch retains normal, subnormal, and genuinely underflowing observations with exact attribution."""
    corner_default = CornerIdentity("default", CornerKind.DEFAULT)
    obs_normal = MetricObservation(
        observation_id="obs_cp3_normal",
        metric_name="tns",
        metric=MetricValue(
            name="tns",
            category=MetricCategory.TIMING,
            value=-500.0,
            unit="ps",
            raw_value=-500.0,
            raw_unit="ps",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256=_SHA_A,
            source_key="cp3_normal",
        ),
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.SIGNOFF_JSON,
        analysis_scope=AnalysisScope.SIGNOFF,
        corner=corner_default,
        parser_name="orfs_signoff_json",
        source_json_pointer="/cp3_normal",
    )
    obs_subnormal = MetricObservation(
        observation_id="obs_cp3_subnormal",
        metric_name="wns",
        metric=MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=0.0,
            unit="s",
            raw_value=1e-318,
            raw_unit="s",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256=_SHA_A,
            source_key="cp3_subnormal",
        ),
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.SIGNOFF_JSON,
        analysis_scope=AnalysisScope.SIGNOFF,
        corner=corner_default,
        parser_name="orfs_signoff_json",
        source_json_pointer="/cp3_subnormal",
    )
    obs_underflow = MetricObservation(
        observation_id="obs_cp3_underflow",
        metric_name="wns",
        metric=MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=0.0,
            unit="s",
            raw_value=0.0,
            raw_unit="s",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256=_SHA_A,
            source_key="cp3_underflow",
        ),
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.SIGNOFF_JSON,
        analysis_scope=AnalysisScope.SIGNOFF,
        corner=corner_default,
        parser_name="orfs_signoff_json",
        source_json_pointer="/cp3_underflow",
    )

    lexical_map = {
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/cp3_normal"): "-500.00",
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/cp3_subnormal"): "1e-318",
        LexicalTokenKey(_SHA_A, "reports/6_report.json", "/cp3_underflow"): "1e-500",
    }

    norm = MetricsNormalizer(MetricDefinitionRegistry())
    batch = norm.normalize_observations((obs_normal, obs_subnormal, obs_underflow), lexical_tokens=lexical_map)

    assert len(batch.observations) == 3
    assert batch.diagnostics == ()

    for original, normalized in zip((obs_normal, obs_subnormal, obs_underflow), batch.observations, strict=True):
        assert normalized.observation_id == original.observation_id
        assert normalized.canonical_stage == original.canonical_stage
        assert normalized.report_role == original.report_role
        assert normalized.analysis_scope == original.analysis_scope
        assert normalized.corner == original.corner
        assert normalized.parser_name == original.parser_name
        assert normalized.source_json_pointer == original.source_json_pointer
        assert normalized.metric.raw_unit == original.metric.raw_unit

    assert batch.observations[0].metric.value == pytest.approx(-0.5)
    assert batch.observations[0].metric.unit == "ns"
    assert batch.lexical_half_ulps["obs_cp3_normal"] == pytest.approx(0.000005)

    subnormal_ulp = batch.lexical_half_ulps["obs_cp3_subnormal"]
    assert subnormal_ulp is not None
    assert 0.0 < subnormal_ulp < sys.float_info.min
    assert subnormal_ulp == pytest.approx(5e-310, rel=1e-12)

    assert batch.lexical_half_ulps["obs_cp3_underflow"] is None
