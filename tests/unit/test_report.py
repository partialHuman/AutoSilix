"""Unit tests for report generation in Markdown, JSON, and CSV."""

from autosilix.report import ReportGenerator


def test_generate_markdown_report():
    manifest_data = {
        "run_id": "run_001",
        "design_name": "sequence_detector",
        "status": "PASS",
        "start_time": "2026-10-25T10:00:00",
        "end_time": "2026-10-25T10:00:05",
        "duration_seconds": 5.0,
        "config_hash": "abc12345",
        "stages": {
            "synthesis": {
                "state": "PASS",
                "duration_seconds": 1.5,
                "exit_code": 0,
                "log_file": "logs/synthesis.log",
                "error_summary": None,
            }
        },
        "metrics": {
            "cell_area": {
                "value": 124.5,
                "unit": "um^2",
                "stage": "synthesis",
                "source_file": "reports/synthesis.rpt",
            }
        },
    }

    md = ReportGenerator.generate_markdown(manifest_data)
    assert "# AutoSilix Implementation Report" in md
    assert "sequence_detector" in md
    assert "run_001" in md
    assert "cell_area" in md
    assert "124.5" in md


def test_generate_csv_metrics():
    manifest_data = {
        "run_id": "run_001",
        "design_name": "sequence_detector",
        "metrics": {
            "cell_area": {
                "value": 124.5,
                "unit": "um^2",
                "stage": "synthesis",
                "source_file": "reports/synthesis.rpt",
            }
        },
    }
    csv_str = ReportGenerator.generate_csv_metrics(manifest_data)
    assert "run_id,design_name,metric_name,value,unit,stage,source_file" in csv_str
    assert "cell_area,124.5,um^2,synthesis" in csv_str


def test_save_all_reports(tmp_path):
    manifest_data = {
        "run_id": "run_001",
        "design_name": "sequence_detector",
        "status": "PASS",
        "stages": {},
        "metrics": {},
    }
    paths = ReportGenerator.save_all_reports(manifest_data, tmp_path)
    assert paths["markdown"].is_file()
    assert paths["json"].is_file()
    assert paths["csv"].is_file()


def test_report_status_badge_encodable():
    """Status badge characters must be encodable in UTF-8, CP1252, and ASCII."""
    manifest_pass = {
        "run_id": "enc_test",
        "design_name": "gcd",
        "status": "PASS",
        "start_time": "2026-01-01T00:00:00+00:00",
        "end_time": "2026-01-01T00:01:00+00:00",
        "duration_seconds": 60.0,
        "config_hash": "abc",
        "environment": {},
        "stages": {},
        "metrics": {},
    }
    manifest_fail = dict(manifest_pass, status="FAIL")

    for m in (manifest_pass, manifest_fail):
        md = ReportGenerator.generate_markdown(m)
        # Must encode without error across UTF-8, Windows CP1252, and 7-bit ASCII
        md.encode("utf-8")
        md.encode("cp1252")
        md.encode("ascii")


def test_cp1252_encoding_regression_reproduction():
    """Demonstrate that previous emoji badges raise UnicodeEncodeError under CP1252."""
    import pytest

    for emoji in ["\U0001f7e2", "\U0001f534", "\u2705", "\u274c"]:
        with pytest.raises(UnicodeEncodeError):
            emoji.encode("cp1252")

    # Pure ASCII status badges never raise
    assert "[PASS]".encode("cp1252") == b"[PASS]"
    assert "[FAIL]".encode("cp1252") == b"[FAIL]"


def test_report_fail_badge_present():
    """FAIL runs must produce a FAIL badge, not PASS."""
    manifest_data = {
        "run_id": "r2",
        "design_name": "gcd",
        "status": "FAIL",
        "start_time": "2026-01-01T00:00:00+00:00",
        "end_time": "2026-01-01T00:00:10+00:00",
        "duration_seconds": 10.0,
        "config_hash": "xyz",
        "environment": {},
        "stages": {},
        "metrics": {},
    }
    md = ReportGenerator.generate_markdown(manifest_data)
    assert "FAIL" in md
    assert "PASS" not in md.split("Status")[1][:40]


