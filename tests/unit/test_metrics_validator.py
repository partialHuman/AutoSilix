"""Comprehensive unit, adversarial, and fixture tests for MetricsValidator (M1.4d.3)."""

from __future__ import annotations

import copy
import datetime
import json
import os
import subprocess
import sys
from enum import Enum
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any

import pytest

from autosilix.exceptions import ValidationError
from autosilix.metrics.definitions import (
    AnalysisScope,
    CanonicalStage,
    CornerIdentity,
    CornerKind,
    CornerMode,
    MetricDefinitionRegistry,
    MetricObservation,
    ReportRole,
)
from autosilix.metrics.models import (
    CalculationInput,
    MeasurementStatus,
    MetricCategory,
    MetricValue,
)
from autosilix.metrics.normalizer import MetricsNormalizer
from autosilix.metrics.parsers.finish_rpt import OpenSTAFinishParser
from autosilix.metrics.parsers.signoff_json import OrfsSignoffJsonParser
from autosilix.metrics.parsers.synth_json import OrfsSynthJsonParser
from autosilix.metrics.registry import OrfsProvenanceStatus
from autosilix.metrics.validator import (
    MetricsValidator,
    ToleranceTier,
    ValidationDisposition,
    ValidationFinding,
    ValidationSeverity,
    ValidationStatus,
)

FIXTURES_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "metrics"
M0_6_SIGNOFF_DIR = FIXTURES_ROOT / "m0_6_signoff"
M1_3C_SYNTH_DIR = FIXTURES_ROOT / "m1_3c_synth"
SHA_A = "a" * 64
SHA_B = "b" * 64


def _mv(
    name: str,
    value: Any,
    unit: str | None,
    *,
    category: MetricCategory = MetricCategory.TIMING,
    status: MeasurementStatus = MeasurementStatus.TOOL_REPORTED,
    stage: str = "finish",
    source_file: str | None = "reports/6_report.json",
    sha256: str | None = SHA_A,
    calculation_formula: str | None = None,
    calculation_method: str | None = None,
    calculation_inputs: tuple[CalculationInput, ...] | None = None,
) -> MetricValue:
    return MetricValue(
        name=name,
        category=category,
        value=value,
        unit=unit,
        status=status,
        stage=stage,
        source_file=source_file,
        source_file_sha256=sha256,
        calculation_formula=calculation_formula,
        calculation_method=calculation_method,
        calculation_inputs=calculation_inputs,
        notes="unavailable in stage" if status == MeasurementStatus.UNAVAILABLE else None,
    )


def _obs(
    obs_id: str,
    metric: MetricValue,
    *,
    stage: CanonicalStage = CanonicalStage.FINISH,
    role: ReportRole = ReportRole.SIGNOFF_JSON,
    scope: AnalysisScope = AnalysisScope.SIGNOFF,
    corner: CornerIdentity | None = None,
    parser_name: str = "OrfsSignoffJsonParser",
) -> MetricObservation:
    return MetricObservation(
        observation_id=obs_id,
        metric_name=metric.name,
        metric=metric,
        canonical_stage=stage,
        report_role=role,
        analysis_scope=scope,
        corner=corner if corner is not None else CornerIdentity("nom", CornerKind.SINGLE),
        parser_name=parser_name,
    )


class _ImmutableTupleEnum(Enum):
    PAIR = (1, "ok", PurePosixPath("reports/a.json"))


class _NestedImmutableEnum(Enum):
    INNER = _ImmutableTupleEnum.PAIR


class _MutableDictEnum(Enum):
    BAD = {"a": 1}


class _MutableListEnum(Enum):
    BAD = [1, 2]


class _MutableNestedTupleEnum(Enum):
    BAD = ([1, 2],)


class _ProxyBackedEnum(Enum):
    BAD = MappingProxyType({"k": "v"})


class _NestedProxyEnum(Enum):
    BAD = (MappingProxyType({"k": "v"}),)


class _NoisyReprA:
    def __repr__(self) -> str:
        return f"<_NoisyReprA at 0x{id(self):x}>"


