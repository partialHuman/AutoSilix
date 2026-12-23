"""Report generation in Markdown, JSON, and CSV formats."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from autosilix.exceptions import ManifestError
from autosilix.manifest import Manifest
from autosilix.metrics.models import MeasurementStatus, MetricValue, RunMetricsManifest


def _validate_in_memory_render_inputs(
    manifest_data: dict[str, Any],
    metrics_manifest: RunMetricsManifest | None,
) -> None:
    """Validate workflow/canonical pairing for trusted in-memory rendering helpers."""
    ref_path = manifest_data.get("metrics_manifest_path")
    if ref_path is None:
        if metrics_manifest is not None:
            raise ManifestError(
                "RunMetricsManifest supplied for workflow manifest without metrics_manifest_path."
            )
        return
    if metrics_manifest is None:
        raise ManifestError(
            "Explicit canonical metrics_manifest_path requires a verified RunMetricsManifest."
        )
    if not isinstance(metrics_manifest, RunMetricsManifest):
        raise ManifestError(
            f"Expected RunMetricsManifest, got {type(metrics_manifest).__name__}."
        )
    if manifest_data.get("metrics_extraction_status") != "SUCCESS":
        raise ManifestError(
            f"Inconsistent linked metrics_manifest_path with metrics_extraction_status="
            f"{manifest_data.get('metrics_extraction_status')!r}."
        )
    if metrics_manifest.schema_version != "2.0.0":
        raise ManifestError(
            f"Unsupported canonical metrics schema_version: {metrics_manifest.schema_version!r}."
        )
    if metrics_manifest.run_id != manifest_data.get("run_id"):
        raise ManifestError(
            f"Linked metrics run_id mismatch: workflow={manifest_data.get('run_id')!r}, "
            f"metrics={metrics_manifest.run_id!r}."
        )
    if metrics_manifest.design_name != manifest_data.get("design_name"):
        raise ManifestError(
            f"Linked metrics design_name mismatch: workflow={manifest_data.get('design_name')!r}, "
            f"metrics={metrics_manifest.design_name!r}."
        )
    if manifest_data.get("metrics_schema_version") != metrics_manifest.schema_version:
        raise ManifestError(
            f"Linked metrics_schema_version mismatch: workflow={manifest_data.get('metrics_schema_version')!r}, "
            f"metrics={metrics_manifest.schema_version!r}."
        )
    ref_hash = manifest_data.get("metrics_provenance_hash")
    if (
        not isinstance(ref_hash, str)
        or not isinstance(metrics_manifest.provenance_hash, str)
        or ref_hash.lower() != metrics_manifest.provenance_hash.lower()
    ):
        raise ManifestError("Linked metrics_provenance_hash mismatch with supplied RunMetricsManifest.")
    if manifest_data.get("metrics_validation_status") != metrics_manifest.metadata.get("validation_status"):
        raise ManifestError("Linked metrics_validation_status mismatch with supplied RunMetricsManifest.")
    if manifest_data.get("metrics") not in (None, {}):
        raise ManifestError(
            "Inconsistent workflow manifest: legacy 'metrics' must be empty when canonical metrics are linked."
        )


def _format_source_file(source_file: str | None) -> str:
    if not source_file:
        return "-"
    return Path(source_file).name


def _format_canonical_value(mv: MetricValue) -> str:
    if mv.status == MeasurementStatus.INVALID:
        return f"{mv.value} (INVALID)" if mv.value is not None else "INVALID"
    if mv.status == MeasurementStatus.UNAVAILABLE or mv.value is None:
        return "N/A"
    return str(mv.value)


def _extract_diagnostics(metrics_manifest: RunMetricsManifest) -> dict[str, Any]:
    meta = metrics_manifest.metadata or {}
    diags: dict[str, Any] = {}
    for key in (
        "selection_diagnostics",
        "validation_findings",
        "extraction_diagnostics",
        "normalization_diagnostics",
        "enrichment_diagnostics",
    ):
        val = meta.get(key)
        if val:
            diags[key] = list(val)
    return diags


class ReportGenerator:
    """Generates execution summaries and PPA reports across multiple formats."""

    @classmethod
    def load_report_inputs(
        cls, manifest_path: str | Path
    ) -> tuple[dict[str, Any], RunMetricsManifest | None]:
        """Load workflow manifest and strictly verify any linked canonical metrics manifest."""
        manifest_data = Manifest.load(manifest_path)
        metrics_manifest = Manifest.load_metrics_manifest(manifest_path)
        return manifest_data, metrics_manifest

    @classmethod
    def save_all_reports_from_manifest(cls, manifest_path: str | Path) -> dict[str, Path]:
        """Load verified manifest inputs from disk and generate all report formats in run_dir."""
        try:
            p = Path(manifest_path).resolve()
        except (TypeError, OSError, ValueError, RuntimeError) as exc:
            raise ManifestError(f"Invalid manifest path {manifest_path!r}: {exc}") from exc
        manifest_data, metrics_manifest = cls.load_report_inputs(p)
        return cls.save_all_reports(
            manifest_data,
            p.parent,
            metrics_manifest=metrics_manifest,
        )

    @staticmethod
    def generate_markdown(
        manifest_data: dict[str, Any],
        *,
        metrics_manifest: RunMetricsManifest | None = None,
    ) -> str:
        """Render Markdown report from trusted in-memory inputs (validated for pairing consistency)."""
        _validate_in_memory_render_inputs(manifest_data, metrics_manifest)
        run_id = manifest_data.get("run_id", "unknown")
        design = manifest_data.get("design_name", "unknown")
        status = manifest_data.get("status", "UNKNOWN")
        start = manifest_data.get("start_time", "N/A")
        end = manifest_data.get("end_time", "N/A")
        dur = manifest_data.get("duration_seconds")
        dur_str = f"{dur:.2f}s" if isinstance(dur, (int, float)) else "N/A"

        env = manifest_data.get("environment", {})
        git_commit = manifest_data.get("git_commit") or "Not a git repo or uncommitted"
        git_dirty = manifest_data.get("git_dirty")
        dirty_str = " (Dirty Working Tree)" if git_dirty else ""

        status_badge = "**[PASS]**" if status == "PASS" else "**[FAIL]**"

        lines = [
            "# AutoSilix Implementation Report",
            "",
            f"**Design**: `{design}` | **Run ID**: `{run_id}` | **Status**: {status_badge}",
            "",
            "## 1. Run Provenance & Environment",
            "",
            f"- **Start Time (UTC)**: `{start}`",
            f"- **End Time (UTC)**: `{end}`",
            f"- **Total Duration**: `{dur_str}`",
            f"- **Git Revision**: `{git_commit}{dirty_str}`",
            f"- **Operating System**: `{env.get('os', 'unknown')}`",
            f"- **Python Version**: `{env.get('python_version', 'unknown')}`",
            f"- **Configuration Hash**: `{manifest_data.get('config_hash', 'N/A')}`",
        ]

        endpoint = manifest_data.get("requested_workflow_endpoint")
        ext_status = manifest_data.get("metrics_extraction_status")
        val_status = (
            metrics_manifest.metadata.get("validation_status")
            if metrics_manifest is not None
            else manifest_data.get("metrics_validation_status")
        )
        schema_ver = (
            metrics_manifest.schema_version
            if metrics_manifest is not None
            else manifest_data.get("metrics_schema_version")
        )
        prov_hash = (
            metrics_manifest.provenance_hash
            if metrics_manifest is not None
            else manifest_data.get("metrics_provenance_hash")
        )
        if any(v is not None for v in (endpoint, ext_status, val_status, schema_ver, prov_hash)):
            lines.append(f"- **Requested Workflow Endpoint**: `{endpoint or 'N/A'}`")
            lines.append(f"- **Metrics Extraction Status**: `{ext_status or 'N/A'}`")
            if val_status is not None:
                lines.append(f"- **Metrics Validation Status**: `{val_status}`")
            if schema_ver is not None:
                lines.append(f"- **Metrics Schema Version**: `{schema_ver}`")
            if prov_hash is not None:
                lines.append(f"- **Metrics Provenance Hash**: `{prov_hash}`")
        if metrics_manifest is not None:
            orfs_prov = metrics_manifest.metadata.get("orfs_provenance_status")
            if orfs_prov is not None:
                lines.append(f"- **ORFS Provenance Status**: `{orfs_prov}`")

        lines.extend([
            "",
            "## 2. Stage Execution Summary",
            "",
            "| Stage | State | Duration (s) | Exit Code | Log File | Error Summary |",
            "|---|---|---|---|---|---|",
        ])

        stages = manifest_data.get("stages", {})
        for name, s in stages.items():
            st = s.get("state", "UNKNOWN")
            d = s.get("duration_seconds", 0.0)
            code = s.get("exit_code") if s.get("exit_code") is not None else "-"
            log = s.get("log_file") or "-"
            err = s.get("error_summary") or "-"
            lines.append(
                f"| `{name}` | `{st}` | {d:.2f} | `{code}` | `{Path(log).name if log != '-' else '-'}` | {err} |"
            )

        lines.extend([
            "",
            "## 3. Extracted PPA Metrics",
            "",
        ])

        if metrics_manifest is not None:
            lines.extend([
                "| Metric Name | Value | Unit | Status | Stage | Source File |",
                "|---|---|---|---|---|---|",
            ])
            if metrics_manifest.metrics:
                for m_name, mv in sorted(metrics_manifest.metrics.items()):
                    val_str = _format_canonical_value(mv)
                    unit = mv.unit or "-"
                    src = _format_source_file(mv.source_file)
                    lines.append(
                        f"| `{m_name}` | **{val_str}** | {unit} | `{mv.status.value}` | `{mv.stage}` | `{src}` |"
                    )
            else:
                lines.append("| *No canonical metrics present* | - | - | - | - | - |")

            diags = _extract_diagnostics(metrics_manifest)
            if diags:
                lines.extend(["", "### Metrics Diagnostics", ""])
                for diag_group, entries in diags.items():
                    for entry in entries:
                        if isinstance(entry, dict):
                            code = entry.get("code", "DIAG")
                            msg = entry.get("message") or entry.get("reason") or str(entry)
                            lines.append(f"- `{diag_group}` [`{code}`]: {msg}")
                        else:
                            lines.append(f"- `{diag_group}`: {entry}")
        else:
            lines.extend([
                "| Metric Name | Value | Unit | Stage | Source File |",
                "|---|---|---|---|---|",
            ])
            metrics = manifest_data.get("metrics", {})
            if metrics:
                for m_name, m_data in sorted(metrics.items()):
                    val = m_data.get("value")
                    val_str = "N/A" if val is None else str(val)
                    unit = m_data.get("unit") or "-"
                    stage = m_data.get("stage", "-")
                    src = _format_source_file(m_data.get("source_file"))
                    lines.append(f"| `{m_name}` | **{val_str}** | {unit} | `{stage}` | `{src}` |")
            else:
                note = (
                    f"*No metrics extracted ({ext_status})*"
                    if ext_status in ("FAILED", "SKIPPED")
                    else "*No metrics extracted*"
                )
                lines.append(f"| {note} | - | - | - | - |")

        lines.extend([
            "",
            "## 4. Verification Scope & Limitations Disclaimer",
            "",
            "> [!IMPORTANT]",
            "> A successful workflow run and generated layout stream (GDSII) do **not** constitute tape-out readiness.",
            "> Fabrication acceptance requires signoff-grade DRC/LVS rule decks, exhaustive multi-corner STA,",
            "> electromigration, and foundry physical verification reviews.",
            "",
            "---",
            "*Generated by AutoSilix v0.1.0 - From RTL to layout, reproducibly.*",
        ])

        return "\n".join(lines) + "\n"

    @staticmethod
    def generate_json_summary(
        manifest_data: dict[str, Any],
        *,
        metrics_manifest: RunMetricsManifest | None = None,
    ) -> str:
        """Render JSON summary from trusted in-memory inputs (validated for pairing consistency)."""
        _validate_in_memory_render_inputs(manifest_data, metrics_manifest)
        if metrics_manifest is not None:
            metrics_payload: dict[str, Any] = {
                k: {
                    "value": mv.value,
                    "unit": mv.unit,
                    "status": mv.status.value,
                    "stage": mv.stage,
                    "source_file": mv.source_file,
                }
                for k, mv in sorted(metrics_manifest.metrics.items())
            }
            schema_version: str | None = metrics_manifest.schema_version
            val_status = metrics_manifest.metadata.get("validation_status")
            prov_hash = metrics_manifest.provenance_hash
            orfs_prov = metrics_manifest.metadata.get("orfs_provenance_status")
        else:
            metrics_payload = {
                k: {"value": v.get("value"), "unit": v.get("unit")}
                for k, v in manifest_data.get("metrics", {}).items()
            }
            schema_version = manifest_data.get("metrics_schema_version") or (
                "1.0.0" if manifest_data.get("metrics") else None
            )
            val_status = manifest_data.get("metrics_validation_status")
            prov_hash = manifest_data.get("metrics_provenance_hash")
            orfs_prov = None

        summary: dict[str, Any] = {
            "run_id": manifest_data.get("run_id"),
            "design_name": manifest_data.get("design_name"),
            "status": manifest_data.get("status"),
            "duration_seconds": manifest_data.get("duration_seconds"),
            "config_hash": manifest_data.get("config_hash"),
            "requested_workflow_endpoint": manifest_data.get("requested_workflow_endpoint"),
            "metrics_schema_version": schema_version,
            "metrics_extraction_status": manifest_data.get("metrics_extraction_status"),
            "metrics_validation_status": val_status,
            "metrics_provenance_hash": prov_hash,
            "orfs_provenance_status": orfs_prov,
            "stages": {
                k: {"state": v.get("state"), "duration_seconds": v.get("duration_seconds")}
                for k, v in manifest_data.get("stages", {}).items()
            },
            "metrics": metrics_payload,
        }
        if metrics_manifest is not None:
            diags = _extract_diagnostics(metrics_manifest)
            if diags:
                summary["diagnostics"] = diags
        return json.dumps(summary, indent=2)

    @staticmethod
    def generate_csv_metrics(
        manifest_data: dict[str, Any],
        *,
        metrics_manifest: RunMetricsManifest | None = None,
    ) -> str:
        """Export metrics as CSV string from trusted in-memory inputs."""
        _validate_in_memory_render_inputs(manifest_data, metrics_manifest)
        output = io.StringIO()
        writer = csv.writer(output)
        run_id = manifest_data.get("run_id", "")
        design = manifest_data.get("design_name", "")

        if metrics_manifest is not None:
            writer.writerow([
                "run_id",
                "design_name",
                "metric_name",
                "value",
                "unit",
                "status",
                "stage",
                "source_file",
                "validation_status",
            ])
            val_status = metrics_manifest.metadata.get("validation_status") or ""
            for m_name, mv in sorted(metrics_manifest.metrics.items()):
                writer.writerow([
                    run_id,
                    design,
                    m_name,
                    "" if mv.value is None else mv.value,
                    mv.unit or "",
                    mv.status.value,
                    mv.stage or "",
                    mv.source_file or "",
                    val_status,
                ])
        else:
            writer.writerow(["run_id", "design_name", "metric_name", "value", "unit", "stage", "source_file"])
            for m_name, m_data in sorted(manifest_data.get("metrics", {}).items()):
                val = m_data.get("value")
                writer.writerow([
                    run_id,
                    design,
                    m_name,
                    "" if val is None else val,
                    m_data.get("unit") or "",
                    m_data.get("stage") or "",
                    m_data.get("source_file") or "",
                ])

        return output.getvalue()

    @classmethod
    def save_all_reports(
        cls,
        manifest_data: dict[str, Any],
        run_dir: Path,
        *,
        metrics_manifest: RunMetricsManifest | None = None,
    ) -> dict[str, Path]:
        """Verify any explicit canonical link on disk and save Markdown, JSON, and CSV reports."""
        if manifest_data.get("metrics_manifest_path") is not None:
            verified_mm = Manifest.load_metrics_manifest(Path(run_dir) / "manifest.json")
            if verified_mm is None:
                raise ManifestError("Canonical metrics_manifest_path could not be verified on disk.")
            if metrics_manifest is not None:
                _validate_in_memory_render_inputs(manifest_data, metrics_manifest)
                if (
                    metrics_manifest.provenance_hash != verified_mm.provenance_hash
                    or metrics_manifest.run_id != verified_mm.run_id
                    or metrics_manifest.design_name != verified_mm.design_name
                    or metrics_manifest.schema_version != verified_mm.schema_version
                ):
                    raise ManifestError(
                        "Supplied RunMetricsManifest does not match verified on-disk metrics_manifest.json."
                    )
            metrics_manifest = verified_mm
        else:
            _validate_in_memory_render_inputs(manifest_data, metrics_manifest)

        md_text = cls.generate_markdown(manifest_data, metrics_manifest=metrics_manifest)
        json_text = cls.generate_json_summary(manifest_data, metrics_manifest=metrics_manifest)
        csv_text = cls.generate_csv_metrics(manifest_data, metrics_manifest=metrics_manifest)

        md_path = run_dir / "reports" / "summary.md"
        json_path = run_dir / "metrics" / "summary.json"
        csv_path = run_dir / "metrics" / "metrics.csv"

        md_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.parent.mkdir(parents=True, exist_ok=True)

        md_path.write_text(md_text, encoding="utf-8")
        json_path.write_text(json_text, encoding="utf-8")
        csv_path.write_text(csv_text, encoding="utf-8")

        return {
            "markdown": md_path,
            "json": json_path,
            "csv": csv_path,
        }
