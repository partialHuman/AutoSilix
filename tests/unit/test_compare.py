"""Unit tests for PPA run comparison engine and safety checks."""

import json

import pytest

from autosilix.compare import RunComparator
from autosilix.exceptions import IncompatibleComparisonError


def create_mock_manifest(tmp_path, run_id, design, metrics):
    m_path = tmp_path / run_id / "manifest.json"
    m_path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "schema_version": "1.0.0",
        "run_id": run_id,
        "design_name": design,
        "status": "PASS",
        "duration_seconds": 10.0,
        "metrics": metrics,
    }
    m_path.write_text(json.dumps(data), encoding="utf-8")
    return m_path


def test_compare_compatible_runs(tmp_path):
    m_a = create_mock_manifest(
        tmp_path, "run_A", "sequence_detector",
        {"cell_area": {"value": 100.0, "unit": "um^2"}, "setup_slack": {"value": 2.0, "unit": "ns"}}
    )
    m_b = create_mock_manifest(
        tmp_path, "run_B", "sequence_detector",
        {"cell_area": {"value": 120.0, "unit": "um^2"}, "setup_slack": {"value": 1.5, "unit": "ns"}}
    )

    res = RunComparator.compare_runs(m_a, m_b)
    assert res["run_a"]["run_id"] == "run_A"
    assert res["run_b"]["run_id"] == "run_B"

    area_comp = next(m for m in res["metrics"] if m["metric"] == "cell_area")
    assert area_comp["delta"] == 20.0
    assert area_comp["pct_change"] == 20.0

    slack_comp = next(m for m in res["metrics"] if m["metric"] == "setup_slack")
    assert slack_comp["delta"] == -0.5
    assert slack_comp["pct_change"] == -25.0


def test_compare_incompatible_designs_raises(tmp_path):
    m_a = create_mock_manifest(tmp_path, "run_A", "sequence_detector", {})
    m_b = create_mock_manifest(tmp_path, "run_B", "alu_accumulator", {})

    with pytest.raises(IncompatibleComparisonError, match="Incompatible run comparison"):
        RunComparator.compare_runs(m_a, m_b, strict_design_check=True)


def _create_canonical_run(
    tmp_path,
    run_id,
    *,
    design="gcd",
    metrics=None,
    metadata=None,
):
    from autosilix.manifest import Manifest
    from autosilix.metrics.models import (
        MeasurementStatus,
        MetricCategory,
        MetricValue,
        RunMetricsManifest,
    )
    from autosilix.metrics.registry import CANONICAL_HASH_VERSION, compute_canonical_provenance_hash

    run_dir = tmp_path / run_id
    m = Manifest(run_id=run_id, design_name=design, config_hash="h", run_dir=run_dir)
    if metrics is None:
        metrics = {
            "stdcell_area": MetricValue(
                name="stdcell_area",
                category=MetricCategory.AREA,
                value=100.0,
                unit="um^2",
                status=MeasurementStatus.TOOL_REPORTED,
                stage="finish",
                source_file="reports/6_report.json",
                source_file_sha256="a" * 64,
            )
        }
    meta = {"provenance_hash_version": CANONICAL_HASH_VERSION, "validation_status": "PASSED"}
    if metadata:
        meta.update(metadata)
    mm = RunMetricsManifest(
        schema_version="2.0.0",
        design_name=design,
        run_id=run_id,
        platform="sky130hd",
        stage="finish",
        tool_backend="orfs",
        provenance_hash=None,
        source_file_hashes={},
        metrics=metrics,
        metadata=meta,
    )
    mm.provenance_hash = compute_canonical_provenance_hash(mm.to_dict(), relative_to=run_dir)
    m.persist_metrics_manifest(mm)
    m.finalize("PASS")
    return m.manifest_path


