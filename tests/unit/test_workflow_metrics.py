"""Unit tests for M1.4e.3 WorkflowEngine metrics integration."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from autosilix.adapters import SimulatorAdapter, get_adapter_for_stage
from autosilix.config import ToolBackend
from autosilix.exceptions import ManifestError, ValidationError
from autosilix.manifest import METRICS_MANIFEST_FILENAME, METRICS_MANIFEST_TEMP_FILENAME, Manifest
from autosilix.metrics import MetricsExtractor
from autosilix.metrics.definitions import CanonicalStage, CornerMode, ExtractionContext
from autosilix.metrics.models import (
    MeasurementStatus,
    MetricCategory,
    MetricValue,
    RunMetricsManifest,
)
from autosilix.metrics.registry import (
    CANONICAL_HASH_VERSION,
    MetricsCoordinator,
    compute_canonical_provenance_hash,
)
from autosilix.report import ReportGenerator
from autosilix.stages import StageResult, StageState
from autosilix.workflow import WorkflowEngine


def _make_config(sample_config, *, backend: ToolBackend, stages: list[str] | None = None, fail_fast: bool = False):
    cfg = copy.deepcopy(sample_config)
    cfg.toolchain.backend = backend
    cfg.flow.fail_fast = fail_fast
    if stages is not None:
        cfg.flow.stages = list(stages)
    return cfg


def _make_adapter(outcome_map: dict[str, StageState] | None = None, default_state: StageState = StageState.PASS, on_execute=None):
    class _FakeAdapter:
        def __init__(self, stage_name: str):
            self.stage_name = stage_name

        def execute(self, config, artifacts, mock: bool = False) -> StageResult:
            if on_execute is not None:
                on_execute(self.stage_name, mock)
            st = (outcome_map or {}).get(self.stage_name, default_state)
            return StageResult(
                name=self.stage_name,
                state=st,
                exit_code=0 if st == StageState.PASS else 1,
                error_summary=None if st == StageState.PASS else f"simulated {st.value}",
            )

    return _FakeAdapter


def _build_valid_mm(
    run_dir: Path,
    *,
    run_id: str,
    design_name: str,
    platform: str = "sky130hd",
    stage: str = "synthesis",
    validation_status: str = "PASSED",
) -> RunMetricsManifest:
    mm = RunMetricsManifest(
        schema_version="2.0.0",
        design_name=design_name,
        run_id=run_id,
        platform=platform,
        stage=stage,
        tool_backend="orfs",
        provenance_hash=None,
        source_file_hashes={"reports/synthesis.rpt": "a" * 64},
        metrics={
            "cell_area": MetricValue(
                name="cell_area",
                category=MetricCategory.AREA,
                value=100.0,
                unit="um^2",
                status=MeasurementStatus.TOOL_REPORTED,
                stage=stage,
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


# ---------------------------------------------------------------------------
# A. Routing and execution mode (all 8 backend/mock combinations)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("backend", "explicit_mock", "expected_eff_mock", "expected_factory_backend", "expected_branch"),
    [
        (ToolBackend.ORFS, False, False, "orfs", "canonical"),
        (ToolBackend.ORFS, True, True, None, "legacy"),
        (ToolBackend.OPENROAD, False, False, None, "legacy"),
        (ToolBackend.OPENROAD, True, True, None, "legacy"),
        (ToolBackend.YOSYS, False, False, None, "legacy"),
        (ToolBackend.YOSYS, True, True, None, "legacy"),
        (ToolBackend.MOCK, False, True, None, "legacy"),
        (ToolBackend.MOCK, True, True, None, "legacy"),
    ],
)
def test_routing_matrix_all_eight_combinations(
    sample_config,
    tmp_path,
    monkeypatch,
    backend,
    explicit_mock,
    expected_eff_mock,
    expected_factory_backend,
    expected_branch,
):
    cfg = _make_config(sample_config, backend=backend, stages=["synthesis"])
    factory_calls: list[tuple[str, str | None]] = []
    exec_mocks: list[bool] = []
    legacy_calls = 0
    canon_calls = 0

    FakeAdapter = _make_adapter(on_execute=lambda _s, m: exec_mocks.append(m))

    def _fake_factory(stage_name: str, backend: str | None = None):
        factory_calls.append((stage_name, backend))
        return FakeAdapter(stage_name)

    def _spy_legacy(run_dir: Path):
        nonlocal legacy_calls
        legacy_calls += 1
        return {"cell_area": {"value": 42.0, "unit": "um^2", "stage": "synthesis", "source_file": "r.rpt"}}

    orig_extract = MetricsCoordinator.extract

    def _spy_canon(self, run_dir, context, *, design_name, run_id, platform="", **kw):
        nonlocal canon_calls
        canon_calls += 1
        return orig_extract(
            self, run_dir, context, design_name=design_name, run_id=run_id, platform=platform, **kw
        )

    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", _fake_factory)
    monkeypatch.setattr(MetricsExtractor, "extract_all", classmethod(lambda cls, rd: _spy_legacy(rd)))
    monkeypatch.setattr(MetricsCoordinator, "extract", _spy_canon)

    engine = WorkflowEngine(
        config=cfg,
        run_id=f"route_{backend.value}_{explicit_mock}",
        base_runs_dir=tmp_path,
        mock=explicit_mock,
    )
    manifest = engine.run()

    assert factory_calls == [("synthesis", expected_factory_backend)]
    assert exec_mocks == [expected_eff_mock]
    assert manifest.status == "PASS"
    assert manifest.requested_workflow_endpoint == "synthesis"

    if expected_branch == "canonical":
        assert canon_calls == 1
        assert legacy_calls == 0
        assert manifest.metrics_extraction_status == "SUCCESS"
        assert manifest.metrics == {}
        assert manifest.metrics_manifest_path == METRICS_MANIFEST_FILENAME
        assert Manifest.load_metrics_manifest(manifest.manifest_path) is not None
    else:
        assert legacy_calls == 1
        assert canon_calls == 0
        assert manifest.metrics_extraction_status == "LEGACY"
        assert manifest.metrics_validation_status is None
        assert manifest.metrics_manifest_path is None
        assert "cell_area" in manifest.metrics


def test_real_simulator_adapter_factory_routing(sample_config, tmp_path, monkeypatch):
    """Real adapter factory returns SimulatorAdapter for rtl_simulation under ORFS and legacy."""
    real_orfs_sim = get_adapter_for_stage("rtl_simulation", backend="orfs")
    real_legacy_sim = get_adapter_for_stage("rtl_simulation", backend=None)
    assert isinstance(real_orfs_sim, SimulatorAdapter)
    assert isinstance(real_legacy_sim, SimulatorAdapter)

    seen_mock: list[bool] = []
    monkeypatch.setattr(
        SimulatorAdapter,
        "execute",
        lambda self, cfg, artifacts, mock=False: (
            seen_mock.append(mock) or StageResult(name="rtl_simulation", state=StageState.PASS, exit_code=0)
        ),
    )
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["rtl_simulation"])
    engine = WorkflowEngine(config=cfg, run_id="sim_orfs", base_runs_dir=tmp_path, mock=False)
    manifest = engine.run()
    assert seen_mock == [False]
    assert manifest.status == "PASS"
    assert manifest.metrics_extraction_status == "SUCCESS"


# ---------------------------------------------------------------------------
# B. Stage, endpoint, empty-plan, and DAG semantics
# ---------------------------------------------------------------------------


def test_pass_only_context_noncontiguous_dag_diagnostics_and_endpoints(sample_config, tmp_path, monkeypatch):
    cfg = _make_config(
        sample_config,
        backend=ToolBackend.ORFS,
        stages=["rtl_simulation", "synthesis", "power_planning", "placement", "drc"],
        fail_fast=False,
    )
    outcomes = {
        "rtl_simulation": StageState.UNSUPPORTED,
        "synthesis": StageState.PASS,
        "power_planning": StageState.UNSUPPORTED,
        "placement": StageState.PASS,
        "drc": StageState.FAIL,
    }
    FakeAdapter = _make_adapter(outcome_map=outcomes)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakeAdapter(s))

    captured_contexts: list[ExtractionContext] = []
    orig_extract = MetricsCoordinator.extract

    def _spy_extract(self, run_dir, context, *, design_name, run_id, platform="", **kw):
        captured_contexts.append(context)
        return orig_extract(
            self, run_dir, context, design_name=design_name, run_id=run_id, platform=platform, **kw
        )

    monkeypatch.setattr(MetricsCoordinator, "extract", _spy_extract)

    engine = WorkflowEngine(config=cfg, run_id="noncontig", base_runs_dir=tmp_path, mock=False)
    manifest = engine.run()

    assert manifest.requested_workflow_endpoint == "drc"
    assert manifest.status == "FAIL"
    assert len(captured_contexts) == 1
    ctx = captured_contexts[0]
    assert ctx.requested_stage == CanonicalStage.PLACEMENT
    assert ctx.executed_stages == (CanonicalStage.SYNTHESIS, CanonicalStage.PLACEMENT)
    assert ctx.strict_dag is False
    assert ctx.orfs_commit is None
    assert ctx.corner_mode == CornerMode.SINGLE
    assert ctx.corner is None
    assert any(d.code == "STAGE-DAG-01" for d in ctx.dag_diagnostics)
    assert manifest.metrics_extraction_status == "SUCCESS"
    mm = Manifest.load_metrics_manifest(manifest.manifest_path)
    assert mm is not None
    assert mm.metadata.get("orfs_provenance_status") == "unknown"


def test_empty_all_skipped_all_unsupported_and_zero_pass_outcomes(sample_config, tmp_path, monkeypatch):
    coord_calls = 0

    def _forbid_coord(*_a, **_kw):
        nonlocal coord_calls
        coord_calls += 1
        raise AssertionError("Coordinator must not be invoked when zero canonical stages passed")

    monkeypatch.setattr(MetricsCoordinator, "extract", _forbid_coord)

    # 1. Empty canonical execution plan -> FAIL / SKIPPED / endpoint=None
    cfg_empty = _make_config(sample_config, backend=ToolBackend.ORFS, stages=[])
    m_empty = WorkflowEngine(config=cfg_empty, run_id="empty_canon", base_runs_dir=tmp_path, mock=False).run()
    assert m_empty.status == "FAIL"
    assert m_empty.requested_workflow_endpoint is None
    assert m_empty.metrics_extraction_status == "SKIPPED"
    assert m_empty.metrics_validation_status is None
    assert m_empty.metrics_manifest_path is None
    assert not (m_empty.run_dir / METRICS_MANIFEST_FILENAME).exists()

    # 2. All SKIPPED -> PASS (existing Manifest.finalize) / SKIPPED
    FakeSkip = _make_adapter(default_state=StageState.SKIPPED)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakeSkip(s))
    cfg_skip = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    m_skip = WorkflowEngine(config=cfg_skip, run_id="all_skip", base_runs_dir=tmp_path, mock=False).run()
    assert m_skip.status == "PASS"
    assert m_skip.requested_workflow_endpoint == "synthesis"
    assert m_skip.metrics_extraction_status == "SKIPPED"
    assert m_skip.metrics_validation_status is None

    # 3. All UNSUPPORTED -> PASS (existing Manifest.finalize) / SKIPPED + warning
    FakeUnsup = _make_adapter(default_state=StageState.UNSUPPORTED)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakeUnsup(s))
    cfg_unsup = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["drc"])
    m_unsup = WorkflowEngine(config=cfg_unsup, run_id="all_unsup", base_runs_dir=tmp_path, mock=False).run()
    assert m_unsup.status == "PASS"
    assert m_unsup.metrics_extraction_status == "SKIPPED"
    assert any("UNSUPPORTED" in w for w in m_unsup.warnings)

    # 4. FAIL with zero PASS -> FAIL / SKIPPED
    FakeFail = _make_adapter(default_state=StageState.FAIL)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakeFail(s))
    cfg_fail = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["rtl_simulation", "synthesis"], fail_fast=True)
    m_fail = WorkflowEngine(config=cfg_fail, run_id="fail_zero_pass", base_runs_dir=tmp_path, mock=False).run()
    assert m_fail.status == "FAIL"
    assert m_fail.stages["rtl_simulation"].state == StageState.FAIL
    assert m_fail.stages["synthesis"].state == StageState.SKIPPED
    assert m_fail.metrics_extraction_status == "SKIPPED"
    assert coord_calls == 0


def test_empty_legacy_execution_preserves_legacy_lifecycle(sample_config, tmp_path, monkeypatch):
    """E3-S01: empty legacy execution preserves existing legacy extraction lifecycle."""
    legacy_calls = 0

    def _spy_legacy(run_dir: Path):
        nonlocal legacy_calls
        legacy_calls += 1
        return {}

    monkeypatch.setattr(MetricsExtractor, "extract_all", classmethod(lambda cls, rd: _spy_legacy(rd)))
    cfg = _make_config(sample_config, backend=ToolBackend.MOCK, stages=[])
    manifest = WorkflowEngine(config=cfg, run_id="empty_legacy", base_runs_dir=tmp_path, mock=False).run()
    assert legacy_calls == 1
    assert manifest.status == "FAIL"
    assert manifest.requested_workflow_endpoint is None
    assert manifest.metrics_extraction_status == "LEGACY"
    assert manifest.metrics == {}
    assert manifest.metrics_manifest_path is None


def test_invalid_stage_in_execution_plan_raises_validation_error(sample_config, tmp_path):
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    engine = WorkflowEngine(config=cfg, run_id="bad_stage", base_runs_dir=tmp_path, mock=False)
    engine.stages_to_run = ["not_a_real_stage"]
    with pytest.raises(ValidationError):
        engine.run()


def test_constructor_filters_unknown_selected_stages(sample_config, tmp_path):
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    engine = WorkflowEngine(
        config=cfg,
        run_id="filter_unknown",
        base_runs_dir=tmp_path,
        mock=False,
        selected_stages=["synthesis", "unknown_stage"],
    )
    assert engine.stages_to_run == ["synthesis"]


# ---------------------------------------------------------------------------
# C. Extraction failures, invalid returns, and empty artifact pool
# ---------------------------------------------------------------------------


def test_legacy_extraction_failure_records_failed_and_clears_metrics(sample_config, tmp_path, monkeypatch):
    FakePass = _make_adapter(default_state=StageState.PASS)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakePass(s))
    monkeypatch.setattr(
        MetricsExtractor,
        "extract_all",
        classmethod(lambda cls, rd: (_ for _ in ()).throw(RuntimeError("boom legacy"))),
    )
    cfg = _make_config(sample_config, backend=ToolBackend.MOCK, stages=["synthesis"])
    manifest = WorkflowEngine(config=cfg, run_id="leg_fail", base_runs_dir=tmp_path, mock=True).run()
    assert manifest.status == "PASS"
    assert manifest.metrics_extraction_status == "FAILED"
    assert manifest.metrics == {}
    assert manifest.metrics_manifest_path is None
    assert any("boom legacy" in e for e in manifest.errors)


@pytest.mark.parametrize("failure_mode", ["context", "ctor", "extract", "return_none", "return_wrong_type"])
def test_canonical_extraction_and_invalid_return_failures_never_fallback(
    sample_config, tmp_path, monkeypatch, failure_mode
):
    FakePass = _make_adapter(default_state=StageState.PASS)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakePass(s))

    legacy_called = False

    def _forbid_legacy(run_dir: Path):
        nonlocal legacy_called
        legacy_called = True
        raise AssertionError("Legacy fallback must never run after canonical failure")

    monkeypatch.setattr(MetricsExtractor, "extract_all", classmethod(lambda cls, rd: _forbid_legacy(rd)))

    if failure_mode == "context":
        monkeypatch.setattr(
            "autosilix.workflow.ExtractionContext",
            lambda **_kw: (_ for _ in ()).throw(ValidationError("bad ctx")),
        )
    elif failure_mode == "ctor":
        monkeypatch.setattr(
            "autosilix.workflow.MetricsCoordinator",
            lambda: (_ for _ in ()).throw(RuntimeError("bad ctor")),
        )
    elif failure_mode == "extract":
        monkeypatch.setattr(
            MetricsCoordinator,
            "extract",
            lambda self, *_a, **_kw: (_ for _ in ()).throw(RuntimeError("bad extract")),
        )
    elif failure_mode == "return_none":
        monkeypatch.setattr(MetricsCoordinator, "extract", lambda self, *_a, **_kw: None)
    elif failure_mode == "return_wrong_type":
        monkeypatch.setattr(MetricsCoordinator, "extract", lambda self, *_a, **_kw: {"not": "manifest"})

    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    manifest = WorkflowEngine(config=cfg, run_id=f"cf_{failure_mode}", base_runs_dir=tmp_path, mock=False).run()

    assert legacy_called is False
    assert manifest.status == "PASS"
    assert manifest.metrics_extraction_status == "FAILED"
    assert manifest.metrics_validation_status is None
    assert manifest.metrics_manifest_path is None
    assert manifest.metrics == {}
    assert manifest.errors


def test_genuine_empty_artifact_pool_and_report_consumer_integration(sample_config, tmp_path, monkeypatch):
    """Genuine offline coordinator extraction on empty run_dir + real Manifest + ReportGenerator."""
    FakePass = _make_adapter(default_state=StageState.PASS)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakePass(s))
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["rtl_simulation"])
    manifest = WorkflowEngine(config=cfg, run_id="empty_pool_real", base_runs_dir=tmp_path, mock=False).run()

    assert manifest.status == "PASS"
    assert manifest.metrics_extraction_status == "SUCCESS"
    assert manifest.metrics_validation_status == "PASSED"
    assert manifest.metrics == {}
    loaded = Manifest.load_metrics_manifest(manifest.manifest_path)
    assert loaded is not None
    assert loaded.metadata.get("orfs_provenance_status") == "unknown"
    sel_diags = loaded.metadata.get("selection_diagnostics", [])
    assert not any(d.get("code") == "SEL-ALL-UNAVAILABLE-01" for d in sel_diags)

    paths = ReportGenerator.save_all_reports_from_manifest(manifest.manifest_path)
    assert all(p.is_file() for p in paths.values())


# ---------------------------------------------------------------------------
# D. Persistence, precondition rejection, orphan, and dual-failure precedence
# ---------------------------------------------------------------------------


def test_canonical_success_with_failed_validation(sample_config, tmp_path, monkeypatch):
    FakePass = _make_adapter(default_state=StageState.PASS)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakePass(s))
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])

    def _fake_extract(self, run_dir, context, *, design_name, run_id, platform="", **kw):
        return _build_valid_mm(
            Path(run_dir),
            run_id=run_id,
            design_name=design_name,
            platform=platform,
            validation_status="FAILED",
        )

    monkeypatch.setattr(MetricsCoordinator, "extract", _fake_extract)
    manifest = WorkflowEngine(config=cfg, run_id="val_failed", base_runs_dir=tmp_path, mock=False).run()

    assert manifest.status == "PASS"
    assert manifest.metrics_extraction_status == "SUCCESS"
    assert manifest.metrics_validation_status == "FAILED"
    assert manifest.metrics_manifest_path == METRICS_MANIFEST_FILENAME
    assert manifest.metrics == {}
    assert any("validation returned FAILED" in w for w in manifest.warnings)


def test_recoverable_canonical_persistence_failure(sample_config, tmp_path, monkeypatch):
    FakePass = _make_adapter(default_state=StageState.PASS)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakePass(s))
    monkeypatch.setattr(
        Path,
        "replace",
        lambda self, target: (_ for _ in ()).throw(OSError("sim replace fail"))
        if self.name == METRICS_MANIFEST_TEMP_FILENAME
        else _ORIG_REPLACE(self, target),
    )
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    manifest = WorkflowEngine(config=cfg, run_id="recov_persist", base_runs_dir=tmp_path, mock=False).run()

    assert manifest.status == "PASS"
    assert manifest.metrics_extraction_status == "FAILED"
    assert manifest.metrics_manifest_path is None
    assert manifest.metrics == {}
    assert not (manifest.run_dir / METRICS_MANIFEST_TEMP_FILENAME).exists()
    assert not (manifest.run_dir / METRICS_MANIFEST_FILENAME).exists()


_ORIG_REPLACE = Path.replace


@pytest.mark.parametrize("existing_name", [METRICS_MANIFEST_FILENAME, METRICS_MANIFEST_TEMP_FILENAME])
def test_preexisting_evidence_precondition_propagates_and_does_not_finalize(
    sample_config, tmp_path, monkeypatch, existing_name
):
    sentinel = b"EXISTING_PROTECTED_EVIDENCE"

    def _plant_evidence(stage_name, cfg, artifacts, mock=False):
        (artifacts.run_dir / existing_name).write_bytes(sentinel)
        return StageResult(name=stage_name, state=StageState.PASS, exit_code=0)

    class _PlantAdapter:
        def __init__(self, stage_name: str):
            self.stage_name = stage_name

        def execute(self, cfg, artifacts, mock=False):
            return _plant_evidence(self.stage_name, cfg, artifacts, mock=mock)

    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: _PlantAdapter(s))
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    engine = WorkflowEngine(config=cfg, run_id=f"preexist_{existing_name}", base_runs_dir=tmp_path, mock=False)

    with pytest.raises(ManifestError):
        engine.run()

    assert engine.manifest is not None
    assert engine.manifest.status == "RUNNING"  # must NOT finalize after fatal precondition rejection
    assert (engine.artifacts.run_dir / existing_name).read_bytes() == sentinel


def test_preexisting_failed_state_does_not_mask_fatal_precondition_rejection(sample_config, tmp_path, monkeypatch):
    """E3-S03: pre-existing FAILED status must not cause a precondition ManifestError to be swallowed."""
    sentinel = b"PROTECTED_DEST"

    class _MutateAdapter:
        def __init__(self, stage_name: str):
            self.stage_name = stage_name

        def execute(self, cfg, artifacts, mock=False):
            (artifacts.run_dir / METRICS_MANIFEST_FILENAME).write_bytes(sentinel)
            return StageResult(name=self.stage_name, state=StageState.PASS, exit_code=0)

    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: _MutateAdapter(s))
    orig_extract = MetricsCoordinator.extract

    def _extract_after_failed(self, run_dir, context, *, design_name, run_id, platform="", **kw):
        engine.manifest.set_metrics_outcome("FAILED")
        return orig_extract(
            self, run_dir, context, design_name=design_name, run_id=run_id, platform=platform, **kw
        )

    monkeypatch.setattr(MetricsCoordinator, "extract", _extract_after_failed)
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    engine = WorkflowEngine(config=cfg, run_id="prefailed_mask", base_runs_dir=tmp_path, mock=False)

    with pytest.raises(ManifestError):
        engine.run()

    assert engine.manifest is not None
    assert engine.manifest.status == "RUNNING"
    assert (engine.artifacts.run_dir / METRICS_MANIFEST_FILENAME).read_bytes() == sentinel


def test_post_canonical_workflow_save_oserror_propagates_and_preserves_orphan(sample_config, tmp_path, monkeypatch):
    FakePass = _make_adapter(default_state=StageState.PASS)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakePass(s))
    orig_save = Manifest.save

    def _fail_after_canon(self):
        if (self.run_dir / METRICS_MANIFEST_FILENAME).is_file():
            raise OSError("disk full after canonical replace")
        return orig_save(self)

    monkeypatch.setattr(Manifest, "save", _fail_after_canon)
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    engine = WorkflowEngine(config=cfg, run_id="post_canon_save_err", base_runs_dir=tmp_path, mock=False)

    with pytest.raises(OSError, match="disk full after canonical replace"):
        engine.run()

    assert (engine.artifacts.run_dir / METRICS_MANIFEST_FILENAME).is_file()


def test_dual_failure_propagates_workflow_save_oserror_chained(sample_config, tmp_path, monkeypatch):
    FakePass = _make_adapter(default_state=StageState.PASS)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakePass(s))
    orig_save = Manifest.save

    def _fail_on_failed_save(self):
        if self.metrics_extraction_status == "FAILED":
            raise OSError("workflow save failed during dual failure")
        return orig_save(self)

    monkeypatch.setattr(
        Path,
        "replace",
        lambda self, target: (_ for _ in ()).throw(OSError("canonical replace failed"))
        if self.name == METRICS_MANIFEST_TEMP_FILENAME
        else _ORIG_REPLACE(self, target),
    )
    monkeypatch.setattr(Manifest, "save", _fail_on_failed_save)
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    engine = WorkflowEngine(config=cfg, run_id="dual_fail", base_runs_dir=tmp_path, mock=False)

    with pytest.raises(OSError, match="workflow save failed during dual failure") as exc_info:
        engine.run()
    assert exc_info.value.__cause__ is not None


def test_save_oserror_during_set_metrics_outcome_and_finalize_propagates(sample_config, tmp_path, monkeypatch):
    FakeSkip = _make_adapter(default_state=StageState.SKIPPED)
    monkeypatch.setattr("autosilix.workflow.get_adapter_for_stage", lambda s, backend=None: FakeSkip(s))
    orig_save = Manifest.save

    def _fail_outcome_save(self):
        if self.metrics_extraction_status == "SKIPPED":
            raise OSError("outcome save failed")
        return orig_save(self)

    monkeypatch.setattr(Manifest, "save", _fail_outcome_save)
    cfg = _make_config(sample_config, backend=ToolBackend.ORFS, stages=["synthesis"])
    with pytest.raises(OSError, match="outcome save failed"):
        WorkflowEngine(config=cfg, run_id="outcome_save_err", base_runs_dir=tmp_path, mock=False).run()

    monkeypatch.setattr(Manifest, "save", orig_save)
    monkeypatch.setattr(
        Manifest,
        "finalize",
        lambda self, final_status=None: (_ for _ in ()).throw(OSError("finalize save failed")),
    )
    with pytest.raises(OSError, match="finalize save failed"):
        WorkflowEngine(config=cfg, run_id="finalize_save_err", base_runs_dir=tmp_path, mock=False).run()


# ---------------------------------------------------------------------------
# E. Compatibility
# ---------------------------------------------------------------------------


def test_existing_mock_return_contract_and_legacy_keys(sample_config, tmp_path):
    engine = WorkflowEngine(config=sample_config, run_id="compat_mock", base_runs_dir=tmp_path, mock=True)
    manifest = engine.run()
    assert isinstance(manifest, Manifest)
    assert manifest.status == "PASS"
    assert manifest.metrics_extraction_status == "LEGACY"
    assert manifest.metrics_validation_status is None
    assert manifest.metrics_manifest_path is None
    assert "cell_area" in manifest.metrics
    assert "setup_slack" in manifest.metrics
    assert "wire_length" in manifest.metrics
