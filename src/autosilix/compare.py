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

VALID_MEASUREMENT_STATUSES = frozenset(status.value for status in MeasurementStatus)


@dataclass(frozen=True)
class _MetricEntry:
    value: Any
    unit: str | None
    status: str | None
    stage: str | None
    analysis_scope: str | None
    corner_mode: str | None
    corner: str | None
    scope_conflict: bool = False
    invalid_legacy_status: bool = False


def _is_finite_number(val: Any) -> bool:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    try:
        return math.isfinite(val)
    except OverflowError:
        return False


def _json_safe_value(val: Any) -> Any:
    if isinstance(val, float) and not math.isfinite(val):
        return str(val)
    return val


def _compute_safe_delta_and_pct(
    val_a: int | float, val_b: int | float
) -> tuple[bool, float | None, float | None]:
    try:
        raw_delta = val_b - val_a
        if not math.isfinite(raw_delta):
            return False, None, None
        delta = round(raw_delta, 4)
        if not math.isfinite(delta):
            return False, None, None
        pct_change: float | None = None
        if val_a != 0:
            raw_pct = (raw_delta / abs(val_a)) * 100.0
            if not math.isfinite(raw_pct):
                return False, None, None
            pct_change = round(raw_pct, 2)
            if not math.isfinite(pct_change):
                return False, None, None
        return True, delta, pct_change
    except (OverflowError, ZeroDivisionError):
        return False, None, None


