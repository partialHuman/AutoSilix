"""Unit and adversarial tests for M1.4d.1 core models, stage DAG, authority rules, and ParserRegistry.

Addresses:
- R-01: Directed acyclic DAG parity & antisymmetric dependency checks against stages.py.
- R-02: Strict tmp_path isolation when testing genuine M1.3c/M0.6 fixture files.
- P-01: Explicit 5-step ParserRegistry dispatch verification consistent with Design Spec Rev 2.6.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from autosilix.adapters.orfs import PINNED_ORFS_COMMIT, STAGE_TO_ORFS_TARGET
from autosilix.exceptions import ValidationError
from autosilix.metrics.definitions import (
    BACKEND_TARGET_EQUIVALENCE,
    CANONICAL_STAGE_DEPENDENCIES,
    SIBLING_LEAF_STAGES,
    AnalysisScope,
    CanonicalStage,
    CornerIdentity,
    CornerKind,
    ExtractionContext,
    LexicalTokenKey,
    MetricDefinition,
    MetricDefinitionRegistry,
    MetricObservation,
    PrecisionSource,
    ReportRole,
    are_observations_stage_comparable,
    get_dag_ancestors,
    is_observation_stage_eligible,
    resolve_stage_authority_roles,
    select_authoritative_observation,
)
from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue
from autosilix.metrics.parsers.base import BaseReportParser
from autosilix.metrics.parsers.finish_rpt import OpenSTAFinishParser
from autosilix.metrics.parsers.route_log import TritonRouteLogParser
from autosilix.metrics.parsers.signoff_json import OrfsSignoffJsonParser
from autosilix.metrics.parsers.synth_json import OrfsSynthJsonParser
from autosilix.metrics.parsers.yosys_log import YosysLogParser
from autosilix.metrics.registry import (
    AmbiguousParserError,
    OrfsProvenanceStatus,
    ParserRegistration,
    ParserRegistry,
    build_default_parser_registry,
    classify_orfs_provenance,
    compute_pattern_specificity,
)
from autosilix.stages import STAGE_DEPENDENCIES, STAGE_ORDER

_SAMPLE_SHA = "a" * 64
_REPO_ROOT = Path(__file__).resolve().parents[2]


class _DummyParser(BaseReportParser):
    """Minimal concrete parser for isolated dispatch and priority unit tests."""

    def __init__(self, name: str = "dummy", *, can_parse_result: bool = False) -> None:
        self.PARSER_NAME = name
        self._can_parse_result = can_parse_result
        self.can_parse_calls = 0

    def can_parse(self, file_path: Path) -> bool:
        self.can_parse_calls += 1
        return self._can_parse_result

    def parse(self, file_path: Path, stage: str = "synthesis", relative_to: Path | None = None) -> list[MetricValue]:
        return []


def _make_obs(
    metric_name: str,
    role: ReportRole,
    value: float | int | None,
    *,
    stage: CanonicalStage = CanonicalStage.FINISH,
    status: MeasurementStatus = MeasurementStatus.TOOL_REPORTED,
    unit: str | None = "ns",
    source_file: str = "reports/finish/report.json",
) -> MetricObservation:
    category = MetricCategory.AREA if metric_name == "die_area" else MetricCategory.TIMING
    if status == MeasurementStatus.INVALID:
        mv = MetricValue(
            name=metric_name,
            category=category,
            value=None,
            unit=unit,
            status=MeasurementStatus.INVALID,
            stage=stage.value,
            source_file=source_file,
            source_file_sha256=_SAMPLE_SHA,
            raw_value=value,
            raw_unit=unit,
            notes="synthetic invalid",
            validation_status="FAILED: synthetic invalid",
        )
    elif status == MeasurementStatus.UNAVAILABLE:
        mv = MetricValue.create_unavailable(
            name=metric_name,
            category=category,
            unit=unit,
            stage=stage.value,
            source_file=source_file,
            source_file_sha256=_SAMPLE_SHA,
            reason="synthetic unavailable candidate",
        )
    else:
        mv = MetricValue(
            name=metric_name,
            category=category,
            value=value,
            unit=unit,
            status=status,
            stage=stage.value,
            source_file=source_file,
            source_file_sha256=_SAMPLE_SHA,
        )
    return MetricObservation(
        observation_id=f"{metric_name}:{role.value}:{stage.value}",
        metric_name=metric_name,
        metric=mv,
        canonical_stage=stage,
        report_role=role,
        analysis_scope=AnalysisScope.SIGNOFF,
        corner=CornerIdentity(),
        parser_name=f"test.{role.value}",
    )


# ---------------------------------------------------------------------------
# R-01: Directed Acyclic DAG Parity, Sibling Isolation & Context Validation
# ---------------------------------------------------------------------------

def test_canonical_dag_directed_parity_and_acyclicity() -> None:
    """Verify directed acyclic dependencies match stages.py trunk + sibling leaves with zero sibling edges."""
    for st in STAGE_ORDER:
        cst = CanonicalStage(st)
        expected_deps = tuple(CanonicalStage(d) for d in STAGE_DEPENDENCIES[st])
        assert CANONICAL_STAGE_DEPENDENCIES[cst] == expected_deps

    assert CANONICAL_STAGE_DEPENDENCIES[CanonicalStage.FINISH] == (CanonicalStage.ROUTING,)

    # Strict DAG invariants: irreflexive, antisymmetric, acyclic, zero sibling edges
    for node, deps in CANONICAL_STAGE_DEPENDENCIES.items():
        assert node not in deps
        ancestors = get_dag_ancestors(node)
        assert node not in ancestors
        for dep in deps:
            assert node not in CANONICAL_STAGE_DEPENDENCIES[dep]
        if node in SIBLING_LEAF_STAGES:
            assert set(deps) == {CanonicalStage.ROUTING}
            assert not (set(deps) & SIBLING_LEAF_STAGES)

    assert set(BACKEND_TARGET_EQUIVALENCE["orfs"]) == {CanonicalStage(k) for k in STAGE_TO_ORFS_TARGET}
    assert BACKEND_TARGET_EQUIVALENCE["orfs"][CanonicalStage.STA] == "finish"
    assert BACKEND_TARGET_EQUIVALENCE["orfs"][CanonicalStage.GDS_EXPORT] == "finish"
    assert BACKEND_TARGET_EQUIVALENCE["orfs"][CanonicalStage.FINISH] == "finish"


def test_extraction_context_executed_stages_validation() -> None:
    """Reject unknown/duplicate/missing stages; enforce strict vs non-strict prerequisite checks."""
    with pytest.raises(ValidationError, match="Unknown canonical stage"):
        ExtractionContext(requested_stage="nonexistent_stage")  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="Duplicate stage"):
        ExtractionContext(
            requested_stage=CanonicalStage.SYNTHESIS,
            executed_stages=(CanonicalStage.RTL_SIMULATION, CanonicalStage.SYNTHESIS, CanonicalStage.SYNTHESIS),
        )

    with pytest.raises(ValidationError, match="missing from executed_stages"):
        ExtractionContext(
            requested_stage=CanonicalStage.STA,
            executed_stages=(CanonicalStage.RTL_SIMULATION, CanonicalStage.SYNTHESIS),
        )

    # Skipped prerequisite raises in strict_dag=True, records STAGE-DAG-01 in strict_dag=False
    with pytest.raises(ValidationError, match="Skipped or out-of-order"):
        ExtractionContext(
            requested_stage=CanonicalStage.ROUTING,
            executed_stages=(CanonicalStage.SYNTHESIS, CanonicalStage.ROUTING),
            strict_dag=True,
        )

    lenient_ctx = ExtractionContext(
        requested_stage=CanonicalStage.ROUTING,
        executed_stages=(CanonicalStage.SYNTHESIS, CanonicalStage.ROUTING),
        strict_dag=False,
    )
    assert len(lenient_ctx.dag_diagnostics) == 1
    assert lenient_ctx.dag_diagnostics[0].code == "STAGE-DAG-01"
    assert lenient_ctx.dag_diagnostics[0].severity == "ERROR"
    assert lenient_ctx.dag_diagnostics[0].disposition == "FAILED"

    # Out-of-order stages (SYNTHESIS before RTL_SIMULATION) fail dependency ordering
    with pytest.raises(ValidationError, match="Skipped or out-of-order"):
        ExtractionContext(
            requested_stage=CanonicalStage.SYNTHESIS,
            executed_stages=(CanonicalStage.SYNTHESIS, CanonicalStage.RTL_SIMULATION),
            strict_dag=True,
        )

    # Full trunk + sibling leaves in either relative order are valid with zero invented sibling edge
    ordered = (
        CanonicalStage.RTL_SIMULATION,
        CanonicalStage.SYNTHESIS,
        CanonicalStage.FLOORPLAN,
        CanonicalStage.POWER_PLANNING,
        CanonicalStage.PLACEMENT,
        CanonicalStage.CTS,
        CanonicalStage.ROUTING,
        CanonicalStage.FINISH,
        CanonicalStage.STA,
    )
    ctx_ok = ExtractionContext(requested_stage=CanonicalStage.STA, executed_stages=ordered, strict_dag=True)
    assert ctx_ok.dag_diagnostics == ()
    assert ctx_ok.orfs_commit is None


def test_stage_eligibility_and_sibling_isolation() -> None:
    """STA accepts ORFS FINISH artifacts via backend mapping while strictly rejecting DRC/LVS siblings."""
    ctx_sta = ExtractionContext(
        requested_stage=CanonicalStage.STA,
        executed_stages=(
            CanonicalStage.RTL_SIMULATION,
            CanonicalStage.SYNTHESIS,
            CanonicalStage.FLOORPLAN,
            CanonicalStage.POWER_PLANNING,
            CanonicalStage.PLACEMENT,
            CanonicalStage.CTS,
            CanonicalStage.ROUTING,
            CanonicalStage.STA,
        ),
    )
    assert is_observation_stage_eligible(CanonicalStage.FINISH, ctx_sta) is True
    assert is_observation_stage_eligible(CanonicalStage.ROUTING, ctx_sta) is True
    assert is_observation_stage_eligible(CanonicalStage.DRC, ctx_sta) is False
    assert is_observation_stage_eligible(CanonicalStage.LVS, ctx_sta) is False

    # Standalone extraction (executed_stages=None) aligns STA with FINISH, never DRC
    ctx_standalone = ExtractionContext(requested_stage=CanonicalStage.STA)
    assert is_observation_stage_eligible(CanonicalStage.FINISH, ctx_standalone) is True
    assert is_observation_stage_eligible(CanonicalStage.DRC, ctx_standalone) is False

    # Incomparable sibling stages trigger stage conflict detection (SEL-AMBIG-STAGE-01)
    assert are_observations_stage_comparable((CanonicalStage.DRC, CanonicalStage.LVS), ctx_standalone) is False
    assert are_observations_stage_comparable((CanonicalStage.ROUTING, CanonicalStage.STA), ctx_standalone) is True
    assert are_observations_stage_comparable((CanonicalStage.FINISH, CanonicalStage.STA), ctx_standalone) is True


# ---------------------------------------------------------------------------
# Catalog Immutability, LexicalTokenKey, Open-Decision Markers & R-02 Isolation
# ---------------------------------------------------------------------------

def test_definition_immutability_and_open_decision_markers() -> None:
    """Enforce MappingProxyType immutability, duplicate-role rejection, and OD-01..OD-03 markers."""
    registry = MetricDefinitionRegistry()
    wns = registry.get("wns")
    assert wns is not None
    with pytest.raises(TypeError):
        wns.authoritative_roles_by_stage[CanonicalStage.STA] = (ReportRole.SIGNOFF_JSON,)  # type: ignore[index]

    with pytest.raises(ValueError, match="Duplicate ReportRole"):
        MetricDefinition(
            name="bad_metric",
            category=MetricCategory.TIMING,
            canonical_unit="ns",
            accepted_units=("ns",),
            value_type=float,
            corner_dependent=True,
            authoritative_roles_by_stage={
                CanonicalStage.FINISH: (ReportRole.SIGNOFF_JSON, ReportRole.SIGNOFF_JSON),
            },
        )

    assert registry.get("fmax_reg2reg_mhz:core_clock") is registry.get("fmax_reg2reg_mhz")
    assert "unknown_xyz" not in registry

    # Conservative OD-01, OD-02, OD-03 declarations preserved
    skew = registry.get("clock_skew_setup")
    inst_area = registry.get("instance_area")
    gds_drc = registry.get("drc_violations")
    assert skew is not None and skew.precision_policy.source == PrecisionSource.UNRESOLVED
    assert "OD-01" in skew.unresolved_semantics
    assert inst_area is not None and inst_area.precision_policy.source == PrecisionSource.UNRESOLVED
    assert "OD-02" in inst_area.unresolved_semantics
    assert gds_drc is not None and gds_drc.corner_dependent is None
    assert dict(gds_drc.authoritative_roles_by_stage) == {}
    assert "OD-03" in gds_drc.unresolved_semantics

    # Individual per-metric corner independence preserved
    assert registry.get("stdcell_area").corner_dependent is False  # type: ignore[union-attr]
    assert registry.get("wire_length").corner_dependent is False  # type: ignore[union-attr]
    assert registry.get("total_power").corner_dependent is True  # type: ignore[union-attr]

    # LexicalTokenKey & CornerIdentity validation
    assert CornerIdentity("tt", CornerKind.SINGLE).is_single_resolved() is True
    assert CornerIdentity("fast_slow", CornerKind.MULTIPLE).is_single_resolved() is False
    key = LexicalTokenKey(_SAMPLE_SHA, "reports/6_report.json", "/finish__timing__setup__ws")
    assert key.json_pointer.startswith("/")
    with pytest.raises(ValueError):
        LexicalTokenKey(_SAMPLE_SHA, "reports/6_report.json", "missing_leading_slash")


def test_catalog_covers_all_existing_parser_metrics_in_isolated_tmp_path(tmp_path: Path) -> None:
    """R-02: Stage curated M1.3c/M0.6 fixtures in tmp_path and confirm every emitted metric is registered."""
    synth_dir = tmp_path / "m1_3c_synth"
    signoff_dir = tmp_path / "m0_6_signoff"
    shutil.copytree(_REPO_ROOT / "tests" / "fixtures" / "metrics" / "m1_3c_synth", synth_dir)
    shutil.copytree(_REPO_ROOT / "tests" / "fixtures" / "metrics" / "m0_6_signoff", signoff_dir)

    emitted_names: set[str] = set()
    for mv in OrfsSynthJsonParser().parse(synth_dir / "1_synth.json", relative_to=tmp_path):
        emitted_names.add(mv.name)
    for mv in YosysLogParser().parse(synth_dir / "synth_stat.txt", relative_to=tmp_path):
        emitted_names.add(mv.name)
    for mv in OrfsSignoffJsonParser().parse(
        signoff_dir / "baseline_2p80_6_report.json",
        relative_to=tmp_path,
        clock_period_ns=2.8,
    ):
        emitted_names.add(mv.name)
    for mv in OpenSTAFinishParser().parse(signoff_dir / "baseline_2p80_6_finish.rpt", relative_to=tmp_path):
        emitted_names.add(mv.name)
    for mv in TritonRouteLogParser().parse(signoff_dir / "baseline_2p80_5_2_route.log", relative_to=tmp_path):
        emitted_names.add(mv.name)

    catalog = MetricDefinitionRegistry()
    assert len(catalog) == 56
    for defn in catalog.definitions.values():
        assert defn.corner_dependent in (True, False, None)
    missing = sorted(name for name in emitted_names if name not in catalog)
    assert missing == []
    assert "drc_violations" in catalog


# ---------------------------------------------------------------------------
# Requested-Stage vs Artifact-Stage Authority (Rev 2.4 F-03, B-02, Rule 4)
# ---------------------------------------------------------------------------

def test_requested_vs_artifact_stage_authority_resolution() -> None:
    """Verify STA vs FINISH priority reversal on identical FINISH artifacts without rewriting canonical_stage."""
    catalog = MetricDefinitionRegistry()
    wns_def = catalog.get("wns")
    assert wns_def is not None

    obs_json = _make_obs("wns", ReportRole.SIGNOFF_JSON, -0.0877, stage=CanonicalStage.FINISH)
    obs_rpt = _make_obs("wns", ReportRole.FINISH_STA_RPT, -0.09, stage=CanonicalStage.FINISH)

    sta_res = select_authoritative_observation(
        wns_def,
        (obs_json, obs_rpt),
        requested_stage=CanonicalStage.STA,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert sta_res.winning_observation is obs_rpt
    assert sta_res.authority_source_stage == CanonicalStage.STA
    assert sta_res.winning_observation.canonical_stage == CanonicalStage.FINISH  # never rewritten

    finish_res = select_authoritative_observation(
        wns_def,
        (obs_json, obs_rpt),
        requested_stage=CanonicalStage.FINISH,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert finish_res.winning_observation is obs_json
    assert finish_res.authority_source_stage == CanonicalStage.FINISH

    # Empty requested_stage tuple falls back to artifact_execution_stage (die_area at GDS_EXPORT -> FINISH)
    die_def = catalog.get("die_area")
    assert die_def is not None
    roles, auth_stage = resolve_stage_authority_roles(
        die_def,
        requested_stage=CanonicalStage.GDS_EXPORT,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert roles == (ReportRole.SIGNOFF_JSON,)
    assert auth_stage == CanonicalStage.FINISH


def test_unlisted_roles_and_authoritative_conflicts() -> None:
    """Verify unlisted roles never outrank listed roles, Case B fallback rules, and Rule 4 conflicts."""
    catalog = MetricDefinitionRegistry()
    wns_def = catalog.get("wns")
    assert wns_def is not None

    obs_listed = _make_obs("wns", ReportRole.SIGNOFF_JSON, -0.0877)
    obs_unlisted = _make_obs("wns", ReportRole.YOSYS_LOG, -0.05)

    res_a = select_authoritative_observation(
        wns_def,
        (obs_unlisted, obs_listed),
        requested_stage=CanonicalStage.FINISH,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert res_a.winning_observation is obs_listed
    assert res_a.alternate_observations == ((obs_unlisted, "unlisted_role_subordinate_to_authoritative_role"),)
    assert any(d.code == "SEL-UNLISTED-ROLE-ALT-01" for d in res_a.diagnostics)

    # Rule 4: Authoritative INVALID at top rank beats lower-authority AVAILABLE
    obs_invalid_top = _make_obs("wns", ReportRole.SIGNOFF_JSON, "bad", status=MeasurementStatus.INVALID)
    obs_avail_lower = _make_obs("wns", ReportRole.FINISH_STA_RPT, -0.09)
    res_rule4 = select_authoritative_observation(
        wns_def,
        (obs_avail_lower, obs_invalid_top),
        requested_stage=CanonicalStage.FINISH,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert res_rule4.winning_observation is obs_invalid_top

    # Equal-authority conflicting values produce SEL-CONFLICT-01 (no filename tiebreak)
    obs_top_a = _make_obs("wns", ReportRole.SIGNOFF_JSON, -0.08, source_file="a.json")
    obs_top_b = _make_obs("wns", ReportRole.SIGNOFF_JSON, -0.12, source_file="z.json")
    res_conflict = select_authoritative_observation(
        wns_def,
        (obs_top_a, obs_top_b),
        requested_stage=CanonicalStage.FINISH,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert res_conflict.winning_observation is None
    assert res_conflict.selection_mode == "authoritative_conflict"
    assert res_conflict.conflict_observations == (obs_top_a, obs_top_b)
    assert any(d.code == "SEL-CONFLICT-01" for d in res_conflict.diagnostics)

    # Case B: zero listed roles in strict vs permissive vs multi-role
    drc_def = catalog.get("drc_violations")
    assert drc_def is not None
    unlisted_drc = _make_obs("drc_violations", ReportRole.EXTERNAL_GDS_DRC, 0, stage=CanonicalStage.DRC, unit="count")
    res_strict = select_authoritative_observation(
        drc_def,
        (unlisted_drc,),
        requested_stage=CanonicalStage.DRC,
        artifact_stage=CanonicalStage.DRC,
        strict_definitions=True,
    )
    assert res_strict.winning_observation is None
    assert any(d.code == "SEL-UNLISTED-ROLE-STRICT-01" for d in res_strict.diagnostics)

    res_fallback = select_authoritative_observation(
        drc_def,
        (unlisted_drc,),
        requested_stage=CanonicalStage.DRC,
        artifact_stage=CanonicalStage.DRC,
        strict_definitions=False,
    )
    assert res_fallback.winning_observation is unlisted_drc
    assert res_fallback.selection_mode == "unlisted_single_role_fallback"
    assert any(d.code == "SEL-UNLISTED-ROLE-FALLBACK-01" for d in res_fallback.diagnostics)

    other_unlisted = _make_obs("drc_violations", ReportRole.UNKNOWN, 1, stage=CanonicalStage.DRC, unit="count")
    res_multi = select_authoritative_observation(
        drc_def,
        (unlisted_drc, other_unlisted),
        requested_stage=CanonicalStage.DRC,
        artifact_stage=CanonicalStage.DRC,
        strict_definitions=False,
    )
    assert res_multi.winning_observation is None
    assert any(d.code == "SEL-NO-STAGE-AUTH-01" for d in res_multi.diagnostics)


def test_unavailable_candidates_excluded_from_authority_selection() -> None:
    """CP1 F-01: Exclude UNAVAILABLE candidates before authority ranking without rewriting attribution or converting to INVALID."""
    catalog = MetricDefinitionRegistry()
    wns_def = catalog.get("wns")
    assert wns_def is not None

    # 1. FINISH: UNAVAILABLE SIGNOFF_JSON must NOT suppress AVAILABLE FINISH_STA_RPT
    unavail_json = _make_obs("wns", ReportRole.SIGNOFF_JSON, None, status=MeasurementStatus.UNAVAILABLE)
    avail_rpt = _make_obs("wns", ReportRole.FINISH_STA_RPT, -0.09)
    res_finish = select_authoritative_observation(
        wns_def,
        (unavail_json, avail_rpt),
        requested_stage=CanonicalStage.FINISH,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert res_finish.winning_observation is avail_rpt
    assert res_finish.selection_mode == "authoritative"
    assert res_finish.authority_source_stage == CanonicalStage.FINISH
    assert res_finish.winning_observation.canonical_stage == CanonicalStage.FINISH
    assert res_finish.alternate_observations == ((unavail_json, "unavailable_candidate_excluded"),)
    assert res_finish.conflict_observations == ()

    # 2. STA: UNAVAILABLE FINISH_STA_RPT must NOT suppress AVAILABLE SIGNOFF_JSON (canonical_stage remains FINISH)
    unavail_rpt = _make_obs("wns", ReportRole.FINISH_STA_RPT, None, status=MeasurementStatus.UNAVAILABLE)
    avail_json = _make_obs("wns", ReportRole.SIGNOFF_JSON, -0.0877, stage=CanonicalStage.FINISH)
    res_sta = select_authoritative_observation(
        wns_def,
        (unavail_rpt, avail_json),
        requested_stage=CanonicalStage.STA,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert res_sta.winning_observation is avail_json
    assert res_sta.selection_mode == "authoritative"
    assert res_sta.authority_source_stage == CanonicalStage.STA
    assert res_sta.winning_observation.canonical_stage == CanonicalStage.FINISH
    assert res_sta.alternate_observations == ((unavail_rpt, "unavailable_candidate_excluded"),)

    # 3. INVALID top-authority observation IS preserved and still beats AVAILABLE lower-authority observation
    invalid_rpt = _make_obs("wns", ReportRole.FINISH_STA_RPT, "corrupt", status=MeasurementStatus.INVALID)
    res_invalid_sta = select_authoritative_observation(
        wns_def,
        (avail_json, invalid_rpt),
        requested_stage=CanonicalStage.STA,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert res_invalid_sta.winning_observation is invalid_rpt
    assert res_invalid_sta.winning_observation.metric.status == MeasurementStatus.INVALID
    assert res_invalid_sta.alternate_observations == ((avail_json, "lower_authority_role"),)

    # 4. All candidate observations UNAVAILABLE -> stays all_unavailable without converting to INVALID (even with strict_definitions=True)
    res_all_unavail = select_authoritative_observation(
        wns_def,
        (unavail_json, unavail_rpt),
        requested_stage=CanonicalStage.STA,
        artifact_stage=CanonicalStage.FINISH,
        strict_definitions=True,
    )
    assert res_all_unavail.winning_observation is None
    assert res_all_unavail.selection_mode == "all_unavailable"
    assert res_all_unavail.conflict_observations == ()
    assert len(res_all_unavail.alternate_observations) == 2
    assert all(reason == "unavailable_candidate_excluded" for _, reason in res_all_unavail.alternate_observations)
    assert any(d.code == "SEL-ALL-UNAVAILABLE-01" and d.disposition == "SKIPPED" and d.severity == "INFO" for d in res_all_unavail.diagnostics)

    # 5. Tied top-authority conflict still triggers SEL-CONFLICT-01 even alongside an excluded UNAVAILABLE subordinate
    avail_rpt_b = _make_obs("wns", ReportRole.FINISH_STA_RPT, -0.15, source_file="b.rpt")
    res_tied_conflict = select_authoritative_observation(
        wns_def,
        (unavail_json, avail_rpt, avail_rpt_b),
        requested_stage=CanonicalStage.STA,
        artifact_stage=CanonicalStage.FINISH,
    )
    assert res_tied_conflict.winning_observation is None
    assert res_tied_conflict.selection_mode == "authoritative_conflict"
    assert res_tied_conflict.conflict_observations == (avail_rpt, avail_rpt_b)
    assert (unavail_json, "unavailable_candidate_excluded") in res_tied_conflict.alternate_observations
    assert any(d.code == "SEL-CONFLICT-01" for d in res_tied_conflict.diagnostics)


# ---------------------------------------------------------------------------
# P-01: 5-Step ParserRegistry Dispatch & Provenance Classification
# ---------------------------------------------------------------------------

def test_parser_registry_5_step_priority_specificity_and_fallback_collisions(tmp_path: Path) -> None:
    """Verify smallest-int priority, explicit pattern suppression, ties, and strict can_parse() errors."""
    assert compute_pattern_specificity("6_report.json") > compute_pattern_specificity("*6_report*.json")
    assert compute_pattern_specificity("*6_report*.json") > compute_pattern_specificity("*.json")

    reg = ParserRegistry()
    # Smallest integer priority wins (10 beats 20) on equal explicit pattern specificity
    p_low = _DummyParser("p_low", can_parse_result=True)
    p_high = _DummyParser("p_high", can_parse_result=True)
    reg.register(
        ParserRegistration(
            parser=p_low,
            parser_name="p_low",
            report_role=ReportRole.SIGNOFF_JSON,
            canonical_stage=CanonicalStage.FINISH,
            priority=20,
            filename_patterns=("*.json",),
        )
    )
    reg.register(
        ParserRegistration(
            parser=p_high,
            parser_name="p_high",
            report_role=ReportRole.SIGNOFF_JSON,
            canonical_stage=CanonicalStage.FINISH,
            priority=10,
            filename_patterns=("*.json",),
        )
    )
    res = reg.resolve_parser(tmp_path / "custom.json", canonical_stage=CanonicalStage.FINISH)
    assert res.dispatch_mode == "explicit_pattern"
    assert res.registration is not None and res.registration.parser_name == "p_high"
    assert p_low.can_parse_calls == 0
    assert p_high.can_parse_calls == 0

    # Higher pattern specificity outranks lower integer priority, and suppresses generic fallback completely
    greedy_fb = _DummyParser("greedy_fallback", can_parse_result=True)
    exact_match = _DummyParser("exact_match", can_parse_result=False)
    reg_spec = ParserRegistry()
    reg_spec.register(
        ParserRegistration(
            parser=greedy_fb,
            parser_name="greedy_fallback",
            report_role=ReportRole.SIGNOFF_JSON,
            canonical_stage=CanonicalStage.FINISH,
            priority=1,
            filename_patterns=(),
        )
    )
    reg_spec.register(
        ParserRegistration(
            parser=exact_match,
            parser_name="exact_match",
            report_role=ReportRole.SIGNOFF_JSON,
            canonical_stage=CanonicalStage.FINISH,
            priority=50,
            filename_patterns=("6_report.json",),
        )
    )
    res_spec = reg_spec.resolve_parser(tmp_path / "6_report.json", canonical_stage=CanonicalStage.FINISH)
    assert res_spec.dispatch_mode == "explicit_pattern"
    assert res_spec.registration is not None and res_spec.registration.parser_name == "exact_match"
    assert greedy_fb.can_parse_calls == 0  # Fallback suppressed!

    # Single generic can_parse() match succeeds cleanly when no explicit pattern matches
    res_single_fb = reg_spec.resolve_parser(tmp_path / "custom_fallback_only.dat", canonical_stage=CanonicalStage.FINISH)
    assert res_single_fb.dispatch_mode == "can_parse_fallback"
    assert res_single_fb.registration is not None and res_single_fb.registration.parser_name == "greedy_fallback"
    assert greedy_fb.can_parse_calls == 1

    # Explicit pattern tie on (specificity, priority) raises AmbiguousParserError
    reg_tie = ParserRegistry()
    reg_tie.register(
        ParserRegistration(
            parser=_DummyParser("a"),
            parser_name="a",
            report_role=ReportRole.SYNTH_JSON,
            canonical_stage=CanonicalStage.SYNTHESIS,
            priority=10,
            filename_patterns=("1_synth.json",),
        )
    )
    reg_tie.register(
        ParserRegistration(
            parser=_DummyParser("b"),
            parser_name="b",
            report_role=ReportRole.SYNTH_JSON,
            canonical_stage=CanonicalStage.SYNTHESIS,
            priority=10,
            filename_patterns=("1_synth.json",),
        )
    )
    with pytest.raises(AmbiguousParserError, match="Ambiguous explicit parser match"):
        reg_tie.resolve_parser(tmp_path / "1_synth.json", canonical_stage=CanonicalStage.SYNTHESIS)

    # Step 5: Generic can_parse() fallback ALWAYS raises AmbiguousParserError on >=2 matches even if priorities differ
    reg_fb = ParserRegistry()
    reg_fb.register(
        ParserRegistration(
            parser=_DummyParser("fb_prio10", can_parse_result=True),
            parser_name="fb_prio10",
            report_role=ReportRole.YOSYS_LOG,
            canonical_stage=CanonicalStage.SYNTHESIS,
            priority=10,
            filename_patterns=(),
        )
    )
    reg_fb.register(
        ParserRegistration(
            parser=_DummyParser("fb_prio99", can_parse_result=True),
            parser_name="fb_prio99",
            report_role=ReportRole.YOSYS_LOG,
            canonical_stage=CanonicalStage.SYNTHESIS,
            priority=99,
            filename_patterns=(),
        )
    )
    with pytest.raises(AmbiguousParserError, match="Ambiguous can_parse\\(\\) fallback match"):
        reg_fb.resolve_parser(tmp_path / "unmatched_name.dat", canonical_stage=CanonicalStage.SYNTHESIS)


def test_default_parser_registry_dispatches_all_fixture_names_and_aliases(tmp_path: Path) -> None:
    """Verify default registry resolves every M1.4b/c artifact pattern, alias, and unmatched files cleanly."""
    registry = build_default_parser_registry()
    assert registry.resolve_alias("YosysStatParser") == "autosilix.parsers.synthesis.yosys"
    assert len(registry.get_by_name("YosysStatParser")) == 2

    cases = [
        ("1_synth.json", CanonicalStage.SYNTHESIS, "autosilix.parsers.synthesis.openroad_json", ReportRole.SYNTH_JSON),
        ("1_2_yosys.log", CanonicalStage.SYNTHESIS, "autosilix.parsers.synthesis.yosys", ReportRole.YOSYS_LOG),
        ("synth_stat.txt", CanonicalStage.SYNTHESIS, "autosilix.parsers.synthesis.yosys", ReportRole.YOSYS_STAT),
        ("baseline_2p80_6_report.json", CanonicalStage.FINISH, "autosilix.parsers.signoff.openroad_json", ReportRole.SIGNOFF_JSON),
        ("control_2p80_6_finish.rpt", CanonicalStage.FINISH, "autosilix.parsers.signoff.opensta_finish", ReportRole.FINISH_STA_RPT),
        ("baseline_2p80_5_2_route.log", CanonicalStage.ROUTING, "autosilix.parsers.signoff.tritonroute_log", ReportRole.DETAIL_ROUTE_LOG),
    ]
    for fname, stage, exp_parser, exp_role in cases:
        res = registry.resolve_parser(tmp_path / fname, canonical_stage=stage)
        assert res.dispatch_mode == "explicit_pattern"
        assert res.registration is not None
        assert res.registration.parser_name == exp_parser
        assert res.registration.report_role == exp_role

    unmatched = registry.resolve_parser(tmp_path / "totally_unrelated.bin")
    assert unmatched.registration is None
    assert unmatched.dispatch_mode == "unmatched"


def test_orfs_provenance_classification() -> None:
    """Verify ORFS commit verification defaults None/empty to UNKNOWN and checks pinned SHA-1."""
    assert classify_orfs_provenance(None) == OrfsProvenanceStatus.UNKNOWN
    assert classify_orfs_provenance("") == OrfsProvenanceStatus.UNKNOWN
    assert classify_orfs_provenance("unknown") == OrfsProvenanceStatus.UNKNOWN
    assert classify_orfs_provenance(PINNED_ORFS_COMMIT) == OrfsProvenanceStatus.VERIFIED_MATCH
    assert classify_orfs_provenance("0" * 40) == OrfsProvenanceStatus.VERIFIED_MISMATCH
    assert classify_orfs_provenance("not-a-commit") == OrfsProvenanceStatus.MALFORMED
    assert classify_orfs_provenance("64939f3") == OrfsProvenanceStatus.MALFORMED
