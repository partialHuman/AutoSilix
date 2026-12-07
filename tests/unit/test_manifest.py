"""Unit tests for manifest generation, updates, and schema compliance."""

import json
from pathlib import Path

import pytest

from autosilix.exceptions import ManifestError
from autosilix.manifest import METRICS_MANIFEST_FILENAME, Manifest
from autosilix.metrics.models import (
    MeasurementStatus,
    MetricCategory,
    MetricValue,
    RunMetricsManifest,
)
from autosilix.metrics.registry import (
    CANONICAL_HASH_VERSION,
    compute_canonical_provenance_hash,
)
from autosilix.stages import StageResult, StageState


def test_manifest_lifecycle(tmp_path):
    run_dir = tmp_path / "test_run"
    m = Manifest(
        run_id="run_test_123",
        design_name="sequence_detector",
        config_hash="abc12345",
        run_dir=run_dir,
    )
    assert m.status == "PENDING"
    assert m.manifest_path.is_file()

    # Update stage
    s1 = StageResult(name="rtl_simulation", state=StageState.PASS, duration_seconds=0.5, exit_code=0)
    m.update_stage(s1)

    loaded = json.loads(m.manifest_path.read_text(encoding="utf-8"))
    assert loaded["stages"]["rtl_simulation"]["state"] == "PASS"

    # Finalize
    m.finalize()
    assert m.status == "PASS"
    assert m.duration_seconds is not None

    final_loaded = Manifest.load(m.manifest_path)
    assert final_loaded["status"] == "PASS"
    assert final_loaded["schema_version"] == "1.0.0"


def test_manifest_record_warning(tmp_path):
    run_dir = tmp_path / "test_warn_run"
    m = Manifest(
        run_id="run_warn_test",
        design_name="sequence_detector",
        config_hash="abc12345",
        run_dir=run_dir,
    )
    m.record_warning("Stage 'drc' marked UNSUPPORTED: KLayout not installed")
    m.finalize()

    loaded = Manifest.load(m.manifest_path)
    assert len(loaded["warnings"]) == 1
    assert "UNSUPPORTED" in loaded["warnings"][0]


def _make_canonical_manifest(
    run_dir: Path,
    *,
    run_id: str = "run_test_123",
    design_name: str = "gcd",
    validation_status: str = "PASSED",
    val: float = 123.4,
    source_file: str | None = "reports/6_report.json",
    source_sha: str | None = "a" * 64,
) -> RunMetricsManifest:
    mv = MetricValue(
        name="stdcell_area",
        category=MetricCategory.AREA,
        value=val,
        unit="um^2",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file=source_file,
        source_file_sha256=source_sha,
    )
    mm = RunMetricsManifest(
        schema_version="2.0.0",
        design_name=design_name,
        run_id=run_id,
        platform="sky130hd",
        stage="finish",
        tool_backend="orfs",
        provenance_hash=None,
        source_file_hashes={source_file: source_sha} if source_file and source_sha else {},
        metrics={"stdcell_area": mv},
        metadata={
            "provenance_hash_version": CANONICAL_HASH_VERSION,
            "validation_status": validation_status,
        },
    )
    mm.provenance_hash = compute_canonical_provenance_hash(mm.to_dict(), relative_to=run_dir)
    return mm


def test_historical_v1_manifest_compatibility_and_field_defaults(tmp_path: Path) -> None:
    run_dir = tmp_path / "hist_run"
    run_dir.mkdir()
    hist_path = run_dir / "manifest.json"
    hist_data = {
        "schema_version": "1.0.0",
        "run_id": "hist_1",
        "design_name": "gcd",
        "status": "PASS",
        "metrics": {"cell_area": {"value": 100.0, "unit": "um^2", "stage": "synthesis", "source_file": "s.rpt"}},
        "stages": {},
        "errors": [],
        "warnings": [],
    }
    hist_path.write_text(json.dumps(hist_data), encoding="utf-8")
    assert Manifest.load(hist_path)["metrics"]["cell_area"]["value"] == 100.0
    assert Manifest.load_metrics_manifest(hist_path) is None

    m = Manifest(run_id="r0", design_name="gcd", config_hash="h0", run_dir=tmp_path / "fresh")
    assert m.requested_workflow_endpoint is None
    assert m.metrics_manifest_path is None
    assert m.metrics_schema_version is None
    assert m.metrics_provenance_hash is None
    assert m.metrics_extraction_status is None
    assert m.metrics_validation_status is None


