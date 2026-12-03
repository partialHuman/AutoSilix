"""Four-layer corner- and precision-aware metrics validator (M1.4d.3).

Implements M1_4D_DESIGN_SPECIFICATION.md (Rev 2.7), M1_4D_IMPLEMENTATION_PLAN.md (Rev 1.2),
and the accepted M1.4d.3 planning specifications (M3-P01–P05, M3-R01–R10):
- Layer 1: Schema & domain validation (DOM-TYPE-01, DOM-UNIT-01, DOM-RANGE-01, DOM-STATUS-01).
- Layer 2: Stage alignment, DAG integrity, multi-corner isolation, and OD-03 DRC handling.
- Layer 3: Intra-report timing (TIM-INTRA-01) and non-mutating power consistency (PWR-INTRA-01).
- Layer 4: Cross-report rounding bounds (TIM-XREF-01), scoped OpenSTA counts (TIM-XREF-CNT-01),
  and area/buffer cross-checks (XM-AREA-01, XM-BUF-01) preserving OD-01 and OD-02.
"""

from __future__ import annotations

import copy
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import PurePath
from types import MappingProxyType
from typing import Any

from autosilix.exceptions import ValidationError
from autosilix.metrics.definitions import (
    CanonicalStage,
    CornerIdentity,
    CornerKind,
    CornerMode,
    ExtractionContext,
    MetricDefinition,
    MetricDefinitionRegistry,
    MetricObservation,
    ReportRole,
    ScopeType,
    _find_missing_prerequisites,
    is_observation_stage_eligible,
)
from autosilix.metrics.models import MeasurementStatus, MetricValue
from autosilix.metrics.normalizer import NormalizationBatchResult
from autosilix.metrics.parsers._common import evaluate_power_consistency
from autosilix.metrics.registry import OrfsProvenanceStatus

_LAYER_ORDER: dict[str, int] = {
    "domain": 1,
    "stage": 2,
    "intra": 3,
    "cross": 4,
}

_OPENSTA_COUNT_METRICS: frozenset[str] = frozenset(
    {
        "setup_violation_count",
        "hold_violation_count",
        "max_slew_violation_count",
        "max_cap_violation_count",
        "max_fanout_violation_count",
    }
)

_POWER_COMPONENTS: tuple[str, ...] = (
    "total_power",
    "internal_power",
    "switching_power",
    "leakage_power",
)


class ValidationSeverity(str, Enum):
    """Orthogonal finding severity."""

    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class ValidationDisposition(str, Enum):
    """Orthogonal finding execution disposition."""

    PASSED = "PASSED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class ValidationStatus(str, Enum):
    """Canonical validation status for outcomes and aggregate reports."""

    PASSED = "PASSED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    UNRESOLVED = "UNRESOLVED"


class ToleranceTier(str, Enum):
    """Precision tier distinguishing rounding bounds from engineering tolerances."""

    ROUNDING = "rounding"
    ENGINEERING = "engineering"


def _qualname(obj: Any) -> str:
    cls = type(obj)
    return f"{cls.__module__}.{cls.__qualname__}"


def _canonical_supported_key(val: Any) -> tuple[int, str, Any]:
    """Return a deterministic structural sort key for supported immutable values."""
    if val is None:
        return (0, "none", 0)
    if isinstance(val, bool):
        return (1, "bool", int(val))
    if isinstance(val, Enum):
        return (2, f"enum:{_qualname(val)}", _canonical_supported_key(val.value))
    if isinstance(val, int):
        return (3, "int", val)
    if isinstance(val, float):
        return (4, "float", 0.0 if val == 0.0 else val)
    if isinstance(val, str):
        return (5, "str", val)
    if isinstance(val, PurePath):
        return (6, "path", val.as_posix())
    if isinstance(val, tuple):
        return (7, "tuple", tuple(_canonical_supported_key(e) for e in val))
    if isinstance(val, frozenset):
        return (8, "frozenset", tuple(sorted(_canonical_supported_key(e) for e in val)))
    if isinstance(val, MappingProxyType):
        return (
            9,
            "map",
            tuple((k, _canonical_supported_key(val[k])) for k in sorted(val.keys())),
        )
    return (99, _qualname(val), "")


def _deterministic_set_sort_key(elem: Any) -> tuple[int, str, Any]:
    """Total, exception-free sort key for set/frozenset elements without calling repr()."""
    if elem is None:
        return (0, "none", 0)
    if isinstance(elem, bool):
        return (0, "bool", int(elem))
    if isinstance(elem, Enum):
        return (0, f"enum:{_qualname(elem)}", _deterministic_set_sort_key(elem.value))
    if isinstance(elem, int):
        return (0, "int", elem)
    if isinstance(elem, float):
        if math.isnan(elem):
            return (0, "float_nan", 0)
        if math.isinf(elem):
            return (0, "float_inf", 1 if elem > 0 else -1)
        return (0, "float", 0.0 if elem == 0.0 else elem)
    if isinstance(elem, str):
        return (0, "str", elem)
    if isinstance(elem, PurePath):
        return (0, "path", elem.as_posix())
    if isinstance(elem, tuple):
        return (0, "tuple", tuple(_deterministic_set_sort_key(e) for e in elem))
    if isinstance(elem, frozenset):
        return (0, "frozenset", tuple(sorted(_deterministic_set_sort_key(e) for e in elem)))
    return (1, _qualname(elem), "")


def _deterministic_raw_key_sort_key(key: Any) -> tuple[int, str]:
    """Deterministic sort key for raw mapping keys before type(k) is str validation."""
    if type(key) is str:
        return (0, key)
    return (1, _qualname(key))


def _validate_deeply_immutable_enum_value(val: Any, path: str) -> None:
    """Validate that Enum.value contains only deeply immutable supported types (no Mappings)."""
    if val is None or isinstance(val, (bool, int, str, PurePath)):
        return
    if isinstance(val, Enum):
        _validate_deeply_immutable_enum_value(val.value, f"{path}.value")
        return
    if isinstance(val, float):
        if not math.isfinite(val):
            raise ValidationError(f"Non-finite float in Enum.value at {path}")
        return
    if isinstance(val, tuple):
        for idx, item in enumerate(val):
            _validate_deeply_immutable_enum_value(item, f"{path}[{idx}]")
        return
    if isinstance(val, frozenset):
        ordered = sorted(val, key=_deterministic_set_sort_key)
        for idx, item in enumerate(ordered):
            _validate_deeply_immutable_enum_value(item, f"{path}[set:{idx}]")
        return
    raise ValidationError(
        f"Unsupported or potentially mutable Enum.value type '{_qualname(val)}' at {path}"
    )


def _validate_and_freeze_context(val: Any, path: str) -> Any:
    """Recursively validate against the closed whitelist and detach mutable containers."""
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, Enum):
        _validate_deeply_immutable_enum_value(val.value, f"{path}.value")
        return val
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        if not math.isfinite(val):
            raise ValidationError(f"Non-finite float in finding context at {path}")
        return val
    if isinstance(val, str):
        return val
    if isinstance(val, PurePath):
        return val
    if isinstance(val, (list, tuple)):
        return tuple(_validate_and_freeze_context(item, f"{path}[{idx}]") for idx, item in enumerate(val))
    if isinstance(val, (set, frozenset)):
        ordered = sorted(val, key=_deterministic_set_sort_key)
        frozen_items = [
            _validate_and_freeze_context(item, f"{path}[set:{idx}]") for idx, item in enumerate(ordered)
        ]
        return frozenset(frozen_items)
    if isinstance(val, Mapping):
        ordered_keys = sorted(val.keys(), key=_deterministic_raw_key_sort_key)
        for raw_key in ordered_keys:
            if type(raw_key) is not str:
                raise ValidationError(
                    f"Non-string mapping key of type '{_qualname(raw_key)}' at {path}"
                )
        detached: dict[str, Any] = {}
        for key in ordered_keys:
            detached[key] = _validate_and_freeze_context(val[key], f"{path}[{key!r}]")
        return MappingProxyType(detached)
    raise ValidationError(f"Unsupported context value type '{_qualname(val)}' at {path}")