class _FailingReprB:
    def __repr__(self) -> str:
        raise RuntimeError("broken repr")


# ---------------------------------------------------------------------------
# Layer 1: Schema & Domain Validation
# ---------------------------------------------------------------------------


def test_layer1_domain_valid_and_invalid_bounds() -> None:
    validator = MetricsValidator()
    ok_obs = _obs(
        "obs_area",
        _mv("stdcell_area", 4227.8, "um^2", category=MetricCategory.AREA),
        stage=CanonicalStage.FINISH,
    )
    bad_tns = _obs("obs_tns", _mv("tns", 0.5, "ns"))
    bad_util = _obs(
        "obs_util",
        _mv("core_utilization", 105.0, "%", category=MetricCategory.PHYSICAL),
    )
    bad_period = _obs(
        "obs_clk",
        _mv("clock_period", 0.0, "ns"),
        role=ReportRole.FINISH_STA_RPT,
        scope=AnalysisScope.STA_CONSTRAINED,
    )

    rep_ok = validator.validate([ok_obs])
    assert rep_ok.status == ValidationStatus.PASSED
    assert rep_ok.invalidated_observation_ids == frozenset()

    rep_bad = validator.validate([bad_tns, bad_util, bad_period])
    assert rep_bad.status == ValidationStatus.FAILED
    assert rep_bad.invalidated_observation_ids == frozenset({"obs_tns", "obs_util", "obs_clk"})
    assert all(
        rep_bad.outcomes_by_observation[oid].status == ValidationStatus.FAILED
        for oid in ("obs_tns", "obs_util", "obs_clk")
    )


def test_layer1_type_finiteness_unit_and_status_distinctions() -> None:
    validator = MetricsValidator()
    # Non-finite float, bool-in-int, wrong unit, UNAVAILABLE, pre-existing INVALID
    nan_obs = _obs("obs_nan", _mv("wns", float("nan"), "ns"))
    bool_obs = _obs("obs_bool", _mv("stdcell_count", True, "count", category=MetricCategory.AREA))
    unit_obs = _obs("obs_unit", _mv("wns", -0.1, "ps"))
    unavail_obs = _obs(
        "obs_unavail",
        _mv("die_area", None, "um^2", category=MetricCategory.AREA, status=MeasurementStatus.UNAVAILABLE),
    )
    invalid_obs = _obs(
        "obs_inv",
        _mv("wns", None, "ns", status=MeasurementStatus.INVALID),
    )

    rep = validator.validate([nan_obs, bool_obs, unit_obs, unavail_obs, invalid_obs])
    assert rep.status == ValidationStatus.FAILED
    assert "obs_nan" in rep.invalidated_observation_ids
    assert "obs_bool" in rep.invalidated_observation_ids
    assert "obs_unit" in rep.invalidated_observation_ids
    assert "obs_inv" in rep.invalidated_observation_ids
    assert "obs_unavail" not in rep.invalidated_observation_ids
    assert rep.outcomes_by_observation["obs_unavail"].status == ValidationStatus.SKIPPED
    # Strict JSON serialization succeeds even when DOM-TYPE-01 reported NaN
    dumped = json.dumps(rep.to_dict(), sort_keys=True, allow_nan=False)
    assert "obs_nan" in dumped


def test_unknown_metric_permissive_vs_strict_never_silently_passes() -> None:
    obs = _obs("obs_unk", _mv("custom_unregistered", 1.23, "ns"))

    perm_rep = MetricsValidator(strict_definitions=False).validate([obs])
    assert perm_rep.status == ValidationStatus.SKIPPED
    assert perm_rep.outcomes_by_observation["obs_unk"].status == ValidationStatus.SKIPPED
    assert any(f.code == "DOM-UNVALIDATED-01" and f.disposition == ValidationDisposition.SKIPPED for f in perm_rep.findings)

    strict_rep = MetricsValidator(strict_definitions=True).validate([obs])
    assert strict_rep.status == ValidationStatus.FAILED
    assert "obs_unk" in strict_rep.invalidated_observation_ids


