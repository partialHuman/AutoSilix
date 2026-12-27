"""Unit tests for AutoSilix CLI interface."""

import pytest

from autosilix.cli import main


def test_cli_help(capsys):
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert "AutoSilix" in captured.out


def test_cli_tools(capsys):
    ret = main(["tools"])
    assert ret == 0
    captured = capsys.readouterr()
    assert "AutoSilix EDA Toolchain Audit" in captured.out


def test_cli_validate(sample_config_path, capsys):
    ret = main(["validate", "--config", str(sample_config_path)])
    assert ret == 0
    captured = capsys.readouterr()
    assert "[OK] Configuration" in captured.out


def test_cli_run_mock(sample_config_path, tmp_path, capsys):
    ret = main([
        "run",
        "--config", str(sample_config_path),
        "--mock",
        "--runs-dir", str(tmp_path),
        "--run-id", "test_cli_run",
    ])
    assert ret == 0
    captured = capsys.readouterr()
    assert "Workflow Summary" in captured.out
    assert "Status: PASS" in captured.out


def test_cli_status_and_report(sample_config_path, tmp_path, capsys):
    # Run once
    main([
        "run",
        "--config", str(sample_config_path),
        "--mock",
        "--runs-dir", str(tmp_path),
        "--run-id", "test_status_run",
    ])

    # Check status
    ret_stat = main(["status", "--run-id", "test_status_run", "--runs-dir", str(tmp_path)])
    assert ret_stat == 0

    # Check report
    ret_rep = main(["report", "--run-id", "test_status_run", "--runs-dir", str(tmp_path), "--format", "json"])
    assert ret_rep == 0


# ---------------------------------------------------------------------------
# M1.4e.4 CLI integration tests
# ---------------------------------------------------------------------------


def _build_canon_mm(
    run_dir,
    *,
    run_id: str,
    design_name: str = "gcd",
    cell_area: float = 100.0,
    validation_status: str = "PASSED",
    status=None,
):
    from autosilix.metrics.models import (
        MeasurementStatus,
        MetricCategory,
        MetricValue,
        RunMetricsManifest,
    )
    from autosilix.metrics.registry import CANONICAL_HASH_VERSION, compute_canonical_provenance_hash

    st = status or MeasurementStatus.TOOL_REPORTED
    mm = RunMetricsManifest(
        schema_version="2.0.0",
        design_name=design_name,
        run_id=run_id,
        platform="sky130hd",
        stage="synthesis",
        tool_backend="orfs",
        provenance_hash=None,
        source_file_hashes={"reports/synthesis.rpt": "a" * 64},
        metrics={
            "cell_area": MetricValue(
                name="cell_area",
                category=MetricCategory.AREA,
                value=cell_area,
                unit="um^2",
                status=st,
                stage="synthesis",
                source_file="reports/synthesis.rpt",
                source_file_sha256="a" * 64,
            )
        },
        metadata={
            "provenance_hash_version": CANONICAL_HASH_VERSION,
            "validation_status": validation_status,
            "orfs_provenance_status": "unknown",
        },
    )
    mm.provenance_hash = compute_canonical_provenance_hash(mm.to_dict(), relative_to=run_dir)
    return mm


def _write_canon_run(base_dir, run_id: str, *, design_name: str = "gcd", cell_area: float = 100.0, validation_status: str = "PASSED", status=None):
    from autosilix.manifest import Manifest

    rd = base_dir / design_name / run_id
    m = Manifest(run_id=run_id, design_name=design_name, config_hash="cfg", run_dir=rd)
    m.set_requested_workflow_endpoint("synthesis")
    mm = _build_canon_mm(
        rd, run_id=run_id, design_name=design_name, cell_area=cell_area, validation_status=validation_status, status=status
    )
    m.persist_metrics_manifest(mm)
    m.finalize("PASS")
    return rd, m


def _write_legacy_run(base_dir, run_id: str, *, design_name: str = "gcd", cell_area: float = 80.0, ext_status: str | None = "LEGACY"):
    from autosilix.manifest import Manifest

    rd = base_dir / design_name / run_id
    m = Manifest(run_id=run_id, design_name=design_name, config_hash="cfg", run_dir=rd)
    if ext_status in ("FAILED", "SKIPPED"):
        m.set_metrics_outcome(ext_status)
    else:
        m.set_metrics({"cell_area": {"value": cell_area, "unit": "um^2", "stage": "synthesis", "source_file": "r.rpt"}})
        if ext_status == "LEGACY":
            m.set_metrics_outcome("LEGACY")
    m.finalize("PASS")
    return rd, m


