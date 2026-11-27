"""Observation-preserving metrics normalizer and lexical precision resolver (M1.4d.2).

Implements Section 5.4 and Section 10 of M1_4D_DESIGN_SPECIFICATION.md (Rev 2.7) and
M1_4D_IMPLEMENTATION_PLAN.md (Rev 1.2):
- Deterministic, idempotent (value, unit)-keyed scaling preserving raw evidence.
- MetricObservation identity, stage, role, scope, and corner retention across stages.
- Composite LexicalTokenKey (sha256, canonical_source_path, json_pointer) half-ULP lookup
  without falling back to str(float) guessing or leaf-key search.
- Unknown-metric preservation and strict_definitions mapping-key mismatch enforcement.
- Non-discarding batch diagnostic collection with narrow exception boundaries.
"""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, DefaultContext, InvalidOperation, localcontext
from types import MappingProxyType

from autosilix.exceptions import ValidationError
from autosilix.metrics.definitions import (
    LexicalTokenKey,
    MetricDefinition,
    MetricDefinitionRegistry,
    MetricObservation,
    PrecisionSource,
)
from autosilix.metrics.models import MeasurementStatus, MetricValue
from autosilix.metrics.parsers._common import (
    build_invalid_metric,
    normalize_power_unit_label,
    parse_finite_numeric,
)

_LEXICAL_NUM_RE = re.compile(r"^[+-]?(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$")

# Canonical scaling maps keyed by lowercase trimmed unit label -> (canonical_unit_symbol, factor_to_canonical)
_TIME_FACTORS_NS: dict[str, tuple[str, float]] = {
    "s": ("ns", 1e9),
    "sec": ("ns", 1e9),
    "second": ("ns", 1e9),
    "seconds": ("ns", 1e9),
    "ms": ("ns", 1e6),
    "us": ("ns", 1e3),
    "ns": ("ns", 1.0),
    "ps": ("ns", 1e-3),
    "fs": ("ns", 1e-6),
}

_FREQ_FACTORS_MHZ: dict[str, tuple[str, float]] = {
    "hz": ("MHz", 1e-6),
    "khz": ("MHz", 1e-3),
    "mhz": ("MHz", 1.0),
    "ghz": ("MHz", 1e3),
}

_AREA_FACTORS_UM2: dict[str, tuple[str, float]] = {
    "m^2": ("um^2", 1e12),
    "m2": ("um^2", 1e12),
    "cm^2": ("um^2", 1e8),
    "cm2": ("um^2", 1e8),
    "mm^2": ("um^2", 1e6),
    "mm2": ("um^2", 1e6),
    "um^2": ("um^2", 1.0),
    "um2": ("um^2", 1.0),
    "nm^2": ("um^2", 1e-6),
    "nm2": ("um^2", 1e-6),
}

_LENGTH_FACTORS_UM: dict[str, tuple[str, float]] = {
    "m": ("um", 1e6),
    "mm": ("um", 1e3),
    "um": ("um", 1.0),
    "nm": ("um", 1e-3),
}

_PCT_FACTORS: dict[str, tuple[str, float]] = {
    "%": ("%", 1.0),
    "pct": ("%", 1.0),
    "percent": ("%", 1.0),
    "ratio": ("%", 100.0),
}

_COUNT_FACTORS: dict[str, tuple[str, float]] = {
    "count": ("count", 1.0),
    "counts": ("count", 1.0),
}


@dataclass(frozen=True)
class NormalizationDiagnostic:
    """Immutable diagnostic produced during observation or mapping normalization."""

    code: str
    severity: str  # "INFO" | "WARNING" | "ERROR"
    message: str
    metric_name: str
    observation_id: str | None = None
    dict_key: str | None = None


@dataclass(frozen=True)
class NormalizationBatchResult:
    """Result of batch observation normalization retaining all items, half-ULPs, and diagnostics."""

    observations: tuple[MetricObservation, ...]
    diagnostics: tuple[NormalizationDiagnostic, ...]
    lexical_half_ulps: Mapping[str, float | None]