# ---------------------------------------------------------------------------
# Layer 2: Stage Alignment, DAG, Multi-Corner, and OD-03
# ---------------------------------------------------------------------------


def test_layer2_stage_align_all_five_classifications() -> None:
    validator = MetricsValidator()
    # Expected stage (FINISH for wns)
    exp_obs = _obs("o_exp", _mv("wns", -0.1, "ns"), stage=CanonicalStage.FINISH)
    # Optional stage (ROUTING for wns)
    opt_obs = _obs("o_opt", _mv("wns", -0.2, "ns"), stage=CanonicalStage.ROUTING)
    # Unexpected stage (SYNTHESIS for wns, without requested_stage filter)
    unexp_obs = _obs("o_unexp", _mv("wns", -0.3, "ns"), stage=CanonicalStage.SYNTHESIS)
    # Unavailable stage evidence
    unavail_obs = _obs(
        "o_unavail",
        _mv("wns", None, "ns", status=MeasurementStatus.UNAVAILABLE),
        stage=CanonicalStage.FINISH,
    )

    rep = validator.validate([exp_obs, opt_obs, unexp_obs, unavail_obs])
    stage_findings = {f.observation_ids[0]: f for f in rep.findings if f.code == "STAGE-ALIGN-01"}
    assert (stage_findings["o_exp"].severity, stage_findings["o_exp"].disposition) == (
        ValidationSeverity.INFO,
        ValidationDisposition.PASSED,
    )
    assert (stage_findings["o_opt"].severity, stage_findings["o_opt"].disposition) == (
        ValidationSeverity.INFO,
        ValidationDisposition.PASSED,
    )
    assert (stage_findings["o_unexp"].severity, stage_findings["o_unexp"].disposition) == (
        ValidationSeverity.WARNING,
        ValidationDisposition.PASSED,
    )
    assert (stage_findings["o_unavail"].severity, stage_findings["o_unavail"].disposition) == (
        ValidationSeverity.INFO,
        ValidationDisposition.SKIPPED,
    )

    # Backend target-stage mismatch: DRC sibling passed when requested_stage=STA
    drc_sibling = _obs(
        "o_drc_sib",
        _mv("route_drc_violations", 0, "count", category=MetricCategory.DRC),
        stage=CanonicalStage.DRC,
        role=ReportRole.DETAIL_ROUTE_LOG,
        scope=AnalysisScope.DETAILED_ROUTE,
    )
    rep_mismatch = validator.validate([drc_sibling], requested_stage=CanonicalStage.STA)
    f_mis = [f for f in rep_mismatch.findings if f.code == "STAGE-ALIGN-01"][0]
    assert (f_mis.severity, f_mis.disposition) == (
        ValidationSeverity.WARNING,
        ValidationDisposition.SKIPPED,
    )


def test_layer2_dag_strict_and_non_strict() -> None:
    validator = MetricsValidator()
    obs = _obs("o1", _mv("wns", -0.1, "ns"))
    bad_exec = (CanonicalStage.SYNTHESIS, CanonicalStage.FINISH)

    with pytest.raises(ValidationError):
        validator.validate(
            [obs],
            requested_stage=CanonicalStage.FINISH,
            executed_stages=bad_exec,
            strict_dag=True,
        )

    rep = validator.validate(
        [obs],
        requested_stage=CanonicalStage.FINISH,
        executed_stages=bad_exec,
        strict_dag=False,
    )
    assert rep.status == ValidationStatus.FAILED
    assert any(f.code == "STAGE-DAG-01" and f.disposition == ValidationDisposition.FAILED for f in rep.findings)