def _serialize_context_value(val: Any) -> Any:
    """Recursively convert frozen context values into detached JSON-compatible structures."""
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, Enum):
        return _serialize_context_value(val.value)
    if isinstance(val, PurePath):
        return val.as_posix()
    if isinstance(val, tuple):
        return [_serialize_context_value(item) for item in val]
    if isinstance(val, frozenset):
        ordered = sorted(val, key=_canonical_supported_key)
        return [_serialize_context_value(item) for item in ordered]
    if isinstance(val, Mapping):
        return {k: _serialize_context_value(val[k]) for k in sorted(val.keys())}
    raise ValidationError(f"Cannot serialize unsupported context type '{_qualname(val)}'")


@dataclass(frozen=True)
class ValidationFinding:
    """Immutable, recursively detached finding emitted by MetricsValidator."""

    code: str
    layer: str
    severity: ValidationSeverity
    disposition: ValidationDisposition
    message: str
    metric_names: tuple[str, ...] = ()
    observation_ids: tuple[str, ...] = ()
    tolerance_tier: ToleranceTier | None = None
    context: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code.strip():
            raise ValidationError("ValidationFinding 'code' must be a non-empty string.")
        if not isinstance(self.layer, str) or not self.layer.strip():
            raise ValidationError("ValidationFinding 'layer' must be a non-empty string.")
        if not isinstance(self.severity, ValidationSeverity):
            object.__setattr__(self, "severity", ValidationSeverity(self.severity))
        if not isinstance(self.disposition, ValidationDisposition):
            object.__setattr__(self, "disposition", ValidationDisposition(self.disposition))
        if self.tolerance_tier is not None and not isinstance(self.tolerance_tier, ToleranceTier):
            object.__setattr__(self, "tolerance_tier", ToleranceTier(self.tolerance_tier))
        object.__setattr__(self, "metric_names", tuple(self.metric_names))
        object.__setattr__(self, "observation_ids", tuple(self.observation_ids))
        if not isinstance(self.context, Mapping):
            raise ValidationError(
                f"ValidationFinding 'context' must be a Mapping, got {_qualname(self.context)}"
            )
        frozen_ctx = _validate_and_freeze_context(self.context, "context")
        object.__setattr__(self, "context", frozen_ctx)

    def to_dict(self) -> dict[str, Any]:
        """Return a detached JSON-compatible dictionary representation."""
        return {
            "code": self.code,
            "layer": self.layer,
            "severity": self.severity.value,
            "disposition": self.disposition.value,
            "message": self.message,
            "metric_names": list(self.metric_names),
            "observation_ids": list(self.observation_ids),
            "tolerance_tier": self.tolerance_tier.value if self.tolerance_tier is not None else None,
            "context": _serialize_context_value(self.context),
        }