def _classify_run_schema(man: dict[str, Any], mm: RunMetricsManifest | None) -> str | None:
    if mm is not None:
        return mm.schema_version
    ext_status = man.get("metrics_extraction_status")
    if ext_status in ("FAILED", "SKIPPED"):
        return None
    if ext_status == "LEGACY":
        return "1.0.0"
    if man.get("metrics"):
        return "1.0.0"
    return None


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
            explicit_mv_scope = getattr(mv, "analysis_scope", None)
            dict_scope = metric_scopes.get(k)
            resolved_explicit_scope = explicit_mv_scope or dict_scope or default_scope

            input_scopes: set[str] = set()
            if mv.calculation_inputs:
                input_scopes = {ci.analysis_scope for ci in mv.calculation_inputs if ci.analysis_scope}

            scope_conflict = False
            if len(input_scopes) > 1:
                scope_conflict = True
                scope = None
            elif explicit_mv_scope is not None and dict_scope is not None and explicit_mv_scope != dict_scope:
                scope_conflict = True
                scope = None
            else:
                resolved_input_scope = next(iter(input_scopes)) if len(input_scopes) == 1 else None
                if (
                    resolved_explicit_scope is not None
                    and resolved_input_scope is not None
                    and resolved_explicit_scope != resolved_input_scope
                ):
                    scope_conflict = True
                    scope = None
                else:
                    scope = resolved_explicit_scope if resolved_explicit_scope is not None else resolved_input_scope

            corner = getattr(mv, "corner", None) or metric_corners.get(k) or default_corner
            entries[k] = _MetricEntry(
                value=mv.value,
                unit=mv.unit,
                status=mv.status.value,
                stage=mv.stage,
                analysis_scope=scope,
                corner_mode=default_corner_mode,
                corner=corner,
                scope_conflict=scope_conflict,
            )
        return entries

    raw_metrics = man.get("metrics") or {}
    legacy_entries: dict[str, _MetricEntry] = {}
    for k, v in raw_metrics.items():
        if not isinstance(v, dict):
            continue
        raw_status = v.get("status")
        invalid_legacy_status = False
        if raw_status is None:
            status_val: str | None = None
        elif isinstance(raw_status, MeasurementStatus):
            status_val = raw_status.value
        elif type(raw_status) is str:
            if raw_status in VALID_MEASUREMENT_STATUSES:
                status_val = raw_status
            else:
                status_val = raw_status
                invalid_legacy_status = True
        else:
            status_val = str(raw_status)
            invalid_legacy_status = True

        legacy_entries[k] = _MetricEntry(
            value=v.get("value"),
            unit=v.get("unit"),
            status=status_val,
            stage=v.get("stage"),
            analysis_scope=v.get("analysis_scope"),
            corner_mode=v.get("corner_mode"),
            corner=v.get("corner"),
            invalid_legacy_status=invalid_legacy_status,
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
    if ea.invalid_legacy_status or eb.invalid_legacy_status or MeasurementStatus.INVALID.value in statuses:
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

    if ea.scope_conflict or eb.scope_conflict or ea.analysis_scope != eb.analysis_scope:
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
            val_a = _json_safe_value(ea.value) if ea is not None else None
            val_b = _json_safe_value(eb.value) if eb is not None else None
            unit_a = ea.unit if ea is not None else None
            unit_b = eb.unit if eb is not None else None
            if unit_a == unit_b:
                display_unit = unit_a or "-"
            else:
                display_unit = f"{unit_a or '-'} vs {unit_b or '-'}"

            comparable, reason = _evaluate_pair(
                ea,
                eb,
                is_canonical_a=is_canon_a,
                is_canonical_b=is_canon_b,
            )

            delta = None
            pct_change = None
            if comparable and ea is not None and eb is not None:
                safe_ok, delta, pct_change = _compute_safe_delta_and_pct(ea.value, eb.value)
                if not safe_ok:
                    comparable = False
                    reason = "non_finite_or_bool"

            comparisons.append({
                "metric": key,
                "val_a": val_a,
                "val_b": val_b,
                "unit": display_unit,
                "unit_a": unit_a,
                "unit_b": unit_b,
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
                "metrics_schema_version": _classify_run_schema(man_a, mm_a),
                "metrics_extraction_status": man_a.get("metrics_extraction_status"),
                "metrics_validation_status": (
                    mm_a.metadata.get("validation_status")
                    if mm_a is not None
                    else man_a.get("metrics_validation_status")
                ),
            },
            "run_b": {
                "run_id": man_b.get("run_id"),
                "design": design_b,
                "status": man_b.get("status"),
                "duration": man_b.get("duration_seconds"),
                "metrics_schema_version": _classify_run_schema(man_b, mm_b),
                "metrics_extraction_status": man_b.get("metrics_extraction_status"),
                "metrics_validation_status": (
                    mm_b.metadata.get("validation_status")
                    if mm_b is not None
                    else man_b.get("metrics_validation_status")
                ),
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
                f"| **Metrics Schema** | `{ra.get('metrics_schema_version') or 'N/A'}` | "
                f"`{rb.get('metrics_schema_version') or 'N/A'}` |"
            )
        if ra.get("metrics_extraction_status") is not None or rb.get("metrics_extraction_status") is not None:
            lines.append(
                f"| **Extraction Status** | `{ra.get('metrics_extraction_status') or 'N/A'}` | "
                f"`{rb.get('metrics_extraction_status') or 'N/A'}` |"
            )
        if ra.get("metrics_validation_status") is not None or rb.get("metrics_validation_status") is not None:
            lines.append(
                f"| **Validation Status** | `{ra.get('metrics_validation_status') or 'N/A'}` | "
                f"`{rb.get('metrics_validation_status') or 'N/A'}` |"
            )

        lines.extend([
            "",
            "## PPA Metric Differences",
            "",
            "| Metric | Run A | Run B | Unit | Delta (B - A) | % Change | Comparability | Unit A | Unit B | Status A | Status B |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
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
            ua = m.get("unit_a") or "-"
            ub = m.get("unit_b") or "-"
            sa = m.get("status_a") or "-"
            sb = m.get("status_b") or "-"
            lines.append(
                f"| `{name}` | {va} | {vb} | {unit} | {delta} | {pct} | {comp_note} | {ua} | {ub} | {sa} | {sb} |"
            )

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
            "unit_a",
            "unit_b",
            "status_a",
            "status_b",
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
                m.get("unit_a") or "",
                m.get("unit_b") or "",
                m.get("status_a") or "",
                m.get("status_b") or "",
            ])

        return output.getvalue()