def test_layer2_multi_corner_isolation_and_od03_drc() -> None:
    validator = MetricsValidator()
    multi_corner = CornerIdentity("multi", CornerKind.MULTIPLE)

    # corner_dependent=True -> FAILED
    wns_obs = _obs("o_wns", _mv("wns", -0.1, "ns"), corner=multi_corner)
    # corner_dependent=False -> PASSED (isolated)
    area_obs = _obs(
        "o_area",
        _mv("stdcell_area", 4227.8, "um^2", category=MetricCategory.AREA),
        corner=multi_corner,
    )
    # corner_dependent=None -> UNRESOLVED (OD-03)
    drc_obs = _obs(
        "o_drc",
        _mv("drc_violations", 0, "count", category=MetricCategory.DRC),
        stage=CanonicalStage.DRC,
        role=ReportRole.EXTERNAL_GDS_DRC,
        corner=multi_corner,
    )

    rep_all = validator.validate([wns_obs, area_obs, drc_obs], corner_mode=CornerMode.MULTI)
    assert rep_all.status == ValidationStatus.FAILED
    assert "o_wns" in rep_all.invalidated_observation_ids
    assert "o_area" not in rep_all.invalidated_observation_ids
    assert rep_all.outcomes_by_observation["o_area"].status == ValidationStatus.PASSED
    assert rep_all.outcomes_by_observation["o_drc"].status == ValidationStatus.UNRESOLVED

    # Without wns failure, active drc_violations (UNRESOLVED) prevents report from becoming PASSED
    rep_drc_area = validator.validate([area_obs, drc_obs], corner_mode=CornerMode.MULTI)
    assert rep_drc_area.status == ValidationStatus.UNRESOLVED


# ---------------------------------------------------------------------------
# Layer 3: Intra-Report Timing & Non-Mutating Power Consistency
# ---------------------------------------------------------------------------


def test_layer3_tim_intra_slack_count_boundary_and_fmax() -> None:
    validator = MetricsValidator()

    # Boundary-guarded slack=-0.004 with half_ulp=0.005 and count=0 -> SKIPPED
    wns_boundary = _obs("o_wns_b", _mv("wns", -0.004, "ns"))
    cnt_zero = _obs("o_cnt_0", _mv("setup_violation_count", 0, "count"))
    rep_skip = validator.validate(
        [wns_boundary, cnt_zero],
        lexical_half_ulps={"o_wns_b": 0.005},
    )
    assert any(
        f.code == "TIM-INTRA-01" and f.disposition == ValidationDisposition.SKIPPED
        for f in rep_skip.findings
    )
    assert rep_skip.status == ValidationStatus.PASSED

    # Unambiguous slack=-0.5 with half_ulp=0.005 and count=0 -> FAILED
    wns_unambig = _obs("o_wns_u", _mv("wns", -0.5, "ns"))
    rep_fail = validator.validate(
        [wns_unambig, cnt_zero],
        lexical_half_ulps={"o_wns_u": 0.005},
    )
    assert rep_fail.status == ValidationStatus.FAILED
    assert "o_wns_u" in rep_fail.invalidated_observation_ids

    # fmax_effective_mhz consistency
    clk = _obs("o_clk", _mv("clock_period", 2.0, "ns"))
    wns_ok = _obs("o_wns_ok", _mv("wns", -0.5, "ns"))
    fmax_bad = _obs(
        "o_fmax",
        _mv(
            "fmax_effective_mhz",
            500.0,  # expected = 1000 / 2.5 = 400.0
            "MHz",
            status=MeasurementStatus.CALCULATED,
            calculation_formula="1000 / (clock_period - min(0, wns))",
            calculation_method="M1.4a_v1",
            calculation_inputs=(CalculationInput("clock_period_ns", 2.0, "ns"),),
        ),
    )
    rep_fmax = validator.validate([clk, wns_ok, fmax_bad], timing_analysis_valid=True)
    assert rep_fmax.status == ValidationStatus.FAILED
    assert "o_fmax" in rep_fmax.invalidated_observation_ids


