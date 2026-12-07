"""Shared numeric safety, power normalization, and consistency helpers for M1.4c signoff parsers."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue

# Accepted power unit scaling factors to milliwatts (mW)
_POWER_UNIT_FACTORS: dict[str, tuple[str, float]] = {
    "w": ("W", 1000.0),
    "watt": ("W", 1000.0),
    "watts": ("W", 1000.0),
    "mw": ("mW", 1.0),
    "milliwatt": ("mW", 1.0),
    "milliwatts": ("mW", 1.0),
    "uw": ("uW", 1e-3),
    "microwatt": ("uW", 1e-3),
    "microwatts": ("uW", 1e-3),
    "nw": ("nW", 1e-6),
    "nanowatt": ("nW", 1e-6),
    "nanowatts": ("nW", 1e-6),
    "pw": ("pW", 1e-9),
    "picowatt": ("pW", 1e-9),
    "picowatts": ("pW", 1e-9),
    "kw": ("kW", 1e6),
    "kilowatt": ("kW", 1e6),
    "kilowatts": ("kW", 1e6),
}

_SCI_NUM_RE = re.compile(r"^[+-]?(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$")


@dataclass(frozen=True)
class PowerConsistencyResult:
    """Result of conditional additive power consistency validation."""

    status: str  # "PASSED", "FAILED", "SKIPPED", "UNAVAILABLE"
    delta_mw: float | None
    tolerance_mw: float
    expected_sum_mw: float | None
    reported_total_mw: float | None
    reason: str
    corner: str | None = None
    analysis_scope: str | None = None


def parse_finite_numeric(raw_val: Any, target_type: type[int] | type[float]) -> int | float:
    """Coerce raw_val to target_type while rejecting booleans, NaN, Inf, and overflows."""
    if isinstance(raw_val, bool):
        raise TypeError(f"Expected numeric value, got boolean: {raw_val!r}")
    coerced = target_type(raw_val)
    if isinstance(coerced, float) and (math.isnan(coerced) or math.isinf(coerced)):
        raise ValueError(f"Non-finite numeric value: {coerced}")
    return coerced


def normalize_power_unit_label(raw_unit: str | None) -> tuple[str, float]:
    """Return canonical (unit_symbol, scale_to_mw) or raise ValueError if unsupported."""
    if not raw_unit or not isinstance(raw_unit, str) or not raw_unit.strip():
        raise ValueError(f"Missing or empty power unit: {raw_unit!r}")
    key = raw_unit.strip().lower()
    if key not in _POWER_UNIT_FACTORS:
        raise ValueError(f"Unsupported power unit: {raw_unit!r}")
    return _POWER_UNIT_FACTORS[key]


def normalize_power_to_mw(raw_val: Any, raw_unit: str) -> tuple[float, float, str]:
    """Validate non-negative finite power value and normalize it to mW.

    Returns:
        (normalized_mw, numeric_raw_value, canonical_raw_unit)
    """
    canon_unit, scale = normalize_power_unit_label(raw_unit)
    fval = float(parse_finite_numeric(raw_val, float))
    if fval < 0.0:
        raise ValueError(f"Negative power value is physically invalid: {fval} {canon_unit}")
    normalized = fval * scale
    if math.isnan(normalized) or math.isinf(normalized):
        raise ValueError(f"Power value overflowed normalization to mW: {raw_val!r} {canon_unit}")
    # Strip binary floating-point representation noise while keeping 12 significant digits
    clean_mw = float(f"{normalized:.12g}") if normalized != 0.0 else 0.0
    return clean_mw, fval, canon_unit


def compute_half_ulp_mw(raw_token: str, raw_unit: str) -> float:
    """Compute half-ULP uncertainty in mW from a formatted numeric literal string."""
    _, scale = normalize_power_unit_label(raw_unit)
    m = _SCI_NUM_RE.match(raw_token.strip())
    if not m:
        return 0.0
    frac = m.group(2) or ""
    exp = int(m.group(3)) if m.group(3) is not None else 0
    ulp_in_raw_unit = 10.0 ** (-len(frac) + exp)
    return 0.5 * ulp_in_raw_unit * scale


def build_invalid_metric(
    *,
    name: str,
    category: MetricCategory,
    unit: str | None,
    stage: str,
    source_file: str,
    source_file_sha256: str,
    source_key: str | None,
    parser_identity: str,
    parser_version: str,
    raw_value: Any,
    raw_unit: str | None,
    description: str,
    reason: str,
) -> MetricValue:
    """Construct a standardized MeasurementStatus.INVALID metric with preserved evidence."""
    return MetricValue(
        name=name,
        category=category,
        value=None,
        unit=unit,
        status=MeasurementStatus.INVALID,
        stage=stage,
        source_file=source_file,
        source_file_sha256=source_file_sha256,
        source_key=source_key,
        parser_identity=parser_identity,
        parser_version=parser_version,
        raw_value=raw_value,
        raw_unit=raw_unit,
        description=description,
        notes=reason,
        validation_status=f"FAILED: {reason}",
    )


def evaluate_power_consistency(
    power_metrics: dict[str, MetricValue],
    *,
    tolerance_mw: float = 1e-3,
    component_contexts: dict[str, tuple[str | None, str | None]] | None = None,
) -> PowerConsistencyResult:
    """Perform conditional additive power consistency validation.

    Checks: |P_total - (P_internal + P_switching + P_leakage)| <= tolerance_mw.

    Executed ONLY when all four components exist, carry valid reported/measured
    status, have unit 'mW', and share compatible corner and analysis_scope.
    If insufficient evidence exists, returns SKIPPED/UNAVAILABLE without
    invalidating partial available metrics.
    """
    required = ("total_power", "internal_power", "switching_power", "leakage_power")
    present = {k: power_metrics.get(k) for k in required}

    if all(m is None or m.status == MeasurementStatus.UNAVAILABLE for m in present.values()):
        return PowerConsistencyResult(
            status="UNAVAILABLE",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason="All power components are unavailable; consistency check not applicable.",
        )

    missing_or_unavail = [
        k
        for k, m in present.items()
        if m is None or m.value is None or m.status in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID)
    ]
    if missing_or_unavail:
        reason = (
            f"Skipped additive power consistency check: missing or invalid components "
            f"({', '.join(missing_or_unavail)})."
        )
        for m in present.values():
            if m is not None and m.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                m.validation_status = f"SKIPPED: {reason}"
        return PowerConsistencyResult(
            status="SKIPPED",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason=reason,
        )

    # Check unit compatibility (all must be normalized to 'mW')
    non_mw = [k for k, m in present.items() if m is not None and m.unit != "mW"]
    if non_mw:
        reason = f"Skipped additive power consistency check: incompatible units on {', '.join(non_mw)}."
        for m in present.values():
            if m is not None and m.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                m.validation_status = f"SKIPPED: {reason}"
        return PowerConsistencyResult(
            status="SKIPPED",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason=reason,
        )

    # Check corner and analysis_scope compatibility (complete explicit context required for every component)
    if component_contexts is None:
        reason = (
            "Skipped additive power consistency check: component_contexts is required "
            "to verify matching corner and analysis_scope."
        )
        for m in present.values():
            if m is not None and m.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                m.validation_status = f"SKIPPED: {reason}"
        return PowerConsistencyResult(
            status="SKIPPED",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason=reason,
        )

    missing_ctx_keys = [k for k in required if k not in component_contexts]
    if missing_ctx_keys:
        reason = (
            f"Skipped additive power consistency check: incomplete component_contexts "
            f"(missing keys: {', '.join(missing_ctx_keys)})."
        )
        for m in present.values():
            if m is not None and m.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                m.validation_status = f"SKIPPED: {reason}"
        return PowerConsistencyResult(
            status="SKIPPED",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason=reason,
        )

    incomplete_ctx_values = [
        k
        for k in required
        if not component_contexts[k][0]
        or not str(component_contexts[k][0]).strip()
        or not component_contexts[k][1]
        or not str(component_contexts[k][1]).strip()
    ]
    if incomplete_ctx_values:
        reason = (
            f"Skipped additive power consistency check: empty or None corner/scope in "
            f"component_contexts for {', '.join(incomplete_ctx_values)}."
        )
        for m in present.values():
            if m is not None and m.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                m.validation_status = f"SKIPPED: {reason}"
        return PowerConsistencyResult(
            status="SKIPPED",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason=reason,
        )

    corners = {str(component_contexts[k][0]).strip() for k in required}
    scopes = {str(component_contexts[k][1]).strip() for k in required}
    if len(corners) > 1 or len(scopes) > 1:
        reason = (
            f"Skipped additive power consistency check: mismatched context "
            f"(corners={sorted(corners)}, scopes={sorted(scopes)})."
        )
        for m in present.values():
            if m is not None and m.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                m.validation_status = f"SKIPPED: {reason}"
        return PowerConsistencyResult(
            status="SKIPPED",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason=reason,
        )

    # Check source provenance (source_file and stage) consistency across all 4 components
    source_files = {m.source_file for m in present.values() if m is not None}
    stages = {m.stage for m in present.values() if m is not None}
    if any(not s or not str(s).strip() for s in source_files) or len(source_files) > 1:
        reason = (
            f"Skipped additive power consistency check: missing or mismatched source_file "
            f"provenance ({sorted(str(s) for s in source_files)})."
        )
        for m in present.values():
            if m is not None and m.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                m.validation_status = f"SKIPPED: {reason}"
        return PowerConsistencyResult(
            status="SKIPPED",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason=reason,
        )

    if any(not st or not str(st).strip() for st in stages) or len(stages) > 1:
        reason = (
            f"Skipped additive power consistency check: missing or mismatched stage "
            f"provenance ({sorted(str(st) for st in stages)})."
        )
        for m in present.values():
            if m is not None and m.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                m.validation_status = f"SKIPPED: {reason}"
        return PowerConsistencyResult(
            status="SKIPPED",
            delta_mw=None,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=None,
            reported_total_mw=None,
            reason=reason,
        )
    resolved_corner = next(iter(corners))
    resolved_scope = next(iter(scopes))

    p_tot = float(present["total_power"].value)  # type: ignore[union-attr, arg-type]
    p_int = float(present["internal_power"].value)  # type: ignore[union-attr, arg-type]
    p_sw = float(present["switching_power"].value)  # type: ignore[union-attr, arg-type]
    p_leak = float(present["leakage_power"].value)  # type: ignore[union-attr, arg-type]

    expected_sum = p_int + p_sw + p_leak
    delta = abs(p_tot - expected_sum)

    if delta <= tolerance_mw:
        reason = (
            f"Additive power consistency passed: |{p_tot:.6g} - {expected_sum:.6g}| = "
            f"{delta:.6g} mW <= tolerance {tolerance_mw:.6g} mW."
        )
        for m in present.values():
            if m is not None:
                m.validation_status = f"PASSED: {reason}"
        return PowerConsistencyResult(
            status="PASSED",
            delta_mw=delta,
            tolerance_mw=tolerance_mw,
            expected_sum_mw=expected_sum,
            reported_total_mw=p_tot,
            reason=reason,
            corner=resolved_corner,
            analysis_scope=resolved_scope,
        )

    reason = (
        f"Additive power consistency mismatch: total_power={p_tot:.6g} mW vs "
        f"sum(internal+switching+leakage)={expected_sum:.6g} mW "
        f"(delta={delta:.6g} mW > tolerance={tolerance_mw:.6g} mW)."
    )
    for k, m in present.items():
        if m is not None:
            m.validation_status = f"FAILED: {reason}"
            if k == "total_power":
                m.status = MeasurementStatus.INVALID
                m.value = None
                m.notes = f"{m.notes} {reason}".strip() if m.notes else reason
    return PowerConsistencyResult(
        status="FAILED",
        delta_mw=delta,
        tolerance_mw=tolerance_mw,
        expected_sum_mw=expected_sum,
        reported_total_mw=p_tot,
        reason=reason,
        corner=resolved_corner,
        analysis_scope=resolved_scope,
    )