def _build_canonical_manifest(run_dir, *, validation_status="PASSED"):
    from autosilix.metrics.models import (
        CalculationInput,
        MeasurementStatus,
        MetricCategory,
        MetricValue,
        RunMetricsManifest,
    )
    from autosilix.metrics.registry import CANONICAL_HASH_VERSION, compute_canonical_provenance_hash

    metrics = {
        "measured_m": MetricValue(
            name="measured_m",
            category=MetricCategory.TIMING,
            value=0.0,
            unit="ns",
            status=MeasurementStatus.MEASURED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256="a" * 64,
        ),
        "reported_m": MetricValue(
            name="reported_m",
            category=MetricCategory.AREA,
            value=123.4,
            unit="um^2",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256="a" * 64,
        ),
        "calc_m": MetricValue(
            name="calc_m",
            category=MetricCategory.TIMING,
            value=250.0,
            unit="MHz",
            status=MeasurementStatus.CALCULATED,
            stage="finish",
            source_file=None,
            calculation_formula="1000 / (period - wns)",
            calculation_method="fmax_v1",
            calculation_inputs=(
                CalculationInput(
                    name="clock_period",
                    value=4.0,
                    unit="ns",
                    source_file="reports/6_report.json",
                ),
            ),
        ),
        "est_m": MetricValue(
            name="est_m",
            category=MetricCategory.POWER,
            value=1.25,
            unit="mW",
            status=MeasurementStatus.ESTIMATED,
            stage="finish",
            source_file="reports/6_report.json",
            source_file_sha256="a" * 64,
            notes="Estimated from wireload model",
        ),
        "unavail_m": MetricValue(
            name="unavail_m",
            category=MetricCategory.DRC,
            value=None,
            unit="count",
            status=MeasurementStatus.UNAVAILABLE,
            stage="finish",
            notes="No DRC report generated",
        ),
        "invalid_m": MetricValue(
            name="invalid_m",
            category=MetricCategory.AREA,
            value=None,
            unit="um^2",
            status=MeasurementStatus.INVALID,
            stage="finish",
            validation_status="FAILED: SEL-AMBIG-STAGE-01",
        ),
    }
    mm = RunMetricsManifest(
        schema_version="2.0.0",
        design_name="gcd",
        run_id="run_canon_01",
        platform="sky130hd",
        stage="finish",
        tool_backend="orfs",
        provenance_hash=None,
        source_file_hashes={"reports/6_report.json": "a" * 64},
        metrics=metrics,
        metadata={
            "provenance_hash_version": CANONICAL_HASH_VERSION,
            "validation_status": validation_status,
            "orfs_provenance_status": "unknown",
            "selection_diagnostics": [
                {
                    "code": "SEL-UNREGISTERED-DEFINITION-CONFLICT-01",
                    "severity": "WARNING",
                    "message": "Unregistered metric omitted per OD-06",
                }
            ],
        },
    )
    mm.provenance_hash = compute_canonical_provenance_hash(mm.to_dict(), relative_to=run_dir)
    return mm


def test_canonical_v2_all_six_statuses_zero_null_and_diagnostics(tmp_path):
    import json

    from autosilix.manifest import Manifest

    run_dir = tmp_path / "canon_report"
    m = Manifest(run_id="run_canon_01", design_name="gcd", config_hash="cfg_1", run_dir=run_dir)
    m.set_requested_workflow_endpoint("finish")
    mm = _build_canonical_manifest(run_dir, validation_status="FAILED")
    m.persist_metrics_manifest(mm)
    m.finalize("PASS")

    paths = ReportGenerator.save_all_reports_from_manifest(m.manifest_path)
    md = paths["markdown"].read_text(encoding="utf-8")
    js = json.loads(paths["json"].read_text(encoding="utf-8"))
    cs = paths["csv"].read_text(encoding="utf-8")

    # Encoding safety
    md.encode("utf-8")
    md.encode("cp1252")
    md.encode("ascii")

    # All 6 statuses, zero value, null source_file, null values, independent outcomes, OD-06 diagnostics
    for status_name in ("MEASURED", "TOOL_REPORTED", "CALCULATED", "ESTIMATED", "UNAVAILABLE", "INVALID"):
        assert status_name in md
        assert status_name in cs
    assert "**0.0**" in md
    assert "**INVALID**" in md
    assert "**N/A**" in md
    assert "`-`" in md
    assert "SEL-UNREGISTERED-DEFINITION-CONFLICT-01" in md
    assert "Metrics Extraction Status" in md and "`SUCCESS`" in md
    assert "Metrics Validation Status" in md and "`FAILED`" in md
    assert mm.provenance_hash in md

    assert js["metrics_schema_version"] == "2.0.0"
    assert js["metrics_extraction_status"] == "SUCCESS"
    assert js["metrics_validation_status"] == "FAILED"
    assert js["metrics"]["measured_m"]["value"] == 0.0
    assert js["metrics"]["calc_m"]["source_file"] is None
    assert js["diagnostics"]["selection_diagnostics"][0]["code"] == "SEL-UNREGISTERED-DEFINITION-CONFLICT-01"