def test_layer3_pwr_intra_pass_fail_partial_and_caller_immutability() -> None:
    validator = MetricsValidator()

    def _pwr_obs(name: str, val: float, *, corner_name: str = "nom") -> MetricObservation:
        return _obs(
            f"o_{name}",
            _mv(name, val, "mW", category=MetricCategory.POWER),
            corner=CornerIdentity(corner_name, CornerKind.SINGLE),
        )

    # Pass case
    pass_set = [
        _pwr_obs("total_power", 1.0),
        _pwr_obs("internal_power", 0.5),
        _pwr_obs("switching_power", 0.3),
        _pwr_obs("leakage_power", 0.2),
    ]
    snapshots_pass = [copy.deepcopy(o.metric) for o in pass_set]
    rep_pass = validator.validate(pass_set)
    assert rep_pass.status == ValidationStatus.PASSED
    for orig, snap in zip(pass_set, snapshots_pass):
        assert orig.metric == snap

    # Fail case (mismatch > 1e-3 mW) — caller MetricValue MUST NOT be mutated!
    fail_set = [
        _pwr_obs("total_power", 2.0),
        _pwr_obs("internal_power", 0.5),
        _pwr_obs("switching_power", 0.3),
        _pwr_obs("leakage_power", 0.2),
    ]
    snapshots_fail = [copy.deepcopy(o.metric) for o in fail_set]
    rep_fail = validator.validate(fail_set)
    assert rep_fail.status == ValidationStatus.FAILED
    for orig, snap in zip(fail_set, snapshots_fail):
        assert orig.metric == snap
        assert orig.metric.validation_status is None
        assert orig.metric.status == MeasurementStatus.TOOL_REPORTED

    # Partial 3-of-4 case -> SKIPPED, remaining 3 stay valid and unmutated
    partial_set = fail_set[:3]
    snapshots_partial = [copy.deepcopy(o.metric) for o in partial_set]
    rep_partial = validator.validate(partial_set)
    assert rep_partial.status == ValidationStatus.PASSED
    assert any(
        f.code == "PWR-INTRA-01" and f.disposition == ValidationDisposition.SKIPPED
        for f in rep_partial.findings
    )
    for orig, snap in zip(partial_set, snapshots_partial):
        assert orig.metric == snap


# ---------------------------------------------------------------------------
# Layer 4: Cross-Report Precision, Scoped Counts, Area/Buffer & Fixtures
# ---------------------------------------------------------------------------


def test_layer4_tim_xref_literal_tolerance_and_missing_half_ulp_skip() -> None:
    validator = MetricsValidator()
    # calc_abs_tol for wns is 1e-4; half_ulp_A=0.005 + half_ulp_B=0.005 + 1e-4 = 0.0101
    obs_a = _obs("o_a", _mv("wns", 1.01, "ns"), role=ReportRole.SIGNOFF_JSON)
    obs_b = _obs(
        "o_b",
        _mv("wns", 1.00, "ns", source_file="reports/6_finish.rpt", sha256=SHA_B),
        role=ReportRole.FINISH_STA_RPT,
    )
    rep_ok = validator.validate(
        [obs_a, obs_b],
        lexical_half_ulps={"o_a": 0.005, "o_b": 0.005},
    )
    assert rep_ok.status == ValidationStatus.PASSED
    xref_ok = [f for f in rep_ok.findings if f.code == "TIM-XREF-01"][0]
    assert xref_ok.tolerance_tier == ToleranceTier.ROUNDING
    assert xref_ok.disposition == ValidationDisposition.PASSED

    # Exact boundary: diff = 0.0101 <= 0.0101
    obs_b_exact = _obs(
        "o_b_ex",
        _mv("wns", 1.0 - 0.0001, "ns", source_file="reports/6_finish.rpt", sha256=SHA_B),
        role=ReportRole.FINISH_STA_RPT,
    )
    rep_exact = validator.validate(
        [obs_a, obs_b_exact],
        lexical_half_ulps={"o_a": 0.005, "o_b_ex": 0.005},
    )
    assert rep_exact.status == ValidationStatus.PASSED

    # Just over boundary: 1.0102 vs 1.00 -> diff = 0.0102 > 0.0101 -> FAILED
    obs_a_over = _obs("o_a_ov", _mv("wns", 1.0102, "ns"), role=ReportRole.SIGNOFF_JSON)
    rep_over = validator.validate(
        [obs_a_over, obs_b],
        lexical_half_ulps={"o_a_ov": 0.005, "o_b": 0.005},
    )
    assert rep_over.status == ValidationStatus.FAILED

    # Missing half_ulp on one side -> INFO/SKIPPED, no ENGINEERING fallback
    rep_missing_ulp = validator.validate(
        [obs_a_over, obs_b],
        lexical_half_ulps={"o_a_ov": None, "o_b": 0.005},
    )
    assert rep_missing_ulp.status == ValidationStatus.PASSED
    xref_skip = [f for f in rep_missing_ulp.findings if f.code == "TIM-XREF-01"][0]
    assert (xref_skip.severity, xref_skip.disposition) == (
        ValidationSeverity.INFO,
        ValidationDisposition.SKIPPED,
    )