@dataclass(frozen=True)
class ValidationOutcome:
    """Per-observation validation outcome derived deterministically from findings."""

    observation_id: str
    metric_name: str
    canonical_stage: CanonicalStage
    report_role: ReportRole
    corner: CornerIdentity
    analysis_scope: ScopeType
    status: ValidationStatus
    effective_measurement_status: MeasurementStatus
    invalidated: bool
    findings: tuple[ValidationFinding, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a detached JSON-compatible dictionary representation."""
        return {
            "observation_id": self.observation_id,
            "metric_name": self.metric_name,
            "canonical_stage": self.canonical_stage.value,
            "report_role": self.report_role.value,
            "corner": {"name": self.corner.name, "kind": self.corner.kind.value},
            "analysis_scope": self.analysis_scope.value,
            "status": self.status.value,
            "effective_measurement_status": self.effective_measurement_status.value,
            "invalidated": self.invalidated,
            "findings": [f.to_dict() for f in self.findings],
        }


@dataclass(frozen=True)
class ValidationReport:
    """Aggregate four-layer validation report preserving all findings and outcomes."""

    status: ValidationStatus
    findings: tuple[ValidationFinding, ...]
    outcomes_by_observation: Mapping[str, ValidationOutcome]
    outcomes_by_metric: Mapping[str, tuple[ValidationOutcome, ...]]
    invalidated_observation_ids: frozenset[str]
    counts: Mapping[str, int]

    def to_dict(self) -> dict[str, Any]:
        """Return a detached JSON-compatible dictionary representation."""
        return {
            "status": self.status.value,
            "findings": [f.to_dict() for f in self.findings],
            "outcomes_by_observation": {
                obs_id: self.outcomes_by_observation[obs_id].to_dict()
                for obs_id in sorted(self.outcomes_by_observation.keys())
            },
            "outcomes_by_metric": {
                name: [outcome.to_dict() for outcome in self.outcomes_by_metric[name]]
                for name in sorted(self.outcomes_by_metric.keys())
            },
            "invalidated_observation_ids": sorted(self.invalidated_observation_ids),
            "counts": {k: self.counts[k] for k in sorted(self.counts.keys())},
        }


def _finding_sort_key(finding: ValidationFinding) -> tuple[int, str, tuple[str, ...], tuple[str, ...], str]:
    return (
        _LAYER_ORDER.get(finding.layer, 99),
        finding.code,
        finding.metric_names,
        finding.observation_ids,
        finding.message,
    )


def _derive_outcome_status(
    applicable_findings: Sequence[ValidationFinding],
    effective_status: MeasurementStatus,
    invalidated: bool,
) -> ValidationStatus:
    """Derive ValidationOutcome.status deterministically from applicable findings."""
    if invalidated or effective_status == MeasurementStatus.INVALID:
        return ValidationStatus.FAILED
    if any(f.disposition == ValidationDisposition.FAILED for f in applicable_findings):
        return ValidationStatus.FAILED
    if any(bool(f.context.get("unresolved")) for f in applicable_findings):
        return ValidationStatus.UNRESOLVED
    if not applicable_findings:
        return ValidationStatus.SKIPPED
    if all(f.disposition == ValidationDisposition.SKIPPED for f in applicable_findings):
        return ValidationStatus.SKIPPED
    if any(f.disposition == ValidationDisposition.PASSED for f in applicable_findings):
        return ValidationStatus.PASSED
    return ValidationStatus.SKIPPED


def _derive_report_status(
    *,
    observations: Sequence[MetricObservation],
    findings: Sequence[ValidationFinding],
    outcomes: Sequence[ValidationOutcome],
    invalidated_ids: frozenset[str],
    counts: Mapping[str, int],
) -> ValidationStatus:
    """Derive aggregate ValidationReport.status following FAILED > UNRESOLVED > SKIPPED > PASSED."""
    if (
        invalidated_ids
        or any(o.status == ValidationStatus.FAILED for o in outcomes)
        or any(o.effective_measurement_status == MeasurementStatus.INVALID for o in outcomes)
        or any(f.disposition == ValidationDisposition.FAILED for f in findings)
    ):
        return ValidationStatus.FAILED

    if any(o.status == ValidationStatus.UNRESOLVED for o in outcomes) or any(
        bool(f.context.get("unresolved")) for f in findings
    ):
        return ValidationStatus.UNRESOLVED

    if counts["passed"] == 0 and (
        counts["skipped"] > 0 or any(o.status == ValidationStatus.SKIPPED for o in outcomes)
    ):
        return ValidationStatus.SKIPPED

    if not observations and counts["total_findings"] == 0:
        return ValidationStatus.PASSED

    if counts["passed"] > 0:
        return ValidationStatus.PASSED

    return ValidationStatus.SKIPPED


class MetricsValidator:
    """Four-layer corner- and precision-aware validator for normalized MetricObservations."""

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
        """Read-only metric definition registry used by this validator."""
        return self._definitions

    @property
    def strict_definitions(self) -> bool:
        """Return whether unknown metrics are rejected as FAILED."""
        return self._strict_definitions

    def validate_batch(
        self,
        batch: NormalizationBatchResult,
        *,
        orfs_provenance: OrfsProvenanceStatus = OrfsProvenanceStatus.UNKNOWN,
        corner_mode: CornerMode = CornerMode.SINGLE,
        resolved_corner: CornerIdentity | None = None,
        requested_stage: CanonicalStage | None = None,
        executed_stages: tuple[CanonicalStage, ...] | None = None,
        tool_backend: str = "orfs",
        timing_analysis_valid: bool | None = None,
        strict_dag: bool = True,
    ) -> ValidationReport:
        """Validate a NormalizationBatchResult without mutating caller objects."""
        return self.validate(
            batch.observations,
            lexical_half_ulps=batch.lexical_half_ulps,
            orfs_provenance=orfs_provenance,
            corner_mode=corner_mode,
            resolved_corner=resolved_corner,
            requested_stage=requested_stage,
            executed_stages=executed_stages,
            tool_backend=tool_backend,
            timing_analysis_valid=timing_analysis_valid,
            strict_dag=strict_dag,
        )

    def validate(
        self,
        observations: Sequence[MetricObservation],
        *,
        lexical_half_ulps: Mapping[str, float | None] | None = None,
        orfs_provenance: OrfsProvenanceStatus = OrfsProvenanceStatus.UNKNOWN,
        corner_mode: CornerMode = CornerMode.SINGLE,
        resolved_corner: CornerIdentity | None = None,
        requested_stage: CanonicalStage | None = None,
        executed_stages: tuple[CanonicalStage, ...] | None = None,
        tool_backend: str = "orfs",
        timing_analysis_valid: bool | None = None,
        strict_dag: bool = True,
    ) -> ValidationReport:
        """Execute all four validation layers deterministically without mutating inputs."""
        half_ulps = lexical_half_ulps if lexical_half_ulps is not None else {}
        seen_ids: set[str] = set()
        for obs in observations:
            if obs.observation_id in seen_ids:
                raise ValidationError(f"Duplicate observation_id in validation batch: {obs.observation_id!r}")
            seen_ids.add(obs.observation_id)

        all_findings: list[ValidationFinding] = []
        invalidated_ids: set[str] = set()

        # Layer 1: Schema & Domain
        for obs in observations:
            defn = self._definitions.get(obs.metric_name)
            l1_findings, l1_invalid = self._validate_layer1_domain(obs, defn)
            all_findings.extend(l1_findings)
            if l1_invalid:
                invalidated_ids.add(obs.observation_id)

        # Layer 2: Stage-Aware & Corner Isolation
        extraction_ctx: ExtractionContext | None = None
        if requested_stage is not None:
            if executed_stages is not None:
                # Validate executed_stages via ExtractionContext rules; strict_dag raises ValidationError.
                extraction_ctx = ExtractionContext(
                    requested_stage=requested_stage,
                    tool_backend=tool_backend,
                    executed_stages=executed_stages,
                    strict_dag=strict_dag,
                    corner_mode=corner_mode,
                    corner=resolved_corner,
                    strict_definitions=self._strict_definitions,
                )
                for diag in extraction_ctx.dag_diagnostics:
                    all_findings.append(
                        ValidationFinding(
                            code=diag.code,
                            layer="stage",
                            severity=ValidationSeverity(diag.severity),
                            disposition=ValidationDisposition(diag.disposition),
                            message=diag.message,
                            context=dict(diag.context),
                        )
                    )
            else:
                extraction_ctx = ExtractionContext(
                    requested_stage=requested_stage,
                    tool_backend=tool_backend,
                    executed_stages=None,
                    strict_dag=strict_dag,
                    corner_mode=corner_mode,
                    corner=resolved_corner,
                    strict_definitions=self._strict_definitions,
                )
        elif executed_stages is not None:
            # Check direct prerequisite order when executed_stages is supplied without requested_stage
            missing = _find_missing_prerequisites(executed_stages, executed_stages[-1]) if executed_stages else []
            if missing:
                msg = f"Skipped or out-of-order prerequisite(s): {[s.value for s in missing]}"
                if strict_dag:
                    raise ValidationError(msg)
                all_findings.append(
                    ValidationFinding(
                        code="STAGE-DAG-01",
                        layer="stage",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message=msg,
                        context={"missing_prerequisites": [s.value for s in missing]},
                    )
                )

        stage_eligible_active: list[MetricObservation] = []
        for obs in observations:
            defn = self._definitions.get(obs.metric_name)
            if defn is None:
                continue
            l2_findings, l2_invalid, eligible_for_downstream = self._validate_layer2_stage_and_corner(
                obs,
                defn,
                extraction_ctx=extraction_ctx,
                corner_mode=corner_mode,
                resolved_corner=resolved_corner,
                already_invalidated=obs.observation_id in invalidated_ids,
            )
            all_findings.extend(l2_findings)
            if l2_invalid:
                invalidated_ids.add(obs.observation_id)
            elif (
                eligible_for_downstream
                and obs.observation_id not in invalidated_ids
                and obs.metric.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID)
            ):
                stage_eligible_active.append(obs)

        # Layer 3: Intra-Report Consistency
        l3_findings, l3_invalidated = self._validate_layer3_intra(
            stage_eligible_active,
            half_ulps=half_ulps,
            timing_analysis_valid=timing_analysis_valid,
        )
        all_findings.extend(l3_findings)
        invalidated_ids.update(l3_invalidated)

        # Layer 4: Cross-Report, Precision Tiers & Geometry/Resource
        cross_candidates = [obs for obs in stage_eligible_active if obs.observation_id not in invalidated_ids]
        l4_findings, l4_invalidated = self._validate_layer4_cross(
            cross_candidates,
            half_ulps=half_ulps,
            orfs_provenance=orfs_provenance,
        )
        all_findings.extend(l4_findings)
        invalidated_ids.update(l4_invalidated)

        sorted_findings = tuple(sorted(all_findings, key=_finding_sort_key))

        findings_by_obs: dict[str, list[ValidationFinding]] = {obs.observation_id: [] for obs in observations}
        for finding in sorted_findings:
            for obs_id in finding.observation_ids:
                if obs_id in findings_by_obs:
                    findings_by_obs[obs_id].append(finding)

        outcomes_by_obs: dict[str, ValidationOutcome] = {}
        by_metric_tmp: dict[str, list[ValidationOutcome]] = {}
        for obs in observations:
            obs_findings = tuple(findings_by_obs[obs.observation_id])
            is_invalidated = obs.observation_id in invalidated_ids
            eff_status = MeasurementStatus.INVALID if is_invalidated else obs.metric.status
            outcome_status = _derive_outcome_status(obs_findings, eff_status, is_invalidated)
            outcome = ValidationOutcome(
                observation_id=obs.observation_id,
                metric_name=obs.metric_name,
                canonical_stage=obs.canonical_stage,
                report_role=obs.report_role,
                corner=obs.corner,
                analysis_scope=obs.analysis_scope,
                status=outcome_status,
                effective_measurement_status=eff_status,
                invalidated=is_invalidated,
                findings=obs_findings,
            )
            outcomes_by_obs[obs.observation_id] = outcome
            by_metric_tmp.setdefault(obs.metric_name, []).append(outcome)

        outcomes_by_metric: dict[str, tuple[ValidationOutcome, ...]] = {}
        for metric_name, outcome_list in by_metric_tmp.items():
            ordered = sorted(
                outcome_list,
                key=lambda o: (
                    o.canonical_stage.value,
                    o.report_role.value,
                    o.corner.name,
                    o.observation_id,
                ),
            )
            outcomes_by_metric[metric_name] = tuple(ordered)

        counts_dict = {
            "passed": sum(1 for f in sorted_findings if f.disposition == ValidationDisposition.PASSED),
            "failed": sum(1 for f in sorted_findings if f.disposition == ValidationDisposition.FAILED),
            "skipped": sum(1 for f in sorted_findings if f.disposition == ValidationDisposition.SKIPPED),
            "info": sum(1 for f in sorted_findings if f.severity == ValidationSeverity.INFO),
            "warning": sum(1 for f in sorted_findings if f.severity == ValidationSeverity.WARNING),
            "error": sum(1 for f in sorted_findings if f.severity == ValidationSeverity.ERROR),
            "total_findings": len(sorted_findings),
        }

        frozen_invalidated = frozenset(invalidated_ids)
        report_status = _derive_report_status(
            observations=observations,
            findings=sorted_findings,
            outcomes=tuple(outcomes_by_obs.values()),
            invalidated_ids=frozen_invalidated,
            counts=counts_dict,
        )

        return ValidationReport(
            status=report_status,
            findings=sorted_findings,
            outcomes_by_observation=MappingProxyType(outcomes_by_obs),
            outcomes_by_metric=MappingProxyType(outcomes_by_metric),
            invalidated_observation_ids=frozen_invalidated,
            counts=MappingProxyType(counts_dict),
        )

    def _validate_layer1_domain(
        self,
        obs: MetricObservation,
        defn: MetricDefinition | None,
    ) -> tuple[list[ValidationFinding], bool]:
        metric = obs.metric
        obs_ids = (obs.observation_id,)
        names = (obs.metric_name,)

        if metric.status == MeasurementStatus.UNAVAILABLE:
            if metric.value is not None:
                return (
                    [
                        ValidationFinding(
                            code="DOM-STATUS-01",
                            layer="domain",
                            severity=ValidationSeverity.ERROR,
                            disposition=ValidationDisposition.FAILED,
                            message=f"UNAVAILABLE metric '{obs.metric_name}' must have value=None.",
                            metric_names=names,
                            observation_ids=obs_ids,
                        )
                    ],
                    True,
                )
            return (
                [
                    ValidationFinding(
                        code="DOM-STATUS-01",
                        layer="domain",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.SKIPPED,
                        message=f"Metric '{obs.metric_name}' is UNAVAILABLE; domain checks skipped.",
                        metric_names=names,
                        observation_ids=obs_ids,
                    )
                ],
                False,
            )

        if metric.status == MeasurementStatus.INVALID:
            return (
                [
                    ValidationFinding(
                        code="DOM-STATUS-01",
                        layer="domain",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message=f"Metric '{obs.metric_name}' carries pre-existing INVALID status.",
                        metric_names=names,
                        observation_ids=obs_ids,
                    )
                ],
                True,
            )

        if defn is None:
            if self._strict_definitions:
                return (
                    [
                        ValidationFinding(
                            code="DOM-UNKNOWN-01",
                            layer="domain",
                            severity=ValidationSeverity.ERROR,
                            disposition=ValidationDisposition.FAILED,
                            message=f"Unknown metric '{obs.metric_name}' rejected under strict_definitions=True.",
                            metric_names=names,
                            observation_ids=obs_ids,
                        )
                    ],
                    True,
                )
            return (
                [
                    ValidationFinding(
                        code="DOM-UNVALIDATED-01",
                        layer="domain",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.SKIPPED,
                        message=f"No validation rules applicable to unregistered metric '{obs.metric_name}'.",
                        metric_names=names,
                        observation_ids=obs_ids,
                    )
                ],
                False,
            )

        findings: list[ValidationFinding] = []
        invalidated = False

        if metric.status == MeasurementStatus.CALCULATED:
            if (
                not metric.calculation_formula
                or not metric.calculation_method
                or not metric.calculation_inputs
            ):
                invalidated = True
                findings.append(
                    ValidationFinding(
                        code="DOM-STATUS-01",
                        layer="domain",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message=f"CALCULATED metric '{obs.metric_name}' lacks complete provenance.",
                        metric_names=names,
                        observation_ids=obs_ids,
                    )
                )

        val = metric.value
        type_ok = True
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            type_ok = False
        elif not math.isfinite(float(val)):
            type_ok = False
        elif defn.value_type is int and not isinstance(val, int):
            type_ok = False

        if not type_ok:
            invalidated = True
            findings.append(
                ValidationFinding(
                    code="DOM-TYPE-01",
                    layer="domain",
                    severity=ValidationSeverity.ERROR,
                    disposition=ValidationDisposition.FAILED,
                    message=(
                        f"Metric '{obs.metric_name}' failed type/finiteness check "
                        f"(expected finite {defn.value_type.__name__})."
                    ),
                    metric_names=names,
                    observation_ids=obs_ids,
                    context={"value_repr": repr(val), "expected_type": defn.value_type.__name__},
                )
            )

        if metric.unit != defn.canonical_unit:
            invalidated = True
            findings.append(
                ValidationFinding(
                    code="DOM-UNIT-01",
                    layer="domain",
                    severity=ValidationSeverity.ERROR,
                    disposition=ValidationDisposition.FAILED,
                    message=(
                        f"Metric '{obs.metric_name}' unit {metric.unit!r} does not match "
                        f"canonical unit {defn.canonical_unit!r}."
                    ),
                    metric_names=names,
                    observation_ids=obs_ids,
                    context={"unit": metric.unit, "canonical_unit": defn.canonical_unit},
                )
            )

        if type_ok:
            fval = float(val)  # type: ignore[arg-type]
            range_errors: list[str] = []
            if not defn.allow_negative and fval < 0.0:
                range_errors.append("negative value disallowed")
            if not defn.allow_zero and fval == 0.0:
                range_errors.append("zero value disallowed")
            if defn.min_value is not None and fval < defn.min_value:
                range_errors.append(f"below min_value={defn.min_value}")
            if defn.max_value is not None and fval > defn.max_value:
                range_errors.append(f"above max_value={defn.max_value}")
            if range_errors:
                invalidated = True
                findings.append(
                    ValidationFinding(
                        code="DOM-RANGE-01",
                        layer="domain",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message=(
                            f"Metric '{obs.metric_name}' value {fval} violated domain bounds: "
                            f"{'; '.join(range_errors)}."
                        ),
                        metric_names=names,
                        observation_ids=obs_ids,
                        context={"value": fval},
                    )
                )

        if not invalidated:
            findings.append(
                ValidationFinding(
                    code="DOM-DOMAIN-01",
                    layer="domain",
                    severity=ValidationSeverity.INFO,
                    disposition=ValidationDisposition.PASSED,
                    message=f"Metric '{obs.metric_name}' passed Layer 1 schema and domain checks.",
                    metric_names=names,
                    observation_ids=obs_ids,
                )
            )

        return findings, invalidated

    def _validate_layer2_stage_and_corner(
        self,
        obs: MetricObservation,
        defn: MetricDefinition,
        *,
        extraction_ctx: ExtractionContext | None,
        corner_mode: CornerMode,
        resolved_corner: CornerIdentity | None,
        already_invalidated: bool,
    ) -> tuple[list[ValidationFinding], bool, bool]:
        findings: list[ValidationFinding] = []
        invalidated = False
        eligible = True
        obs_ids = (obs.observation_id,)
        names = (obs.metric_name,)

        if obs.metric.status in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID) or already_invalidated:
            findings.append(
                ValidationFinding(
                    code="STAGE-ALIGN-01",
                    layer="stage",
                    severity=ValidationSeverity.INFO,
                    disposition=ValidationDisposition.SKIPPED,
                    message=f"Stage alignment skipped for non-active metric '{obs.metric_name}'.",
                    metric_names=names,
                    observation_ids=obs_ids,
                )
            )
            if obs.metric_name == "drc_violations":
                findings.append(
                    ValidationFinding(
                        code="DRC-EXT-01",
                        layer="stage",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.SKIPPED,
                        message="External GDS DRC ('drc_violations') remains UNRESOLVED (OD-03).",
                        metric_names=names,
                        observation_ids=obs_ids,
                        context={"od_ref": "OD-03", "unresolved": obs.metric.status != MeasurementStatus.UNAVAILABLE},
                    )
                )
            return findings, False, False

        # STAGE-ALIGN-01
        if extraction_ctx is not None and not is_observation_stage_eligible(obs.canonical_stage, extraction_ctx):
            eligible = False
            findings.append(
                ValidationFinding(
                    code="STAGE-ALIGN-01",
                    layer="stage",
                    severity=ValidationSeverity.WARNING,
                    disposition=ValidationDisposition.SKIPPED,
                    message=(
                        f"Observation stage '{obs.canonical_stage.value}' is not eligible for "
                        f"requested stage '{extraction_ctx.requested_stage.value}'."
                    ),
                    metric_names=names,
                    observation_ids=obs_ids,
                    context={
                        "canonical_stage": obs.canonical_stage.value,
                        "requested_stage": extraction_ctx.requested_stage.value,
                    },
                )
            )
        elif obs.canonical_stage in defn.expected_stages:
            findings.append(
                ValidationFinding(
                    code="STAGE-ALIGN-01",
                    layer="stage",
                    severity=ValidationSeverity.INFO,
                    disposition=ValidationDisposition.PASSED,
                    message=f"Metric '{obs.metric_name}' observed at expected stage '{obs.canonical_stage.value}'.",
                    metric_names=names,
                    observation_ids=obs_ids,
                )
            )
        elif obs.canonical_stage in defn.optional_stages:
            findings.append(
                ValidationFinding(
                    code="STAGE-ALIGN-01",
                    layer="stage",
                    severity=ValidationSeverity.INFO,
                    disposition=ValidationDisposition.PASSED,
                    message=f"Metric '{obs.metric_name}' observed at optional stage '{obs.canonical_stage.value}'.",
                    metric_names=names,
                    observation_ids=obs_ids,
                )
            )
        else:
            findings.append(
                ValidationFinding(
                    code="STAGE-ALIGN-01",
                    layer="stage",
                    severity=ValidationSeverity.WARNING,
                    disposition=ValidationDisposition.PASSED,
                    message=f"Metric '{obs.metric_name}' observed at unexpected stage '{obs.canonical_stage.value}'.",
                    metric_names=names,
                    observation_ids=obs_ids,
                    context={"canonical_stage": obs.canonical_stage.value},
                )
            )

        # OD-03 External GDS DRC
        if obs.metric_name == "drc_violations":
            findings.append(
                ValidationFinding(
                    code="DRC-EXT-01",
                    layer="stage",
                    severity=ValidationSeverity.INFO,
                    disposition=ValidationDisposition.SKIPPED,
                    message="External GDS DRC ('drc_violations') semantics remain UNRESOLVED (OD-03).",
                    metric_names=names,
                    observation_ids=obs_ids,
                    context={"od_ref": "OD-03", "unresolved": True},
                )
            )

        # CORNER-MULTI-01 (C-02)
        single_resolved = resolved_corner is not None and resolved_corner.is_single_resolved()
        ambiguous_multi = (
            corner_mode == CornerMode.MULTI or obs.corner.kind == CornerKind.MULTIPLE
        ) and not single_resolved

        if ambiguous_multi:
            if defn.corner_dependent is True:
                invalidated = True
                findings.append(
                    ValidationFinding(
                        code="CORNER-MULTI-01",
                        layer="stage",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message=(
                            f"Corner-dependent metric '{obs.metric_name}' is ambiguous under "
                            "multi-corner mode without a resolved single corner."
                        ),
                        metric_names=names,
                        observation_ids=obs_ids,
                        context={"corner_mode": corner_mode.value, "corner_kind": obs.corner.kind.value},
                    )
                )
            elif defn.corner_dependent is False:
                findings.append(
                    ValidationFinding(
                        code="CORNER-MULTI-01",
                        layer="stage",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.PASSED,
                        message=(
                            f"Corner-independent metric '{obs.metric_name}' isolated and preserved "
                            "under multi-corner mode."
                        ),
                        metric_names=names,
                        observation_ids=obs_ids,
                    )
                )
            else:
                findings.append(
                    ValidationFinding(
                        code="CORNER-MULTI-01",
                        layer="stage",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.SKIPPED,
                        message=(
                            f"Metric '{obs.metric_name}' has corner_dependent=None (UNRESOLVED) "
                            "under multi-corner mode."
                        ),
                        metric_names=names,
                        observation_ids=obs_ids,
                        context={"unresolved": True},
                    )
                )

        return findings, invalidated, eligible

    def _validate_layer3_intra(
        self,
        observations: Sequence[MetricObservation],
        *,
        half_ulps: Mapping[str, float | None],
        timing_analysis_valid: bool | None,
    ) -> tuple[list[ValidationFinding], set[str]]:
        findings: list[ValidationFinding] = []
        invalidated: set[str] = set()

        by_report: dict[tuple[str, ReportRole, CanonicalStage, str, ScopeType], dict[str, list[MetricObservation]]] = {}
        for obs in observations:
            src_key = obs.metric.source_file_sha256 or obs.metric.source_file or ""
            rpt_key = (src_key, obs.report_role, obs.canonical_stage, obs.corner.name, obs.analysis_scope)
            by_report.setdefault(rpt_key, {}).setdefault(obs.metric_name, []).append(obs)

        for rpt_key in sorted(
            by_report.keys(),
            key=lambda k: (k[0], k[1].value, k[2].value, k[3], k[4].value),
        ):
            metrics_lists = {
                name: sorted(obs_list, key=lambda o: o.observation_id)
                for name, obs_list in by_report[rpt_key].items()
            }

            # TIM-INTRA-01
            self._check_tim_intra(
                metrics_lists,
                half_ulps=half_ulps,
                timing_analysis_valid=timing_analysis_valid,
                findings=findings,
                invalidated=invalidated,
            )

            # PWR-INTRA-01 (non-mutating evaluation)
            self._check_pwr_intra(metrics_lists, findings=findings, invalidated=invalidated)

        return findings, invalidated

    def _check_tim_intra(
        self,
        metrics: Mapping[str, list[MetricObservation]],
        *,
        half_ulps: Mapping[str, float | None],
        timing_analysis_valid: bool | None,
        findings: list[ValidationFinding],
        invalidated: set[str],
    ) -> None:
        wns_list = metrics.get("wns", [])
        tns_list = metrics.get("tns", [])
        setup_cnt_list = metrics.get("setup_violation_count", [])
        hold_wns_list = metrics.get("hold_wns", [])
        hold_tns_list = metrics.get("hold_tns", [])
        hold_cnt_list = metrics.get("hold_violation_count", [])
        clk_period_list = metrics.get("clock_period", [])
        fmax_eff_list = metrics.get("fmax_effective_mhz", [])

        for wns, tns in itertools.product(wns_list, tns_list):
            tns_val = float(tns.metric.value)  # type: ignore[arg-type]
            wns_val = float(wns.metric.value)  # type: ignore[arg-type]
            if (wns_val >= 0.0 and tns_val < -1e-12) or (wns_val < 0.0 and tns_val > wns_val + 1e-12):
                invalidated.add(tns.observation_id)
                findings.append(
                    ValidationFinding(
                        code="TIM-INTRA-01",
                        layer="intra",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message=f"Inconsistent setup slack: tns ({tns_val}) vs wns ({wns_val}).",
                        metric_names=("tns", "wns"),
                        observation_ids=(tns.observation_id, wns.observation_id),
                        context={"tns": tns_val, "wns": wns_val},
                    )
                )
            else:
                findings.append(
                    ValidationFinding(
                        code="TIM-INTRA-01",
                        layer="intra",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.PASSED,
                        message="Intra-report setup WNS/TNS consistency passed.",
                        metric_names=("tns", "wns"),
                        observation_ids=(tns.observation_id, wns.observation_id),
                    )
                )

        for hold_wns, hold_tns in itertools.product(hold_wns_list, hold_tns_list):
            htns_val = float(hold_tns.metric.value)  # type: ignore[arg-type]
            hwns_val = float(hold_wns.metric.value)  # type: ignore[arg-type]
            if (hwns_val >= 0.0 and htns_val < -1e-12) or (hwns_val < 0.0 and htns_val > hwns_val + 1e-12):
                invalidated.add(hold_tns.observation_id)
                findings.append(
                    ValidationFinding(
                        code="TIM-INTRA-01",
                        layer="intra",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message=f"Inconsistent hold slack: hold_tns ({htns_val}) vs hold_wns ({hwns_val}).",
                        metric_names=("hold_tns", "hold_wns"),
                        observation_ids=(hold_tns.observation_id, hold_wns.observation_id),
                        context={"hold_tns": htns_val, "hold_wns": hwns_val},
                    )
                )
            else:
                findings.append(
                    ValidationFinding(
                        code="TIM-INTRA-01",
                        layer="intra",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.PASSED,
                        message="Intra-report hold WNS/TNS consistency passed.",
                        metric_names=("hold_tns", "hold_wns"),
                        observation_ids=(hold_tns.observation_id, hold_wns.observation_id),
                    )
                )

        for slack_list, cnt_list, label in (
            (wns_list, setup_cnt_list, "setup"),
            (hold_wns_list, hold_cnt_list, "hold"),
        ):
            for slack_obs, cnt_obs in itertools.product(slack_list, cnt_list):
                s_val = float(slack_obs.metric.value)  # type: ignore[arg-type]
                c_val = int(cnt_obs.metric.value)  # type: ignore[arg-type]
                h_ulp = half_ulps.get(slack_obs.observation_id)
                contradiction = (s_val < 0.0 and c_val == 0) or (s_val >= 0.0 and c_val > 0)
                if contradiction:
                    if h_ulp is None or abs(s_val) <= h_ulp:
                        findings.append(
                            ValidationFinding(
                                code="TIM-INTRA-01",
                                layer="intra",
                                severity=ValidationSeverity.INFO,
                                disposition=ValidationDisposition.SKIPPED,
                                message=(
                                    f"Skipped {label} slack-vs-count check: slack={s_val} within "
                                    f"half-ULP boundary (half_ulp={h_ulp})."
                                ),
                                metric_names=(slack_obs.metric_name, cnt_obs.metric_name),
                                observation_ids=(slack_obs.observation_id, cnt_obs.observation_id),
                                tolerance_tier=ToleranceTier.ROUNDING if h_ulp is not None else None,
                                context={"slack": s_val, "count": c_val, "half_ulp": h_ulp},
                            )
                        )
                    else:
                        invalidated.add(slack_obs.observation_id)
                        findings.append(
                            ValidationFinding(
                                code="TIM-INTRA-01",
                                layer="intra",
                                severity=ValidationSeverity.ERROR,
                                disposition=ValidationDisposition.FAILED,
                                message=(
                                    f"Unambiguous {label} slack-vs-count contradiction: "
                                    f"slack={s_val}, count={c_val}, half_ulp={h_ulp}."
                                ),
                                metric_names=(slack_obs.metric_name, cnt_obs.metric_name),
                                observation_ids=(slack_obs.observation_id, cnt_obs.observation_id),
                                tolerance_tier=ToleranceTier.ROUNDING,
                                context={"slack": s_val, "count": c_val, "half_ulp": h_ulp},
                            )
                        )
                else:
                    findings.append(
                        ValidationFinding(
                            code="TIM-INTRA-01",
                            layer="intra",
                            severity=ValidationSeverity.INFO,
                            disposition=ValidationDisposition.PASSED,
                            message=f"Intra-report {label} slack-vs-count consistency passed.",
                            metric_names=(slack_obs.metric_name, cnt_obs.metric_name),
                            observation_ids=(slack_obs.observation_id, cnt_obs.observation_id),
                        )
                    )

        for fmax_eff in fmax_eff_list:
            if timing_analysis_valid is False:
                invalidated.add(fmax_eff.observation_id)
                findings.append(
                    ValidationFinding(
                        code="TIM-INTRA-01",
                        layer="intra",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message="fmax_effective_mhz cannot be valid when timing_analysis_valid=False.",
                        metric_names=("fmax_effective_mhz",),
                        observation_ids=(fmax_eff.observation_id,),
                    )
                )
            elif clk_period_list and wns_list:
                for clk_period, wns in itertools.product(clk_period_list, wns_list):
                    period_val = float(clk_period.metric.value)  # type: ignore[arg-type]
                    wns_val = float(wns.metric.value)  # type: ignore[arg-type]
                    fmax_val = float(fmax_eff.metric.value)  # type: ignore[arg-type]
                    denom = period_val - min(0.0, wns_val)
                    if denom <= 0.0:
                        invalidated.add(fmax_eff.observation_id)
                        findings.append(
                            ValidationFinding(
                                code="TIM-INTRA-01",
                                layer="intra",
                                severity=ValidationSeverity.ERROR,
                                disposition=ValidationDisposition.FAILED,
                                message=f"Non-positive effective period denominator ({denom}) for fmax_effective_mhz.",
                                metric_names=("fmax_effective_mhz", "clock_period", "wns"),
                                observation_ids=(
                                    fmax_eff.observation_id,
                                    clk_period.observation_id,
                                    wns.observation_id,
                                ),
                            )
                        )
                    else:
                        expected_fmax = 1000.0 / denom
                        defn = self._definitions.get("fmax_effective_mhz")
                        tol = defn.precision_policy.calc_abs_tol if defn is not None else 1e-4
                        if abs(fmax_val - expected_fmax) <= tol:
                            findings.append(
                                ValidationFinding(
                                    code="TIM-INTRA-01",
                                    layer="intra",
                                    severity=ValidationSeverity.INFO,
                                    disposition=ValidationDisposition.PASSED,
                                    message="fmax_effective_mhz matches clock_period and wns.",
                                    metric_names=("fmax_effective_mhz", "clock_period", "wns"),
                                    observation_ids=(
                                        fmax_eff.observation_id,
                                        clk_period.observation_id,
                                        wns.observation_id,
                                    ),
                                    tolerance_tier=ToleranceTier.ENGINEERING,
                                )
                            )
                        else:
                            invalidated.add(fmax_eff.observation_id)
                            findings.append(
                                ValidationFinding(
                                    code="TIM-INTRA-01",
                                    layer="intra",
                                    severity=ValidationSeverity.ERROR,
                                    disposition=ValidationDisposition.FAILED,
                                    message=(
                                        f"fmax_effective_mhz={fmax_val} disagrees with expected "
                                        f"{expected_fmax} (tol={tol})."
                                    ),
                                    metric_names=("fmax_effective_mhz", "clock_period", "wns"),
                                    observation_ids=(
                                        fmax_eff.observation_id,
                                        clk_period.observation_id,
                                        wns.observation_id,
                                    ),
                                    tolerance_tier=ToleranceTier.ENGINEERING,
                                    context={"reported": fmax_val, "expected": expected_fmax, "tolerance": tol},
                                )
                            )

    def _check_pwr_intra(
        self,
        metrics: Mapping[str, list[MetricObservation]],
        *,
        findings: list[ValidationFinding],
        invalidated: set[str],
    ) -> None:
        present_lists = {k: metrics[k] for k in _POWER_COMPONENTS if metrics.get(k)}
        if not present_lists:
            return

        if len(present_lists) < len(_POWER_COMPONENTS):
            all_obs = [obs for comp_list in present_lists.values() for obs in comp_list]
            copied_metrics: dict[str, MetricValue] = {
                comp: copy.copy(present_lists[comp][0].metric)
                for comp in sorted(present_lists.keys())
            }
            contexts = {
                comp: (present_lists[comp][0].corner.name, present_lists[comp][0].analysis_scope.value)
                for comp in sorted(present_lists.keys())
            }
            res = evaluate_power_consistency(
                copied_metrics,
                tolerance_mw=1e-3,
                component_contexts=contexts,
            )
            obs_ids = tuple(sorted({obs.observation_id for obs in all_obs}))
            names = tuple(sorted(present_lists.keys()))
            findings.append(
                ValidationFinding(
                    code="PWR-INTRA-01",
                    layer="intra",
                    severity=ValidationSeverity.INFO,
                    disposition=ValidationDisposition.SKIPPED,
                    message=res.reason,
                    metric_names=names,
                    observation_ids=obs_ids,
                )
            )
            return

        for combo in itertools.product(*(present_lists[k] for k in _POWER_COMPONENTS)):
            present_obs = dict(zip(_POWER_COMPONENTS, combo))
            copied_metrics = {
                k: copy.copy(obs.metric) for k, obs in present_obs.items()
            }
            contexts = {
                k: (obs.corner.name, obs.analysis_scope.value)
                for k, obs in present_obs.items()
            }
            res = evaluate_power_consistency(
                copied_metrics,
                tolerance_mw=1e-3,
                component_contexts=contexts,
            )
            obs_ids = tuple(present_obs[k].observation_id for k in sorted(present_obs.keys()))
            names = tuple(sorted(present_obs.keys()))

            if res.status == "PASSED":
                findings.append(
                    ValidationFinding(
                        code="PWR-INTRA-01",
                        layer="intra",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.PASSED,
                        message=res.reason,
                        metric_names=names,
                        observation_ids=obs_ids,
                        tolerance_tier=ToleranceTier.ENGINEERING,
                        context={"delta_mw": res.delta_mw, "tolerance_mw": res.tolerance_mw},
                    )
                )
            elif res.status == "FAILED":
                invalidated.add(present_obs["total_power"].observation_id)
                findings.append(
                    ValidationFinding(
                        code="PWR-INTRA-01",
                        layer="intra",
                        severity=ValidationSeverity.ERROR,
                        disposition=ValidationDisposition.FAILED,
                        message=res.reason,
                        metric_names=names,
                        observation_ids=obs_ids,
                        tolerance_tier=ToleranceTier.ENGINEERING,
                        context={"delta_mw": res.delta_mw, "tolerance_mw": res.tolerance_mw},
                    )
                )
            else:
                findings.append(
                    ValidationFinding(
                        code="PWR-INTRA-01",
                        layer="intra",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.SKIPPED,
                        message=res.reason,
                        metric_names=names,
                        observation_ids=obs_ids,
                    )
                )

    def _validate_layer4_cross(
        self,
        observations: Sequence[MetricObservation],
        *,
        half_ulps: Mapping[str, float | None],
        orfs_provenance: OrfsProvenanceStatus,
    ) -> tuple[list[ValidationFinding], set[str]]:
        findings: list[ValidationFinding] = []
        invalidated: set[str] = set()

        # Cross-role comparisons (SIGNOFF_JSON vs FINISH_STA_RPT) grouped by (metric_name, corner, scope)
        xref_groups: dict[tuple[str, str, ScopeType], dict[ReportRole, list[MetricObservation]]] = {}
        for obs in observations:
            if obs.report_role in (ReportRole.SIGNOFF_JSON, ReportRole.FINISH_STA_RPT):
                key = (obs.metric_name, obs.corner.name, obs.analysis_scope)
                xref_groups.setdefault(key, {}).setdefault(obs.report_role, []).append(obs)

        for key in sorted(xref_groups.keys(), key=lambda k: (k[0], k[1], k[2].value)):
            metric_name, _, _ = key
            roles_map = xref_groups[key]
            if ReportRole.SIGNOFF_JSON not in roles_map or ReportRole.FINISH_STA_RPT not in roles_map:
                continue
            signoff_list = sorted(roles_map[ReportRole.SIGNOFF_JSON], key=lambda o: o.observation_id)
            sta_list = sorted(roles_map[ReportRole.FINISH_STA_RPT], key=lambda o: o.observation_id)

            for obs_a, obs_b in itertools.product(signoff_list, sta_list):
                obs_ids = (obs_a.observation_id, obs_b.observation_id)
                names = (metric_name,)

                if metric_name == "clock_skew_setup":
                    findings.append(
                        ValidationFinding(
                            code="TIM-XREF-01",
                            layer="cross",
                            severity=ValidationSeverity.INFO,
                            disposition=ValidationDisposition.SKIPPED,
                            message="Skipped cross-role clock_skew_setup comparison per OD-01.",
                            metric_names=names,
                            observation_ids=obs_ids,
                            context={"od_ref": "OD-01"},
                        )
                    )
                    continue

                if metric_name in _OPENSTA_COUNT_METRICS:
                    if orfs_provenance == OrfsProvenanceStatus.VERIFIED_MATCH:
                        val_a = int(obs_a.metric.value)  # type: ignore[arg-type]
                        val_b = int(obs_b.metric.value)  # type: ignore[arg-type]
                        if val_a == val_b:
                            findings.append(
                                ValidationFinding(
                                    code="TIM-XREF-CNT-01",
                                    layer="cross",
                                    severity=ValidationSeverity.INFO,
                                    disposition=ValidationDisposition.PASSED,
                                    message=f"Scoped OpenSTA count '{metric_name}' matched ({val_a}).",
                                    metric_names=names,
                                    observation_ids=obs_ids,
                                )
                            )
                        else:
                            invalidated.update(obs_ids)
                            findings.append(
                                ValidationFinding(
                                    code="TIM-XREF-CNT-01",
                                    layer="cross",
                                    severity=ValidationSeverity.ERROR,
                                    disposition=ValidationDisposition.FAILED,
                                    message=(
                                        f"Scoped OpenSTA count '{metric_name}' mismatch under VERIFIED_MATCH: "
                                        f"{val_a} != {val_b}."
                                    ),
                                    metric_names=names,
                                    observation_ids=obs_ids,
                                    context={"signoff_json": val_a, "finish_sta_rpt": val_b},
                                )
                            )
                    else:
                        findings.append(
                            ValidationFinding(
                                code="TIM-XREF-CNT-01",
                                layer="cross",
                                severity=ValidationSeverity.INFO,
                                disposition=ValidationDisposition.SKIPPED,
                                message=(
                                    f"Skipped OpenSTA count equivalence for '{metric_name}': "
                                    f"orfs_provenance={orfs_provenance.value}."
                                ),
                                metric_names=names,
                                observation_ids=obs_ids,
                                context={"orfs_provenance": orfs_provenance.value},
                            )
                        )
                    continue

                # Continuous TIM-XREF-01 (B-03 / B-04 / M3-P05)
                h_a = half_ulps.get(obs_a.observation_id)
                h_b = half_ulps.get(obs_b.observation_id)
                if h_a is None or h_b is None:
                    findings.append(
                        ValidationFinding(
                            code="TIM-XREF-01",
                            layer="cross",
                            severity=ValidationSeverity.INFO,
                            disposition=ValidationDisposition.SKIPPED,
                            message=(
                                f"Skipped TIM-XREF-01 for '{metric_name}': missing lexical half-ULP "
                                "(no ENGINEERING fallback)."
                            ),
                            metric_names=names,
                            observation_ids=obs_ids,
                            context={"half_ulp_a": h_a, "half_ulp_b": h_b},
                        )
                    )
                    continue

                defn = self._definitions.get(metric_name)
                calc_abs_tol = defn.precision_policy.calc_abs_tol if defn is not None else 1e-4
                allowed_diff = h_a + h_b + calc_abs_tol
                val_a_f = float(obs_a.metric.value)  # type: ignore[arg-type]
                val_b_f = float(obs_b.metric.value)  # type: ignore[arg-type]
                diff = abs(val_a_f - val_b_f)

                if diff <= allowed_diff:
                    findings.append(
                        ValidationFinding(
                            code="TIM-XREF-01",
                            layer="cross",
                            severity=ValidationSeverity.INFO,
                            disposition=ValidationDisposition.PASSED,
                            message=(
                                f"TIM-XREF-01 passed for '{metric_name}': "
                                f"|{val_a_f} - {val_b_f}| = {diff} <= {allowed_diff}."
                            ),
                            metric_names=names,
                            observation_ids=obs_ids,
                            tolerance_tier=ToleranceTier.ROUNDING,
                            context={"diff": diff, "allowed_diff": allowed_diff},
                        )
                    )
                else:
                    invalidated.update(obs_ids)
                    findings.append(
                        ValidationFinding(
                            code="TIM-XREF-01",
                            layer="cross",
                            severity=ValidationSeverity.ERROR,
                            disposition=ValidationDisposition.FAILED,
                            message=(
                                f"TIM-XREF-01 failed for '{metric_name}': "
                                f"|{val_a_f} - {val_b_f}| = {diff} > {allowed_diff}."
                            ),
                            metric_names=names,
                            observation_ids=obs_ids,
                            tolerance_tier=ToleranceTier.ROUNDING,
                            context={"diff": diff, "allowed_diff": allowed_diff},
                        )
                    )

        # XM-AREA-01 & XM-BUF-01 grouped by (canonical_stage, corner.name, analysis_scope)
        ctx_groups: dict[tuple[CanonicalStage, str, ScopeType], dict[str, list[MetricObservation]]] = {}
        for obs in observations:
            gkey = (obs.canonical_stage, obs.corner.name, obs.analysis_scope)
            ctx_groups.setdefault(gkey, {}).setdefault(obs.metric_name, []).append(obs)

        for gkey in sorted(ctx_groups.keys(), key=lambda k: (k[0].value, k[1], k[2].value)):
            gmap = {
                name: sorted(obs_list, key=lambda o: o.observation_id)
                for name, obs_list in ctx_groups[gkey].items()
            }

            # OD-02: skip instance_area vs stdcell_area
            for inst_obs, std_obs in itertools.product(
                gmap.get("instance_area", []),
                gmap.get("stdcell_area", []),
            ):
                findings.append(
                    ValidationFinding(
                        code="XM-AREA-01",
                        layer="cross",
                        severity=ValidationSeverity.INFO,
                        disposition=ValidationDisposition.SKIPPED,
                        message="Skipped instance_area vs stdcell_area comparison per OD-02.",
                        metric_names=("instance_area", "stdcell_area"),
                        observation_ids=(inst_obs.observation_id, std_obs.observation_id),
                        context={"od_ref": "OD-02"},
                    )
                )

            # sequential_cell_count + combinational_cell_count == stdcell_count
            for seq_obs, comb_obs, std_obs in itertools.product(
                gmap.get("sequential_cell_count", []),
                gmap.get("combinational_cell_count", []),
                gmap.get("stdcell_count", []),
            ):
                seq_c = int(seq_obs.metric.value)  # type: ignore[arg-type]
                comb_c = int(comb_obs.metric.value)  # type: ignore[arg-type]
                std_c = int(std_obs.metric.value)  # type: ignore[arg-type]
                obs_ids = (seq_obs.observation_id, comb_obs.observation_id, std_obs.observation_id)
                if seq_c + comb_c == std_c:
                    findings.append(
                        ValidationFinding(
                            code="XM-AREA-01",
                            layer="cross",
                            severity=ValidationSeverity.INFO,
                            disposition=ValidationDisposition.PASSED,
                            message=f"Cell count sum passed: {seq_c} + {comb_c} == {std_c}.",
                            metric_names=("sequential_cell_count", "combinational_cell_count", "stdcell_count"),
                            observation_ids=obs_ids,
                        )
                    )
                else:
                    invalidated.update(obs_ids)
                    findings.append(
                        ValidationFinding(
                            code="XM-AREA-01",
                            layer="cross",
                            severity=ValidationSeverity.ERROR,
                            disposition=ValidationDisposition.FAILED,
                            message=f"Cell count sum mismatch: {seq_c} + {comb_c} != {std_c}.",
                            metric_names=("sequential_cell_count", "combinational_cell_count", "stdcell_count"),
                            observation_ids=obs_ids,
                            context={"seq": seq_c, "comb": comb_c, "stdcell": std_c},
                        )
                    )

            # XM-BUF-01: buffer_cell_count <= stdcell_count
            for buf_c_obs, std_c_obs in itertools.product(
                gmap.get("buffer_cell_count", []),
                gmap.get("stdcell_count", []),
            ):
                buf_c = int(buf_c_obs.metric.value)  # type: ignore[arg-type]
                std_c = int(std_c_obs.metric.value)  # type: ignore[arg-type]
                obs_ids = (buf_c_obs.observation_id, std_c_obs.observation_id)
                if buf_c <= std_c:
                    findings.append(
                        ValidationFinding(
                            code="XM-BUF-01",
                            layer="cross",
                            severity=ValidationSeverity.INFO,
                            disposition=ValidationDisposition.PASSED,
                            message=f"buffer_cell_count ({buf_c}) <= stdcell_count ({std_c}).",
                            metric_names=("buffer_cell_count", "stdcell_count"),
                            observation_ids=obs_ids,
                        )
                    )
                else:
                    invalidated.add(buf_c_obs.observation_id)
                    findings.append(
                        ValidationFinding(
                            code="XM-BUF-01",
                            layer="cross",
                            severity=ValidationSeverity.ERROR,
                            disposition=ValidationDisposition.FAILED,
                            message=f"buffer_cell_count ({buf_c}) exceeds stdcell_count ({std_c}).",
                            metric_names=("buffer_cell_count", "stdcell_count"),
                            observation_ids=obs_ids,
                            context={"buffer_cell_count": buf_c, "stdcell_count": std_c},
                        )
                    )

            # XM-BUF-01: buffer_area <= stdcell_area + calc_abs_tol
            for buf_a_obs, std_a_obs in itertools.product(
                gmap.get("buffer_area", []),
                gmap.get("stdcell_area", []),
            ):
                buf_a = float(buf_a_obs.metric.value)  # type: ignore[arg-type]
                std_a = float(std_a_obs.metric.value)  # type: ignore[arg-type]
                defn_buf = self._definitions.get("buffer_area")
                tol = defn_buf.precision_policy.calc_abs_tol if defn_buf is not None else 1e-4
                obs_ids = (buf_a_obs.observation_id, std_a_obs.observation_id)
                if buf_a <= std_a + tol:
                    findings.append(
                        ValidationFinding(
                            code="XM-BUF-01",
                            layer="cross",
                            severity=ValidationSeverity.INFO,
                            disposition=ValidationDisposition.PASSED,
                            message=f"buffer_area ({buf_a}) <= stdcell_area ({std_a}) + {tol}.",
                            metric_names=("buffer_area", "stdcell_area"),
                            observation_ids=obs_ids,
                            tolerance_tier=ToleranceTier.ENGINEERING,
                        )
                    )
                else:
                    invalidated.add(buf_a_obs.observation_id)
                    findings.append(
                        ValidationFinding(
                            code="XM-BUF-01",
                            layer="cross",
                            severity=ValidationSeverity.ERROR,
                            disposition=ValidationDisposition.FAILED,
                            message=f"buffer_area ({buf_a}) exceeds stdcell_area ({std_a}) + {tol}.",
                            metric_names=("buffer_area", "stdcell_area"),
                            observation_ids=obs_ids,
                            tolerance_tier=ToleranceTier.ENGINEERING,
                            context={"buffer_area": buf_a, "stdcell_area": std_a, "tolerance": tol},
                        )
                    )

        return findings, invalidated