def test_cli_run_configured_mock_without_flag(sample_config_path, tmp_path, monkeypatch, capsys):
    from autosilix.config import ConfigManager, ToolBackend

    cfg = ConfigManager.load(sample_config_path)
    cfg.toolchain.backend = ToolBackend.MOCK
    monkeypatch.setattr(ConfigManager, "load", classmethod(lambda cls, _p: cfg))

    rc = main(["run", "--config", str(sample_config_path), "--runs-dir", str(tmp_path), "--run-id", "cfg_mock"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Status: PASS" in out
    assert "Metrics Extraction: LEGACY" in out


def test_cli_run_fatal_manifest_error_and_oserror_exit_codes(sample_config_path, tmp_path, monkeypatch, capsys):
    from autosilix.config import ConfigManager, ToolBackend
    from autosilix.exceptions import ManifestError
    from autosilix.manifest import METRICS_MANIFEST_FILENAME, Manifest
    from autosilix.report import ReportGenerator
    from autosilix.stages import StageResult, StageState

    # 1. Fatal ManifestError during run -> exit 1
    cfg = ConfigManager.load(sample_config_path)
    cfg.toolchain.backend = ToolBackend.ORFS
    cfg.flow.stages = ["synthesis"]
    monkeypatch.setattr(ConfigManager, "load", classmethod(lambda cls, _p: cfg))

    class _PassAdapter:
        def execute(self, _c, _a, mock=False):
            return StageResult(name="synthesis", state=StageState.PASS, exit_code=0)

    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda _s, backend=None: _PassAdapter())
    monkeypatch.setattr(
        Manifest,
        "persist_metrics_manifest",
        lambda self, mm: (_ for _ in ()).throw(ManifestError("precondition fatal")),
    )
    rc_fatal = main(["run", "--config", str(sample_config_path), "--runs-dir", str(tmp_path), "--run-id", "run_fatal"])
    assert rc_fatal == 1
    assert "precondition fatal" in capsys.readouterr().err

    # 2. Post-canonical workflow-save OSError -> exit 2 and orphan preserved
    orig_save = Manifest.save

    def _fail_save_after_canon(self):
        if (self.run_dir / METRICS_MANIFEST_FILENAME).is_file():
            raise OSError("disk full")
        return orig_save(self)

    monkeypatch.undo()
    monkeypatch.setattr(ConfigManager, "load", classmethod(lambda cls, _p: cfg))
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda _s, backend=None: _PassAdapter())
    monkeypatch.setattr(Manifest, "save", _fail_save_after_canon)
    rc_os = main(["run", "--config", str(sample_config_path), "--runs-dir", str(tmp_path), "--run-id", "run_oserr"])
    assert rc_os == 2
    assert (tmp_path / cfg.design.name / "run_oserr" / METRICS_MANIFEST_FILENAME).is_file()

    # 3. Post-workflow report ManifestError -> exit 1; unexpected OSError -> exit 2
    monkeypatch.undo()
    monkeypatch.setattr(ConfigManager, "load", classmethod(lambda cls, _p: cfg))
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda _s, backend=None: _PassAdapter())
    monkeypatch.setattr(
        ReportGenerator,
        "save_all_reports",
        classmethod(lambda cls, *_a, **_kw: (_ for _ in ()).throw(ManifestError("bad report link"))),
    )
    assert main(["run", "--config", str(sample_config_path), "--runs-dir", str(tmp_path), "--run-id", "rep_me"]) == 1

    monkeypatch.setattr(
        ReportGenerator,
        "save_all_reports",
        classmethod(lambda cls, *_a, **_kw: (_ for _ in ()).throw(OSError("report disk full"))),
    )
    assert main(["run", "--config", str(sample_config_path), "--runs-dir", str(tmp_path), "--run-id", "rep_os"]) == 2