def test_layer4_scoped_opensta_counts_and_area_buffer() -> None:
    validator = MetricsValidator()
    cnt_a = _obs("c_a", _mv("setup_violation_count", 2, "count"), role=ReportRole.SIGNOFF_JSON)
    cnt_b = _obs(
        "c_b",
        _mv("setup_violation_count", 3, "count", source_file="reports/6_finish.rpt", sha256=SHA_B),
        role=ReportRole.FINISH_STA_RPT,
    )

    rep_unpinned = validator.validate([cnt_a, cnt_b], orfs_provenance=OrfsProvenanceStatus.UNKNOWN)
    assert rep_unpinned.status == ValidationStatus.PASSED
    assert any(
        f.code == "TIM-XREF-CNT-01" and f.disposition == ValidationDisposition.SKIPPED
        for f in rep_unpinned.findings
    )

    rep_pinned = validator.validate([cnt_a, cnt_b], orfs_provenance=OrfsProvenanceStatus.VERIFIED_MATCH)
    assert rep_pinned.status == ValidationStatus.FAILED

    # XM-AREA-01 & XM-BUF-01
    seq = _obs("seq", _mv("sequential_cell_count", 10, "count", category=MetricCategory.AREA))
    comb = _obs("comb", _mv("combinational_cell_count", 20, "count", category=MetricCategory.AREA))
    std = _obs("std", _mv("stdcell_count", 30, "count", category=MetricCategory.AREA))
    buf_ok = _obs("buf_ok", _mv("buffer_cell_count", 5, "count", category=MetricCategory.AREA))
    rep_xm = validator.validate([seq, comb, std, buf_ok])
    assert rep_xm.status == ValidationStatus.PASSED

    buf_bad = _obs("buf_bad", _mv("buffer_cell_count", 35, "count", category=MetricCategory.AREA))
    rep_xm_bad = validator.validate([seq, comb, std, buf_bad])
    assert rep_xm_bad.status == ValidationStatus.FAILED


