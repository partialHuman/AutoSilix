"""Comprehensive unit, adversarial, and integration tests for M1.4d.4 (registry.py & __init__.py)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from enum import Enum, IntEnum
from pathlib import Path

import pytest

import autosilix.metrics as metrics_pkg
from autosilix.exceptions import MetricsExtractionError
from autosilix.metrics.definitions import (
    AnalysisScope,
    CanonicalStage,
    CornerIdentity,
    CornerKind,
    ExtractionContext,
    MetricDefinitionRegistry,
    MetricObservation,
    ReportRole,
)
from autosilix.metrics.models import (
    CalculationInput,
    MeasurementStatus,
    MetricCategory,
    MetricValue,
    RunMetricsManifest,
)
from autosilix.metrics.parsers.base import BaseReportParser
from autosilix.metrics.registry import (
    CANONICAL_HASH_VERSION,
    CanonicalHashCollisionError,
    MetricsCoordinator,
    ParserRegistration,
    ParserRegistry,
    UnsupportedHashVersionError,
    _build_observation_id,
    _encode_typed,
    _reconcile_clock_period,
    _select_winning_artifact_stage,
    compute_canonical_provenance_hash,
    verify_provenance_hash,
)

FIXTURES_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "metrics"
M1_3C_SYNTH_DIR = FIXTURES_ROOT / "m1_3c_synth"
M0_6_SIGNOFF_DIR = FIXTURES_ROOT / "m0_6_signoff"
SYNTH_COORD_DIR = FIXTURES_ROOT / "synthetic" / "coordinator"
REPO_ROOT = Path(__file__).resolve().parents[2]


class _StageCode(IntEnum):
    FINISH = 1


class _AltStageCode(IntEnum):
    DONE = 1


class _RoleStr(str, Enum):
    FINISH = "finish"
    CREATED_AT = "created_at"


class _AltRoleStr(str, Enum):
    FINISH = "finish"


class _DummyClockParser(BaseReportParser):
    PARSER_NAME = "DummyClockParser"
    PARSER_VERSION = "1.0.0"

    def __init__(self, metrics_factory) -> None:
        self._factory = metrics_factory

    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix == ".clk"

    def parse(self, file_path: Path, stage: str = "finish", relative_to: Path | None = None) -> list[MetricValue]:
        sha = self.compute_sha256(file_path)
        src = self.resolve_source_path(file_path, relative_to)
        return self._factory(file_path, stage, src, sha)


# ---------------------------------------------------------------------------
# D4.1: Canonical Provenance Hashing, Versioning & Legacy Verification
# ---------------------------------------------------------------------------


def test_canonical_hash_preserves_containers_scalars_enums_and_volatile_keys(tmp_path: Path) -> None:
    # 1. Set containing both tuple and frozenset with equivalent elements
    s_tuple = _encode_typed({(1, 2)}, relative_to=None)
    s_frozen = _encode_typed({frozenset({1, 2})}, relative_to=None)
    s_both = _encode_typed({(1, 2), frozenset({1, 2})}, relative_to=None)
    assert s_tuple != s_frozen
    assert len(s_both[1]) == 2

    # 2. Scalar & Enum dispatch distinction (bool before int; Enum before int and str)
    assert _encode_typed(1, relative_to=None) == ["int", 1]
    assert _encode_typed(True, relative_to=None) == ["bool", True]
    assert _encode_typed("finish", relative_to=None) == ["str", "finish"]
    assert _encode_typed(_StageCode.FINISH, relative_to=None)[0] == "enum"
    assert _encode_typed(_StageCode.FINISH, relative_to=None) != _encode_typed(_AltStageCode.DONE, relative_to=None)
    assert _encode_typed(_RoleStr.FINISH, relative_to=None) != _encode_typed(_AltRoleStr.FINISH, relative_to=None)

    # Separate-mapping digest inequality
    assert compute_canonical_provenance_hash({True: "x"}) != compute_canonical_provenance_hash({1: "x"})
    assert compute_canonical_provenance_hash({_StageCode.FINISH: "x"}) != compute_canonical_provenance_hash({1: "x"})
    assert compute_canonical_provenance_hash({_RoleStr.FINISH: "x"}) != compute_canonical_provenance_hash({"finish": "x"})

    # Plain-str volatile exclusion vs StrEnum retention
    assert _encode_typed({"created_at": "dropped"}, relative_to=None) == ["map", []]
    enum_kept = _encode_typed({_RoleStr.CREATED_AT: "kept"}, relative_to=None)
    assert len(enum_kept[1]) == 1

    # Single-dict mixed-key coexistence
    h_mixed = compute_canonical_provenance_hash({1: "integer", "1": "string", "k": True})
    assert len(h_mixed) == 64

    # -0.0 == 0.0; non-finite rejected
    assert _encode_typed(-0.0, relative_to=None) == ["float", 0.0]
    with pytest.raises(ValueError, match="Non-finite"):
        _encode_typed(float("nan"), relative_to=None)

    # Duplicate canonical path-key encoding under relative_to=tmp_path
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "a.json").write_text("{}", encoding="utf-8")
    dup_map = {
        tmp_path / "reports/a.json": "first",
        tmp_path / "reports/../reports/a.json": "second",
    }
    assert len(dup_map) == 2
    encoded_dup = _encode_typed(dup_map, relative_to=tmp_path, reject_duplicate_canonical_keys=False)
    assert len(encoded_dup[1]) == 2
    with pytest.raises(CanonicalHashCollisionError):
        compute_canonical_provenance_hash(dup_map, relative_to=tmp_path, reject_duplicate_canonical_keys=True)


def test_canonical_hash_pythonhashseed_and_legacy_verification() -> None:
    script = (
        "import json; "
        "from autosilix.metrics.registry import compute_canonical_provenance_hash; "
        "d1 = {'b': {(1, 2), frozenset({3, 4})}, 'a': [1, True, 'x'], 'created_at': 't1'}; "
        "d2 = {'created_at': 't2', 'a': [1, True, 'x'], 'b': {frozenset({3, 4}), (1, 2)}}; "
        "print(compute_canonical_provenance_hash(d1), compute_canonical_provenance_hash(d2))"
    )
    digests = set()
    for seed in ("0", "1", "42", "99999"):
        env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH="src")
        out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, check=True).stdout.strip()
        h1, h2 = out.split()
        assert h1 == h2
        digests.add(h1)
    assert len(digests) == 1

    # Legacy unversioned manifest (D4-R03): loads without synthesizing version, refuses canon_typed_v1 fallback
    legacy_manifest = RunMetricsManifest(
        design_name="gcd",
        run_id="legacy_1",
        provenance_hash="a" * 64,
        metadata={},
    )
    loaded_legacy = RunMetricsManifest.from_json(legacy_manifest.to_json())
    assert "provenance_hash_version" not in loaded_legacy.metadata
    assert verify_provenance_hash(loaded_legacy, strict_version=False) == "LEGACY_UNVERSIONED"
    with pytest.raises(UnsupportedHashVersionError):
        verify_provenance_hash(loaded_legacy, strict_version=True)

    # Unsupported hash version
    bad_ver_manifest = RunMetricsManifest(
        design_name="gcd",
        run_id="bad_ver",
        provenance_hash="b" * 64,
        metadata={"provenance_hash_version": "canon_typed_v99"},
    )
    assert verify_provenance_hash(bad_ver_manifest, strict_version=False) == "UNSUPPORTED_VERSION"
    with pytest.raises(UnsupportedHashVersionError):
        verify_provenance_hash(bad_ver_manifest, strict_version=True)

    # Missing hash
    no_hash = RunMetricsManifest(design_name="gcd", run_id="no_hash", provenance_hash=None)
    assert verify_provenance_hash(no_hash) == "MISSING_HASH"


# ---------------------------------------------------------------------------
# D4.2: Collision-Safe Observation Identity (D4-R02)
# ---------------------------------------------------------------------------


def test_observation_identity_collision_safe_with_delimiters_and_unicode() -> None:
    sha = "c" * 64
    id1 = _build_observation_id(
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.FINISH_STA_RPT,
        parser_name="P|A",
        sha256=sha,
        canonical_source_path="reports/a|b:c[0]/λ.rpt",
        metric_name="clock_period",
        source_location="/a|b",
        ordinal_index=0,
    )
    id2 = _build_observation_id(
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.FINISH_STA_RPT,
        parser_name="P",
        sha256=sha,
        canonical_source_path="A|reports/a|b:c[0]/λ.rpt",
        metric_name="clock_period",
        source_location="/a|b",
        ordinal_index=0,
    )
    id3 = _build_observation_id(
        canonical_stage=CanonicalStage.FINISH,
        report_role=ReportRole.FINISH_STA_RPT,
        parser_name="P|A",
        sha256=sha,
        canonical_source_path="reports/a|b:c[0]/λ.rpt",
        metric_name="clock_period",
        source_location="/a|b",
        ordinal_index=1,
    )
    assert len({id1, id2, id3}) == 3
    assert sha in id1


# ---------------------------------------------------------------------------
# D4.3: Clock-Period Unit Normalization & R1-R8 Reconciliation (D4-R01, R04, R05)
# ---------------------------------------------------------------------------


def _clk_obs(
    oid: str,
    val: float,
    unit: str | None,
    *,
    role: ReportRole = ReportRole.FINISH_STA_RPT,
    stage: CanonicalStage = CanonicalStage.FINISH,
    src: str = "reports/6_finish.rpt",
    sha: str = "a" * 64,
    ptr: str | None = None,
) -> MetricObservation:
    mv = MetricValue(
        name="clock_period",
        category=MetricCategory.TIMING,
        value=val,
        unit=unit,
        raw_value=str(val),
        raw_unit=unit,
        status=MeasurementStatus.TOOL_REPORTED,
        stage=stage.value,
        source_file=src,
        source_file_sha256=sha,
    )
    return MetricObservation(
        observation_id=oid,
        metric_name="clock_period",
        metric=mv,
        canonical_stage=stage,
        report_role=role,
        analysis_scope=AnalysisScope.STA_CONSTRAINED,
        corner=CornerIdentity("default", CornerKind.DEFAULT),
        parser_name="OpenSTAFinishParser",
        source_json_pointer=ptr,
    )


def test_clock_period_reconciliation_r1_through_r8_and_unit_normalization() -> None:
    defs = MetricDefinitionRegistry()
    ctx = ExtractionContext(requested_stage=CanonicalStage.FINISH)

    # R1: Empty
    r1 = _reconcile_clock_period([], context=ctx, definitions=defs, ordinal_by_obs_id={})
    assert r1.clock_period_ns is None and r1.timing_analysis_valid is True

    # R2 (Case 3b): Equal-authority conflict -> INVALID
    c_top1 = _clk_obs("t1", 2.8, "ns", sha="a" * 64)
    c_top2 = _clk_obs("t2", 3.0, "ns", sha="b" * 64)
    r2 = _reconcile_clock_period([c_top1, c_top2], context=ctx, definitions=defs, ordinal_by_obs_id={"t1": 0, "t2": 0})
    assert r2.clock_period_ns is None and r2.timing_analysis_valid is False
    assert len(r2.conflicts) == 2

    # R3 (Case 2b pure): Equal-authority corroborating across >=2 SHAs with unit conversion (2.8 ns vs 2800 ps vs 2.8e-9 s)
    c_ps = _clk_obs("t_ps", 2800.0, "ps", src="reports/b.rpt", sha="b" * 64)
    c_s = _clk_obs("t_s", 2.8e-9, "s", src="reports/c.rpt", sha="c" * 64)
    r3 = _reconcile_clock_period([c_top1, c_ps, c_s], context=ctx, definitions=defs, ordinal_by_obs_id={"t1": 0, "t_ps": 0, "t_s": 0})
    assert r3.clock_period_ns is None and r3.timing_analysis_valid is True
    assert len(r3.corroborating_evidence) == 3

    # R4 (Case 2b + 3a mixed): Multi-SHA top corroboration + disagreeing lower authority
    c_low_bad = _clk_obs("l_bad", 5.0, "ns", role=ReportRole.DETAIL_ROUTE_LOG, stage=CanonicalStage.ROUTING, src="logs/5_2.log", sha="d" * 64)
    r4 = _reconcile_clock_period(
        [c_top1, c_ps, c_low_bad],
        context=ctx,
        definitions=defs,
        ordinal_by_obs_id={"t1": 0, "t_ps": 0, "l_bad": 0},
    )
    assert r4.clock_period_ns is None and r4.timing_analysis_valid is True
    assert len(r4.corroborating_evidence) == 2
    assert len(r4.disagreements) == 1

    # R5 (Case 1): Unique top candidate
    r5 = _reconcile_clock_period([c_ps], context=ctx, definitions=defs, ordinal_by_obs_id={"t_ps": 0})
    assert r5.clock_period_ns == pytest.approx(2.8)
    assert r5.representative is not None and r5.representative.observation is c_ps

    # R6 (Case 2a): Top + lower agreeing (2800.05 ps = 2.80005 ns <= 1e-4 tol)
    c_low_ok = _clk_obs("l_ok", 2800.05, "ps", role=ReportRole.DETAIL_ROUTE_LOG, stage=CanonicalStage.ROUTING, src="logs/5_2.log", sha="e" * 64)
    r6 = _reconcile_clock_period([c_top1, c_low_ok], context=ctx, definitions=defs, ordinal_by_obs_id={"t1": 0, "l_ok": 0})
    assert r6.clock_period_ns == pytest.approx(2.8)
    assert len(r6.corroborating_evidence) == 1 and len(r6.disagreements) == 0

    # R7 (Case 3a pure): Top + lower disagreeing (2800.2 ps = 2.8002 ns > 1e-4 tol)
    c_low_edge_bad = _clk_obs("l_eb", 2800.2, "ps", role=ReportRole.DETAIL_ROUTE_LOG, stage=CanonicalStage.ROUTING, src="logs/5_2.log", sha="f" * 64)
    r7 = _reconcile_clock_period([c_top1, c_low_edge_bad], context=ctx, definitions=defs, ordinal_by_obs_id={"t1": 0, "l_eb": 0})
    assert r7.clock_period_ns == pytest.approx(2.8)
    assert len(r7.disagreements) == 1 and len(r7.corroborating_evidence) == 0

    # R8 (Case 3a + 2a mixed): Top + agreeing lower + disagreeing lower
    r8 = _reconcile_clock_period(
        [c_top1, c_low_ok, c_low_edge_bad],
        context=ctx,
        definitions=defs,
        ordinal_by_obs_id={"t1": 0, "l_ok": 0, "l_eb": 0},
    )
    assert r8.clock_period_ns == pytest.approx(2.8)
    assert len(r8.corroborating_evidence) == 1 and len(r8.disagreements) == 1

    # Unsupported / missing units -> ineligible (Case 4), never assumed ns
    c_bad_unit = _clk_obs("bad_u", 2.8, "kHz")
    c_none_unit = _clk_obs("none_u", 2.8, None)
    r_bad_u = _reconcile_clock_period([c_bad_unit, c_none_unit], context=ctx, definitions=defs, ordinal_by_obs_id={"bad_u": 0, "none_u": 0})
    assert r_bad_u.clock_period_ns is None and len(r_bad_u.ineligible) == 2


def test_d4_r04_top_representative_selection_and_permutation_invariance() -> None:
    defs = MetricDefinitionRegistry()
    ctx = ExtractionContext(requested_stage=CanonicalStage.FINISH)
    shared_sha = "1" * 64
    # Same SHA, different canonical paths, values within 1e-4 ns (2.80000 vs 2.80005)
    c_b = _clk_obs("cb", 2.80000, "ns", src="reports/b_finish.rpt", sha=shared_sha)
    c_a = _clk_obs("ca", 2.80005, "ns", src="reports/a_finish.rpt", sha=shared_sha)
    # Lower authority at 2.80012 ns: within 1e-4 of top_val=2.80005 (diff=7e-5), NOT min=2.80000 (diff=1.2e-4)!
    c_low = _clk_obs("cl", 2.80012, "ns", role=ReportRole.DETAIL_ROUTE_LOG, stage=CanonicalStage.ROUTING, src="logs/5_2.log", sha="2" * 64)

    res_fwd = _reconcile_clock_period([c_a, c_b, c_low], context=ctx, definitions=defs, ordinal_by_obs_id={"ca": 0, "cb": 0, "cl": 0})
    res_rev = _reconcile_clock_period([c_low, c_b, c_a], context=ctx, definitions=defs, ordinal_by_obs_id={"ca": 0, "cb": 0, "cl": 0})
    assert res_fwd.clock_period_ns == pytest.approx(2.80005)  # exact value of a_finish.rpt, not averaged
    assert res_fwd == res_rev
    assert len(res_fwd.disagreements) == 0  # c_low agrees with top_val=2.80005
    assert len(res_fwd.corroborating_evidence) == 2  # c_b + c_low


# ---------------------------------------------------------------------------
# D4.4–D4.6: End-to-End Coordinator, D4-R06/R07 (C1/C2), OD-04 Case 2b & Fixtures
# ---------------------------------------------------------------------------


def test_coordinator_end_to_end_no_double_normalization_and_c1_c2(tmp_path: Path) -> None:
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    clk_file = reports_dir / "clock.clk"
    clk_file.write_text("clk=2800 ps\n", encoding="utf-8")
    shutil.copy2(M0_6_SIGNOFF_DIR / "baseline_2p80_6_report.json", reports_dir / "6_report.json")

    def _clk_factory(_fp: Path, stage: str, src: str, sha: str) -> list[MetricValue]:
        return [
            MetricValue(
                name="clock_period",
                category=MetricCategory.TIMING,
                value=2800.0,
                unit="ps",
                raw_value="2800",
                raw_unit="ps",
                status=MeasurementStatus.TOOL_REPORTED,
                stage=stage,
                source_file=src,
                source_file_sha256=sha,
            )
        ]

    preg = ParserRegistry()
    for reg in MetricsCoordinator()._parser_registry.registrations():
        preg.register(reg)
    preg.register(
        ParserRegistration(
            parser=_DummyClockParser(_clk_factory),
            parser_name="DummyClockParser",
            report_role=ReportRole.FINISH_STA_RPT,
            canonical_stage=CanonicalStage.FINISH,
            priority=5,
            filename_patterns=("clock.clk",),
        )
    )

    coord = MetricsCoordinator(parser_registry=preg)
    manifest = coord.extract_all(tmp_path, design_name="gcd", run_id="r_d4_r06")

    # C1: manifest.schema_version == "2.0.0"
    assert manifest.schema_version == "2.0.0"
    # D4-R06: no double normalization (2800 ps -> 2.8 ns, never 0.0028 ns)
    assert manifest.metrics["clock_period"].value == pytest.approx(2.8)
    assert manifest.metrics["clock_period"].unit == "ns"
    assert manifest.metrics["clock_period"].raw_unit == "ps"

    # C2: locate clock_period_ns by name, asserting len == 1
    fmax_m = manifest.metrics["fmax_effective_mhz"]
    assert fmax_m.status == MeasurementStatus.CALCULATED
    assert fmax_m.calculation_inputs is not None
    clock_inputs = [inp for inp in fmax_m.calculation_inputs if inp.name == "clock_period_ns"]
    assert len(clock_inputs) == 1
    assert clock_inputs[0].value == pytest.approx(2.8)
    assert clock_inputs[0].unit == "ns"
    assert clock_inputs[0].source_file == "reports/clock.clk"
    assert clock_inputs[0].source_file_sha256 == BaseReportParser.compute_sha256(clk_file)

    assert manifest.metadata["enrichment_provenance"]["clock_period"]["raw_unit"] == "ps"
    assert manifest.metadata["enrichment_provenance"]["clock_period"]["normalized_ns"] == pytest.approx(2.8)
    assert verify_provenance_hash(manifest, relative_to=tmp_path) == "VERIFIED"

    # Round-trip JSON parity
    reloaded = RunMetricsManifest.from_json(manifest.to_json())
    assert reloaded.to_dict() == manifest.to_dict()


def test_p04_case_2b_equal_authority_corroboration_defers_safely(tmp_path: Path) -> None:
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    (reports_dir / "a.clk").write_text("2.8 ns A\n", encoding="utf-8")
    (reports_dir / "b.clk").write_text("2.8 ns B\n", encoding="utf-8")
    shutil.copy2(M0_6_SIGNOFF_DIR / "baseline_2p80_6_report.json", reports_dir / "6_report.json")

    def _clk_factory(_fp: Path, stage: str, src: str, sha: str) -> list[MetricValue]:
        return [
            MetricValue(
                name="clock_period",
                category=MetricCategory.TIMING,
                value=2.8,
                unit="ns",
                raw_value="2.8",
                raw_unit="ns",
                status=MeasurementStatus.TOOL_REPORTED,
                stage=stage,
                source_file=src,
                source_file_sha256=sha,
            )
        ]

    preg = ParserRegistry()
    for reg in MetricsCoordinator()._parser_registry.registrations():
        preg.register(reg)
    preg.register(
        ParserRegistration(
            parser=_DummyClockParser(_clk_factory),
            parser_name="DummyClockParser",
            report_role=ReportRole.FINISH_STA_RPT,
            canonical_stage=CanonicalStage.FINISH,
            priority=5,
            filename_patterns=("*.clk",),
        )
    )

    manifest = MetricsCoordinator(parser_registry=preg).extract_all(tmp_path, design_name="gcd", run_id="case2b")
    fmax_m = manifest.metrics["fmax_effective_mhz"]
    assert fmax_m.status == MeasurementStatus.UNAVAILABLE
    assert fmax_m.value is None
    assert fmax_m.calculation_inputs == ()
    corrob = manifest.metadata["corroborating_evidence"]["clock_period"]
    assert len(corrob) == 2
    assert len({entry["source_file_sha256"] for entry in corrob}) == 2
    assert any(d["code"] == "ENRICH-CORROB-MULTI-SRC-01" for d in manifest.metadata["enrichment_diagnostics"])


def test_genuine_m1_3c_synth_and_m0_6_signoff_integration(tmp_path: Path) -> None:
    coord = MetricsCoordinator()

    # Genuine M1.3c synthesis fixtures (signoff metrics backfilled as UNAVAILABLE)
    synth_manifest = coord.extract_for_stage(
        M1_3C_SYNTH_DIR,
        CanonicalStage.SYNTHESIS,
        design_name="gcd",
        run_id="m1_3c_synth",
    )
    assert synth_manifest.metrics["stdcell_count"].status == MeasurementStatus.TOOL_REPORTED
    assert synth_manifest.metrics["wns"].status == MeasurementStatus.UNAVAILABLE
    assert synth_manifest.metrics["wns"].value is None
    assert len(synth_manifest.metrics) == 56
    # Validation counts exclude catalog UNAVAILABLE backfill
    assert synth_manifest.metadata["validation_counts"]["total_findings"] < 56

    # Genuine M0.6 signoff fixtures (baseline_2p80 run in isolated dir: STA vs FINISH divergence + OD-01/OD-02)
    base_dir = tmp_path / "baseline_2p80"
    base_dir.mkdir()
    for fname in ("baseline_2p80_5_2_route.log", "baseline_2p80_6_finish.rpt", "baseline_2p80_6_report.json"):
        shutil.copy2(M0_6_SIGNOFF_DIR / fname, base_dir / fname)

    sta_manifest = coord.extract_for_stage(
        base_dir,
        CanonicalStage.STA,
        design_name="gcd",
        run_id="m0_6_sta",
    )
    fin_manifest = coord.extract_for_stage(
        base_dir,
        CanonicalStage.FINISH,
        design_name="gcd",
        run_id="m0_6_fin",
    )
    assert sta_manifest.metrics["wns"].source_file.endswith("6_finish.rpt")
    assert fin_manifest.metrics["wns"].source_file.endswith("6_report.json")
    assert sta_manifest.metrics["yosys_chip_area"].status == MeasurementStatus.UNAVAILABLE
    assert fin_manifest.metrics["clock_skew_setup"].status != MeasurementStatus.INVALID
    assert any(
        f["code"] == "TIM-XREF-01" and "clock_skew_setup" in f["metric_names"] and f["disposition"] == "SKIPPED"
        for f in fin_manifest.metadata["validation_findings"]
    )
    assert any(
        f["code"] == "XM-AREA-01" and "instance_area" in f["metric_names"] and f["disposition"] == "SKIPPED"
        for f in fin_manifest.metadata["validation_findings"]
    )


def test_failure_paths_and_historical_reconstruction_without_fabrication(tmp_path: Path) -> None:
    coord = MetricsCoordinator()
    # Recoverable malformed JSON + unmatched file
    reports = tmp_path / "reports"
    reports.mkdir()
    shutil.copy2(SYNTH_COORD_DIR / "malformed_6_report.json", reports / "6_report.json")
    (reports / "notes.txt").write_text("ignored", encoding="utf-8")

    manifest_rec = coord.extract_all(tmp_path, design_name="gcd", run_id="rec_fail")
    assert any(d["code"] == "PARSE-ERROR-01" for d in manifest_rec.metadata["extraction_diagnostics"])
    assert any(d["code"] == "PARSE-UNMATCHED-01" for d in manifest_rec.metadata["extraction_diagnostics"])
    assert manifest_rec.provenance_hash is not None

    with pytest.raises(MetricsExtractionError):
        MetricsCoordinator(fail_on_parse_error=True).extract_all(tmp_path, design_name="gcd", run_id="fatal")

    # Historical reconstruction on copied m0_6_signoff subset in tmp_path
    hist_dir = tmp_path / "hist_m06"
    hist_dir.mkdir()
    for fname in ("baseline_2p80_5_2_route.log", "baseline_2p80_6_finish.rpt", "baseline_2p80_6_report.json"):
        shutil.copy2(M0_6_SIGNOFF_DIR / fname, hist_dir / fname)
    hist_manifest = coord.extract_all(hist_dir, design_name="gcd", run_id="hist_06", is_reconstructed=True)
    assert hist_manifest.metrics["wns"].is_reconstructed is True
    assert hist_manifest.metrics["yosys_chip_area"].status == MeasurementStatus.UNAVAILABLE
    assert hist_manifest.metrics["yosys_chip_area"].is_reconstructed is True


def test_public_exports_include_m1_4d_and_preserve_legacy() -> None:
    for sym in (
        "MetricsCoordinator",
        "MetricsNormalizer",
        "MetricsValidator",
        "ParserRegistry",
        "MetricDefinitionRegistry",
        "CANONICAL_HASH_VERSION",
        "compute_canonical_provenance_hash",
        "verify_provenance_hash",
        "MetricsExtractor",
        "RunMetricsManifest",
    ):
        assert hasattr(metrics_pkg, sym)


# ---------------------------------------------------------------------------
# F-01 Stage-Selection Corrective Pass Tests
# ---------------------------------------------------------------------------


def test_f01_sta_prefers_backend_aligned_finish_over_earlier_synthesis(tmp_path: Path) -> None:
    shutil.copy2(M1_3C_SYNTH_DIR / "1_synth.json", tmp_path / "1_synth.json")
    shutil.copy2(M0_6_SIGNOFF_DIR / "baseline_2p80_6_report.json", tmp_path / "6_report.json")

    coord = MetricsCoordinator()
    manifest = coord.extract_for_stage(
        tmp_path,
        CanonicalStage.STA,
        design_name="gcd",
        run_id="f01_repro",
    )
    std_area = manifest.metrics["stdcell_area"]
    assert std_area.status == MeasurementStatus.TOOL_REPORTED
    assert std_area.stage == CanonicalStage.FINISH.value
    assert std_area.source_file == "6_report.json"
    assert std_area.source_file_sha256 == BaseReportParser.compute_sha256(tmp_path / "6_report.json")


def test_f01_stage_selection_precedence_and_unavailable_filtering(tmp_path: Path) -> None:
    def _synth_factory(_fp: Path, stage: str, src: str, sha: str) -> list[MetricValue]:
        return [
            MetricValue(
                name="stdcell_area",
                category=MetricCategory.AREA,
                value=100.0,
                unit="um^2",
                raw_value="100.0",
                raw_unit="um^2",
                status=MeasurementStatus.TOOL_REPORTED,
                stage=stage,
                source_file=src,
                source_file_sha256=sha,
            )
        ]

    def _finish_unavail_factory(_fp: Path, stage: str, src: str, sha: str) -> list[MetricValue]:
        return [
            MetricValue(
                name="stdcell_area",
                category=MetricCategory.AREA,
                value=None,
                unit="um^2",
                status=MeasurementStatus.UNAVAILABLE,
                stage=stage,
                source_file=src,
                source_file_sha256=sha,
                notes="unavailable at finish",
            )
        ]

    # 1. Exact requested_stage preference (FINISH requested when SYNTHESIS & FINISH both active)
    d_exact = tmp_path / "exact"
    d_exact.mkdir()
    shutil.copy2(M1_3C_SYNTH_DIR / "1_synth.json", d_exact / "1_synth.json")
    shutil.copy2(M0_6_SIGNOFF_DIR / "baseline_2p80_6_report.json", d_exact / "6_report.json")
    m_fin = MetricsCoordinator().extract_for_stage(d_exact, CanonicalStage.FINISH, design_name="gcd", run_id="exact")
    assert m_fin.metrics["stdcell_area"].stage == CanonicalStage.FINISH.value
    assert m_fin.metrics["stdcell_area"].source_file == "6_report.json"

    # 2. UNAVAILABLE at later FINISH must not suppress TOOL_REPORTED at earlier SYNTHESIS
    d_unavail = tmp_path / "unavail_later"
    d_unavail.mkdir()
    (d_unavail / "a_synth.clk").write_text("synth", encoding="utf-8")
    (d_unavail / "z_finish.fin").write_text("finish", encoding="utf-8")

    preg = ParserRegistry()
    preg.register(
        ParserRegistration(
            parser=_DummyClockParser(_synth_factory),
            parser_name="SynthAreaParser",
            report_role=ReportRole.SYNTH_JSON,
            canonical_stage=CanonicalStage.SYNTHESIS,
            priority=10,
            filename_patterns=("*.clk",),
        )
    )
    preg.register(
        ParserRegistration(
            parser=_DummyClockParser(_finish_unavail_factory),
            parser_name="FinishUnavailParser",
            report_role=ReportRole.SIGNOFF_JSON,
            canonical_stage=CanonicalStage.FINISH,
            priority=10,
            filename_patterns=("*.fin",),
        )
    )
    m_unavail = MetricsCoordinator(parser_registry=preg).extract_for_stage(
        d_unavail, CanonicalStage.FINISH, design_name="gcd", run_id="unavail_later"
    )
    assert m_unavail.metrics["stdcell_area"].status == MeasurementStatus.TOOL_REPORTED
    assert m_unavail.metrics["stdcell_area"].stage == CanonicalStage.SYNTHESIS.value
    assert m_unavail.metrics["stdcell_area"].value == pytest.approx(100.0)

    # 3. All UNAVAILABLE preserves safe UNAVAILABLE fallback
    d_all_u = tmp_path / "all_unavail"
    d_all_u.mkdir()
    (d_all_u / "z_finish.fin").write_text("finish", encoding="utf-8")
    m_all_u = MetricsCoordinator(parser_registry=preg).extract_for_stage(
        d_all_u, CanonicalStage.FINISH, design_name="gcd", run_id="all_u"
    )
    assert m_all_u.metrics["stdcell_area"].status == MeasurementStatus.UNAVAILABLE
    assert m_all_u.metrics["stdcell_area"].value is None


def test_f01_multiple_backend_aligned_and_permutation_invariance(tmp_path: Path) -> None:
    def _val_factory(val: float):
        def _f(_fp: Path, stage: str, src: str, sha: str) -> list[MetricValue]:
            return [
                MetricValue(
                    name="stdcell_area",
                    category=MetricCategory.AREA,
                    value=val,
                    unit="um^2",
                    raw_value=str(val),
                    raw_unit="um^2",
                    status=MeasurementStatus.TOOL_REPORTED,
                    stage=stage,
                    source_file=src,
                    source_file_sha256=sha,
                )
            ]
        return _f

    # Multiple backend-aligned stages for STA: FINISH and GDS_EXPORT (both map to ORFS "finish")
    d1 = tmp_path / "perm1"
    d1.mkdir()
    (d1 / "a_finish.fin").write_text("f", encoding="utf-8")
    (d1 / "b_gds.gds").write_text("g", encoding="utf-8")

    preg = ParserRegistry()
    preg.register(
        ParserRegistration(
            parser=_DummyClockParser(_val_factory(200.0)),
            parser_name="FinishAreaParser",
            report_role=ReportRole.SIGNOFF_JSON,
            canonical_stage=CanonicalStage.FINISH,
            priority=10,
            filename_patterns=("*.fin",),
        )
    )
    preg.register(
        ParserRegistration(
            parser=_DummyClockParser(_val_factory(250.0)),
            parser_name="GdsAreaParser",
            report_role=ReportRole.SIGNOFF_JSON,
            canonical_stage=CanonicalStage.GDS_EXPORT,
            priority=10,
            filename_patterns=("*.gds",),
        )
    )

    m1 = MetricsCoordinator(parser_registry=preg).extract_for_stage(
        d1, CanonicalStage.STA, design_name="gcd", run_id="multi_aligned"
    )

    # Reverse filename lexical order: z_finish vs a_gds -> deterministic stage tie-break still picks identical stage
    d2 = tmp_path / "perm2"
    d2.mkdir()
    (d2 / "z_finish.fin").write_text("f", encoding="utf-8")
    (d2 / "a_gds.gds").write_text("g", encoding="utf-8")
    m2 = MetricsCoordinator(parser_registry=preg).extract_for_stage(
        d2, CanonicalStage.STA, design_name="gcd", run_id="multi_aligned"
    )
    assert m1.metrics["stdcell_area"].stage == m2.metrics["stdcell_area"].stage
    assert m1.metrics["stdcell_area"].value == m2.metrics["stdcell_area"].value


def test_f01_incomparable_dag_stages_emit_sel_ambig_stage_01(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copy2(M1_3C_SYNTH_DIR / "1_synth.json", tmp_path / "1_synth.json")
    shutil.copy2(M0_6_SIGNOFF_DIR / "baseline_2p80_6_report.json", tmp_path / "6_report.json")

    # Verify MetricsCoordinator respects are_observations_stage_comparable -> SEL-AMBIG-STAGE-01
    monkeypatch.setattr(
        "autosilix.metrics.registry.are_observations_stage_comparable",
        lambda stages, ctx: False if len(set(stages)) > 1 else True,
    )
    manifest = MetricsCoordinator().extract_for_stage(
        tmp_path, CanonicalStage.STA, design_name="gcd", run_id="ambig_stage"
    )
    assert manifest.metrics["stdcell_area"].status == MeasurementStatus.INVALID
    assert any(d["code"] == "SEL-AMBIG-STAGE-01" for d in manifest.metadata["selection_diagnostics"])


def _cp2_make_coord(specs: list[tuple[str, CanonicalStage, ReportRole, object]]) -> MetricsCoordinator:
    """Build a MetricsCoordinator with synthetic parsers for CP2 coordinator extraction tests."""
    preg = ParserRegistry()
    for idx, (pattern, st, role, factory) in enumerate(specs):
        preg.register(
            ParserRegistration(
                parser=_DummyClockParser(factory),
                parser_name=f"cp2_parser_{idx}_{st.value}",
                report_role=role,
                canonical_stage=st,
                priority=10,
                filename_patterns=(pattern,),
            )
        )
    return MetricsCoordinator(parser_registry=preg)


def _cp2_obs_factory(
    *,
    name: str = "stdcell_area",
    category: MetricCategory = MetricCategory.AREA,
    value: float | None = 100.0,
    unit: str | None = "um^2",
    raw_value: str | None = None,
    raw_unit: str | None = None,
    status: MeasurementStatus = MeasurementStatus.TOOL_REPORTED,
    source_key: str | None = None,
    calc_inputs: tuple[CalculationInput, ...] = (),
    notes: str = "",
):
    def _f(_fp: Path, stage: str, src: str, sha: str) -> list[MetricValue]:
        return [
            MetricValue(
                name=name,
                category=category,
                value=value,
                unit=unit,
                raw_value=raw_value if raw_value is not None else (str(value) if value is not None else None),
                raw_unit=raw_unit if raw_unit is not None else unit,
                status=status,
                stage=stage,
                source_file=src,
                source_file_sha256=sha,
                source_key=source_key,
                calculation_inputs=calc_inputs,
                notes=notes or ("unavailable in test" if status == MeasurementStatus.UNAVAILABLE else ""),
            )
        ]

    return _f


@pytest.mark.parametrize(
    ("case_id", "req_stage", "entries", "expected_status", "expected_stage_or_diag"),
    [
        (1, CanonicalStage.STA, [("a.syn", CanonicalStage.SYNTHESIS, ReportRole.SYNTH_JSON, _cp2_obs_factory(value=50.0)), ("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=120.0))], MeasurementStatus.TOOL_REPORTED, "finish"),
        (2, CanonicalStage.STA, [("a.sta", CanonicalStage.STA, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=110.0)), ("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=120.0)), ("c.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=130.0))], MeasurementStatus.TOOL_REPORTED, "sta"),
        (3, CanonicalStage.STA, [("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=120.0))], MeasurementStatus.TOOL_REPORTED, "finish"),
        (4, CanonicalStage.STA, [("c.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=130.0))], MeasurementStatus.TOOL_REPORTED, "gds_export"),
        (5, CanonicalStage.STA, [("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=120.0)), ("c.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=130.0))], MeasurementStatus.INVALID, "SEL-AMBIG-STAGE-01"),
        (6, CanonicalStage.STA, [("a.syn", CanonicalStage.SYNTHESIS, ReportRole.SYNTH_JSON, _cp2_obs_factory(value=50.0)), ("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=120.0)), ("c.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=130.0))], MeasurementStatus.INVALID, "SEL-AMBIG-STAGE-01"),
        (7, CanonicalStage.STA, [("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=120.0)), ("c.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=None, status=MeasurementStatus.UNAVAILABLE))], MeasurementStatus.TOOL_REPORTED, "finish"),
        (8, CanonicalStage.STA, [("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=None, status=MeasurementStatus.UNAVAILABLE)), ("c.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=130.0))], MeasurementStatus.TOOL_REPORTED, "gds_export"),
        (9, CanonicalStage.STA, [("a.syn", CanonicalStage.SYNTHESIS, ReportRole.SYNTH_JSON, _cp2_obs_factory(value=50.0)), ("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=None, status=MeasurementStatus.UNAVAILABLE))], MeasurementStatus.TOOL_REPORTED, "synthesis"),
        (10, CanonicalStage.STA, [("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=None, status=MeasurementStatus.UNAVAILABLE)), ("c.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=None, status=MeasurementStatus.UNAVAILABLE))], MeasurementStatus.UNAVAILABLE, "SEL-ALL-UNAVAILABLE-01"),
        (11, CanonicalStage.FLOORPLAN, [("p.pdn", CanonicalStage.POWER_PLANNING, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=77.0))], MeasurementStatus.TOOL_REPORTED, "power_planning"),
        (12, CanonicalStage.ROUTING, [("a.syn", CanonicalStage.SYNTHESIS, ReportRole.SYNTH_JSON, _cp2_obs_factory(value=50.0)), ("b.plc", CanonicalStage.PLACEMENT, ReportRole.SYNTH_JSON, _cp2_obs_factory(value=80.0))], MeasurementStatus.TOOL_REPORTED, "placement"),
        (14, CanonicalStage.STA, [("a.syn", CanonicalStage.SYNTHESIS, ReportRole.SYNTH_JSON, _cp2_obs_factory(name="die_area", value=200.0))], MeasurementStatus.UNAVAILABLE, "backfill"),
        (16, CanonicalStage.STA, [("a.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="custom_unreg_u", category=MetricCategory.PHYSICAL, value=None, unit="cycles", status=MeasurementStatus.UNAVAILABLE)), ("b.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="custom_unreg_u", category=MetricCategory.PHYSICAL, value=None, unit="cycles", status=MeasurementStatus.UNAVAILABLE))], MeasurementStatus.UNAVAILABLE, "SEL-ALL-UNAVAILABLE-01"),
        (17, CanonicalStage.STA, [("a.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="custom_unreg_c", category=MetricCategory.TIMING, value=None, unit="ns", status=MeasurementStatus.UNAVAILABLE)), ("b.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="custom_unreg_c", category=MetricCategory.TIMING, value=None, unit="ps", status=MeasurementStatus.UNAVAILABLE))], None, "SEL-UNREGISTERED-DEFINITION-CONFLICT-01"),
        (18, CanonicalStage.STA, [("b.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="custom_unreg_act", category=MetricCategory.PHYSICAL, value=42.0, unit="cycles", status=MeasurementStatus.TOOL_REPORTED))], MeasurementStatus.TOOL_REPORTED, "finish"),
    ],
)
def test_cp2_decision_table_coordinator_cases(
    tmp_path: Path,
    case_id: int,
    req_stage: CanonicalStage,
    entries: list[tuple[str, CanonicalStage, ReportRole, object]],
    expected_status: MeasurementStatus | None,
    expected_stage_or_diag: str,
) -> None:
    d = tmp_path / f"case_{case_id}"
    d.mkdir()
    specs = []
    for fname, st, role, factory in entries:
        (d / fname).write_text(f"payload_{fname}", encoding="utf-8")
        specs.append((fname, st, role, factory))
    coord = _cp2_make_coord(specs)
    manifest = coord.extract_for_stage(d, req_stage, design_name="gcd", run_id=f"dt_{case_id}")
    target_name = entries[0][3](d, "finish", "x", "0" * 64)[0].name if case_id != 14 else "stdcell_area"
    if expected_status is None:
        assert target_name not in manifest.metrics
        assert any(diag["code"] == expected_stage_or_diag for diag in manifest.metadata["selection_diagnostics"])
        assert not any(
            diag["code"] == "SEL-ALL-UNAVAILABLE-01" and diag.get("metric_name") == target_name
            for diag in manifest.metadata["selection_diagnostics"]
        )
    elif expected_status == MeasurementStatus.INVALID:
        m = manifest.metrics[target_name]
        assert m.status == MeasurementStatus.INVALID
        assert m.value is None
        assert m.source_file is None
        assert m.source_file_sha256 is None
        assert any(diag["code"] == expected_stage_or_diag for diag in manifest.metadata["selection_diagnostics"])
    elif expected_status == MeasurementStatus.UNAVAILABLE:
        m = manifest.metrics[target_name]
        assert m.status == MeasurementStatus.UNAVAILABLE
        assert m.value is None
        assert m.source_file is None
        assert m.source_file_sha256 is None
        if expected_stage_or_diag != "backfill":
            assert any(diag["code"] == expected_stage_or_diag for diag in manifest.metadata["selection_diagnostics"])
    else:
        m = manifest.metrics[target_name]
        assert m.status == expected_status
        assert m.stage == expected_stage_or_diag


def test_cp2_empty_stage_pool_and_case13_incomparable_maximal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Decision-table row 15: explicit empty stage_pool result
    ctx = ExtractionContext(requested_stage=CanonicalStage.STA, tool_backend="orfs")
    empty_res = _select_winning_artifact_stage([], ctx)
    assert empty_res.status == "empty"
    assert empty_res.winning_stage is None
    assert empty_res.ambiguous_stages == ()

    # Decision-table row 13: incomparable maximal active stages via comparability gate
    d = tmp_path / "row13"
    d.mkdir()
    (d / "a.fin").write_text("f", encoding="utf-8")
    (d / "b.lvs").write_text("l", encoding="utf-8")
    coord = _cp2_make_coord([
        ("a.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=10.0)),
        ("b.lvs", CanonicalStage.LVS, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=20.0)),
    ])
    monkeypatch.setattr("autosilix.metrics.registry.is_observation_stage_eligible", lambda st, _ctx: True)
    manifest = coord.extract_for_stage(d, CanonicalStage.STA, design_name="gcd", run_id="row13")
    assert manifest.metrics["stdcell_area"].status == MeasurementStatus.INVALID
    assert manifest.metrics["stdcell_area"].source_file is None
    assert manifest.metrics["stdcell_area"].source_file_sha256 is None
    assert len(manifest.metadata["selection_conflicts"]["stdcell_area"]) == 2


def test_cp2_od05_equal_diff_role_invalid_active_and_evidence_preservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = {"auth": 0}
    orig_auth = __import__("autosilix.metrics.definitions", fromlist=["select_authoritative_observation"]).select_authoritative_observation

    def _spy_auth(*args, **kwargs):
        called["auth"] += 1
        return orig_auth(*args, **kwargs)

    monkeypatch.setattr("autosilix.metrics.registry.select_authoritative_observation", _spy_auth)

    for label, fin_val, gds_val, gds_role, gds_status in [
        ("equal_vals", 200.0, 200.0, ReportRole.SIGNOFF_JSON, MeasurementStatus.TOOL_REPORTED),
        ("diff_vals", 200.0, 250.0, ReportRole.SIGNOFF_JSON, MeasurementStatus.TOOL_REPORTED),
        ("diff_roles", 200.0, 200.0, ReportRole.DETAIL_ROUTE_LOG, MeasurementStatus.TOOL_REPORTED),
        ("invalid_active", 200.0, None, ReportRole.SIGNOFF_JSON, MeasurementStatus.INVALID),
    ]:
        d = tmp_path / label
        d.mkdir()
        (d / "a.fin").write_text(f"fin_{label}", encoding="utf-8")
        (d / "b.gds").write_text(f"gds_{label}", encoding="utf-8")
        ci = CalculationInput(name="clk", value=2.8, unit="ns", source_file="a.fin", source_file_sha256="a" * 64)
        coord = _cp2_make_coord([
            ("a.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(value=fin_val, raw_value="200.00", raw_unit="um^2", source_key="k_fin", calc_inputs=(ci,), notes="fin_note")),
            ("b.gds", CanonicalStage.GDS_EXPORT, gds_role, _cp2_obs_factory(value=gds_val, raw_value="gds_raw" if gds_val is None else str(gds_val), raw_unit="um^2", status=gds_status, source_key="k_gds", notes="gds_note")),
        ])
        calls_before = called["auth"]
        manifest = coord.extract_for_stage(d, CanonicalStage.STA, design_name="gcd", run_id=label)
        # No cross-stage pooling: select_authoritative_observation not invoked for stdcell_area
        assert called["auth"] == calls_before

        m = manifest.metrics["stdcell_area"]
        assert m.status == MeasurementStatus.INVALID
        assert m.value is None
        assert m.source_file is None
        assert m.source_file_sha256 is None
        assert m.validation_status == "FAILED: SEL-AMBIG-STAGE-01"
        # Aggregate validator status remains distinct from selection failure
        expected_val_status = "FAILED" if label == "invalid_active" else "PASSED"
        assert manifest.metadata["validation_status"] == expected_val_status

        conflicts = manifest.metadata["selection_conflicts"]["stdcell_area"]
        assert len(conflicts) == 2
        for entry in conflicts:
            for key in (
                "observation_id", "canonical_stage", "report_role", "analysis_scope",
                "corner", "parser_name", "source_file", "source_file_sha256",
                "source_key", "source_json_pointer", "category", "value", "unit",
                "raw_value", "raw_unit", "status", "calculation_inputs", "notes", "validation_status",
            ):
                assert key in entry
            assert len(entry["source_file_sha256"]) == 64

        roundtrip = RunMetricsManifest.from_json(manifest.to_json())
        assert roundtrip.metrics["stdcell_area"].status == MeasurementStatus.INVALID
        assert roundtrip.metadata["selection_conflicts"]["stdcell_area"] == conflicts


def test_cp2_od06_registered_and_unregistered_unavailable_conflicts(tmp_path: Path) -> None:
    # 1. Registered all-UNAVAILABLE with inconsistent candidate category/unit uses registered definition
    d_reg = tmp_path / "reg_inconsistent"
    d_reg.mkdir()
    (d_reg / "a.fin").write_text("f", encoding="utf-8")
    (d_reg / "b.gds").write_text("g", encoding="utf-8")
    coord_reg = _cp2_make_coord([
        ("a.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="stdcell_area", category=MetricCategory.PHYSICAL, value=None, unit="mm^2", status=MeasurementStatus.UNAVAILABLE)),
        ("b.gds", CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="stdcell_area", category=MetricCategory.TIMING, value=None, unit="um^2", status=MeasurementStatus.UNAVAILABLE)),
    ])
    m_reg = coord_reg.extract_for_stage(d_reg, CanonicalStage.STA, design_name="gcd", run_id="reg_inc")
    assert m_reg.metrics["stdcell_area"].status == MeasurementStatus.UNAVAILABLE
    assert m_reg.metrics["stdcell_area"].category == MetricCategory.AREA
    assert m_reg.metrics["stdcell_area"].unit == "um^2"
    assert m_reg.metrics["stdcell_area"].source_file is None
    assert any(d["code"] == "SEL-ALL-UNAVAILABLE-01" and d["metric_name"] == "stdcell_area" for d in m_reg.metadata["selection_diagnostics"])
    assert len(m_reg.metadata["alternate_observations"]["stdcell_area"]) == 2

    # 2. Unregistered all-UNAVAILABLE conflicts: category-only, unit-only, both, incomparable stages + unaffected metric
    for label, c1, u1, c2, u2, st2 in [
        ("cat_only", MetricCategory.AREA, "um^2", MetricCategory.TIMING, "um^2", CanonicalStage.GDS_EXPORT),
        ("unit_only", MetricCategory.TIMING, "ns", MetricCategory.TIMING, "ps", CanonicalStage.GDS_EXPORT),
        ("both", MetricCategory.AREA, "um^2", MetricCategory.POWER, "mW", CanonicalStage.GDS_EXPORT),
        ("incomp_unavail", MetricCategory.AREA, "um^2", MetricCategory.TIMING, "ns", CanonicalStage.SYNTHESIS),
    ]:
        d = tmp_path / label
        d.mkdir()
        (d / "a.fin").write_text(f"a_{label}", encoding="utf-8")
        (d / "b.other").write_text(f"b_{label}", encoding="utf-8")

        def _multi_factory(cat: MetricCategory, un: str, extra: bool):
            def _f(_fp: Path, stage: str, src: str, sha: str) -> list[MetricValue]:
                out = [
                    MetricValue(
                        name="unreg_conflict_metric",
                        category=cat,
                        value=None,
                        unit=un,
                        raw_value="N/A",
                        raw_unit=un,
                        status=MeasurementStatus.UNAVAILABLE,
                        stage=stage,
                        source_file=src,
                        source_file_sha256=sha,
                        source_key="unreg_key",
                        notes="unavailable in test",
                    )
                ]
                if extra:
                    out.append(
                        MetricValue(
                            name="stdcell_area",
                            category=MetricCategory.AREA,
                            value=333.0,
                            unit="um^2",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=src,
                            source_file_sha256=sha,
                        )
                    )
                return out
            return _f

        coord = _cp2_make_coord([
            ("a.fin", CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _multi_factory(c1, u1, True)),
            ("b.other", st2, ReportRole.DETAIL_ROUTE_LOG, _multi_factory(c2, u2, False)),
        ])
        manifest = coord.extract_for_stage(d, CanonicalStage.STA, design_name="gcd", run_id=label)
        assert "unreg_conflict_metric" not in manifest.metrics
        assert manifest.metrics["stdcell_area"].status == MeasurementStatus.TOOL_REPORTED
        assert manifest.metrics["stdcell_area"].value == pytest.approx(333.0)
        diags = [x for x in manifest.metadata["selection_diagnostics"] if x.get("metric_name") == "unreg_conflict_metric"]
        assert len(diags) == 1
        assert diags[0]["code"] == "SEL-UNREGISTERED-DEFINITION-CONFLICT-01"
        assert diags[0]["severity"] == "ERROR"
        assert diags[0]["disposition"] == "FAILED"
        assert len(diags[0]["conflicting_definitions"]) == 2
        assert len(manifest.metadata["selection_conflicts"]["unreg_conflict_metric"]) == 2
        rt = RunMetricsManifest.from_json(manifest.to_json())
        assert "unreg_conflict_metric" not in rt.metrics
        assert len(rt.metadata["selection_conflicts"]["unreg_conflict_metric"]) == 2


def test_cp2_permutation_and_pythonhashseed_invariance(tmp_path: Path) -> None:
    d1 = tmp_path / "p1"
    d2 = tmp_path / "p2"
    for d, f1, f2 in [(d1, "a_fin.fin", "b_gds.gds"), (d2, "z_fin.fin", "a_gds.gds")]:
        d.mkdir()
        (d / f1).write_text("fin_bytes", encoding="utf-8")
        (d / f2).write_text("gds_bytes", encoding="utf-8")

    def _run_dir(root: Path, f1: str, f2: str) -> RunMetricsManifest:
        coord = _cp2_make_coord([
            (f1, CanonicalStage.FINISH, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="stdcell_area", value=100.0)),
            (f2, CanonicalStage.GDS_EXPORT, ReportRole.SIGNOFF_JSON, _cp2_obs_factory(name="stdcell_area", value=200.0)),
        ])
        return coord.extract_for_stage(root, CanonicalStage.STA, design_name="gcd", run_id="perm")

    m1 = _run_dir(d1, "a_fin.fin", "b_gds.gds")
    m2 = _run_dir(d2, "z_fin.fin", "a_gds.gds")
    assert m1.metrics["stdcell_area"].status == MeasurementStatus.INVALID
    assert m2.metrics["stdcell_area"].status == MeasurementStatus.INVALID
    assert m1.metadata["selection_diagnostics"] == m2.metadata["selection_diagnostics"]

    script = """