def test_compare_canonical_runs_different_hashes_and_zero_baseline(tmp_path):
    from autosilix.metrics.models import (
        CalculationInput,
        MeasurementStatus,
        MetricCategory,
        MetricValue,
    )

    calc_in = (
        CalculationInput(
            name="clock_period",
            value=10.0,
            unit="ns",
            source_file="reports/6_report.json",
        ),
    )
    pa = _create_canonical_run(
        tmp_path,
        "canon_a",
        metrics={
            "stdcell_area": MetricValue(
                name="stdcell_area",
                category=MetricCategory.AREA,
                value=0.0,
                unit="um^2",
                status=MeasurementStatus.MEASURED,
                stage="finish",
                source_file="reports/6_report.json",
                source_file_sha256="a" * 64,
            ),
            "fmax": MetricValue(
                name="fmax",
                category=MetricCategory.TIMING,
                value=100.0,
                unit="MHz",
                status=MeasurementStatus.CALCULATED,
                stage="finish",
                calculation_formula="1000 / clock_period",
                calculation_method="fmax_v1",
                calculation_inputs=calc_in,
            ),
        },
    )
    pb = _create_canonical_run(
        tmp_path,
        "canon_b",
        metrics={
            "stdcell_area": MetricValue(
                name="stdcell_area",
                category=MetricCategory.AREA,
                value=50.0,
                unit="um^2",
                status=MeasurementStatus.TOOL_REPORTED,
                stage="finish",
                source_file="reports/6_report.json",
                source_file_sha256="a" * 64,
            ),
            "fmax": MetricValue(
                name="fmax",
                category=MetricCategory.TIMING,
                value=125.0,
                unit="MHz",
                status=MeasurementStatus.CALCULATED,
                stage="finish",
                calculation_formula="1000 / clock_period",
                calculation_method="fmax_v1",
                calculation_inputs=calc_in,
            ),
        },
    )

    res = RunComparator.compare_runs(pa, pb)
    area = next(m for m in res["metrics"] if m["metric"] == "stdcell_area")
    assert area["comparable"] is True
    assert area["incomparable_reason"] is None
    assert area["delta"] == 50.0
    assert area["pct_change"] is None  # zero baseline

    fmax = next(m for m in res["metrics"] if m["metric"] == "fmax")
    assert fmax["comparable"] is True
    assert fmax["delta"] == 25.0
    assert fmax["pct_change"] == 25.0

    md = RunComparator.generate_markdown(res)
    assert "2.0.0" in md
    assert "| `stdcell_area` | 0.0 | 50.0 |" in md
    csv_out = RunComparator.generate_csv(res)
    assert "comparable,incomparable_reason" in csv_out


def test_compare_cross_schema_and_estimated_suppression(tmp_path):
    from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue

    p_v1 = create_mock_manifest(
        tmp_path,
        "v1_run",
        "gcd",
        {"stdcell_area": {"value": 100.0, "unit": "um^2", "stage": "finish"}},
    )
    p_v2 = _create_canonical_run(tmp_path, "v2_run")

    cross = RunComparator.compare_runs(p_v1, p_v2)
    row = cross["metrics"][0]
    assert row["comparable"] is False
    assert row["incomparable_reason"] == "schema_mismatch"
    assert row["delta"] is None
    assert row["pct_change"] is None

    p_est = _create_canonical_run(
        tmp_path,
        "est_run",
        metrics={
            "stdcell_area": MetricValue(
                name="stdcell_area",
                category=MetricCategory.AREA,
                value=95.0,
                unit="um^2",
                status=MeasurementStatus.ESTIMATED,
                stage="finish",
                source_file="reports/6_report.json",
                source_file_sha256="a" * 64,
                notes="Estimated",
            )
        },
    )
    est_cmp = RunComparator.compare_runs(p_v2, p_est)
    est_row = est_cmp["metrics"][0]
    assert est_row["comparable"] is False
    assert est_row["incomparable_reason"] == "estimated_status"
    assert est_row["delta"] is None