@dataclass(frozen=True)
class NormalizationMappingResult:
    """Result of dictionary mapping normalization preserving keys/diagnostics safely."""

    metrics: Mapping[str, MetricValue]
    diagnostics: tuple[NormalizationDiagnostic, ...]


def escape_rfc6901(token: str) -> str:
    """Escape a JSON object key per RFC 6901 (~ -> ~0, / -> ~1)."""
    return token.replace("~", "~0").replace("/", "~1")


def make_json_pointer(source_key: str) -> str:
    """Map a flat source key to an RFC 6901 JSON pointer."""
    return f"/{escape_rfc6901(source_key)}"


def resolve_unit_factor(raw_unit: str | None, canonical_unit: str | None) -> float:
    """Return multiplier converting `raw_unit` to `canonical_unit`, or raise ValueError."""
    if canonical_unit is None:
        if raw_unit is None:
            return 1.0
        raise ValueError(f"Expected unit None for unitless metric, got {raw_unit!r}")

    if not raw_unit or not isinstance(raw_unit, str) or not raw_unit.strip():
        raise ValueError(f"Missing unit for metric expecting canonical unit {canonical_unit!r}")

    key = raw_unit.strip().lower()
    if canonical_unit == "mW":
        _, scale = normalize_power_unit_label(raw_unit)
        return scale

    table_by_canonical: dict[str, dict[str, tuple[str, float]]] = {
        "ns": _TIME_FACTORS_NS,
        "MHz": _FREQ_FACTORS_MHZ,
        "um^2": _AREA_FACTORS_UM2,
        "um": _LENGTH_FACTORS_UM,
        "%": _PCT_FACTORS,
        "count": _COUNT_FACTORS,
    }
    table = table_by_canonical.get(canonical_unit)
    if table is not None:
        entry = table.get(key)
        if entry is None:
            raise ValueError(
                f"Incompatible unit {raw_unit!r} for metric expecting canonical unit {canonical_unit!r}"
            )
        return entry[1]

    if raw_unit.strip() == canonical_unit:
        return 1.0
    raise ValueError(f"Unsupported canonical unit mapping: {raw_unit!r} -> {canonical_unit!r}")


