"""Manifest generation, persistence, provenance tracking, and schema validation."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from autosilix.exceptions import ManifestError
from autosilix.metrics.models import RunMetricsManifest
from autosilix.metrics.registry import UnsupportedHashVersionError, verify_provenance_hash
from autosilix.stages import StageResult, StageState
from autosilix.toolchain import ToolchainDetector

METRICS_MANIFEST_FILENAME = "metrics_manifest.json"
METRICS_MANIFEST_TEMP_FILENAME = "metrics_manifest.json.tmp"
VALID_METRICS_EXTRACTION_STATUSES = frozenset({"SUCCESS", "FAILED", "SKIPPED", "LEGACY"})


class Manifest:
    """Represents an AutoSilix run manifest recording full provenance and stage results."""

    SCHEMA_VERSION = "1.0.0"

    def __init__(
        self,
        run_id: str,
        design_name: str,
        config_hash: str,
        run_dir: Path,
        workspace_dir: str | Path | None = None,
    ) -> None:
        self.run_id = run_id
        self.design_name = design_name
        self.config_hash = config_hash
        self.run_dir = Path(run_dir).resolve()
        self.manifest_path = self.run_dir / "manifest.json"

        self.status = "PENDING"
        self.start_time: str = datetime.now(timezone.utc).isoformat()
        self.end_time: str | None = None
        self.duration_seconds: float | None = None

        env = ToolchainDetector.get_environment_info(str(workspace_dir) if workspace_dir else None)
        self.git_commit = env.get("git_commit")
        self.git_dirty = env.get("git_dirty")
        self.environment = env

        self.stages: dict[str, StageResult] = {}
        self.metrics: dict[str, dict[str, Any]] = {}
        self.requested_workflow_endpoint: str | None = None
        self.metrics_manifest_path: str | None = None
        self.metrics_schema_version: str | None = None
        self.metrics_provenance_hash: str | None = None
        self.metrics_extraction_status: str | None = None
        self.metrics_validation_status: str | None = None
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.save()

    def set_status(self, status: str) -> None:
        self.status = status

    def update_stage(self, stage_result: StageResult) -> None:
        self.stages[stage_result.name] = stage_result
        self.save()

    def record_error(self, err_msg: str) -> None:
        self.errors.append(err_msg)
        self.save()

    def record_warning(self, warn_msg: str) -> None:
        self.warnings.append(warn_msg)
        self.save()

    def set_metrics(self, metrics: dict[str, dict[str, Any]]) -> None:
        self.metrics = metrics
        self.save()

    def set_requested_workflow_endpoint(self, endpoint: str | None) -> None:
        """Record the requested workflow endpoint independently of extraction outcome."""
        if endpoint is not None and (not isinstance(endpoint, str) or not endpoint.strip()):
            raise ManifestError("requested_workflow_endpoint must be None or a non-empty string.")
        self.requested_workflow_endpoint = endpoint
        self.save()

    def _clear_canonical_metrics_refs(self) -> None:
        self.metrics_manifest_path = None
        self.metrics_schema_version = None
        self.metrics_provenance_hash = None
        self.metrics_validation_status = None

    def set_metrics_outcome(
        self,
        extraction_status: str,
        *,
        clear_canonical_refs: bool = True,
    ) -> None:
        """Record metrics_extraction_status independently of canonical persistence."""
        if extraction_status not in VALID_METRICS_EXTRACTION_STATUSES:
            raise ManifestError(
                f"Invalid metrics_extraction_status {extraction_status!r}; "
                f"expected one of {sorted(VALID_METRICS_EXTRACTION_STATUSES)}."
            )
        self.metrics_extraction_status = extraction_status
        if clear_canonical_refs:
            self._clear_canonical_metrics_refs()
        self.save()

    def persist_metrics_manifest(self, metrics_manifest: RunMetricsManifest) -> Path:
        """Atomically persist RunMetricsManifest v2.0.0 and link it after replacement succeeds."""
        dest_path = self.run_dir / METRICS_MANIFEST_FILENAME
        temp_path = self.run_dir / METRICS_MANIFEST_TEMP_FILENAME

        try:
            if not isinstance(metrics_manifest, RunMetricsManifest):
                raise ManifestError(
                    f"Expected RunMetricsManifest, got {type(metrics_manifest).__name__}"
                )
            if metrics_manifest.schema_version != "2.0.0":
                raise ManifestError(
                    f"Unsupported canonical metrics schema_version: {metrics_manifest.schema_version!r}"
                )
            if metrics_manifest.run_id != self.run_id:
                raise ManifestError(
                    f"Run ID mismatch: workflow={self.run_id!r}, metrics={metrics_manifest.run_id!r}"
                )
            if metrics_manifest.design_name != self.design_name:
                raise ManifestError(
                    f"Design mismatch: workflow={self.design_name!r}, metrics={metrics_manifest.design_name!r}"
                )
            if (
                not isinstance(metrics_manifest.provenance_hash, str)
                or not metrics_manifest.provenance_hash.strip()
            ):
                raise ManifestError("Canonical metrics manifest lacks a valid provenance_hash.")
            verdict = verify_provenance_hash(
                metrics_manifest,
                relative_to=self.run_dir,
                strict_version=True,
            )
            if verdict != "VERIFIED":
                raise ManifestError(
                    f"Canonical metrics manifest provenance verification failed before persistence: {verdict}"
                )
            payload = metrics_manifest.to_json()
            self.run_dir.mkdir(parents=True, exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as f:
                f.write(payload)
            temp_path.replace(dest_path)
        except Exception as exc:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            self._clear_canonical_metrics_refs()
            self.metrics_extraction_status = "FAILED"
            self.errors.append(f"Canonical metrics persistence failed: {exc}")
            try:
                self.save()
            except OSError:
                pass
            if isinstance(exc, ManifestError):
                raise
            raise ManifestError(f"Canonical metrics persistence failed: {exc}") from exc

        val_status = metrics_manifest.metadata.get("validation_status")
        if val_status is not None and not isinstance(val_status, str):
            val_status = str(val_status)
        self.metrics_manifest_path = METRICS_MANIFEST_FILENAME
        self.metrics_schema_version = metrics_manifest.schema_version
        self.metrics_provenance_hash = metrics_manifest.provenance_hash
        self.metrics_validation_status = val_status
        self.metrics_extraction_status = "SUCCESS"
        self.metrics = {}
        self.save()
        return dest_path

    def finalize(self, final_status: str | None = None) -> None:
        """Mark workflow completion, calculate duration, and persist."""
        now = datetime.now(timezone.utc)
        self.end_time = now.isoformat()
        start_dt = datetime.fromisoformat(self.start_time)
        self.duration_seconds = round((now - start_dt).total_seconds(), 3)

        if final_status:
            self.status = final_status
        else:
            # Determine from stage states
            all_passed = all(
                s.state in (StageState.PASS, StageState.SKIPPED, StageState.UNSUPPORTED)
                for s in self.stages.values()
            )
            has_fail = any(s.state == StageState.FAIL for s in self.stages.values())
            if has_fail:
                self.status = "FAIL"
            elif all_passed and self.stages:
                self.status = "PASS"
            else:
                self.status = "FAIL"

        self.save()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.SCHEMA_VERSION,
            "run_id": self.run_id,
            "design_name": self.design_name,
            "status": self.status,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_seconds": self.duration_seconds,
            "config_hash": self.config_hash,
            "git_commit": self.git_commit,
            "git_dirty": self.git_dirty,
            "environment": self.environment,
            "stages": {k: v.to_dict() for k, v in self.stages.items()},
            "metrics": self.metrics,
            "requested_workflow_endpoint": self.requested_workflow_endpoint,
            "metrics_manifest_path": self.metrics_manifest_path,
            "metrics_schema_version": self.metrics_schema_version,
            "metrics_provenance_hash": self.metrics_provenance_hash,
            "metrics_extraction_status": self.metrics_extraction_status,
            "metrics_validation_status": self.metrics_validation_status,
            "errors": self.errors,
            "warnings": self.warnings,
        }

    def save(self) -> None:
        """Atomically persist manifest to run_dir/manifest.json."""
        self.run_dir.mkdir(parents=True, exist_ok=True)
        temp_path = self.run_dir / "manifest.json.tmp"
        data = self.to_dict()

        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        temp_path.replace(self.manifest_path)

    @classmethod
    def load(cls, manifest_path: str | Path) -> dict[str, Any]:
        """Load and return manifest data dictionary."""
        p = Path(manifest_path).resolve()
        if not p.is_file():
            raise ManifestError(f"Manifest file not found: {p}")
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            raise ManifestError(f"Failed to read manifest at {p}: {e}") from e

    @classmethod
    def load_metrics_manifest(cls, manifest_path: str | Path) -> RunMetricsManifest | None:
        """Load and strictly verify linked RunMetricsManifest v2.0.0, or return None if unlinked."""
        data = cls.load(manifest_path)
        run_dir = Path(manifest_path).resolve().parent

        ref_path = data.get("metrics_manifest_path")
        ref_schema = data.get("metrics_schema_version")
        ref_hash = data.get("metrics_provenance_hash")
        ref_val_status = data.get("metrics_validation_status")
        ext_status = data.get("metrics_extraction_status")

        if ref_path is None:
            if any(v is not None for v in (ref_schema, ref_hash, ref_val_status)):
                raise ManifestError(
                    "Inconsistent linked metrics metadata: metrics_manifest_path is None while "
                    "canonical reference fields are populated."
                )
            if ext_status == "SUCCESS":
                raise ManifestError(
                    "Inconsistent metrics_extraction_status='SUCCESS' with metrics_manifest_path=None."
                )
            return None

        if not isinstance(ref_path, str) or ref_path != METRICS_MANIFEST_FILENAME:
            raise ManifestError(
                f"Invalid linked metrics_manifest_path {ref_path!r}; expected exact {METRICS_MANIFEST_FILENAME!r}."
            )
        if ext_status is not None and ext_status != "SUCCESS":
            raise ManifestError(
                f"Inconsistent linked metrics_manifest_path with metrics_extraction_status={ext_status!r}."
            )

        linked_path = run_dir / METRICS_MANIFEST_FILENAME
        try:
            if not linked_path.exists():
                raise ManifestError(f"Linked metrics manifest file not found: {linked_path}")
            resolved_linked = linked_path.resolve()
            if resolved_linked.parent != run_dir or not resolved_linked.is_file():
                raise ManifestError(
                    f"Linked metrics manifest escapes run directory or is not a file: {linked_path}"
                )
            raw_text = resolved_linked.read_text(encoding="utf-8")
            raw_obj = json.loads(raw_text)
        except ManifestError:
            raise
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ManifestError(f"Failed to read linked metrics manifest at {linked_path}: {exc}") from exc

        if not isinstance(raw_obj, dict):
            raise ManifestError("Linked metrics manifest JSON root must be an object.")
        if raw_obj.get("schema_version") != "2.0.0":
            raise ManifestError(
                f"Unsupported linked metrics schema_version: {raw_obj.get('schema_version')!r}"
            )

        try:
            loaded = RunMetricsManifest.from_dict(raw_obj)
        except (TypeError, ValueError, KeyError) as exc:
            raise ManifestError(f"Invalid canonical metrics manifest content: {exc}") from exc

        if loaded.schema_version != "2.0.0":
            raise ManifestError(f"Unsupported canonical schema_version: {loaded.schema_version!r}")
        if loaded.run_id != data.get("run_id"):
            raise ManifestError(
                f"Linked metrics run_id mismatch: workflow={data.get('run_id')!r}, metrics={loaded.run_id!r}"
            )
        if loaded.design_name != data.get("design_name"):
            raise ManifestError(
                f"Linked metrics design_name mismatch: workflow={data.get('design_name')!r}, "
                f"metrics={loaded.design_name!r}"
            )
        if ref_schema != loaded.schema_version:
            raise ManifestError(
                f"Linked metrics_schema_version mismatch: workflow={ref_schema!r}, metrics={loaded.schema_version!r}"
            )
        if (
            not isinstance(ref_hash, str)
            or not isinstance(loaded.provenance_hash, str)
            or ref_hash.lower() != loaded.provenance_hash.lower()
        ):
            raise ManifestError(
                f"Linked metrics_provenance_hash mismatch: workflow={ref_hash!r}, metrics={loaded.provenance_hash!r}"
            )
        actual_val_status = loaded.metadata.get("validation_status")
        if ref_val_status != actual_val_status:
            raise ManifestError(
                f"Linked metrics_validation_status mismatch: workflow={ref_val_status!r}, "
                f"metrics={actual_val_status!r}"
            )

        try:
            verdict = verify_provenance_hash(loaded, relative_to=run_dir, strict_version=True)
        except (UnsupportedHashVersionError, ValueError, TypeError) as exc:
            raise ManifestError(f"Canonical provenance hash verification error: {exc}") from exc

        if verdict != "VERIFIED":
            raise ManifestError(f"Canonical metrics manifest integrity check failed: {verdict}")

        return loaded