def test_field_lifecycles_failed_skipped_and_legacy(tmp_path: Path) -> None:
    for status in ("FAILED", "SKIPPED", "LEGACY"):
        m = Manifest(run_id=f"r_{status}", design_name="gcd", config_hash="h", run_dir=tmp_path / status)
        m.set_requested_workflow_endpoint("sta")
        if status == "LEGACY":
            m.set_metrics({"cell_area": {"value": 50.0}})
        m.set_metrics_outcome(status)
        assert m.requested_workflow_endpoint == "sta"
        assert m.metrics_extraction_status == status
        assert m.metrics_manifest_path is None
        assert m.metrics_schema_version is None
        assert m.metrics_provenance_hash is None
        assert m.metrics_validation_status is None
        assert Manifest.load_metrics_manifest(m.manifest_path) is None

    with pytest.raises(ManifestError, match="Invalid metrics_extraction_status"):
        m.set_metrics_outcome("UNKNOWN_STATUS")


def test_canonical_persistence_roundtrip_and_validator_failed_separation(tmp_path: Path) -> None:
    run_dir = tmp_path / "canon_run"
    m = Manifest(run_id="run_test_123", design_name="gcd", config_hash="cfg_h", run_dir=run_dir)
    m.set_requested_workflow_endpoint("finish")
    m.update_stage(StageResult(name="finish", state=StageState.PASS, duration_seconds=1.0, exit_code=0))

    mm = _make_canonical_manifest(run_dir, validation_status="FAILED")
    dest = m.persist_metrics_manifest(mm)
    m.finalize()

    assert dest == run_dir / METRICS_MANIFEST_FILENAME
    assert dest.is_file()
    assert not (run_dir / "metrics_manifest.json.tmp").exists()
    assert m.status == "PASS"
    assert m.metrics == {}
    assert m.metrics_manifest_path == METRICS_MANIFEST_FILENAME
    assert m.metrics_schema_version == "2.0.0"
    assert m.metrics_provenance_hash == mm.provenance_hash
    assert m.metrics_extraction_status == "SUCCESS"
    assert m.metrics_validation_status == "FAILED"

    loaded = Manifest.load_metrics_manifest(m.manifest_path)
    assert loaded is not None
    assert loaded.provenance_hash == mm.provenance_hash
    assert loaded.metrics["stdcell_area"].value == 123.4