def derive_source_half_ulp(
    metric: MetricValue,
    *,
    definition: MetricDefinition | None,
    lexical_tokens: Mapping[LexicalTokenKey, str] | None = None,
    canonical_source_path: str | None = None,
    source_json_pointer: str | None = None,
) -> float | None:
    """Derive half-ULP uncertainty in canonical units strictly from verified lexical string tokens.

    Follows Design Spec Section 5.4 (B-04):
    - Only string tokens indexed by exact (source_file_sha256, canonical_source_path, json_pointer)
      or explicit lexical string `raw_value` tokens are accepted.
    - Never falls back to str(float) on pre-rounded Python floats or leaf-key suffix searches.
    - Returns None when pointer/SHA is absent, token syntax is non-lexical, or precision is UNRESOLVED.
    """
    if definition is not None and definition.precision_policy.source == PrecisionSource.UNRESOLVED:
        return None
    if definition is not None and definition.precision_policy.source == PrecisionSource.EXACT_INTEGER:
        return 0.0

    token: str | None = None
    if lexical_tokens is not None:
        pointer = source_json_pointer
        if pointer is None and metric.source_key:
            pointer = make_json_pointer(metric.source_key)
        src_path = canonical_source_path or metric.source_file
        if metric.source_file_sha256 and src_path and pointer:
            key = LexicalTokenKey(
                source_file_sha256=metric.source_file_sha256,
                canonical_source_path=src_path,
                json_pointer=pointer,
            )
            matched = lexical_tokens.get(key)
            if isinstance(matched, str):
                token = matched

    # When no pre-scanned lexical_tokens entry matched, accept explicit string token ONLY if raw_value is str
    # (never accept a Python float via str(raw_value)) and pointer wasn't required-but-missing in a provided map.
    if token is None and isinstance(metric.raw_value, str):
        if lexical_tokens is None or source_json_pointer is None:
            token = metric.raw_value

    if token is None:
        return None

    m = _LEXICAL_NUM_RE.match(token.strip())
    if not m:
        return None

    frac = m.group(2) or ""
    exp_token = m.group(3)
    if exp_token is not None:
        exp_sign = -1 if exp_token[0] == "-" else 1
        exp_digits = exp_token.lstrip("+-0") or "0"
        if len(exp_digits) > 6:
            return None
        exp = exp_sign * int(exp_digits)
    else:
        exp = 0

    raw_unit = metric.raw_unit if metric.raw_unit is not None else metric.unit
    canonical_unit = definition.canonical_unit if definition is not None else metric.unit

    try:
        factor = resolve_unit_factor(raw_unit, canonical_unit)
    except ValueError:
        return None

    if not math.isfinite(factor) or factor <= 0.0:
        return None

    net_exp = -len(frac) + exp

    # Evaluate 0.5 * 10**net_exp * factor in Decimal space before converting to float so
    # recoverable subnormal raw intermediates (e.g., 1e-308 s scaled by 1e9 -> 5e-300 ns)
    # do not prematurely underflow to zero or subnormal prior to unit scaling.
    with localcontext(DefaultContext.copy()):
        try:
            factor_dec = Decimal(str(factor))
        except InvalidOperation:
            return None

        combined_exp10 = net_exp + factor_dec.adjusted()
        if (
            combined_exp10 < sys.float_info.min_10_exp - 20
            or combined_exp10 > sys.float_info.max_10_exp + 2
        ):
            return None

        try:
            scaled_dec = (Decimal("0.5") * factor_dec).scaleb(net_exp)
            half_ulp = float(scaled_dec)
        except (OverflowError, ValueError, InvalidOperation):
            return None

        if not math.isfinite(half_ulp) or half_ulp <= 0.0:
            return None

        # Accept representable subnormal binary64 values (do not reject solely on
        # half_ulp < sys.float_info.min), but reject floor subnormals near 2**-1074
        # where binary64 rounding drops below ~9 decimal digits (~30 bits) of accuracy.
        if half_ulp < sys.float_info.min:
            rel_error = abs(Decimal.from_float(half_ulp) - scaled_dec) / scaled_dec
            if rel_error > Decimal("1e-9"):
                return None

    return half_ulp