def test_compare_incomparable_reason_precedence_and_semantic_gates(tmp_path):
    from autosilix.metrics.definitions import CornerMode
    from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue

    # Test semantic gates: invalid, unavailable, unit, stage, scope, corner
    pa = _create_canonical_run(
        tmp_path,
        "sem_a",
        metrics={
            "only_a": MetricValue("only_a", MetricCategory.AREA, 10.0, "um^2", MeasurementStatus.TOOL_REPORTED, "finish", source_file="r.json", source_file_sha256="a" * 64),
            "inv_m": MetricValue("inv_m", MetricCategory.AREA, None, "um^2", MeasurementStatus.INVALID, "finish", validation_status="FAILED: x"),
            "unav_m": MetricValue("unav_m", MetricCategory.AREA, None, "um^2", MeasurementStatus.UNAVAILABLE, "finish", notes="missing"),
            "unit_m": MetricValue("unit_m", MetricCategory.AREA, 10.0, "um^2", MeasurementStatus.TOOL_REPORTED, "finish", source_file="r.json", source_file_sha256="a" * 64),
            "stage_m": MetricValue("stage_m", MetricCategory.AREA, 10.0, "um^2", MeasurementStatus.TOOL_REPORTED, "synth", source_file="r.json", source_file_sha256="a" * 64),
            "scope_m": MetricValue("scope_m", MetricCategory.TIMING, 1.0, "ns", MeasurementStatus.TOOL_REPORTED, "finish", source_file="r.json", source_file_sha256="a" * 64),
        },
        metadata={"analysis_scope": "signoff", "corner_mode": CornerMode.SINGLE.value, "corner": "tt"},
    )
    pb = _create_canonical_run(
        tmp_path,
        "sem_b",
        metrics={
            "inv_m": MetricValue("inv_m", MetricCategory.AREA, None, "um^2", MeasurementStatus.UNAVAILABLE, "finish", notes="missing"),
            "unav_m": MetricValue("unav_m", MetricCategory.AREA, 1.2, "um^2", MeasurementStatus.ESTIMATED, "finish", source_file="r.json", source_file_sha256="a" * 64, notes="est"),
            "unit_m": MetricValue("unit_m", MetricCategory.AREA, 10.0, "mm^2", MeasurementStatus.TOOL_REPORTED, "finish", source_file="r.json", source_file_sha256="a" * 64),
            "stage_m": MetricValue("stage_m", MetricCategory.AREA, 10.0, "um^2", MeasurementStatus.TOOL_REPORTED, "finish", source_file="r.json", source_file_sha256="a" * 64),
            "scope_m": MetricValue("scope_m", MetricCategory.TIMING, 1.0, "ns", MeasurementStatus.TOOL_REPORTED, "finish", source_file="r.json", source_file_sha256="a" * 64),
        },
        metadata={"analysis_scope": "sta_constrained", "corner_mode": CornerMode.SINGLE.value, "corner": "tt"},
    )

    res = RunComparator.compare_runs(pa, pb)
    by_name = {m["metric"]: m for m in res["metrics"]}
    assert by_name["only_a"]["incomparable_reason"] == "missing_metric"
    assert by_name["inv_m"]["incomparable_reason"] == "invalid_status"
    assert by_name["unav_m"]["incomparable_reason"] == "unavailable_status"
    assert by_name["unit_m"]["incomparable_reason"] == "unit_mismatch"
    assert by_name["stage_m"]["incomparable_reason"] == "stage_mismatch"
    assert by_name["scope_m"]["incomparable_reason"] == "scope_mismatch"

    # CornerMode.MULTI without resolved corner -> corner_mismatch
    pm1 = _create_canonical_run(
        tmp_path,
        "multi_1",
        metadata={"corner_mode": CornerMode.MULTI.value, "corner": None},
    )
    pm2 = _create_canonical_run(
        tmp_path,
        "multi_2",
        metadata={"corner_mode": CornerMode.MULTI.value, "corner": None},
    )
    res_multi = RunComparator.compare_runs(pm1, pm2)
    assert res_multi["metrics"][0]["incomparable_reason"] == "corner_mismatch"

    # Legacy bool and non-finite rejection
    p_bool_a = create_mock_manifest(tmp_path, "bool_a", "gcd", {"x": {"value": True, "unit": "u"}})
    p_bool_b = create_mock_manifest(tmp_path, "bool_b", "gcd", {"x": {"value": 1.0, "unit": "u"}})
    res_bool = RunComparator.compare_runs(p_bool_a, p_bool_b)
    assert res_bool["metrics"][0]["incomparable_reason"] == "non_finite_or_bool"
    assert res_bool["metrics"][0]["delta"] is None