@pytest.mark.parametrize(
    ("mutator", "err_match"),
    [
        (lambda rd, d: (rd / METRICS_MANIFEST_FILENAME).unlink(), "not found"),
        (lambda rd, d: (rd / METRICS_MANIFEST_FILENAME).write_text("{bad json", encoding="utf-8"), "Failed to read linked"),
        (lambda rd, d: (rd / METRICS_MANIFEST_FILENAME).write_text("[]", encoding="utf-8"), "root must be an object"),
        (lambda rd, d: (rd / METRICS_MANIFEST_FILENAME).write_text(json.dumps({"schema_version": "1.0.0"}), encoding="utf-8"), "Unsupported linked metrics schema_version"),
        (lambda rd, d: (rd / METRICS_MANIFEST_FILENAME).write_text(json.dumps({"schema_version": "2.1.0", "design_name": "gcd", "run_id": "run_test_123"}), encoding="utf-8"), "Unsupported linked metrics schema_version"),
        (lambda rd, d: (rd / METRICS_MANIFEST_FILENAME).write_text(json.dumps({"schema_version": "2.0.0", "design_name": "", "run_id": "run_test_123"}), encoding="utf-8"), "Invalid canonical metrics manifest"),
        (lambda rd, d: d.__setitem__("metrics_schema_version", "2.1.0"), "metrics_schema_version mismatch"),
        (lambda rd, d: d.__setitem__("run_id", "wrong_run"), "run_id mismatch"),
        (lambda rd, d: d.__setitem__("design_name", "wrong_design"), "design_name mismatch"),
        (lambda rd, d: d.__setitem__("metrics_provenance_hash", "0" * 64), "metrics_provenance_hash mismatch"),
        (lambda rd, d: d.__setitem__("metrics_validation_status", "FAILED"), "metrics_validation_status mismatch"),
        (lambda rd, d: d.__setitem__("metrics_extraction_status", "FAILED"), "Inconsistent linked metrics_manifest_path"),
        (lambda rd, d: (d.__setitem__("metrics_manifest_path", None), d.__setitem__("metrics_provenance_hash", "a" * 64)), "Inconsistent linked metrics metadata"),
        (lambda rd, d: (d.__setitem__("metrics_manifest_path", None), d.__setitem__("metrics_schema_version", None), d.__setitem__("metrics_provenance_hash", None), d.__setitem__("metrics_validation_status", None)), "Inconsistent metrics_extraction_status='SUCCESS'"),
    ],
)
def test_linked_manifest_integrity_rejections(tmp_path: Path, mutator, err_match: str) -> None:
    run_dir = tmp_path / "int_run"
    m = Manifest(run_id="run_test_123", design_name="gcd", config_hash="h", run_dir=run_dir)
    mm = _make_canonical_manifest(run_dir)
    m.persist_metrics_manifest(mm)

    raw_wf = json.loads(m.manifest_path.read_text(encoding="utf-8"))
    mutator(run_dir, raw_wf)
    m.manifest_path.write_text(json.dumps(raw_wf), encoding="utf-8")

    with pytest.raises(ManifestError, match=err_match):
        Manifest.load_metrics_manifest(m.manifest_path)


@pytest.mark.parametrize(
    "unsafe_ref",
    [
        "/tmp/metrics_manifest.json",
        "C:\\temp\\metrics_manifest.json",
        "../metrics_manifest.json",
        "sub/metrics_manifest.json",
        "sub\\metrics_manifest.json",
        "other.json",
        "",
    ],
)
def test_linked_manifest_unsafe_paths_rejected(tmp_path: Path, unsafe_ref: str) -> None:
    run_dir = tmp_path / "path_run"
    m = Manifest(run_id="run_test_123", design_name="gcd", config_hash="h", run_dir=run_dir)
    m.persist_metrics_manifest(_make_canonical_manifest(run_dir))

    raw_wf = json.loads(m.manifest_path.read_text(encoding="utf-8"))
    raw_wf["metrics_manifest_path"] = unsafe_ref
    m.manifest_path.write_text(json.dumps(raw_wf), encoding="utf-8")

    with pytest.raises(ManifestError, match="Invalid linked metrics_manifest_path"):
        Manifest.load_metrics_manifest(m.manifest_path)


def test_linked_manifest_symlink_escape_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run_dir = tmp_path / "sym_run"
    outside = tmp_path / "outside.json"
    m = Manifest(run_id="run_test_123", design_name="gcd", config_hash="h", run_dir=run_dir)
    mm = _make_canonical_manifest(run_dir)
    m.persist_metrics_manifest(mm)
    outside.write_text((run_dir / METRICS_MANIFEST_FILENAME).read_text(encoding="utf-8"), encoding="utf-8")
    (run_dir / METRICS_MANIFEST_FILENAME).unlink()

    linked = run_dir / METRICS_MANIFEST_FILENAME
    try:
        linked.symlink_to(outside)
    except (OSError, NotImplementedError):
        # Windows without Developer Mode may disallow symlinks; simulate escape via resolve()
        linked.write_text(outside.read_text(encoding="utf-8"), encoding="utf-8")
        orig_resolve = Path.resolve

        def _fake_resolve(self: Path, strict: bool = False) -> Path:
            if self == linked:
                return outside
            return orig_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", _fake_resolve)

    with pytest.raises(ManifestError, match="escapes run directory"):
        Manifest.load_metrics_manifest(m.manifest_path)


