"""End-to-end integration tests for complete implementation workflows."""

from autosilix.config import ConfigManager
from autosilix.manifest import Manifest
from autosilix.workflow import WorkflowEngine


def test_e2e_sequence_detector_mock_flow(sample_config, tmp_path):
    engine = WorkflowEngine(
        config=sample_config,
        run_id="e2e_test_seq",
        base_runs_dir=tmp_path,
        mock=True,
    )
    manifest = engine.run()
    assert manifest.status == "PASS"

    # Verify manifest on disk
    m_disk = Manifest.load(engine.artifacts.run_dir / "manifest.json")
    assert m_disk["status"] == "PASS"
    assert m_disk["design_name"] == "sequence_detector"

    # Verify all expected artifacts exist
    assert (engine.artifacts.run_dir / "netlists" / "synthesized.v").is_file()
    assert (engine.artifacts.run_dir / "reports" / "synthesis.rpt").is_file()
    assert (engine.artifacts.run_dir / "databases" / "routed.def").is_file()
    assert (engine.artifacts.run_dir / "layout" / "final.gds").is_file()

    # Verify metrics extracted
    metrics = m_disk["metrics"]
    assert "cell_area" in metrics
    assert "setup_slack" in metrics
    assert "wire_length" in metrics


def test_e2e_alu_accumulator_mock_flow(repo_root, tmp_path):
    alu_cfg_path = repo_root / "configs" / "designs" / "alu_accumulator.yaml"
    alu_cfg = ConfigManager.load(alu_cfg_path, workspace_root=repo_root)

    engine = WorkflowEngine(
        config=alu_cfg,
        run_id="e2e_test_alu",
        base_runs_dir=tmp_path,
        mock=True,
    )
    manifest = engine.run()
    assert manifest.status == "PASS"

    m_disk = Manifest.load(engine.artifacts.run_dir / "manifest.json")
    assert m_disk["design_name"] == "alu_accumulator"
    assert "cell_area" in m_disk["metrics"]


def test_e2e_offline_canonical_orfs_cli_pipeline(repo_root, sample_config_path, tmp_path, monkeypatch, capsys):
    """Genuine offline canonical ORFS pipeline through public CLI: run -> report -> compare -> status."""
    import json
    import shutil

    from autosilix.cli import main
    from autosilix.config import ToolBackend
    from autosilix.manifest import METRICS_MANIFEST_FILENAME
    from autosilix.stages import StageResult, StageState

    synth_fixtures = repo_root / "tests" / "fixtures" / "metrics" / "m1_3c_synth"
    cfg = ConfigManager.load(sample_config_path)
    cfg.toolchain.backend = ToolBackend.ORFS
    cfg.flow.stages = ["rtl_simulation", "synthesis"]
    monkeypatch.setattr(ConfigManager, "load", classmethod(lambda cls, _p: cfg))

    class _FixtureORFSAdapter:
        def __init__(self, stage_name: str):
            self.stage_name = stage_name

        def execute(self, _cfg, artifacts, mock=False):
            if self.stage_name == "synthesis":
                rdir = artifacts.run_dir / "reports"
                rdir.mkdir(parents=True, exist_ok=True)
                for fn in ("1_synth.json", "synth_stat.txt", "1_2_yosys.log"):
                    shutil.copy2(synth_fixtures / fn, rdir / fn)
            return StageResult(name=self.stage_name, state=StageState.PASS, exit_code=0)

    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: _FixtureORFSAdapter(s))

    # 1. Public CLI run
    rc_run = main(["run", "--config", str(sample_config_path), "--runs-dir", str(tmp_path), "--run-id", "e2e_canon"])
    assert rc_run == 0
    run_out = capsys.readouterr().out
    assert "Status: PASS" in run_out
    assert "Requested Endpoint: synthesis" in run_out
    assert "Metrics Extraction: SUCCESS" in run_out
    assert "Metrics Validation: PASSED" in run_out
    assert f"Metrics Manifest: {METRICS_MANIFEST_FILENAME}" in run_out

    run_dir = tmp_path / cfg.design.name / "e2e_canon"
    wf_path = run_dir / "manifest.json"
    mm_path = run_dir / METRICS_MANIFEST_FILENAME
    assert wf_path.is_file()
    assert mm_path.is_file()
    wf_data = Manifest.load(wf_path)
    assert wf_data["metrics"] == {}
    mm_loaded = Manifest.load_metrics_manifest(wf_path)
    assert mm_loaded is not None
    assert mm_loaded.metadata.get("orfs_provenance_status") == "unknown"
    comb = mm_loaded.metrics["combinational_cell_count"]
    assert comb.value == 187
    assert comb.unit == "count"
    assert comb.status.value == "CALCULATED"

    assert (run_dir / "reports" / "summary.md").is_file()
    assert (run_dir / "metrics" / "summary.json").is_file()
    assert (run_dir / "metrics" / "metrics.csv").is_file()

    # Explicit strict provenance verification (E4-A09-F01)
    import os

    from autosilix.metrics import MetricsExtractor
    from autosilix.metrics.registry import MetricsCoordinator, verify_provenance_hash

    assert verify_provenance_hash(mm_loaded, relative_to=run_dir, strict_version=True) == "VERIFIED"

    orig_mm_bytes = mm_path.read_bytes()
    orig_mm_mtime = os.stat(mm_path).st_mtime_ns

    # Guard consumer commands against any re-extraction (E4-A09-F01)
    monkeypatch.setattr(
        MetricsCoordinator,
        "extract",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("Consumer must not re-extract canonical metrics")),
    )
    monkeypatch.setattr(
        MetricsExtractor,
        "extract_all",
        classmethod(lambda cls, *_a, **_kw: (_ for _ in ()).throw(AssertionError("Consumer must not run legacy extraction"))),
    )

    # 2. Public CLI report across all 3 formats (E4-F01)
    for fmt in ("markdown", "json", "csv"):
        rc_rep = main(["report", "--run-id", "e2e_canon", "--runs-dir", str(tmp_path), "--format", fmt])
        assert rc_rep == 0
        rep_out = capsys.readouterr().out
        assert "combinational_cell_count" in rep_out
        if fmt == "json":
            js = json.loads(rep_out)
            assert js["metrics"]["combinational_cell_count"]["value"] == 187

    # 3. Public CLI compare (self-compare v2/v2)
    rc_cmp = main(["compare", "--runs", "e2e_canon", "e2e_canon", "--runs-dir", str(tmp_path), "--format", "csv"])
    assert rc_cmp == 0
    assert "combinational_cell_count" in capsys.readouterr().out

    # 4. Public CLI status (Option A metadata-only)
    rc_stat = main(["status", "--run-id", "e2e_canon", "--runs-dir", str(tmp_path)])
    assert rc_stat == 0
    stat_out = capsys.readouterr().out
    assert "Metrics Extraction : SUCCESS" in stat_out
    assert "Metrics Validation : PASSED" in stat_out

    # Canonical evidence bytes and mtime remained completely untouched by read-only consumer commands
    assert mm_path.read_bytes() == orig_mm_bytes
    assert os.stat(mm_path).st_mtime_ns == orig_mm_mtime
