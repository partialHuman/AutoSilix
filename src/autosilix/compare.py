"""PPA run comparison engine with compatibility checks and delta analysis."""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autosilix.exceptions import IncompatibleComparisonError
from autosilix.manifest import Manifest
from autosilix.metrics.definitions import CornerMode
from autosilix.metrics.models import MeasurementStatus, MetricValue, RunMetricsManifest


@dataclass(frozen=True)
class _MetricEntry:
    value: Any
    unit: str | None
    status: str | None
    stage: str | None
    analysis_scope: str | None
    corner_mode: str | None
    corner: str | None


def _is_finite_number(val: Any) -> bool:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(val)


def _extract_metric_map(
    man: dict[str, Any], mm: RunMetricsManifest | None
) -> dict[str, _MetricEntry]:
    if mm is not None:
        meta = mm.metadata or {}
        default_scope = meta.get("analysis_scope")
        metric_scopes = meta.get("metric_scopes") if isinstance(meta.get("metric_scopes"), dict) else {}
        default_corner_mode = meta.get("corner_mode")
        default_corner = meta.get("corner")
        metric_corners = meta.get("metric_corners") if isinstance(meta.get("metric_corners"), dict) else {}

        entries: dict[str, _MetricEntry] = {}
        for k, mv in mm.metrics.items():
            assert isinstance(mv, MetricValue)
            scope = getattr(mv, "analysis_scope", None) or metric_scopes.get(k) or default_scope
            if scope is None and mv.calculation_inputs:
                scopes = {ci.analysis_scope for ci in mv.calculation_inputs if ci.analysis_scope}
                if len(scopes) == 1:
                    scope = next(iter(scopes))
            corner = getattr(mv, "corner", None) or metric_corners.get(k) or default_corner
            entries[k] = _MetricEntry(
                value=mv.value,
                unit=mv.unit,
                status=mv.status.value,
                stage=mv.stage,
                analysis_scope=scope,
                corner_mode=default_corner_mode,
                corner=corner,
            )
        return entries

    raw_metrics = man.get("metrics") or {}
    legacy_entries: dict[str, _MetricEntry] = {}
    for k, v in raw_metrics.items():
        if not isinstance(v, dict):
            continue
        raw_status = v.get("status")
        if isinstance(raw_status, MeasurementStatus):
            raw_status = raw_status.value
        legacy_entries[k] = _MetricEntry(
            value=v.get("value"),
            unit=v.get("unit"),
            status=raw_status,
            stage=v.get("stage"),
            analysis_scope=v.get("analysis_scope"),
            corner_mode=v.get("corner_mode"),
            corner=v.get("corner"),
        )
    return legacy_entries


def _evaluate_pair(
    ea: _MetricEntry | None,
    eb: _MetricEntry | None,
    *,
    is_canonical_a: bool,
    is_canonical_b: bool,
) -> tuple[bool, str | None]:
    """Evaluate comparability in deterministic OD-E04 precedence order."""
    if ea is None or eb is None:
        return False, "missing_metric"
    if is_canonical_a != is_canonical_b:
        return False, "schema_mismatch"

    statuses = (ea.status, eb.status)
    if MeasurementStatus.INVALID.value in statuses:
        return False, "invalid_status"
    if MeasurementStatus.UNAVAILABLE.value in statuses:
        return False, "unavailable_status"
    if MeasurementStatus.ESTIMATED.value in statuses:
        return False, "estimated_status"

    if not (_is_finite_number(ea.value) and _is_finite_number(eb.value)):
        return False, "non_finite_or_bool"

    if is_canonical_a and is_canonical_b:
        if not ea.unit or not eb.unit or ea.unit != eb.unit:
            return False, "unit_mismatch"
        if not ea.stage or not eb.stage or ea.stage == "unknown" or eb.stage == "unknown" or ea.stage != eb.stage:
            return False, "stage_mismatch"
    else:
        if (ea.unit or eb.unit) and ea.unit != eb.unit:
            return False, "unit_mismatch"
        if (ea.stage or eb.stage) and ea.stage != eb.stage:
            return False, "stage_mismatch"

    if ea.analysis_scope != eb.analysis_scope:
        return False, "scope_mismatch"

    if (
        (ea.corner_mode == CornerMode.MULTI.value and not ea.corner)
        or (eb.corner_mode == CornerMode.MULTI.value and not eb.corner)
        or ea.corner_mode != eb.corner_mode
        or ea.corner != eb.corner
    ):
        return False, "corner_mismatch"

    return True, None


