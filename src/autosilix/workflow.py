"""Stage-oriented workflow engine with dependency enforcement and manifest tracking."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from autosilix.adapters import get_adapter_for_stage
from autosilix.artifacts import ArtifactManager
from autosilix.config import ToolBackend
from autosilix.exceptions import ManifestError
from autosilix.manifest import Manifest
from autosilix.metrics import MetricsExtractor
from autosilix.metrics.definitions import (
    CanonicalStage,
    CornerMode,
    ExtractionContext,
    parse_canonical_stage,
)
from autosilix.metrics.models import RunMetricsManifest
from autosilix.metrics.registry import MetricsCoordinator
from autosilix.stages import STAGE_DEPENDENCIES, STAGE_ORDER, StageResult, StageState

if TYPE_CHECKING:
    from autosilix.config import AutoSilixConfig

logger = logging.getLogger("autosilix.workflow")


class WorkflowEngine:
    """Orchestrates end-to-end execution of digital implementation flows."""

    def __init__(
        self,
        config: AutoSilixConfig,
        run_id: str | None = None,
        base_runs_dir: str | Path = "runs",
        mock: bool = False,
        selected_stages: list[str] | None = None,
    ) -> None:
        self.config = config
        self.mock = mock
        self.artifacts = ArtifactManager(
            design_name=config.design.name,
            run_id=run_id,
            base_runs_dir=base_runs_dir,
        )

        # Determine stages to execute
        all_stages = config.flow.stages
        if selected_stages:
            # Maintain standard topological order
            self.stages_to_run = [s for s in STAGE_ORDER if s in selected_stages and s in all_stages]
        else:
            self.stages_to_run = [s for s in STAGE_ORDER if s in all_stages]

        self.manifest: Manifest | None = None

    def run(self) -> Manifest:
        """Execute the configured workflow."""
        backend = self.config.toolchain.backend
        effective_mock = self.mock or backend == ToolBackend.MOCK
        use_canonical = (not effective_mock) and (backend == ToolBackend.ORFS)
        adapter_backend = "orfs" if use_canonical else None

        # Validate every actual execution-plan stage through the frozen canonical parser (OD-E01)
        canonical_stage_map = {s: parse_canonical_stage(s) for s in self.stages_to_run}

        # 1. Initialize run directory and snapshot config
        run_dir = self.artifacts.initialize_run_dir()
        self.artifacts.snapshot_config(self.config.raw_dict)

        # 2. Initialize manifest and record original requested workflow endpoint
        self.manifest = Manifest(
            run_id=self.artifacts.run_id,
            design_name=self.config.design.name,
            config_hash=self.config.config_hash,
            run_dir=run_dir,
        )
        self.manifest.set_status("RUNNING")
        self.manifest.set_requested_workflow_endpoint(
            self.stages_to_run[-1] if self.stages_to_run else None
        )

        failed_stages: set[str] = set()
        completed_stages: set[str] = set()
        passed_canonical_stages: list[CanonicalStage] = []

        for stage_name in self.stages_to_run:
            # Check prerequisites
            prereqs = STAGE_DEPENDENCIES.get(stage_name, [])
            unsatisfied = [p for p in prereqs if p in self.stages_to_run and p not in completed_stages]

            if unsatisfied or (self.config.flow.fail_fast and failed_stages):
                # Skip this stage
                res = StageResult(
                    name=stage_name,
                    state=StageState.SKIPPED,
                    error_summary=f"Skipped due to unsatisfied prerequisite(s): {unsatisfied}" if unsatisfied else "Skipped due to prior stage failure",
                )
                self.manifest.update_stage(res)
                continue

            # Execute stage via adapter
            try:
                adapter = get_adapter_for_stage(stage_name, backend=adapter_backend)
                res = adapter.execute(self.config, self.artifacts, mock=effective_mock)
            except Exception as e:
                res = StageResult(
                    name=stage_name,
                    state=StageState.FAIL,
                    error_summary=f"Stage execution exception: {e}",
                    exit_code=1,
                )

            self.manifest.update_stage(res)

            if res.state == StageState.PASS:
                completed_stages.add(stage_name)
                passed_canonical_stages.append(canonical_stage_map[stage_name])
            elif res.state in (StageState.SKIPPED, StageState.UNSUPPORTED):
                # SKIPPED: stage was bypassed due to failed prerequisite or fail-fast.
                # UNSUPPORTED: required tool not installed on this host (e.g. KLayout, Magic).
                # Both satisfy dependency checks so optional verification stages (DRC, LVS)
                # do not block downstream reporting. Strictly required stages must return FAIL.
                completed_stages.add(stage_name)
                if res.state == StageState.UNSUPPORTED:
                    self.manifest.record_warning(
                        f"Stage '{stage_name}' marked UNSUPPORTED: {res.error_summary}"
                    )
            else:
                failed_stages.add(stage_name)
                self.manifest.record_error(f"Stage '{stage_name}' failed: {res.error_summary}")
                if self.config.flow.fail_fast:
                    logger.warning(f"Fail-fast enabled; aborting after failure in stage '{stage_name}'")

        # 3. Mutually exclusive metrics extraction
        if not use_canonical:
            try:
                metrics = MetricsExtractor.extract_all(self.artifacts.run_dir)
            except Exception as e:
                self.manifest.set_metrics_outcome("FAILED")
                self.manifest.record_error(f"Legacy metrics extraction failed: {e}")
            else:
                self.manifest.set_metrics(metrics)
                self.manifest.set_metrics_outcome("LEGACY")
        elif not passed_canonical_stages:
            self.manifest.set_metrics_outcome("SKIPPED")
        else:
            try:
                context = ExtractionContext(
                    requested_stage=passed_canonical_stages[-1],
                    tool_backend=backend.value,
                    orfs_commit=None,
                    executed_stages=tuple(passed_canonical_stages),
                    strict_dag=False,
                    corner_mode=CornerMode.SINGLE,
                    corner=None,
                )
                coordinator = MetricsCoordinator()
                metrics_manifest = coordinator.extract(
                    run_dir=self.artifacts.run_dir,
                    context=context,
                    design_name=self.config.design.name,
                    run_id=self.artifacts.run_id,
                    platform=self.config.platform.name,
                )
            except Exception as e:
                self.manifest.set_metrics_outcome("FAILED")
                self.manifest.record_error(f"Canonical metrics extraction failed: {e}")
            else:
                if not isinstance(metrics_manifest, RunMetricsManifest):
                    self.manifest.set_metrics_outcome("FAILED")
                    self.manifest.record_error(
                        "Canonical metrics coordinator returned invalid type: "
                        f"{type(metrics_manifest).__name__}"
                    )
                else:
                    pre_status = self.manifest.metrics_extraction_status
                    pre_error_count = len(self.manifest.errors)
                    try:
                        self.manifest.persist_metrics_manifest(metrics_manifest)
                    except ManifestError as e:
                        if (
                            pre_status != "FAILED"
                            and self.manifest.metrics_extraction_status == "FAILED"
                            and len(self.manifest.errors) > pre_error_count
                        ):
                            logger.warning(f"Canonical metrics persistence failed: {e}")
                        else:
                            raise
                    else:
                        if metrics_manifest.metadata.get("validation_status") == "FAILED":
                            self.manifest.record_warning(
                                "Canonical metrics validation returned FAILED."
                            )

        # 4. Finalize manifest
        self.manifest.finalize()
        return self.manifest
