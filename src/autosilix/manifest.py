"""Manifest generation, persistence, provenance tracking, and schema validation."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from autosilix.exceptions import AutoSilixError, ManifestError
from autosilix.metrics.models import RunMetricsManifest
from autosilix.metrics.registry import (
    CanonicalHashCollisionError,
    UnsupportedHashVersionError,
    verify_provenance_hash,
)
from autosilix.metrics.validator import ValidationStatus
from autosilix.stages import StageResult, StageState
from autosilix.toolchain import ToolchainDetector

METRICS_MANIFEST_FILENAME = "metrics_manifest.json"
METRICS_MANIFEST_TEMP_FILENAME = "metrics_manifest.json.tmp"
VALID_METRICS_EXTRACTION_STATUSES = frozenset({"SUCCESS", "FAILED", "SKIPPED", "LEGACY"})
VALID_NON_SUCCESS_EXTRACTION_STATUSES = frozenset({"FAILED", "SKIPPED", "LEGACY"})
VALID_METRICS_VALIDATION_STATUSES = frozenset(status.value for status in ValidationStatus)


def _validate_validation_status(val_status: Any) -> str | None:
    """Validate canonical validation_status without coercing invalid types or values."""
    if val_status is None:
        return None
    if type(val_status) is not str:
        raise ManifestError(
            f"Invalid metrics validation_status type {type(val_status).__name__}; "
            f"expected str or None, got {val_status!r}."
        )
    if val_status not in VALID_METRICS_VALIDATION_STATUSES:
        raise ManifestError(
            f"Invalid metrics validation_status {val_status!r}; "
            f"expected one of {sorted(VALID_METRICS_VALIDATION_STATUSES)} or None."
        )
    return val_status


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
        if (
            self.metrics_extraction_status in ("SUCCESS", "FAILED", "SKIPPED")
            or self._has_canonical_refs()
        ):
            raise ManifestError(
                f"Cannot record legacy metrics when metrics_extraction_status={self.metrics_extraction_status!r}."
            )
        self.metrics = metrics
        self.save()

    def set_requested_workflow_endpoint(self, endpoint: str | None) -> None:
        """Record the requested workflow endpoint independently of extraction outcome."""
        if endpoint is not None and (not isinstance(endpoint, str) or not endpoint.strip()):
            raise ManifestError("requested_workflow_endpoint must be None or a non-empty string.")
        self.requested_workflow_endpoint = endpoint
        self.save()

    def _has_canonical_refs(self) -> bool:
        return any(
            v is not None
            for v in (
                self.metrics_manifest_path,
                self.metrics_schema_version,
                self.metrics_provenance_hash,
                self.metrics_validation_status,
            )
        )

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
        """Record a non-SUCCESS metrics_extraction_status while enforcing valid transitions."""
        if type(extraction_status) is not str:
            raise ManifestError(
                f"Invalid metrics_extraction_status type {type(extraction_status).__name__}; "
                f"expected str, got {extraction_status!r}."
            )
        if extraction_status == "SUCCESS":
            raise ManifestError(
                "Cannot set metrics_extraction_status='SUCCESS' via set_metrics_outcome(); "
                "use persist_metrics_manifest()."
            )
        if extraction_status not in VALID_NON_SUCCESS_EXTRACTION_STATUSES:
            raise ManifestError(
                f"Invalid metrics_extraction_status {extraction_status!r}; "
                f"expected one of {sorted(VALID_NON_SUCCESS_EXTRACTION_STATUSES)}."
            )
        if self.metrics_extraction_status == "SUCCESS" or self.metrics_manifest_path is not None:
            raise ManifestError(
                f"Cannot overwrite existing canonical metrics outcome "
                f"({self.metrics_extraction_status!r}) with {extraction_status!r}."
            )
        if (
            self.metrics_extraction_status in ("SKIPPED", "LEGACY")
            and extraction_status != self.metrics_extraction_status
        ):
            raise ManifestError(
                f"Invalid metrics_extraction_status transition from "
                f"{self.metrics_extraction_status!r} to {extraction_status!r}."
            )
        if self.metrics_extraction_status == "FAILED" and extraction_status not in ("FAILED", "LEGACY"):
            raise ManifestError(
                f"Invalid metrics_extraction_status transition from 'FAILED' to {extraction_status!r}."
            )
        if not clear_canonical_refs and self._has_canonical_refs():
            raise ManifestError(
                "Cannot preserve canonical reference fields alongside non-SUCCESS extraction status."
            )
        self.metrics_extraction_status = extraction_status
        if extraction_status in ("FAILED", "SKIPPED"):
            self.metrics = {}
        if clear_canonical_refs:
            self._clear_canonical_metrics_refs()
        self.save()

    def persist_metrics_manifest(self, metrics_manifest: RunMetricsManifest) -> Path:
        """Atomically persist RunMetricsManifest v2.0.0 and link it after replacement succeeds.

        Concurrency assumption: single-writer-per-run_dir. Exclusive temp-file creation
        (O_CREAT | O_EXCL | O_NOFOLLOW where supported) and destination non-existence checks
        protect pre-existing temp, canonical, symlink, and orphan files, though Path.replace()
        remains subject to an external concurrent-writer race if two writers share run_dir.
        """
        if (
            self.metrics_extraction_status in ("SUCCESS", "SKIPPED", "LEGACY")
            or self._has_canonical_refs()
        ):
            raise ManifestError(
                f"Cannot persist canonical metrics manifest from state "
                f"metrics_extraction_status={self.metrics_extraction_status!r}."
            )

        dest_path = self.run_dir / METRICS_MANIFEST_FILENAME
        temp_path = self.run_dir / METRICS_MANIFEST_TEMP_FILENAME

        if dest_path.exists() or dest_path.is_symlink():
            raise ManifestError(
                f"Destination canonical metrics manifest already exists and will not be overwritten: {dest_path}"
            )
        if temp_path.exists() or temp_path.is_symlink():
            raise ManifestError(
                f"Pre-existing temporary metrics manifest found and will not be overwritten or removed: {temp_path}"
            )

        temp_owned = False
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
            val_status = _validate_validation_status(
                metrics_manifest.metadata.get("validation_status")
            )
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
            if temp_path.exists() or temp_path.is_symlink():
                raise ManifestError(
                    f"Pre-existing temporary metrics manifest found and will not be overwritten or removed: {temp_path}"
                )
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            fd = os.open(temp_path, flags, 0o600)
            temp_owned = True
            try:
                f = os.fdopen(fd, "w", encoding="utf-8")
            except Exception:
                os.close(fd)
                raise
            with f:
                f.write(payload)
            if dest_path.exists() or dest_path.is_symlink():
                raise ManifestError(
                    f"Destination canonical metrics manifest already exists and will not be overwritten: {dest_path}"
                )
            temp_path.replace(dest_path)
            temp_owned = False
        except Exception as exc:
            if temp_owned:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            self._clear_canonical_metrics_refs()
            self.metrics_extraction_status = "FAILED"
            self.metrics = {}
            self.errors.append(f"Canonical metrics persistence failed: {exc}")
            try:
                self.save()
            except Exception as save_exc:
                self.errors.append(
                    f"Workflow manifest save also failed after canonical metrics failure: {save_exc}"
                )
                if hasattr(save_exc, "add_note"):
                    save_exc.add_note(f"Primary canonical metrics persistence error: {exc!r}")
                raise save_exc from exc
            if isinstance(exc, ManifestError):
                raise
            raise ManifestError(f"Canonical metrics persistence failed: {exc}") from exc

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
        try:
            p = Path(manifest_path).resolve()
        except (TypeError, OSError, ValueError, RuntimeError) as e:
            raise ManifestError(f"Invalid manifest path {manifest_path!r}: {e}") from e
        if not p.is_file():
            raise ManifestError(f"Manifest file not found: {p}")
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            raise ManifestError(f"Failed to read manifest at {p}: {e}") from e
        if not isinstance(data, dict):
            raise ManifestError(f"Manifest JSON root at {p} must be an object.")
        return data

    @classmethod
    def load_metrics_manifest(cls, manifest_path: str | Path) -> RunMetricsManifest | None:
        """Load and strictly verify linked RunMetricsManifest v2.0.0, or return None if unlinked."""
        data = cls.load(manifest_path)
        run_dir = Path(manifest_path).resolve().parent

        ref_path = data.get("metrics_manifest_path")
        ref_schema = data.get("metrics_schema_version")
        ref_hash = data.get("metrics_provenance_hash")
        ref_val_status = _validate_validation_status(data.get("metrics_validation_status"))
        ext_status = data.get("metrics_extraction_status")
        wf_metrics = data.get("metrics")

        if ext_status is not None and type(ext_status) is not str:
            raise ManifestError(
                f"Invalid metrics_extraction_status type {type(ext_status).__name__}; "
                f"expected str or None, got {ext_status!r}."
            )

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
            if ext_status is not None and ext_status not in VALID_NON_SUCCESS_EXTRACTION_STATUSES:
                raise ManifestError(
                    f"Invalid unlinked metrics_extraction_status {ext_status!r}."
                )
            if ext_status in ("FAILED", "SKIPPED") and wf_metrics not in (None, {}):
                raise ManifestError(
                    f"Inconsistent workflow manifest: legacy 'metrics' must be empty when "
                    f"metrics_extraction_status={ext_status!r}."
                )
            return None

        if not isinstance(ref_path, str) or ref_path != METRICS_MANIFEST_FILENAME:
            raise ManifestError(
                f"Invalid linked metrics_manifest_path {ref_path!r}; expected exact {METRICS_MANIFEST_FILENAME!r}."
            )
        if ext_status != "SUCCESS":
            raise ManifestError(
                f"Inconsistent linked metrics_manifest_path with metrics_extraction_status={ext_status!r}."
            )
        if ref_schema != "2.0.0":
            raise ManifestError(
                f"Linked metrics_schema_version mismatch or unsupported: {ref_schema!r}"
            )
        if not isinstance(ref_hash, str) or not ref_hash.strip():
            raise ManifestError(
                f"Invalid linked metrics_provenance_hash {ref_hash!r}."
            )
        if wf_metrics not in (None, {}):
            raise ManifestError(
                "Inconsistent workflow manifest: legacy 'metrics' must be empty when canonical metrics are linked."
            )
        wf_run_id = data.get("run_id")
        wf_design_name = data.get("design_name")
        if not isinstance(wf_run_id, str) or not wf_run_id.strip():
            raise ManifestError("Workflow manifest lacks a valid run_id.")
        if not isinstance(wf_design_name, str) or not wf_design_name.strip():
            raise ManifestError("Workflow manifest lacks a valid design_name.")

        linked_path = run_dir / METRICS_MANIFEST_FILENAME
        try:
            if not linked_path.exists():
                raise ManifestError(f"Linked metrics manifest file not found: {linked_path}")
            try:
                resolved_linked = linked_path.resolve()
            except (OSError, RuntimeError) as exc:
                raise ManifestError(
                    f"Failed to resolve linked metrics manifest at {linked_path}: {exc}"
                ) from exc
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
        except (TypeError, ValueError, KeyError, AttributeError, AutoSilixError) as exc:
            raise ManifestError(f"Invalid canonical metrics manifest content: {exc}") from exc

        if loaded.schema_version != "2.0.0":
            raise ManifestError(f"Unsupported canonical schema_version: {loaded.schema_version!r}")
        if loaded.run_id != wf_run_id:
            raise ManifestError(
                f"Linked metrics run_id mismatch: workflow={wf_run_id!r}, metrics={loaded.run_id!r}"
            )
        if loaded.design_name != wf_design_name:
            raise ManifestError(
                f"Linked metrics design_name mismatch: workflow={wf_design_name!r}, "
                f"metrics={loaded.design_name!r}"
            )
        if ref_schema != loaded.schema_version:
            raise ManifestError(
                f"Linked metrics_schema_version mismatch: workflow={ref_schema!r}, metrics={loaded.schema_version!r}"
            )
        if not isinstance(loaded.provenance_hash, str) or ref_hash.lower() != loaded.provenance_hash.lower():
            raise ManifestError(
                f"Linked metrics_provenance_hash mismatch: workflow={ref_hash!r}, metrics={loaded.provenance_hash!r}"
            )
        actual_val_status = _validate_validation_status(loaded.metadata.get("validation_status"))
        if ref_val_status != actual_val_status:
            raise ManifestError(
                f"Linked metrics_validation_status mismatch: workflow={ref_val_status!r}, "
                f"metrics={actual_val_status!r}"
            )

        try:
            verdict = verify_provenance_hash(loaded, relative_to=run_dir, strict_version=True)
        except (
            UnsupportedHashVersionError,
            CanonicalHashCollisionError,
            ValueError,
            TypeError,
            OSError,
            AutoSilixError,
        ) as exc:
            raise ManifestError(f"Canonical provenance hash verification error: {exc}") from exc

        if verdict != "VERIFIED":
            raise ManifestError(f"Canonical metrics manifest integrity check failed: {verdict}")

        return loaded