def test_cli_report_canonical_legacy_outcomes_and_errors(tmp_path, monkeypatch, capsys):
    import json

    from autosilix.manifest import METRICS_MANIFEST_FILENAME
    from autosilix.report import ReportGenerator

    _write_canon_run(tmp_path, "canon_ok", validation_status="PASSED")
    _write_canon_run(tmp_path, "canon_val_fail", validation_status="FAILED")
    _write_legacy_run(tmp_path, "hist_v1", ext_status=None)
    _write_legacy_run(tmp_path, "leg_ok", ext_status="LEGACY")
    _write_legacy_run(tmp_path, "mod_failed", ext_status="FAILED")
    _write_legacy_run(tmp_path, "mod_skipped", ext_status="SKIPPED")

    # All 3 formats succeed on canonical v2 run (E4-F01 fix)
    for fmt in ("markdown", "json", "csv"):
        rc = main(["report", "--run-id", "canon_ok", "--runs-dir", str(tmp_path), "--format", fmt])
        assert rc == 0
        out = capsys.readouterr().out
        assert "cell_area" in out
        if fmt == "json":
            js = json.loads(out)
            assert js["metrics_schema_version"] == "2.0.0"
            assert js["metrics"]["cell_area"]["status"] == "TOOL_REPORTED"

    for rid in ("canon_val_fail", "hist_v1", "leg_ok", "mod_failed", "mod_skipped"):
        assert main(["report", "--run-id", rid, "--runs-dir", str(tmp_path), "--format", "markdown"]) == 0
        capsys.readouterr()

    # Invalid explicit canonical linkage -> exit 1 (no fallback)
    bad_rd, _ = _write_canon_run(tmp_path, "canon_bad")
    (bad_rd / METRICS_MANIFEST_FILENAME).write_text("{corrupt", encoding="utf-8")
    assert main(["report", "--run-id", "canon_bad", "--runs-dir", str(tmp_path)]) == 1
    assert "ERROR" in capsys.readouterr().err

    # Missing requested run -> exit 1
    assert main(["report", "--run-id", "no_such_run", "--runs-dir", str(tmp_path)]) == 1

    # Unexpected FileNotFoundError & OSError during rendering -> exit 2 (E4-P01)
    monkeypatch.setattr(
        ReportGenerator,
        "generate_markdown",
        staticmethod(lambda *_a, **_kw: (_ for _ in ()).throw(FileNotFoundError("unexpected renderer fnf"))),
    )
    assert main(["report", "--run-id", "canon_ok", "--runs-dir", str(tmp_path)]) == 2

    monkeypatch.setattr(
        ReportGenerator,
        "generate_markdown",
        staticmethod(lambda *_a, **_kw: (_ for _ in ()).throw(OSError("unexpected stdout io"))),
    )
    assert main(["report", "--run-id", "canon_ok", "--runs-dir", str(tmp_path)]) == 2


def test_cli_compare_matrix_and_error_classification(tmp_path, monkeypatch, capsys):
    from autosilix.compare import RunComparator
    from autosilix.manifest import METRICS_MANIFEST_FILENAME
    from autosilix.metrics.models import MeasurementStatus

    _write_legacy_run(tmp_path, "leg_a", cell_area=100.0)
    _write_legacy_run(tmp_path, "leg_b", cell_area=120.0)
    _write_canon_run(tmp_path, "can_a", cell_area=100.0)
    _write_canon_run(tmp_path, "can_b", cell_area=125.0)
    _write_canon_run(tmp_path, "can_est", cell_area=110.0, status=MeasurementStatus.ESTIMATED)
    _write_canon_run(tmp_path, "other_design", design_name="alu", cell_area=50.0)

    # v1/v1 and controlled v2/v2 with real delta
    assert main(["compare", "--runs", "leg_a", "leg_b", "--runs-dir", str(tmp_path), "--format", "csv"]) == 0
    assert "20.0" in capsys.readouterr().out
    assert main(["compare", "--runs", "can_a", "can_b", "--runs-dir", str(tmp_path), "--format", "csv"]) == 0
    assert "25.0" in capsys.readouterr().out

    # Cross-schema suppression in both directions (shared key cell_area -> schema_mismatch)
    for pair in (("leg_a", "can_a"), ("can_a", "leg_a")):
        assert main(["compare", "--runs", pair[0], pair[1], "--runs-dir", str(tmp_path), "--format", "markdown"]) == 0
        assert "schema_mismatch" in capsys.readouterr().out

    # ESTIMATED suppression
    assert main(["compare", "--runs", "can_a", "can_est", "--runs-dir", str(tmp_path), "--format", "markdown"]) == 0
    assert "estimated_status" in capsys.readouterr().out

    # Incompatible design -> exit 1
    assert main(["compare", "--runs", "can_a", "other_design", "--runs-dir", str(tmp_path)]) == 1
    assert "INCOMPATIBLE" in capsys.readouterr().err

    # Invalid explicit canonical link -> exit 1
    bad_rd, _ = _write_canon_run(tmp_path, "can_corrupt")
    (bad_rd / METRICS_MANIFEST_FILENAME).write_text("{bad", encoding="utf-8")
    assert main(["compare", "--runs", "can_a", "can_corrupt", "--runs-dir", str(tmp_path)]) == 1

    # Missing requested run -> exit 1
    assert main(["compare", "--runs", "can_a", "missing_run", "--runs-dir", str(tmp_path)]) == 1

    # Unexpected FileNotFoundError & OSError after locate_manifest -> exit 2 (E4-P01)
    monkeypatch.setattr(
        RunComparator,
        "generate_markdown",
        staticmethod(lambda *_a, **_kw: (_ for _ in ()).throw(FileNotFoundError("unexpected compare fnf"))),
    )
    assert main(["compare", "--runs", "can_a", "can_b", "--runs-dir", str(tmp_path)]) == 2

    monkeypatch.setattr(
        RunComparator,
        "generate_markdown",
        staticmethod(lambda *_a, **_kw: (_ for _ in ()).throw(OSError("unexpected compare os"))),
    )
    assert main(["compare", "--runs", "can_a", "can_b", "--runs-dir", str(tmp_path)]) == 2