def test_compare_invalid_canonical_link_raises_without_mutating(tmp_path):
    from autosilix.exceptions import ManifestError
    from autosilix.manifest import METRICS_MANIFEST_FILENAME

    pa = _create_canonical_run(tmp_path, "ok_run")
    pb = _create_canonical_run(tmp_path, "corrupt_run")
    (pb.parent / METRICS_MANIFEST_FILENAME).unlink()
    before_a = pa.read_text(encoding="utf-8")
    before_b = pb.read_text(encoding="utf-8")

    with pytest.raises(ManifestError, match="not found"):
        RunComparator.compare_runs(pa, pb)
    assert pa.read_text(encoding="utf-8") == before_a
    assert pb.read_text(encoding="utf-8") == before_b


def test_cp1_f01_conflicting_calculation_input_scopes(tmp_path):
    from autosilix.metrics.models import (
        CalculationInput,
        MeasurementStatus,
        MetricCategory,
        MetricValue,
    )

    ci_signoff = CalculationInput("a", 1.0, "ns", "r.json", analysis_scope="signoff")
    ci_sta = CalculationInput("b", 2.0, "ns", "r.json", analysis_scope="sta_constrained")

    def _mv(inputs):
        return MetricValue(
            name="fmax",
            category=MetricCategory.TIMING,
            value=100.0,
            unit="MHz",
            status=MeasurementStatus.CALCULATED,
            stage="finish",
            calculation_formula="f",
            calculation_method="m",
            calculation_inputs=tuple(inputs),
        )

    p_one = _create_canonical_run(tmp_path, "f01_one", metrics={"fmax": _mv([ci_signoff])})
    p_agree = _create_canonical_run(tmp_path, "f01_agree", metrics={"fmax": _mv([ci_signoff, ci_signoff])})
    p_conf_a = _create_canonical_run(tmp_path, "f01_conf_a", metrics={"fmax": _mv([ci_signoff, ci_sta])})
    p_conf_b = _create_canonical_run(tmp_path, "f01_conf_b", metrics={"fmax": _mv([ci_signoff, ci_sta])})
    p_explicit_conflict = _create_canonical_run(
        tmp_path,
        "f01_exp_conf",
        metrics={"fmax": _mv([ci_signoff])},
        metadata={"metric_scopes": {"fmax": "sta_constrained"}},
    )

    assert RunComparator.compare_runs(p_one, p_agree)["metrics"][0]["comparable"] is True
    for left, right in ((p_conf_a, p_conf_b), (p_conf_a, p_one), (p_explicit_conflict, p_one)):
        row = RunComparator.compare_runs(left, right)["metrics"][0]
        assert row["comparable"] is False
        assert row["incomparable_reason"] == "scope_mismatch"
        assert row["delta"] is None


def test_cp1_f02_numerical_overflow_and_finite_safety(tmp_path):
    for label, va, vb in (
        ("sub_overflow", -1e308, 1e308),
        ("pct_overflow", 1e-308, 1e308),
        ("huge_int", 10**400, 1),
        ("num_str", "100", "200"),
        ("nonnum_str", "abc", "def"),
        ("none_val", None, 1.0),
    ):
        pa = create_mock_manifest(tmp_path, f"{label}_a", "gcd", {"m": {"value": va, "unit": "u"}})
        pb = create_mock_manifest(tmp_path, f"{label}_b", "gcd", {"m": {"value": vb, "unit": "u"}})
        res = RunComparator.compare_runs(pa, pb)
        row = res["metrics"][0]
        assert row["comparable"] is False
        assert row["incomparable_reason"] == "non_finite_or_bool"
        assert row["delta"] is None
        assert row["pct_change"] is None
        json.dumps(res, allow_nan=False)
        md = RunComparator.generate_markdown(res)
        assert "Infinity" not in md and "NaN" not in md