import json
from pathlib import Path
from autosilix.metrics.definitions import CanonicalStage, ReportRole
from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue
from autosilix.metrics.parsers.base import BaseReportParser
from autosilix.metrics.registry import MetricsCoordinator, ParserRegistration, ParserRegistry

class _SubParser(BaseReportParser):
    def __init__(self, fn):
        self._fn = fn
    def can_parse(self, file_path):
        return False
    def parse(self, file_path, *, stage, relative_to=None, **kwargs):
        src = self.resolve_source_path(file_path, relative_to)
        sha = self.compute_sha256(file_path)
        return self._fn(file_path, stage, src, sha)

root = Path(%r)
def _f(val, st_name, name="stdcell_area", status=MeasurementStatus.TOOL_REPORTED, cat=MetricCategory.AREA, un="um^2"):
    def _inner(_fp, stage, src, sha):
        return [MetricValue(name=name, category=cat, value=val, unit=un, status=status, stage=stage, source_file=src, source_file_sha256=sha)]
    return _inner

preg = ParserRegistry()
preg.register(ParserRegistration(parser=_SubParser(_f(100.0, "finish")), parser_name="p1", report_role=ReportRole.SIGNOFF_JSON, canonical_stage=CanonicalStage.FINISH, priority=10, filename_patterns=("a_fin.fin",)))
preg.register(ParserRegistration(parser=_SubParser(_f(200.0, "gds_export")), parser_name="p2", report_role=ReportRole.SIGNOFF_JSON, canonical_stage=CanonicalStage.GDS_EXPORT, priority=10, filename_patterns=("b_gds.gds",)))
m = MetricsCoordinator(parser_registry=preg).extract_for_stage(root, CanonicalStage.STA, design_name="gcd", run_id="seed")
d = m.to_dict()
d["created_at"] = "FIXED_TS"
for mv in d["metrics"].values():
    if "extraction_timestamp" in mv:
        mv["extraction_timestamp"] = "FIXED_TS"
print(json.dumps({"hash": m.provenance_hash, "ver": m.metadata["provenance_hash_version"], "manifest": d}, sort_keys=True))
""" % str(d1)

    outputs = []
    for seed in ("0", "1", "42", "99999"):
        env = os.environ.copy()
        env["PYTHONHASHSEED"] = seed
        env["PYTHONPATH"] = "src"
        out = subprocess.check_output([sys.executable, "-c", script], env=env, text=True).strip()
        outputs.append(out)
    assert len(set(outputs)) == 1
    assert f'"ver": "{CANONICAL_HASH_VERSION}"' in outputs[0]