def test_cli_status_metadata_only_and_s2_exit_codes(tmp_path, monkeypatch, capsys):
    from autosilix.manifest import METRICS_MANIFEST_FILENAME, Manifest

    rd, _ = _write_canon_run(tmp_path, "stat_canon", validation_status="FAILED")
    # Delete canonical file to prove cmd_status is metadata-only and does NOT load/verify it (Option A)
    (rd / METRICS_MANIFEST_FILENAME).unlink()

    rc = main(["status", "--run-id", "stat_canon", "--runs-dir", str(tmp_path)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Requested Endpoint : synthesis" in out
    assert "Metrics Extraction : SUCCESS" in out
    assert "Metrics Validation : FAILED" in out
    assert "Metrics Manifest   : metrics_manifest.json" in out

    # Missing run -> exit 1
    assert main(["status", "--run-id", "no_such_status", "--runs-dir", str(tmp_path)]) == 1

    # Malformed manifest.json (ManifestError) -> exit 1
    bad_dir = tmp_path / "gcd" / "bad_stat"
    bad_dir.mkdir(parents=True)
    (bad_dir / "manifest.json").write_text("{bad json", encoding="utf-8")
    assert main(["status", "--run-id", "bad_stat", "--runs-dir", str(tmp_path)]) == 1

    # Unexpected exception -> exit 2 (Alternative S2)
    monkeypatch.setattr(
        Manifest,
        "load",
        classmethod(lambda cls, _p: (_ for _ in ()).throw(OSError("unexpected status io"))),
    )
    assert main(["status", "--run-id", "stat_canon", "--runs-dir", str(tmp_path)]) == 2


# ---------------------------------------------------------------------------
# M1.4e.4-CP1 corrective regression tests (E4-A01-F01 & E4-A09-F01)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "exc_factory",
    [
        lambda: PermissionError("denied"),
        lambda: RuntimeError("unexpected locate runtime error"),
        lambda: OSError("unexpected locate os error"),
    ],
)
@pytest.mark.parametrize(
    "argv_fn",
    [
        lambda rd: ["report", "--run-id", "any_run", "--runs-dir", str(rd)],
        lambda rd: ["compare", "--runs", "run_a", "run_b", "--runs-dir", str(rd)],
        lambda rd: ["status", "--run-id", "any_run", "--runs-dir", str(rd)],
    ],
)
def test_cp1_locate_manifest_unexpected_errors_exit_2(tmp_path, monkeypatch, capsys, exc_factory, argv_fn):
    """E4-A01-F01: unexpected errors from locate_manifest must be caught and return exit 2."""
    monkeypatch.setattr(
        "autosilix.cli.locate_manifest",
        lambda *_a, **_kw: (_ for _ in ()).throw(exc_factory()),
    )
    rc = main(argv_fn(tmp_path))
    assert rc == 2
    assert "[UNEXPECTED ERROR]" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("case_id", "stages", "mode", "expected_rc", "expected_backend", "expected_ext", "expected_val"),
    [
        ("pass_val_fail", ["synthesis"], "val_fail", 0, "PASS", "SUCCESS", "FAILED"),
        ("pass_recov_fail", ["synthesis"], "ext_fail", 0, "PASS", "FAILED", None),
        ("pass_skipped", ["synthesis"], "skip", 0, "PASS", "SKIPPED", None),
        ("fail_partial_succ", ["rtl_simulation", "synthesis", "drc"], "partial_fail", 1, "FAIL", "SUCCESS", "PASSED"),
    ],
)
def test_cp1_cli_run_outcome_matrix(
    sample_config_path,
    tmp_path,
    monkeypatch,
    capsys,
    case_id,
    stages,
    mode,
    expected_rc,
    expected_backend,
    expected_ext,
    expected_val,
):
    """E4-A09-F01: permanent coverage for orthogonal CLI run outcomes and exit codes."""
    from autosilix.config import ConfigManager, ToolBackend
    from autosilix.manifest import Manifest
    from autosilix.metrics.registry import MetricsCoordinator
    from autosilix.stages import StageResult, StageState

    cfg = ConfigManager.load(sample_config_path)
    cfg.toolchain.backend = ToolBackend.ORFS
    cfg.flow.stages = list(stages)
    cfg.flow.fail_fast = False
    monkeypatch.setattr(ConfigManager, "load", classmethod(lambda cls, _p: cfg))

    class _OutcomeAdapter:
        def __init__(self, stage_name: str):
            self.stage_name = stage_name

        def execute(self, _c, _a, mock=False):
            if mode == "skip":
                return StageResult(name=self.stage_name, state=StageState.SKIPPED, exit_code=0)
            if mode == "partial_fail" and self.stage_name == "drc":
                return StageResult(name=self.stage_name, state=StageState.FAIL, exit_code=1, error_summary="drc fail")
            return StageResult(name=self.stage_name, state=StageState.PASS, exit_code=0)

    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: _OutcomeAdapter(s))
    if mode == "ext_fail":
        monkeypatch.setattr(
            MetricsCoordinator,
            "extract",
            lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("recoverable ext boom")),
        )

    rc = main(["run", "--config", str(sample_config_path), "--runs-dir", str(tmp_path), "--run-id", case_id])
    assert rc == expected_rc
    out = capsys.readouterr().out
    assert f"Status: {expected_backend}" in out
    assert f"Metrics Extraction: {expected_ext}" in out
    if expected_val is not None:
        assert f"Metrics Validation: {expected_val}" in out
    else:
        assert "Metrics Validation:" not in out

    wf = Manifest.load(tmp_path / cfg.design.name / case_id / "manifest.json")
    assert wf["status"] == expected_backend
    assert wf["metrics_extraction_status"] == expected_ext
    assert wf["metrics_validation_status"] == expected_val