class RunComparator:
    """Compares two implementation runs, checking validity and calculating deltas."""

    @classmethod
    def compare_runs(
        cls,
        manifest_a_path: str | Path,
        manifest_b_path: str | Path,
        strict_design_check: bool = True,
    ) -> dict[str, Any]:
        man_a = Manifest.load(manifest_a_path)
        man_b = Manifest.load(manifest_b_path)
        mm_a = Manifest.load_metrics_manifest(manifest_a_path)
        mm_b = Manifest.load_metrics_manifest(manifest_b_path)

        design_a = man_a.get("design_name")
        design_b = man_b.get("design_name")

        if strict_design_check and design_a != design_b:
            raise IncompatibleComparisonError(
                f"Incompatible run comparison: Design '{design_a}' vs '{design_b}'",
                details="Runs must target the same design for valid PPA trade-off comparison.",
            )

        is_canon_a = mm_a is not None
        is_canon_b = mm_b is not None
        metrics_a = _extract_metric_map(man_a, mm_a)
        metrics_b = _extract_metric_map(man_b, mm_b)

        all_keys = sorted(set(metrics_a.keys()) | set(metrics_b.keys()))
        comparisons = []

        for key in all_keys:
            ea = metrics_a.get(key)
            eb = metrics_b.get(key)
            val_a = ea.value if ea is not None else None
            val_b = eb.value if eb is not None else None
            unit = (ea.unit if ea is not None else None) or (eb.unit if eb is not None else None)

            comparable, reason = _evaluate_pair(
                ea,
                eb,
                is_canonical_a=is_canon_a,
                is_canonical_b=is_canon_b,
            )

            delta = None
            pct_change = None
            if comparable and ea is not None and eb is not None:
                delta = round(eb.value - ea.value, 4)
                if ea.value != 0:
                    pct_change = round(((eb.value - ea.value) / abs(ea.value)) * 100.0, 2)

            comparisons.append({
                "metric": key,
                "val_a": val_a,
                "val_b": val_b,
                "unit": unit or "-",
                "status_a": ea.status if ea is not None else None,
                "status_b": eb.status if eb is not None else None,
                "delta": delta,
                "pct_change": pct_change,
                "comparable": comparable,
                "incomparable_reason": reason,
            })

        return {
            "run_a": {
                "run_id": man_a.get("run_id"),
                "design": design_a,
                "status": man_a.get("status"),
                "duration": man_a.get("duration_seconds"),
                "metrics_schema_version": mm_a.schema_version if mm_a is not None else "1.0.0",
            },
            "run_b": {
                "run_id": man_b.get("run_id"),
                "design": design_b,
                "status": man_b.get("status"),
                "duration": man_b.get("duration_seconds"),
                "metrics_schema_version": mm_b.schema_version if mm_b is not None else "1.0.0",
            },
            "metrics": comparisons,
        }

    @classmethod
    def generate_markdown(cls, comp_data: dict[str, Any]) -> str:
        ra = comp_data["run_a"]
        rb = comp_data["run_b"]

        lines = [
            "# AutoSilix PPA Run Comparison",
            "",
            "| Attribute | Baseline Run (A) | Comparison Run (B) |",
            "|---|---|---|",
            f"| **Run ID** | `{ra['run_id']}` | `{rb['run_id']}` |",
            f"| **Design** | `{ra['design']}` | `{rb['design']}` |",
            f"| **Status** | `{ra['status']}` | `{rb['status']}` |",
            f"| **Duration** | {ra['duration']}s | {rb['duration']}s |",
        ]
        if "metrics_schema_version" in ra or "metrics_schema_version" in rb:
            lines.append(
                f"| **Metrics Schema** | `{ra.get('metrics_schema_version', '1.0.0')}` | "
                f"`{rb.get('metrics_schema_version', '1.0.0')}` |"
            )

        lines.extend([
            "",
            "## PPA Metric Differences",
            "",
            "| Metric | Run A | Run B | Unit | Delta (B - A) | % Change | Comparability |",
            "|---|---|---|---|---|---|---|",
        ])

        for m in comp_data["metrics"]:
            name = m["metric"]
            va = m["val_a"] if m["val_a"] is not None else "N/A"
            vb = m["val_b"] if m["val_b"] is not None else "N/A"
            unit = m["unit"]
            delta = f"{m['delta']:+}" if m["delta"] is not None else "N/A"
            pct = f"{m['pct_change']:+.2f}%" if m["pct_change"] is not None else "N/A"
            if m.get("comparable", True):
                comp_note = "comparable"
            else:
                comp_note = f"incomparable ({m.get('incomparable_reason') or 'unknown'})"
            lines.append(f"| `{name}` | {va} | {vb} | {unit} | {delta} | {pct} | {comp_note} |")

        lines.extend([
            "",
            "> [!NOTE]",
            "> Percentage changes are calculated relative to Baseline Run (A).",
            "> Negative delta indicates reduction (e.g. smaller area or lower delay).",
        ])

        return "\n".join(lines) + "\n"

    @classmethod
    def generate_csv(cls, comp_data: dict[str, Any]) -> str:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "metric",
            "run_a_value",
            "run_b_value",
            "unit",
            "delta",
            "pct_change",
            "comparable",
            "incomparable_reason",
        ])

        for m in comp_data["metrics"]:
            writer.writerow([
                m["metric"],
                m["val_a"],
                m["val_b"],
                m["unit"],
                m["delta"],
                m["pct_change"],
                m.get("comparable", True),
                m.get("incomparable_reason") or "",
            ])

        return output.getvalue()