def test_canonical_content_tampering_and_missing_source_artifacts(tmp_path: Path) -> None:
    run_dir = tmp_path / "tamper_run"
    m = Manifest(run_id="run_test_123", design_name="gcd", config_hash="h", run_dir=run_dir)
    mm = _make_canonical_manifest(run_dir, source_file="reports/nonexistent_source.json")
    m.persist_metrics_manifest(mm)

    # 1. Missing original source artifact on disk must NOT invalidate valid historical manifest
    loaded = Manifest.load_metrics_manifest(m.manifest_path)
    assert loaded is not None

    # 2. Tampering metric value while leaving BOTH stored hashes unchanged must fail verification
    raw_mm = json.loads((run_dir / METRICS_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    raw_mm["metrics"]["stdcell_area"]["value"] = 999.0
    (run_dir / METRICS_MANIFEST_FILENAME).write_text(json.dumps(raw_mm), encoding="utf-8")
    with pytest.raises(ManifestError, match="integrity check failed: MISMATCH"):
        Manifest.load_metrics_manifest(m.manifest_path)

    # 3. Unsupported provenance_hash_version rejected
    raw_mm["metrics"]["stdcell_area"]["value"] = 123.4
    raw_mm["metadata"]["provenance_hash_version"] = "legacy_v0"
    (run_dir / METRICS_MANIFEST_FILENAME).write_text(json.dumps(raw_mm), encoding="utf-8")
    with pytest.raises(ManifestError, match="provenance hash verification error"):
        Manifest.load_metrics_manifest(m.manifest_path)


def test_persistence_failure_injection_and_orphan_preservation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Serialization failure
    run1 = tmp_path / "ser_fail"
    m1 = Manifest(run_id="run_test_123", design_name="gcd", config_hash="h", run_dir=run1)
    m1.update_stage(StageResult(name="finish", state=StageState.PASS, duration_seconds=0.1, exit_code=0))
    mm1 = _make_canonical_manifest(run1)
    monkeypatch.setattr(mm1, "to_json", lambda: (_ for _ in ()).throw(TypeError("bad json")))
    with pytest.raises(ManifestError, match="bad json"):
        m1.persist_metrics_manifest(mm1)
    m1.finalize()
    assert m1.status == "PASS"
    assert m1.metrics_extraction_status == "FAILED"
    assert m1.metrics_manifest_path is None
    assert not (run1 / METRICS_MANIFEST_FILENAME).exists()
    assert not (run1 / "metrics_manifest.json.tmp").exists()

    # 2. Atomic replace failure cleans up .tmp and preserves unlinked manifest.json
    run2 = tmp_path / "rep_fail"
    m2 = Manifest(run_id="run_test_123", design_name="gcd", config_hash="h", run_dir=run2)
    mm2 = _make_canonical_manifest(run2)
    orig_replace = Path.replace

    def _fail_replace(self: Path, target: Path) -> Path:
        if self.name == "metrics_manifest.json.tmp":
            raise OSError("disk full on replace")
        return orig_replace(self, target)

    monkeypatch.setattr(Path, "replace", _fail_replace)
    with pytest.raises(ManifestError, match="disk full on replace"):
        m2.persist_metrics_manifest(mm2)
    monkeypatch.setattr(Path, "replace", orig_replace)
    assert m2.metrics_extraction_status == "FAILED"
    assert m2.metrics_manifest_path is None
    assert not (run2 / "metrics_manifest.json.tmp").exists()
    assert not (run2 / METRICS_MANIFEST_FILENAME).exists()

    # 3. Workflow manifest save failure AFTER metrics_manifest.json succeeds preserves recoverable orphan
    run3 = tmp_path / "orphan_run"
    m3 = Manifest(run_id="run_test_123", design_name="gcd", config_hash="h", run_dir=run3)
    mm3 = _make_canonical_manifest(run3)
    orig_save = m3.save

    def _fail_save() -> None:
        raise OSError("manifest write failed")

    monkeypatch.setattr(m3, "save", _fail_save)
    with pytest.raises(OSError, match="manifest write failed"):
        m3.persist_metrics_manifest(mm3)
    monkeypatch.setattr(m3, "save", orig_save)
    assert (run3 / METRICS_MANIFEST_FILENAME).is_file()
    orphan_loaded = RunMetricsManifest.from_json((run3 / METRICS_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    assert orphan_loaded.provenance_hash == mm3.provenance_hash