def test_report_failed_and_skipped_outcomes_and_invalid_link_no_fallback(tmp_path):
    import json

    import pytest

    from autosilix.exceptions import ManifestError
    from autosilix.manifest import METRICS_MANIFEST_FILENAME, Manifest

    for ext_status in ("FAILED", "SKIPPED"):
        d = tmp_path / f"run_{ext_status}"
        m = Manifest(run_id=f"r_{ext_status}", design_name="gcd", config_hash="h", run_dir=d)
        m.set_metrics_outcome(ext_status)
        m.finalize("PASS")
        data, mm = ReportGenerator.load_report_inputs(m.manifest_path)
        assert mm is None
        md = ReportGenerator.generate_markdown(data, metrics_manifest=mm)
        assert f"No metrics extracted ({ext_status})" in md
        assert f"`{ext_status}`" in md

    # Corrupt linked manifest must raise ManifestError rather than falling back to legacy metrics
    bad_dir = tmp_path / "bad_link_report"
    mb = Manifest(run_id="run_canon_01", design_name="gcd", config_hash="h", run_dir=bad_dir)
    mmb = _build_canonical_manifest(bad_dir)
    mb.persist_metrics_manifest(mmb)
    raw = json.loads((bad_dir / METRICS_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    raw["metrics"]["reported_m"]["value"] = 9999.0
    (bad_dir / METRICS_MANIFEST_FILENAME).write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ManifestError, match="MISMATCH"):
        ReportGenerator.save_all_reports_from_manifest(mb.manifest_path)


def test_legacy_report_null_source_file_guard():
    manifest_data = {
        "run_id": "leg_01",
        "design_name": "gcd",
        "status": "PASS",
        "metrics_extraction_status": "LEGACY",
        "metrics": {
            "cell_area": {"value": 0.0, "unit": "um^2", "stage": "synthesis", "source_file": None}
        },
    }
    md = ReportGenerator.generate_markdown(manifest_data)
    assert "**0.0**" in md
    assert "`-`" in md
    csv_out = ReportGenerator.generate_csv_metrics(manifest_data)
    assert "cell_area,0.0,um^2,synthesis," in csv_out


def test_cp1_f06_reporting_integrity_boundary_and_json_fields(tmp_path):
    import json

    import pytest

    from autosilix.exceptions import ManifestError
    from autosilix.manifest import METRICS_MANIFEST_FILENAME, Manifest
    from autosilix.metrics.definitions import CanonicalStage, CornerMode
    from autosilix.metrics.registry import ExtractionContext, MetricsCoordinator

    # 1. JSON summary includes requested_workflow_endpoint and orfs_provenance_status
    run_dir = tmp_path / "coord_rep"
    m = Manifest(run_id="coord_01", design_name="gcd", config_hash="h", run_dir=run_dir)
    m.set_requested_workflow_endpoint("finish")
    coord = MetricsCoordinator()
    mm = coord.extract(
        run_dir=run_dir,
        design_name="gcd",
        run_id="coord_01",
        platform="sky130hd",
        context=ExtractionContext(
            requested_stage=CanonicalStage.FINISH,
            executed_stages=(CanonicalStage.FINISH,),
            strict_dag=False,
            tool_backend="orfs",
            orfs_commit=None,
            corner_mode=CornerMode.SINGLE,
            corner=None,
        ),
    )
    m.persist_metrics_manifest(mm)
    m.finalize("PASS")

    paths = ReportGenerator.save_all_reports_from_manifest(m.manifest_path)
    js = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert js["requested_workflow_endpoint"] == "finish"
    assert js["orfs_provenance_status"] == "unknown"

    # 2. save_all_reports rejects supplied RunMetricsManifest from another run/design BEFORE writing files
    third_dir = tmp_path / "third_run"
    m3 = Manifest(run_id="run_canon_01", design_name="gcd", config_hash="h", run_dir=third_dir)
    mm3 = _build_canonical_manifest(third_dir)
    m3.persist_metrics_manifest(mm3)

    # Supplying mm3 against m (coord_01) must fail BEFORE overwriting reports
    out_bypass = tmp_path / "bypass_check"
    mb = Manifest(run_id="coord_01", design_name="gcd", config_hash="h", run_dir=out_bypass)
    mb.persist_metrics_manifest(mm)
    mb_data = Manifest.load(mb.manifest_path)
    with pytest.raises(ManifestError):
        ReportGenerator.save_all_reports(mb_data, out_bypass, metrics_manifest=mm3)
    assert not (out_bypass / "reports" / "summary.md").exists()

    # 3. Corrupted on-disk metrics_manifest.json cannot be bypassed even by passing valid mm object
    raw_mm = json.loads((out_bypass / METRICS_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    raw_mm["metrics"]["stdcell_area"]["notes"] = "tampered"
    (out_bypass / METRICS_MANIFEST_FILENAME).write_text(json.dumps(raw_mm), encoding="utf-8")
    with pytest.raises(ManifestError, match="MISMATCH"):
        ReportGenerator.save_all_reports(mb_data, out_bypass, metrics_manifest=mm)
    assert not (out_bypass / "reports" / "summary.md").exists()

    # 4. In-memory renderers reject explicit canonical link without RunMetricsManifest and vice versa
    with pytest.raises(ManifestError, match="requires a verified RunMetricsManifest"):
        ReportGenerator.generate_markdown(mb_data, metrics_manifest=None)
    with pytest.raises(ManifestError, match="without metrics_manifest_path"):
        ReportGenerator.generate_json_summary({"run_id": "x", "design_name": "gcd", "metrics": {}}, metrics_manifest=mm)

    # 5. save_all_reports_from_manifest normalizes invalid path to ManifestError
    with pytest.raises(ManifestError):
        ReportGenerator.save_all_reports_from_manifest(tmp_path / "nonexistent" / "manifest.json")


def test_cp2_f01_authoritative_persisted_workflow_prevents_bypass_and_downgrade(tmp_path):
    import copy
    import json

    import pytest

    from autosilix.exceptions import ManifestError
    from autosilix.manifest import METRICS_MANIFEST_FILENAME, Manifest

    # 1. Corrupt disk metrics_manifest.json: caller dict stripping/nulling/downgrading ref must raise ManifestError
    #    and preserve existing report bytes byte-for-byte.
    d1 = tmp_path / "cp2_f01_corrupt"
    m1 = Manifest(run_id="run_canon_01", design_name="gcd", config_hash="h", run_dir=d1)
    m1.set_requested_workflow_endpoint("finish")
    m1.persist_metrics_manifest(_build_canonical_manifest(d1))
    m1.finalize("PASS")

    orig_paths = ReportGenerator.save_all_reports_from_manifest(m1.manifest_path)
    orig_bytes = {k: p.read_bytes() for k, p in orig_paths.items()}
    persisted = Manifest.load(m1.manifest_path)

    raw_mm = json.loads((d1 / METRICS_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    raw_mm["metrics"]["reported_m"]["value"] = 88888.0
    (d1 / METRICS_MANIFEST_FILENAME).write_text(json.dumps(raw_mm), encoding="utf-8")

    d_stripped = copy.deepcopy(persisted)
    d_stripped.pop("metrics_manifest_path", None)
    d_nulled = copy.deepcopy(persisted)
    d_nulled["metrics_manifest_path"] = None
    d_legacy = copy.deepcopy(persisted)
    d_legacy["metrics_manifest_path"] = None
    d_legacy["metrics_extraction_status"] = "LEGACY"
    d_legacy["metrics_schema_version"] = None
    d_legacy["metrics_provenance_hash"] = None
    d_legacy["metrics_validation_status"] = None
    d_legacy["metrics"] = {"cell_area": {"value": 1.0, "unit": "um^2", "stage": "synth"}}

    for bad_caller in (d_stripped, d_nulled, d_legacy):
        with pytest.raises(ManifestError):
            ReportGenerator.save_all_reports(bad_caller, d1)
        assert {k: p.read_bytes() for k, p in orig_paths.items()} == orig_bytes

    # 2. Intact disk canonical run: caller downgrade to LEGACY must raise ManifestError and preserve bytes
    d2 = tmp_path / "cp2_f01_intact"
    m2 = Manifest(run_id="run_canon_01", design_name="gcd", config_hash="h", run_dir=d2)
    m2.set_requested_workflow_endpoint("finish")
    m2.persist_metrics_manifest(_build_canonical_manifest(d2))
    m2.finalize("PASS")
    intact_paths = ReportGenerator.save_all_reports_from_manifest(m2.manifest_path)
    intact_bytes = {k: p.read_bytes() for k, p in intact_paths.items()}

    with pytest.raises(ManifestError, match="contradicts persisted manifest.json"):
        ReportGenerator.save_all_reports(d_legacy, d2)
    assert {k: p.read_bytes() for k, p in intact_paths.items()} == intact_bytes

    # 3. Malformed persisted manifest.json is rejected rather than treated as absent
    d3 = tmp_path / "cp2_f01_malformed"
    d3.mkdir()
    (d3 / "manifest.json").write_text("{bad json", encoding="utf-8")
    with pytest.raises(ManifestError):
        ReportGenerator.save_all_reports({"run_id": "x", "design_name": "gcd", "metrics": {}}, d3)


def test_cp2_f02_supplied_canonical_object_tampering_and_volatile_fields(tmp_path):
    from dataclasses import replace

    import pytest

    from autosilix.exceptions import ManifestError
    from autosilix.manifest import Manifest

    d = tmp_path / "cp2_f02"
    m = Manifest(run_id="run_canon_01", design_name="gcd", config_hash="h", run_dir=d)
    m.set_requested_workflow_endpoint("finish")
    mm = _build_canonical_manifest(d)
    m.persist_metrics_manifest(mm)
    m.finalize("PASS")

    orig_paths = ReportGenerator.save_all_reports_from_manifest(m.manifest_path)
    orig_bytes = {k: p.read_bytes() for k, p in orig_paths.items()}
    wf_data = Manifest.load(m.manifest_path)

    # 1. Tampered supplied canonical content with unchanged provenance_hash is REJECTED (not silently replaced)
    tampered_mv = replace(mm.metrics["reported_m"], value=99999.0)
    mm_tampered = replace(mm, metrics={**mm.metrics, "reported_m": tampered_mv})
    with pytest.raises(ManifestError, match="integrity check failed: MISMATCH"):
        ReportGenerator.save_all_reports(wf_data, d, metrics_manifest=mm_tampered)
    assert {k: p.read_bytes() for k, p in orig_paths.items()} == orig_bytes

    # 2. Supplied object differing only in volatile created_at passes verification
    mm_volatile = replace(mm, created_at="2099-01-01T00:00:00+00:00")
    out = ReportGenerator.save_all_reports(wf_data, d, metrics_manifest=mm_volatile)
    assert all(p.is_file() for p in out.values())


def test_cp2_f03_no_report_files_created_on_initially_empty_dir_rejection(tmp_path):
    import pytest

    from autosilix.exceptions import ManifestError
    from autosilix.manifest import METRICS_MANIFEST_FILENAME

    empty_dir = tmp_path / "cp2_f03_empty"
    empty_dir.mkdir()
    fake_canon = {
        "run_id": "run_canon_01",
        "design_name": "gcd",
        "status": "PASS",
        "metrics_manifest_path": METRICS_MANIFEST_FILENAME,
        "metrics_extraction_status": "SUCCESS",
        "metrics_schema_version": "2.0.0",
        "metrics_provenance_hash": "a" * 64,
        "metrics_validation_status": "PASSED",
        "metrics": {},
    }
    with pytest.raises(ManifestError, match="Persisted manifest.json is required"):
        ReportGenerator.save_all_reports(fake_canon, empty_dir)
    assert list(empty_dir.iterdir()) == []


def _snapshot_tree(root):
    """Capture complete relative file/dir inventory and exact file bytes under reports/ and metrics/."""
    snap = {}
    for sub in ("reports", "metrics"):
        base = root / sub
        if not base.exists() and not base.is_symlink():
            continue
        snap[sub] = "<dir>"
        for entry in sorted(base.rglob("*")):
            rel = entry.relative_to(root).as_posix()
            if entry.is_symlink():
                snap[rel] = ("symlink", str(entry.readlink()))
            elif entry.is_dir():
                snap[rel] = ("dir",)
            else:
                snap[rel] = ("file", entry.read_bytes())
    return snap


def test_cp3_f01_verified_disk_canonical_object_is_rendering_authority(tmp_path, monkeypatch):
    from dataclasses import replace

    from autosilix.manifest import Manifest

    d = tmp_path / "cp3_f01"
    m = Manifest(run_id="run_canon_01", design_name="gcd", config_hash="h", run_dir=d)
    m.set_requested_workflow_endpoint("finish")
    mm = _build_canonical_manifest(d)
    m.persist_metrics_manifest(mm)
    m.finalize("PASS")

    # Baseline outputs from disk-only API
    base_paths = ReportGenerator.save_all_reports_from_manifest(m.manifest_path)
    base_bytes = {k: p.read_bytes() for k, p in base_paths.items()}
    wf_data = Manifest.load(m.manifest_path)

    # Valid supplied object differing only in permitted volatile keys
    mm_volatile = replace(
        mm,
        created_at="2099-01-01T00:00:00+00:00",
        metadata={**mm.metadata, "extraction_timestamp": "2099-01-01T00:00:00+00:00"},
    )
    assert mm_volatile.created_at != mm.created_at

    # Capture the exact RunMetricsManifest object identity passed to each renderer
    orig_load_mm = Manifest.load_metrics_manifest
    loaded_objs = []

    def _spy_load_mm(manifest_path):
        obj = orig_load_mm(manifest_path)
        loaded_objs.append(obj)
        return obj

    seen = {}
    orig_md = ReportGenerator.generate_markdown
    orig_js = ReportGenerator.generate_json_summary
    orig_csv = ReportGenerator.generate_csv_metrics

    def _spy_md(data, *, metrics_manifest=None):
        seen["md"] = metrics_manifest
        return orig_md(data, metrics_manifest=metrics_manifest)

    def _spy_js(data, *, metrics_manifest=None):
        seen["js"] = metrics_manifest
        return orig_js(data, metrics_manifest=metrics_manifest)

    def _spy_csv(data, *, metrics_manifest=None):
        seen["csv"] = metrics_manifest
        return orig_csv(data, metrics_manifest=metrics_manifest)

    monkeypatch.setattr(Manifest, "load_metrics_manifest", _spy_load_mm)
    monkeypatch.setattr(ReportGenerator, "generate_markdown", staticmethod(_spy_md))
    monkeypatch.setattr(ReportGenerator, "generate_json_summary", staticmethod(_spy_js))
    monkeypatch.setattr(ReportGenerator, "generate_csv_metrics", staticmethod(_spy_csv))

    out_paths = ReportGenerator.save_all_reports(wf_data, d, metrics_manifest=mm_volatile)

    assert len(loaded_objs) == 1
    disk_mm = loaded_objs[0]
    assert disk_mm is not mm_volatile
    assert seen["md"] is disk_mm
    assert seen["js"] is disk_mm
    assert seen["csv"] is disk_mm
    assert {k: p.read_bytes() for k, p in out_paths.items()} == base_bytes


def test_cp3_f02_lstat_distinguishes_absence_from_os_errors_and_bad_types(tmp_path, monkeypatch):
    import errno
    import os

    import pytest

    from autosilix.exceptions import ManifestError

    legacy_data = {
        "run_id": "leg_cp3",
        "design_name": "gcd",
        "status": "PASS",
        "stages": {},
        "metrics": {"cell_area": {"value": 10.0, "unit": "um^2", "stage": "synth"}},
    }

    # 1. Genuine absent manifest in a valid new directory preserves historical direct legacy reporting
    new_dir = tmp_path / "cp3_f02_new_dir"
    out_new = ReportGenerator.save_all_reports(legacy_data, new_dir)
    assert all(p.is_file() for p in out_new.values())

    # 2. Simulated PermissionError on os.lstat for manifest.json must NOT fall back to legacy reporting
    perm_dir = tmp_path / "cp3_f02_perm"
    perm_dir.mkdir()
    orig_lstat = os.lstat
    target_manifest_key = os.path.normpath(os.path.abspath(os.fspath(perm_dir / "manifest.json")))

    def _matches_target(path) -> bool:
        try:
            raw = os.fspath(path)
        except TypeError:
            return False
        if isinstance(raw, bytes):
            raw = os.fsdecode(raw)
        return os.path.normpath(os.path.abspath(raw)) == target_manifest_key

    def _perm_lstat(path, *args, **kwargs):
        if _matches_target(path):
            raise PermissionError(errno.EACCES, "simulated permission denied", str(path))
        return orig_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _perm_lstat)
    before = _snapshot_tree(perm_dir)
    with pytest.raises(ManifestError, match="Cannot inspect persisted workflow manifest"):
        ReportGenerator.save_all_reports(legacy_data, perm_dir)
    assert _snapshot_tree(perm_dir) == before

    # 3. Simulated non-ENOENT OSError (EIO) on os.lstat for manifest.json must NOT fall back
    def _eio_lstat(path, *args, **kwargs):
        if _matches_target(path):
            raise OSError(errno.EIO, "simulated I/O error", str(path))
        return orig_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _eio_lstat)
    with pytest.raises(ManifestError, match="Cannot inspect persisted workflow manifest"):
        ReportGenerator.save_all_reports(legacy_data, perm_dir)
    assert _snapshot_tree(perm_dir) == before
    monkeypatch.setattr(os, "lstat", orig_lstat)

    # 4. Native directory occupying manifest.json must raise ManifestError and preserve reports/metrics
    dir_manifest = tmp_path / "cp3_f02_dir_manifest"
    dir_manifest.mkdir()
    (dir_manifest / "manifest.json").mkdir()
    (dir_manifest / "reports").mkdir()
    existing_md = dir_manifest / "reports" / "summary.md"
    existing_md.write_bytes(b"KEEP_EXACT_BYTES")
    snap_dir = _snapshot_tree(dir_manifest)
    with pytest.raises(ManifestError, match="is a directory"):
        ReportGenerator.save_all_reports(legacy_data, dir_manifest)
    assert _snapshot_tree(dir_manifest) == snap_dir

    # 5. Native dangling symlink at manifest.json must NOT be treated as absent (skip if OS blocks symlinks)
    sym_dir = tmp_path / "cp3_f02_dangling"
    sym_dir.mkdir()
    sym_path = sym_dir / "manifest.json"
    try:
        sym_path.symlink_to(sym_dir / "does_not_exist.json")
    except OSError:
        pytest.skip("OS environment does not permit creating symlinks")
    snap_sym = _snapshot_tree(sym_dir)
    with pytest.raises(ManifestError):
        ReportGenerator.save_all_reports(legacy_data, sym_dir)
    assert _snapshot_tree(sym_dir) == snap_sym


def test_cp3_f03_regular_file_run_dir_raises_manifest_error(tmp_path):
    import pytest

    from autosilix.exceptions import ManifestError

    file_run_dir = tmp_path / "not_a_dir"
    file_run_dir.write_bytes(b"REGULAR_FILE_SENTINEL")
    legacy_data = {
        "run_id": "leg_cp3_file",
        "design_name": "gcd",
        "status": "PASS",
        "stages": {},
        "metrics": {},
    }
    with pytest.raises(ManifestError, match="not a directory"):
        ReportGenerator.save_all_reports(legacy_data, file_run_dir)
    assert file_run_dir.read_bytes() == b"REGULAR_FILE_SENTINEL"