class MetricsNormalizer:
    """Stage-, role-, and precision-preserving normalizer for M1.4 metric observations and mappings."""

    def __init__(
        self,
        definitions: MetricDefinitionRegistry | None = None,
        *,
        strict_definitions: bool = False,
    ) -> None:
        self._definitions = definitions if definitions is not None else MetricDefinitionRegistry()
        self._strict_definitions = strict_definitions

    @property
    def definitions(self) -> MetricDefinitionRegistry:
        """Read-only metric definition registry used by this normalizer."""
        return self._definitions

    @property
    def strict_definitions(self) -> bool:
        """Return whether mapping normalization rejects key mismatches / strict violations."""
        return self._strict_definitions

    def normalize_observation(
        self,
        observation: MetricObservation,
        *,
        lexical_tokens: Mapping[LexicalTokenKey, str] | None = None,
        canonical_source_path: str | None = None,
    ) -> tuple[MetricObservation, tuple[NormalizationDiagnostic, ...]]:
        """Normalize a single MetricObservation idempotently while preserving attribution and raw evidence."""
        metric = observation.metric
        defn = self._definitions.get(observation.metric_name)

        if defn is None and self._strict_definitions:
            raise ValidationError(
                f"Metric '{observation.metric_name}' is not in MetricDefinitionRegistry "
                "and strict_definitions=True."
            )

        if metric.status == MeasurementStatus.UNAVAILABLE:
            return observation, ()

        if metric.status == MeasurementStatus.INVALID:
            return observation, ()

        if defn is None:
            diag = NormalizationDiagnostic(
                code="NORM-UNKNOWN-METRIC-01",
                severity="WARNING",
                message=(
                    f"Metric '{observation.metric_name}' is not in MetricDefinitionRegistry; "
                    "preserved with raw value and unit."
                ),
                metric_name=observation.metric_name,
                observation_id=observation.observation_id,
            )
            return observation, (diag,)

        norm_metric, diags = self._normalize_metric_value(
            metric,
            defn=defn,
            observation_id=observation.observation_id,
        )
        if norm_metric is metric:
            return observation, diags

        normalized_obs = replace(observation, metric=norm_metric)
        return normalized_obs, diags

    def normalize_observations(
        self,
        observations: Sequence[MetricObservation],
        *,
        lexical_tokens: Mapping[LexicalTokenKey, str] | None = None,
        canonical_source_path_by_sha: Mapping[str, str] | None = None,
    ) -> NormalizationBatchResult:
        """Normalize a batch of observations without discarding entries or diagnostics."""
        out_obs: list[MetricObservation] = []
        all_diags: list[NormalizationDiagnostic] = []
        half_ulps: dict[str, float | None] = {}

        for obs in observations:
            src_path = None
            if canonical_source_path_by_sha and obs.metric.source_file_sha256:
                src_path = canonical_source_path_by_sha.get(obs.metric.source_file_sha256)
            norm_obs, diags = self.normalize_observation(
                obs,
                lexical_tokens=lexical_tokens,
                canonical_source_path=src_path,
            )
            out_obs.append(norm_obs)
            all_diags.extend(diags)

            defn = self._definitions.get(norm_obs.metric_name)
            half_ulps[norm_obs.observation_id] = derive_source_half_ulp(
                norm_obs.metric,
                definition=defn,
                lexical_tokens=lexical_tokens,
                canonical_source_path=src_path,
                source_json_pointer=norm_obs.source_json_pointer,
            )

        return NormalizationBatchResult(
            observations=tuple(out_obs),
            diagnostics=tuple(all_diags),
            lexical_half_ulps=MappingProxyType(half_ulps),
        )

    def normalize_mapping(
        self,
        metrics: Mapping[str, MetricValue],
        *,
        strict_definitions: bool | None = None,
    ) -> NormalizationMappingResult:
        """Normalize a dict[str, MetricValue] enforcing F-11 mapping-key mismatch rules."""
        strict = self._strict_definitions if strict_definitions is None else strict_definitions
        out_map: dict[str, MetricValue] = {}
        all_diags: list[NormalizationDiagnostic] = []

        for dict_key, metric in metrics.items():
            if not isinstance(metric, MetricValue):
                raise TypeError(f"Expected MetricValue for key {dict_key!r}, got {type(metric).__name__}")

            if dict_key != metric.name:
                msg = (
                    f"Mapping key {dict_key!r} does not match MetricValue.name {metric.name!r}."
                )
                if strict:
                    raise ValidationError(msg)
                all_diags.append(
                    NormalizationDiagnostic(
                        code="NORM-KEY-MISMATCH-01",
                        severity="WARNING",
                        message=msg,
                        metric_name=metric.name,
                        dict_key=dict_key,
                    )
                )

            defn = self._definitions.get(metric.name)
            if defn is None and strict:
                raise ValidationError(
                    f"Metric '{metric.name}' is not in MetricDefinitionRegistry "
                    "and strict_definitions=True."
                )

            if metric.status in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID):
                out_map[dict_key] = metric
                continue

            if defn is None:
                all_diags.append(
                    NormalizationDiagnostic(
                        code="NORM-UNKNOWN-METRIC-01",
                        severity="WARNING",
                        message=f"Unknown metric '{metric.name}' preserved verbatim.",
                        metric_name=metric.name,
                        dict_key=dict_key,
                    )
                )
                out_map[dict_key] = metric
                continue

            norm_mv, diags = self._normalize_metric_value(metric, defn=defn)
            out_map[dict_key] = norm_mv
            for d in diags:
                all_diags.append(replace(d, dict_key=dict_key))

        return NormalizationMappingResult(
            metrics=MappingProxyType(out_map),
            diagnostics=tuple(all_diags),
        )

    def _normalize_metric_value(
        self,
        metric: MetricValue,
        *,
        defn: MetricDefinition,
        observation_id: str | None = None,
    ) -> tuple[MetricValue, tuple[NormalizationDiagnostic, ...]]:
        """Normalize one active MetricValue to defn.canonical_unit & value_type idempotently."""
        if defn.accepted_units and metric.unit is not None:
            normalized_accepted = {u.lower() for u in defn.accepted_units}
            if metric.unit.strip().lower() not in normalized_accepted and metric.unit != defn.canonical_unit:
                return self._mark_invalid(
                    metric,
                    reason=(
                        f"Unit {metric.unit!r} is not in accepted units {defn.accepted_units} "
                        f"for '{defn.name}'."
                    ),
                    code="NORM-UNIT-INVALID-01",
                    observation_id=observation_id,
                )

        # Idempotent fast path: already in canonical unit with exact numeric type and populated raw provenance.
        val = metric.value
        already_canonical_unit = metric.unit == defn.canonical_unit
        has_raw_evidence = metric.raw_value is not None and metric.raw_unit is not None
        if (
            already_canonical_unit
            and has_raw_evidence
            and not isinstance(val, bool)
            and isinstance(val, (int, float))
            and not (isinstance(val, float) and (math.isnan(val) or math.isinf(val)))
        ):
            if defn.value_type is int and isinstance(val, int):
                return metric, ()
            if defn.value_type is float and isinstance(val, float):
                if val == 0.0 and math.copysign(1.0, val) < 0:
                    return replace(metric, value=0.0), ()
                return metric, ()

        try:
            scale = resolve_unit_factor(metric.unit, defn.canonical_unit)
            if defn.value_type is int:
                numeric_val = parse_finite_numeric(val, float) if scale != 1.0 else parse_finite_numeric(val, int)
                if isinstance(val, float) and scale == 1.0 and not val.is_integer():
                    raise ValueError(f"Non-integer float {val!r} invalid for integer metric '{defn.name}'")
                scaled_num = float(numeric_val) * scale if scale != 1.0 else int(numeric_val)
                if isinstance(scaled_num, float):
                    if not scaled_num.is_integer():
                        raise ValueError(
                            f"Scaled value {scaled_num!r} is not an exact integer for '{defn.name}'"
                        )
                    coerced_value: int | float = int(scaled_num)
                else:
                    coerced_value = int(scaled_num)
            else:
                fval = float(parse_finite_numeric(val, float))
                scaled = fval * scale
                if not math.isfinite(scaled):
                    raise ValueError(f"Scaled float is non-finite for '{defn.name}': {val!r} * {scale}")
                coerced_value = float(f"{scaled:.12g}") if scaled != 0.0 else 0.0
        except (ValueError, TypeError, ArithmeticError, OverflowError, KeyError) as exc:
            return self._mark_invalid(
                metric,
                reason=f"Normalization failed for '{defn.name}': {exc}",
                code="NORM-CONVERT-INVALID-01",
                observation_id=observation_id,
            )

        preserved_raw_val = metric.raw_value if metric.raw_value is not None else metric.value
        preserved_raw_unit = metric.raw_unit if metric.raw_unit is not None else metric.unit

        updated = replace(
            metric,
            value=coerced_value,
            unit=defn.canonical_unit,
            raw_value=preserved_raw_val,
            raw_unit=preserved_raw_unit,
        )
        return updated, ()

    @staticmethod
    def _mark_invalid(
        metric: MetricValue,
        *,
        reason: str,
        code: str,
        observation_id: str | None,
    ) -> tuple[MetricValue, tuple[NormalizationDiagnostic, ...]]:
        invalid_mv = build_invalid_metric(
            name=metric.name,
            category=metric.category,
            unit=metric.unit,
            stage=metric.stage,
            source_file=metric.source_file or "unknown",
            source_file_sha256=metric.source_file_sha256 or ("0" * 64),
            source_key=metric.source_key,
            parser_identity=metric.parser_identity,
            parser_version=metric.parser_version,
            raw_value=metric.raw_value if metric.raw_value is not None else metric.value,
            raw_unit=metric.raw_unit if metric.raw_unit is not None else metric.unit,
            description=metric.description or f"Normalized {metric.name}",
            reason=reason,
        )
        diag = NormalizationDiagnostic(
            code=code,
            severity="ERROR",
            message=reason,
            metric_name=metric.name,
            observation_id=observation_id,
        )
        return invalid_mv, (diag,)