def test_genuine_m0_6_signoff_od01_od02_and_m1_3c_synth_fixtures() -> None:
    json_parser = OrfsSignoffJsonParser()
    rpt_parser = OpenSTAFinishParser()
    synth_parser = OrfsSynthJsonParser()

    json_metrics = json_parser.parse(M0_6_SIGNOFF_DIR / "baseline_2p80_6_report.json")
    rpt_metrics = rpt_parser.parse(M0_6_SIGNOFF_DIR / "baseline_2p80_6_finish.rpt")
    synth_metrics = synth_parser.parse(M1_3C_SYNTH_DIR / "1_synth.json")

    observations: list[MetricObservation] = []
    for idx, mv in enumerate(json_metrics):
        observations.append(
            _obs(
                f"json_{idx}_{mv.name}",
                mv,
                stage=CanonicalStage.FINISH,
                role=ReportRole.SIGNOFF_JSON,
                scope=AnalysisScope.SIGNOFF,
            )
        )
    for idx, mv in enumerate(rpt_metrics):
        observations.append(
            _obs(
                f"rpt_{idx}_{mv.name}",
                mv,
                stage=CanonicalStage.FINISH,
                role=ReportRole.FINISH_STA_RPT,
                scope=AnalysisScope.SIGNOFF,
            )
        )
    for idx, mv in enumerate(synth_metrics):
        observations.append(
            _obs(
                f"synth_{idx}_{mv.name}",
                mv,
                stage=CanonicalStage.SYNTHESIS,
                role=ReportRole.SYNTH_JSON,
                scope=AnalysisScope.SYNTHESIS_NETLIST,
            )
        )

    normalizer = MetricsNormalizer(MetricDefinitionRegistry())
    batch = normalizer.normalize_observations(observations)
    rep = MetricsValidator().validate_batch(batch)

    # OD-01: clock_skew_setup cross-role divergence emits SKIPPED without failing
    od01_skips = [
        f
        for f in rep.findings
        if f.code == "TIM-XREF-01"
        and "clock_skew_setup" in f.metric_names
        and f.disposition == ValidationDisposition.SKIPPED
    ]
    assert len(od01_skips) == 1

    # OD-02: instance_area vs stdcell_area emits SKIPPED without failing
    od02_skips = [
        f
        for f in rep.findings
        if f.code == "XM-AREA-01"
        and "instance_area" in f.metric_names
        and f.disposition == ValidationDisposition.SKIPPED
    ]
    assert len(od02_skips) >= 1

    # Multi-observation preservation for wns (SIGNOFF_JSON + FINISH_STA_RPT)
    assert len(rep.outcomes_by_metric["wns"]) == 2
    # Synthesis UNAVAILABLE die_area/core_area never become INVALID
    synth_die = [o for o in rep.outcomes_by_metric["die_area"] if o.canonical_stage == CanonicalStage.SYNTHESIS]
    assert synth_die[0].status == ValidationStatus.SKIPPED


# ---------------------------------------------------------------------------
# Multi-Observation, Status Precedence, Counts, Immutability & Serialization
# ---------------------------------------------------------------------------


def test_duplicate_observation_id_empty_input_and_count_invariants() -> None:
    validator = MetricsValidator()
    # Empty input -> vacuous PASSED
    empty_rep = validator.validate([])
    assert empty_rep.status == ValidationStatus.PASSED
    assert empty_rep.counts["total_findings"] == 0

    o1 = _obs("dup", _mv("wns", -0.1, "ns"))
    o2 = _obs("dup", _mv("tns", -0.2, "ns"))
    with pytest.raises(ValidationError):
        validator.validate([o1, o2])

    # Count invariants on mixed findings
    o_unavail = _obs("u1", _mv("die_area", None, "um^2", category=MetricCategory.AREA, status=MeasurementStatus.UNAVAILABLE))
    o_unexp = _obs("u2", _mv("wns", -0.1, "ns"), stage=CanonicalStage.SYNTHESIS)
    rep = validator.validate([o_unavail, o_unexp])
    c = rep.counts
    assert c["passed"] + c["failed"] + c["skipped"] == c["total_findings"]
    assert c["info"] + c["warning"] + c["error"] == c["total_findings"]


