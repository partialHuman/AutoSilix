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
    MeasurementStatus,
    MetricCategory,
    MetricValue,
    RunMetricsManifest,
)
from autosilix.metrics.parsers.base import BaseReportParser
from autosilix.metrics.registry import (
    CanonicalHashCollisionError,
    MetricsCoordinator,
    ParserRegistration,
    ParserRegistry,
    UnsupportedHashVersionError,
    _build_observation_id,
    _encode_typed,
    _reconcile_clock_period,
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