def test_cp1_cli_run_dual_persistence_failure_exit_2(sample_config_path, tmp_path, monkeypatch, capsys):
    """E4-A09-F01: genuine dual canonical/workflow-save failure exits 2 and cleans owned .tmp."""
    from pathlib import Path

    from autosilix.config import ConfigManager, ToolBackend
    from autosilix.manifest import (
        METRICS_MANIFEST_FILENAME,
        METRICS_MANIFEST_TEMP_FILENAME,
        Manifest,
    )
    from autosilix.stages import StageResult, StageState

    cfg = ConfigManager.load(sample_config_path)
    cfg.toolchain.backend = ToolBackend.ORFS
    cfg.flow.stages = ["synthesis"]
    monkeypatch.setattr(ConfigManager, "load", classmethod(lambda cls, _p: cfg))

    class _PassAdapter:
        def execute(self, _c, _a, mock=False):
            return StageResult(name="synthesis", state=StageState.PASS, exit_code=0)

    orig_replace = Path.replace
    orig_save = Manifest.save

    def _fail_replace(self, target):
        if self.name == METRICS_MANIFEST_TEMP_FILENAME:
            raise OSError("sim canonical replace fail")
        return orig_replace(self, target)

    def _fail_save(self):
        if self.metrics_extraction_status == "FAILED":
            raise OSError("sim dual workflow save fail")
        return orig_save(self)

    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda _s, backend=None: _PassAdapter())
    monkeypatch.setattr(Path, "replace", _fail_replace)
    monkeypatch.setattr(Manifest, "save", _fail_save)

    rc = main(["run", "--config", str(sample_config_path), "--runs-dir", str(tmp_path), "--run-id", "cp1_dual_fail"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "[UNEXPECTED ERROR]" in err
    assert "sim dual workflow save fail" in err
    rd = tmp_path / cfg.design.name / "cp1_dual_fail"
    assert not (rd / METRICS_MANIFEST_TEMP_FILENAME).exists()
    assert not (rd / METRICS_MANIFEST_FILENAME).exists()