def test_validation_finding_context_whitelisting_detachment_and_enum_rules() -> None:
    # Nested mutable containers are detached
    backing_list = [1, 2]
    backing_set = {"x", "y"}
    backing_dict = {"inner_list": backing_list, "inner_set": backing_set}
    proxy_in_ctx = MappingProxyType(backing_dict)

    finding = ValidationFinding(
        code="TEST-01",
        layer="domain",
        severity=ValidationSeverity.INFO,
        disposition=ValidationDisposition.PASSED,
        message="ok",
        context={
            "nested": backing_dict,
            "proxy": proxy_in_ctx,
            "enum_ok": _NestedImmutableEnum.INNER,
            "path": PurePosixPath("reports/a.json"),
        },
    )
    backing_list.append(999)
    backing_set.add("z")
    backing_dict["new_key"] = "mutated"

    assert finding.context["nested"]["inner_list"] == (1, 2)
    assert finding.context["nested"]["inner_set"] == frozenset({"x", "y"})
    assert "new_key" not in finding.context["nested"]
    assert "new_key" not in finding.context["proxy"]
    with pytest.raises(TypeError):
        finding.context["nested"]["x"] = 1  # type: ignore[index]

    # Non-finite floats rejected with path
    for bad_f in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValidationError, match=r"context\['a'\]\[1\]"):
            ValidationFinding(
                code="TEST-02",
                layer="domain",
                severity=ValidationSeverity.INFO,
                disposition=ValidationDisposition.PASSED,
                message="bad float",
                context={"a": [1.0, bad_f]},
            )

    # Non-string mapping keys rejected (no str(k) coercion, no 1 vs "1" collision)
    with pytest.raises(ValidationError, match="Non-string mapping key"):
        ValidationFinding(
            code="TEST-03",
            layer="domain",
            severity=ValidationSeverity.INFO,
            disposition=ValidationDisposition.PASSED,
            message="bad key",
            context={"nested": {1: "int", "1": "str"}},  # type: ignore[dict-item]
        )

    # Unsupported types rejected
    for bad_val in (b"bytes", bytearray(b"a"), complex(1, 2), datetime.datetime.now(datetime.timezone.utc), _NoisyReprA()):
        with pytest.raises(ValidationError, match="Unsupported context value type"):
            ValidationFinding(
                code="TEST-04",
                layer="domain",
                severity=ValidationSeverity.INFO,
                disposition=ValidationDisposition.PASSED,
                message="bad type",
                context={"bad": bad_val},
            )

    # Mutable and MappingProxyType inside Enum.value rejected
    for bad_enum in (
        _MutableDictEnum.BAD,
        _MutableListEnum.BAD,
        _MutableNestedTupleEnum.BAD,
        _ProxyBackedEnum.BAD,
        _NestedProxyEnum.BAD,
    ):
        with pytest.raises(ValidationError, match=r"\.value"):
            ValidationFinding(
                code="TEST-05",
                layer="domain",
                severity=ValidationSeverity.INFO,
                disposition=ValidationDisposition.PASSED,
                message="bad enum",
                context={"e": bad_enum},
            )

    # Detached to_dict() and strict JSON
    d = finding.to_dict()
    d["context"]["nested"]["inner_list"].append(888)
    assert finding.context["nested"]["inner_list"] == (1, 2)
    serialized = json.dumps(finding.to_dict(), sort_keys=True, allow_nan=False)
    assert "reports/a.json" in serialized


def test_deterministic_error_ordering_without_repr_or_hashseed_variance() -> None:
    # Multiple unsupported objects with noisy/failing repr produce identical deterministic error
    messages: list[str] = []
    for _ in range(5):
        with pytest.raises(ValidationError) as exc_info:
            ValidationFinding(
                code="TEST-06",
                layer="domain",
                severity=ValidationSeverity.INFO,
                disposition=ValidationDisposition.PASSED,
                message="bad set",
                context={"items": {_NoisyReprA(), _FailingReprB(), _NoisyReprA()}},
            )
        msg = str(exc_info.value)
        assert "0x" not in msg
        messages.append(msg)
    assert len(set(messages)) == 1

    # Cross-process PYTHONHASHSEED repeatability
    script = (
        "import json; "
        "from autosilix.metrics.validator import ValidationFinding, ValidationSeverity, ValidationDisposition; "
        "f = ValidationFinding(code='T', layer='domain', severity=ValidationSeverity.INFO, "
        "disposition=ValidationDisposition.PASSED, message='m', context={'s': {'b', 'a', 'c'}, 'd': {'z': 1, 'a': 2}}); "
        "print(json.dumps(f.to_dict(), sort_keys=True, allow_nan=False))"
    )
    outputs = set()
    for seed in ("0", "1", "42", "99999"):
        env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH="src")
        proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, check=True)
        outputs.add(proc.stdout.strip())
    assert len(outputs) == 1