def test_cp1_f03_extraction_outcome_and_schema_distinction(tmp_path):
    from autosilix.manifest import Manifest

    for ext in ("FAILED", "SKIPPED"):
        d = tmp_path / f"run_{ext}"
        m = Manifest(run_id=f"r_{ext}", design_name="gcd", config_hash="h", run_dir=d)
        m.set_metrics_outcome(ext)
        m.finalize("PASS")
        p_canon = _create_canonical_run(tmp_path, f"canon_for_{ext}", metadata={"validation_status": "FAILED"})
        res = RunComparator.compare_runs(m.manifest_path, p_canon)
        assert res["run_a"]["metrics_schema_version"] is None
        assert res["run_a"]["metrics_extraction_status"] == ext
        assert res["run_b"]["metrics_schema_version"] == "2.0.0"
        assert res["run_b"]["metrics_validation_status"] == "FAILED"
        md = RunComparator.generate_markdown(res)
        assert "Extraction Status" in md
        assert ext in md

    # Empty modern initial vs populated historical v1 vs explicit empty LEGACY
    p_init = create_mock_manifest(tmp_path, "init_empty", "gcd", {})
    p_hist = create_mock_manifest(tmp_path, "hist_pop", "gcd", {"cell_area": {"value": 10.0, "unit": "um^2"}})
    d_leg = tmp_path / "leg_empty"
    ml = Manifest(run_id="leg_empty", design_name="gcd", config_hash="h", run_dir=d_leg)
    ml.set_metrics_outcome("LEGACY")
    ml.finalize("PASS")

    res_init_hist = RunComparator.compare_runs(p_init, p_hist)
    assert res_init_hist["run_a"]["metrics_schema_version"] is None
    assert res_init_hist["run_b"]["metrics_schema_version"] == "1.0.0"
    res_leg = RunComparator.compare_runs(ml.manifest_path, p_hist)
    assert res_leg["run_a"]["metrics_schema_version"] == "1.0.0"
    assert res_leg["run_a"]["metrics_extraction_status"] == "LEGACY"


def test_cp1_f04_per_run_unit_and_status_visibility(tmp_path):
    from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue

    pa = _create_canonical_run(
        tmp_path,
        "u_a",
        metrics={
            "area": MetricValue("area", MetricCategory.AREA, 10.0, "um^2", MeasurementStatus.MEASURED, "finish", source_file="r.json", source_file_sha256="a" * 64),
            "only_a": MetricValue("only_a", MetricCategory.AREA, 5.0, "um^2", MeasurementStatus.TOOL_REPORTED, "finish", source_file="r.json", source_file_sha256="a" * 64),
        },
    )
    pb = _create_canonical_run(
        tmp_path,
        "u_b",
        metrics={
            "area": MetricValue("area", MetricCategory.AREA, 10.0, "mm^2", MeasurementStatus.TOOL_REPORTED, "finish", source_file="r.json", source_file_sha256="a" * 64),
        },
    )
    res = RunComparator.compare_runs(pa, pb)
    area = next(m for m in res["metrics"] if m["metric"] == "area")
    assert area["unit"] == "um^2 vs mm^2"
    assert area["unit_a"] == "um^2"
    assert area["unit_b"] == "mm^2"
    assert area["status_a"] == "MEASURED"
    assert area["status_b"] == "TOOL_REPORTED"
    assert area["incomparable_reason"] == "unit_mismatch"
    md = RunComparator.generate_markdown(res)
    assert "um^2 vs mm^2" in md
    assert "MEASURED" in md and "TOOL_REPORTED" in md
    csv_out = RunComparator.generate_csv(res)
    assert "unit_a,unit_b,status_a,status_b" in csv_out


@pytest.mark.parametrize(
    ("raw_status", "expected_comp", "expected_reason"),
    [
        ("MEASURED", True, None),
        ("TOOL_REPORTED", True, None),
        ("CALCULATED", True, None),
        ("ESTIMATED", False, "estimated_status"),
        ("UNAVAILABLE", False, "unavailable_status"),
        ("INVALID", False, "invalid_status"),
        ("BOGUS", False, "invalid_status"),
        ("measured", False, "invalid_status"),
        ("", False, "invalid_status"),
        (123, False, "invalid_status"),
        (True, False, "invalid_status"),
        (["MEASURED"], False, "invalid_status"),
        ({"s": 1}, False, "invalid_status"),
    ],
)
def test_cp1_f05_legacy_status_validation(tmp_path, raw_status, expected_comp, expected_reason):
    pa = create_mock_manifest(tmp_path, "leg_st_a", "gcd", {"x": {"value": 10.0, "unit": "u", "status": raw_status}})
    pb = create_mock_manifest(tmp_path, "leg_st_b", "gcd", {"x": {"value": 20.0, "unit": "u"}})
    row = RunComparator.compare_runs(pa, pb)["metrics"][0]
    assert row["comparable"] is expected_comp
    assert row["incomparable_reason"] == expected_reason
