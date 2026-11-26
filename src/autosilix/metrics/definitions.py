"""Canonical metric definitions, stage DAG, authority mappings, and scope/corner types (M1.4d.1).

Implements the data-model and catalog layer defined in M1_4D_DESIGN_SPECIFICATION.md (Rev 2.6)
and M1_4D_IMPLEMENTATION_PLAN.md (Rev 1.1) without altering frozen M1.4a models or M1.4b/c parsers.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType

from autosilix.adapters.orfs import STAGE_TO_ORFS_TARGET
from autosilix.exceptions import ValidationError
from autosilix.metrics.models import (
    MeasurementStatus,
    MetricCategory,
    MetricValue,
    validate_sha256_hash,
)

_DYNAMIC_REG2REG_PREFIX = "fmax_reg2reg_mhz:"
_TRAILING_HEX_64_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class CanonicalStage(str, Enum):
    """Canonical physical-design lifecycle stage executed by AutoSilix or ORFS artifacts."""

    RTL_SIMULATION = "rtl_simulation"
    SYNTHESIS = "synthesis"
    FLOORPLAN = "floorplan"
    POWER_PLANNING = "power_planning"
    PLACEMENT = "placement"
    CTS = "cts"
    ROUTING = "routing"
    STA = "sta"
    FINISH = "finish"
    DRC = "drc"
    LVS = "lvs"
    GDS_EXPORT = "gds_export"


class ReportRole(str, Enum):
    """Artifact and report classification orthogonal to CanonicalStage and AnalysisScope."""

    SYNTH_JSON = "synth_json"
    YOSYS_STAT = "yosys_stat"
    YOSYS_LOG = "yosys_log"
    SIGNOFF_JSON = "signoff_json"
    FINISH_STA_RPT = "finish_sta_rpt"
    DETAIL_ROUTE_LOG = "detail_route_log"
    EXTERNAL_GDS_DRC = "external_gds_drc"
    EXTERNAL_LVS = "external_lvs"
    UNKNOWN = "unknown"


class AnalysisScope(str, Enum):
    """Typed analysis semantics describing what a reported metric measures."""

    UNSPECIFIED = "unspecified"
    SYNTHESIS_NETLIST = "synthesis_netlist"
    SIGNOFF = "signoff"
    STA_CONSTRAINED = "sta_constrained"
    STA_REG2REG = "sta_reg2reg"
    STA_MIN = "sta_min"
    STA_MAX = "sta_max"
    DETAILED_ROUTE = "detailed_route"


ScopeType = AnalysisScope


class CornerMode(str, Enum):
    """Run-level PVT corner policy controlling multi-corner ambiguity checks."""

    SINGLE = "single"
    MULTI = "multi"


class CornerKind(str, Enum):
    """Detected corner cardinality for extracted artifacts or observations."""

    DEFAULT = "default"
    SINGLE = "single"
    MULTIPLE = "multiple"
    UNKNOWN = "unknown"


class PrecisionSource(str, Enum):
    """Provenance tier governing precision checks for a metric definition."""

    LEXICAL_TOKEN = "lexical_token"
    EXACT_INTEGER = "exact_integer"
    CALCULATED = "calculated"
    ENGINEERING = "engineering"
    UNRESOLVED = "unresolved"


# Canonical directed acyclic stage dependency map aligned with stages.py, extended with ORFS FINISH leaf.
# Sibling leaves (STA, FINISH, DRC, LVS, GDS_EXPORT) all depend strictly on ROUTING with zero sibling edges.
CANONICAL_STAGE_DEPENDENCIES: Mapping[CanonicalStage, tuple[CanonicalStage, ...]] = MappingProxyType(
    {
        CanonicalStage.RTL_SIMULATION: (),
        CanonicalStage.SYNTHESIS: (CanonicalStage.RTL_SIMULATION,),
        CanonicalStage.FLOORPLAN: (CanonicalStage.SYNTHESIS,),
        CanonicalStage.POWER_PLANNING: (CanonicalStage.FLOORPLAN,),
        CanonicalStage.PLACEMENT: (CanonicalStage.POWER_PLANNING,),
        CanonicalStage.CTS: (CanonicalStage.PLACEMENT,),
        CanonicalStage.ROUTING: (CanonicalStage.CTS,),
        CanonicalStage.STA: (CanonicalStage.ROUTING,),
        CanonicalStage.FINISH: (CanonicalStage.ROUTING,),
        CanonicalStage.DRC: (CanonicalStage.ROUTING,),
        CanonicalStage.LVS: (CanonicalStage.ROUTING,),
        CanonicalStage.GDS_EXPORT: (CanonicalStage.ROUTING,),
    }
)

SIBLING_LEAF_STAGES: frozenset[CanonicalStage] = frozenset(
    {
        CanonicalStage.STA,
        CanonicalStage.FINISH,
        CanonicalStage.DRC,
        CanonicalStage.LVS,
        CanonicalStage.GDS_EXPORT,
    }
)

# Backend target equivalence mapping derived strictly from adapters/orfs.py STAGE_TO_ORFS_TARGET.
BACKEND_TARGET_EQUIVALENCE: Mapping[str, Mapping[CanonicalStage, str]] = MappingProxyType(
    {
        "orfs": MappingProxyType(
            {
                CanonicalStage(stage_name): target
                for stage_name, target in STAGE_TO_ORFS_TARGET.items()
            }
        )
    }
)


def parse_canonical_stage(value: CanonicalStage | str) -> CanonicalStage:
    """Parse a CanonicalStage enum or valid stage string, raising ValidationError otherwise."""
    if isinstance(value, CanonicalStage):
        return value
    if not isinstance(value, str):
        raise ValidationError(f"Canonical stage must be string or CanonicalStage, got {type(value).__name__}")
    normalized = value.strip().lower()
    try:
        return CanonicalStage(normalized)
    except ValueError as exc:
        raise ValidationError(f"Unknown canonical stage: {value!r}") from exc


def get_dag_ancestors(stage: CanonicalStage) -> frozenset[CanonicalStage]:
    """Return strict transitive DAG prerequisites for `stage`."""
    ancestors: set[CanonicalStage] = set()
    stack = list(CANONICAL_STAGE_DEPENDENCIES.get(stage, ()))
    while stack:
        prereq = stack.pop()
        if prereq not in ancestors:
            ancestors.add(prereq)
            stack.extend(CANONICAL_STAGE_DEPENDENCIES.get(prereq, ()))
    return frozenset(ancestors)


@dataclass(frozen=True)
class StageDiagnostic:
    """Lightweight immutable diagnostic emitted by stage/authority resolution prior to Layer 1-4 validation."""

    code: str
    layer: str
    severity: str
    disposition: str
    message: str
    metric_name: str | None = None
    context: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        object.__setattr__(self, "context", MappingProxyType(dict(self.context)))


@dataclass(frozen=True)
class CornerIdentity:
    """Corner attribution carried on an observation or ExtractionContext."""

    name: str = "default"
    kind: CornerKind = CornerKind.DEFAULT

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValidationError("CornerIdentity 'name' must be a non-empty string.")
        object.__setattr__(self, "name", self.name.strip())
        if not isinstance(self.kind, CornerKind):
            object.__setattr__(self, "kind", CornerKind(str(self.kind).lower()))

    def is_single_resolved(self) -> bool:
        """Return True when this corner represents a single known PVT corner."""
        return self.kind in (CornerKind.DEFAULT, CornerKind.SINGLE)


@dataclass(frozen=True)
class LexicalTokenKey:
    """Composite identity disambiguating nested/duplicate JSON keys across report artifacts (B-04)."""

    source_file_sha256: str
    canonical_source_path: str
    json_pointer: str

    def __post_init__(self) -> None:
        validate_sha256_hash(self.source_file_sha256, field_name="LexicalTokenKey.source_file_sha256")
        if not self.source_file_sha256 or not _TRAILING_HEX_64_RE.match(self.source_file_sha256):
            raise ValueError("LexicalTokenKey requires a 64-char hex source_file_sha256.")
        if not isinstance(self.canonical_source_path, str) or not self.canonical_source_path.strip():
            raise ValueError("LexicalTokenKey requires a non-empty canonical_source_path.")
        if not isinstance(self.json_pointer, str) or not self.json_pointer.startswith("/"):
            raise ValueError("LexicalTokenKey requires an RFC 6901 json_pointer starting with '/'.")


@dataclass(frozen=True)
class PrecisionPolicy:
    """Defines allowed comparison precision and rounding policy for a MetricDefinition."""

    source: PrecisionSource = PrecisionSource.CALCULATED
    calc_abs_tol: float = 1e-4
    eng_abs_tol: float | None = None
    notes: str = ""


@dataclass(frozen=True)
class MetricObservation:
    """Single stage-, role-, scope-, and corner-attributed metric record (C-01)."""

    observation_id: str
    metric_name: str
    metric: MetricValue
    canonical_stage: CanonicalStage
    report_role: ReportRole
    analysis_scope: ScopeType
    corner: CornerIdentity
    parser_name: str
    source_json_pointer: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.observation_id, str) or not self.observation_id.strip():
            raise ValueError("MetricObservation 'observation_id' must be non-empty.")
        if not isinstance(self.metric_name, str) or not self.metric_name.strip():
            raise ValueError("MetricObservation 'metric_name' must be non-empty.")
        if not isinstance(self.metric, MetricValue):
            raise TypeError(f"MetricObservation 'metric' must be MetricValue, got {type(self.metric).__name__}")
        if not isinstance(self.canonical_stage, CanonicalStage):
            object.__setattr__(self, "canonical_stage", parse_canonical_stage(self.canonical_stage))
        if not isinstance(self.report_role, ReportRole):
            object.__setattr__(self, "report_role", ReportRole(self.report_role))
        if not isinstance(self.analysis_scope, AnalysisScope):
            object.__setattr__(self, "analysis_scope", AnalysisScope(self.analysis_scope))


@dataclass(frozen=True)
class MetricDefinition:
    """Immutable specification of a canonical metric, valid domains, and stage authority."""

    name: str
    category: MetricCategory
    canonical_unit: str | None
    accepted_units: tuple[str, ...]
    value_type: type[int] | type[float]
    corner_dependent: bool | None
    allow_negative: bool = False
    allow_zero: bool = True
    min_value: float | None = None
    max_value: float | None = None
    expected_stages: tuple[CanonicalStage, ...] = ()
    optional_stages: tuple[CanonicalStage, ...] = ()
    authoritative_roles_by_stage: Mapping[CanonicalStage, tuple[ReportRole, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    default_scope: ScopeType = AnalysisScope.UNSPECIFIED
    precision_policy: PrecisionPolicy = field(default_factory=PrecisionPolicy)
    unresolved_semantics: tuple[str, ...] = ()
    description: str = ""

    def __post_init__(self) -> None:
        if self.value_type not in (int, float):
            raise ValueError(f"MetricDefinition '{self.name}' value_type must be int or float.")
        object.__setattr__(self, "accepted_units", tuple(self.accepted_units))
        object.__setattr__(self, "expected_stages", tuple(self.expected_stages))
        object.__setattr__(self, "optional_stages", tuple(self.optional_stages))
        object.__setattr__(self, "unresolved_semantics", tuple(self.unresolved_semantics))

        frozen_map: dict[CanonicalStage, tuple[ReportRole, ...]] = {}
        for st, roles in self.authoritative_roles_by_stage.items():
            stage_key = parse_canonical_stage(st)
            seen: set[ReportRole] = set()
            deduped: list[ReportRole] = []
            for role in roles:
                role_enum = role if isinstance(role, ReportRole) else ReportRole(role)
                if role_enum in seen:
                    raise ValueError(f"Duplicate ReportRole {role_enum} for stage {stage_key} in '{self.name}'")
                seen.add(role_enum)
                deduped.append(role_enum)
            frozen_map[stage_key] = tuple(deduped)
        object.__setattr__(self, "authoritative_roles_by_stage", MappingProxyType(frozen_map))


@dataclass(frozen=True)
class ExtractionContext:
    """Execution and validation context passed through registry, normalizer, and coordinator."""

    requested_stage: CanonicalStage
    tool_backend: str = "orfs"
    orfs_commit: str | None = None  # None -> OrfsProvenanceStatus.UNKNOWN (A-04)
    executed_stages: tuple[CanonicalStage, ...] | None = None
    strict_dag: bool = False
    corner_mode: CornerMode = CornerMode.SINGLE
    corner: CornerIdentity | None = None
    strict_definitions: bool = False
    dag_diagnostics: tuple[StageDiagnostic, ...] = field(init=False)

    def __post_init__(self) -> None:
        req = parse_canonical_stage(self.requested_stage)
        object.__setattr__(self, "requested_stage", req)

        if not isinstance(self.tool_backend, str) or not self.tool_backend.strip():
            raise ValidationError("ExtractionContext 'tool_backend' must be a non-empty string.")
        object.__setattr__(self, "tool_backend", self.tool_backend.strip().lower())

        diagnostics: list[StageDiagnostic] = []
        if self.executed_stages is not None:
            parsed_exec: list[CanonicalStage] = []
            seen: set[CanonicalStage] = set()
            for item in self.executed_stages:
                st = parse_canonical_stage(item)
                if st in seen:
                    raise ValidationError(f"Duplicate stage in executed_stages: {st.value}")
                seen.add(st)
                parsed_exec.append(st)

            if req not in seen:
                raise ValidationError(
                    f"requested_stage '{req.value}' is missing from executed_stages {[s.value for s in parsed_exec]}"
                )

            missing_prereqs = _find_missing_prerequisites(parsed_exec, req)
            if missing_prereqs:
                msg = (
                    f"Skipped or out-of-order prerequisite(s) for '{req.value}': "
                    f"{[s.value for s in missing_prereqs]}"
                )
                if self.strict_dag:
                    raise ValidationError(msg)
                diagnostics.append(
                    StageDiagnostic(
                        code="STAGE-DAG-01",
                        layer="stage",
                        severity="ERROR",
                        disposition="FAILED",
                        message=msg,
                        context={"requested_stage": req.value, "missing_prerequisites": [s.value for s in missing_prereqs]},
                    )
                )

            object.__setattr__(self, "executed_stages", tuple(parsed_exec))

        object.__setattr__(self, "dag_diagnostics", tuple(diagnostics))


def _find_missing_prerequisites(
    executed_order: Sequence[CanonicalStage],
    requested_stage: CanonicalStage,
) -> list[CanonicalStage]:
    """Return strict DAG ancestors of executed stages missing prior execution."""
    executed_pos = {stage: idx for idx, stage in enumerate(executed_order)}
    missing: list[CanonicalStage] = []
    # Check transitive ancestors of requested_stage AND direct dependencies of every executed stage
    for stage in executed_order:
        stage_idx = executed_pos[stage]
        for dep in CANONICAL_STAGE_DEPENDENCIES.get(stage, ()):
            if dep not in executed_pos or executed_pos[dep] >= stage_idx:
                if dep not in missing:
                    missing.append(dep)
    for anc in sorted(get_dag_ancestors(requested_stage), key=lambda s: s.value):
        if anc not in executed_pos and anc not in missing:
            missing.append(anc)
    return missing


def is_stage_aligned_via_backend(
    artifact_stage: CanonicalStage,
    requested_stage: CanonicalStage,
    tool_backend: str,
) -> bool:
    """Return True iff backend execution equivalence maps both stages to the same target."""
    backend_map = BACKEND_TARGET_EQUIVALENCE.get(tool_backend)
    if backend_map is None:
        return False
    req_target = backend_map.get(requested_stage)
    art_target = backend_map.get(artifact_stage)
    if req_target is None or art_target is None or req_target != art_target:
        return False
    # Sibling DRC/LVS leaves remain strictly isolated even if backend mappings change.
    if (
        artifact_stage != requested_stage
        and artifact_stage in (CanonicalStage.DRC, CanonicalStage.LVS)
    ):
        return False
    return True


def is_observation_stage_eligible(
    artifact_stage: CanonicalStage,
    context: ExtractionContext,
) -> bool:
    """Implement Section 4.2 attribution-preserving eligibility without sibling precedence."""
    req = context.requested_stage
    backend_aligned = is_stage_aligned_via_backend(artifact_stage, req, context.tool_backend)
    ancestors = get_dag_ancestors(req)

    if context.executed_stages is not None:
        executed_set = set(context.executed_stages)
        if artifact_stage == req:
            return True
        if artifact_stage in ancestors and artifact_stage in executed_set:
            return True
        if backend_aligned and req in executed_set:
            return True
        return False

    return artifact_stage == req or artifact_stage in ancestors or backend_aligned


def are_observations_stage_comparable(
    obs_stages: Iterable[CanonicalStage],
    context: ExtractionContext,
) -> bool:
    """Return False when eligible non-UNAVAILABLE observations span incomparable sibling stages (SEL-AMBIG-STAGE-01)."""
    distinct = set(obs_stages)
    if len(distinct) <= 1:
        return True
    ordered = sorted(distinct, key=lambda s: s.value)
    for i, st_a in enumerate(ordered):
        for st_b in ordered[i + 1 :]:
            comparable = (
                st_a in get_dag_ancestors(st_b)
                or st_b in get_dag_ancestors(st_a)
                or is_stage_aligned_via_backend(st_a, st_b, context.tool_backend)
            )
            if not comparable:
                return False
    return True


def resolve_stage_authority_roles(
    definition: MetricDefinition,
    *,
    requested_stage: CanonicalStage,
    artifact_stage: CanonicalStage,
) -> tuple[tuple[ReportRole, ...], CanonicalStage | None]:
    """Resolve authority tuple per Section 5.2 Rules 1-3 without rewriting observation attribution.

    Rule 1: Nonempty requested_stage tuple governs unconditionally.
    Rule 2: Empty requested_stage tuple falls back to artifact_execution_stage tuple.
    Rule 3: Empty in both yields ((), None) for Case B unlisted-role handling.
    """
    req_roles = definition.authoritative_roles_by_stage.get(requested_stage, ())
    if req_roles:
        return req_roles, requested_stage
    art_roles = definition.authoritative_roles_by_stage.get(artifact_stage, ())
    if art_roles:
        return art_roles, artifact_stage
    return (), None


@dataclass(frozen=True)
class AuthoritySelectionResult:
    """Result of Section 5.2 deterministic role-authority selection at winning artifact stage."""

    winning_observation: MetricObservation | None
    listed_roles_used: tuple[ReportRole, ...]
    authority_source_stage: CanonicalStage | None
    alternate_observations: tuple[tuple[MetricObservation, str], ...]
    conflict_observations: tuple[MetricObservation, ...]
    selection_mode: str
    diagnostics: tuple[StageDiagnostic, ...]


def select_authoritative_observation(
    definition: MetricDefinition,
    observations: Sequence[MetricObservation],
    *,
    requested_stage: CanonicalStage,
    artifact_stage: CanonicalStage,
    strict_definitions: bool = False,
) -> AuthoritySelectionResult:
    """Select winning observation at `artifact_stage` obeying Section 5.2 Cases A, B & conflicts.

    Excludes MeasurementStatus.UNAVAILABLE observations before partitioning into listed/unlisted
    candidates so unavailable high-authority entries never suppress available lower-authority
    observations, while retaining MeasurementStatus.INVALID as an authoritative candidate (Rule 4)
    and handling all-UNAVAILABLE inputs without silently converting UNAVAILABLE to INVALID.
    """
    if not observations:
        return AuthoritySelectionResult(
            winning_observation=None,
            listed_roles_used=(),
            authority_source_stage=None,
            alternate_observations=(),
            conflict_observations=(),
            selection_mode="empty",
            diagnostics=(),
        )

    listed_roles, auth_stage = resolve_stage_authority_roles(
        definition,
        requested_stage=requested_stage,
        artifact_stage=artifact_stage,
    )
    unavailable_obs = [obs for obs in observations if obs.metric.status == MeasurementStatus.UNAVAILABLE]
    candidates = [obs for obs in observations if obs.metric.status != MeasurementStatus.UNAVAILABLE]

    diagnostics: list[StageDiagnostic] = []
    alternates: list[tuple[MetricObservation, str]] = [
        (obs, "unavailable_candidate_excluded") for obs in unavailable_obs
    ]

    if not candidates:
        diagnostics.append(
            StageDiagnostic(
                code="SEL-ALL-UNAVAILABLE-01",
                layer="selection",
                severity="INFO",
                disposition="SKIPPED",
                message=(
                    f"All {len(unavailable_obs)} candidate observation(s) for '{definition.name}' "
                    "have status UNAVAILABLE; metric remains UNAVAILABLE."
                ),
                metric_name=definition.name,
            )
        )
        return AuthoritySelectionResult(
            winning_observation=None,
            listed_roles_used=listed_roles,
            authority_source_stage=auth_stage,
            alternate_observations=tuple(alternates),
            conflict_observations=(),
            selection_mode="all_unavailable",
            diagnostics=tuple(diagnostics),
        )

    listed_set = set(listed_roles)
    listed_obs = [obs for obs in candidates if obs.report_role in listed_set]
    unlisted_obs = [obs for obs in candidates if obs.report_role not in listed_set]

    if listed_obs:
        role_rank = {role: idx for idx, role in enumerate(listed_roles)}
        min_rank = min(role_rank[obs.report_role] for obs in listed_obs)
        top_obs = [obs for obs in listed_obs if role_rank[obs.report_role] == min_rank]
        lower_listed = [obs for obs in listed_obs if role_rank[obs.report_role] > min_rank]

        for obs in lower_listed:
            alternates.append((obs, "lower_authority_role"))
        for obs in unlisted_obs:
            alternates.append((obs, "unlisted_role_subordinate_to_authoritative_role"))
        if unlisted_obs:
            diagnostics.append(
                StageDiagnostic(
                    code="SEL-UNLISTED-ROLE-ALT-01",
                    layer="selection",
                    severity="INFO",
                    disposition="PASSED",
                    message=(
                        f"Subordinated {len(unlisted_obs)} unlisted role observation(s) "
                        f"beneath authoritative role(s) for '{definition.name}'."
                    ),
                    metric_name=definition.name,
                )
            )

        if len(top_obs) == 1:
            return AuthoritySelectionResult(
                winning_observation=top_obs[0],
                listed_roles_used=listed_roles,
                authority_source_stage=auth_stage,
                alternate_observations=tuple(alternates),
                conflict_observations=(),
                selection_mode="authoritative",
                diagnostics=tuple(diagnostics),
            )

        # Multiple top-rank observations: agree if identical status and value; otherwise SEL-CONFLICT-01.
        signatures = {(obs.metric.status, obs.metric.value) for obs in top_obs}
        if len(signatures) == 1:
            for extra in top_obs[1:]:
                alternates.append((extra, "duplicate_top_authority_role"))
            return AuthoritySelectionResult(
                winning_observation=top_obs[0],
                listed_roles_used=listed_roles,
                authority_source_stage=auth_stage,
                alternate_observations=tuple(alternates),
                conflict_observations=(),
                selection_mode="authoritative",
                diagnostics=tuple(diagnostics),
            )

        diagnostics.append(
            StageDiagnostic(
                code="SEL-CONFLICT-01",
                layer="selection",
                severity="ERROR",
                disposition="FAILED",
                message=(
                    f"Conflicting observations at tied top authority rank {listed_roles[min_rank].value} "
                    f"for '{definition.name}'."
                ),
                metric_name=definition.name,
            )
        )
        return AuthoritySelectionResult(
            winning_observation=None,
            listed_roles_used=listed_roles,
            authority_source_stage=auth_stage,
            alternate_observations=tuple(alternates),
            conflict_observations=tuple(top_obs),
            selection_mode="authoritative_conflict",
            diagnostics=tuple(diagnostics),
        )

    # Case B: zero listed authoritative observations exist, >= 1 unlisted observations exist.
    if strict_definitions:
        diagnostics.append(
            StageDiagnostic(
                code="SEL-UNLISTED-ROLE-STRICT-01",
                layer="selection",
                severity="ERROR",
                disposition="FAILED",
                message=f"Strict definitions forbid unlisted-role fallback for '{definition.name}'.",
                metric_name=definition.name,
            )
        )
        return AuthoritySelectionResult(
            winning_observation=None,
            listed_roles_used=listed_roles,
            authority_source_stage=auth_stage,
            alternate_observations=tuple(alternates),
            conflict_observations=tuple(unlisted_obs),
            selection_mode="unlisted_strict_rejected",
            diagnostics=tuple(diagnostics),
        )

    distinct_roles = {obs.report_role for obs in unlisted_obs}
    if len(distinct_roles) >= 2:
        diagnostics.append(
            StageDiagnostic(
                code="SEL-NO-STAGE-AUTH-01",
                layer="selection",
                severity="ERROR",
                disposition="FAILED",
                message=(
                    f"Multiple distinct unlisted roles {[r.value for r in sorted(distinct_roles, key=lambda x: x.value)]} "
                    f"without stage authority for '{definition.name}'."
                ),
                metric_name=definition.name,
            )
        )
        return AuthoritySelectionResult(
            winning_observation=None,
            listed_roles_used=listed_roles,
            authority_source_stage=auth_stage,
            alternate_observations=tuple(alternates),
            conflict_observations=tuple(unlisted_obs),
            selection_mode="unlisted_multi_role_conflict",
            diagnostics=tuple(diagnostics),
        )

    # Single unique unlisted role with strict_definitions=False
    if len(unlisted_obs) > 1:
        sigs = {(obs.metric.status, obs.metric.value) for obs in unlisted_obs}
        if len(sigs) > 1:
            diagnostics.append(
                StageDiagnostic(
                    code="SEL-CONFLICT-01",
                    layer="selection",
                    severity="ERROR",
                    disposition="FAILED",
                    message=f"Conflicting values across unlisted single-role observations for '{definition.name}'.",
                    metric_name=definition.name,
                )
            )
            return AuthoritySelectionResult(
                winning_observation=None,
                listed_roles_used=listed_roles,
                authority_source_stage=auth_stage,
                alternate_observations=tuple(alternates),
                conflict_observations=tuple(unlisted_obs),
                selection_mode="unlisted_conflict",
                diagnostics=tuple(diagnostics),
            )
        for extra in unlisted_obs[1:]:
            alternates.append((extra, "duplicate_unlisted_role"))

    diagnostics.append(
        StageDiagnostic(
            code="SEL-UNLISTED-ROLE-FALLBACK-01",
            layer="selection",
            severity="WARNING",
            disposition="PASSED",
            message=(
                f"Selected unlisted single-role fallback ({unlisted_obs[0].report_role.value}) "
                f"for '{definition.name}'."
            ),
            metric_name=definition.name,
        )
    )
    return AuthoritySelectionResult(
        winning_observation=unlisted_obs[0],
        listed_roles_used=listed_roles,
        authority_source_stage=auth_stage,
        alternate_observations=tuple(alternates),
        conflict_observations=(),
        selection_mode="unlisted_single_role_fallback",
        diagnostics=tuple(diagnostics),
    )


# ---------------------------------------------------------------------------
# Canonical 56-Metric Catalog (+ dynamic fmax_reg2reg_mhz:<clk>) per Section 6
# ---------------------------------------------------------------------------

def _m(
    name: str,
    category: MetricCategory,
    unit: str | None,
    accepted: tuple[str, ...],
    val_type: type[int] | type[float],
    corner_dep: bool | None,
    expected: tuple[CanonicalStage, ...],
    optional: tuple[CanonicalStage, ...],
    auth: dict[CanonicalStage, tuple[ReportRole, ...]],
    scope: AnalysisScope,
    precision: PrecisionPolicy,
    *,
    allow_negative: bool = False,
    allow_zero: bool = True,
    min_value: float | None = None,
    max_value: float | None = None,
    unresolved: tuple[str, ...] = (),
    description: str = "",
) -> MetricDefinition:
    return MetricDefinition(
        name=name,
        category=category,
        canonical_unit=unit,
        accepted_units=accepted,
        value_type=val_type,
        corner_dependent=corner_dep,
        allow_negative=allow_negative,
        allow_zero=allow_zero,
        min_value=min_value,
        max_value=max_value,
        expected_stages=expected,
        optional_stages=optional,
        authoritative_roles_by_stage=auth,
        default_scope=scope,
        precision_policy=precision,
        unresolved_semantics=unresolved,
        description=description,
    )


_S = CanonicalStage
_R = ReportRole
_C = MetricCategory
_A = AnalysisScope
_LEX_HALF_ULP = PrecisionPolicy(PrecisionSource.LEXICAL_TOKEN, calc_abs_tol=1e-4)
_EXACT_INT = PrecisionPolicy(PrecisionSource.EXACT_INTEGER, calc_abs_tol=0.0)
_CALC_1E4 = PrecisionPolicy(PrecisionSource.CALCULATED, calc_abs_tol=1e-4)
_CALC_1E6 = PrecisionPolicy(PrecisionSource.CALCULATED, calc_abs_tol=1e-6)
_POWER_POLICY = PrecisionPolicy(PrecisionSource.LEXICAL_TOKEN, calc_abs_tol=1e-4, eng_abs_tol=1e-3)
_UTIL_ENG = PrecisionPolicy(PrecisionSource.ENGINEERING, calc_abs_tol=1e-4, eng_abs_tol=0.1)

_TIME_UNITS = ("ns", "s", "ms", "us", "ps", "fs")
_FREQ_UNITS = ("MHz", "Hz", "kHz", "GHz")
_POWER_UNITS = ("mW", "W", "uW", "nW", "pW", "kW")
_AREA_UNITS = ("um^2", "m^2", "cm^2", "mm^2", "nm^2")
_COUNT_UNITS = ("count",)
_PCT_UNITS = ("%", "ratio")

_TIMING_AUTH = {
    _S.FINISH: (_R.SIGNOFF_JSON, _R.FINISH_STA_RPT),
    _S.STA: (_R.FINISH_STA_RPT, _R.SIGNOFF_JSON),
}
_SYNTH_TO_ROUTING = (_S.FLOORPLAN, _S.POWER_PLANNING, _S.PLACEMENT, _S.CTS, _S.ROUTING)
_SYNTH_JSON_AND_FINISH = {
    _S.SYNTHESIS: (_R.SYNTH_JSON,),
    _S.FINISH: (_R.SIGNOFF_JSON,),
}
_ROUTE_LOG_AUTH = {
    _S.ROUTING: (_R.DETAIL_ROUTE_LOG,),
    _S.FINISH: (_R.DETAIL_ROUTE_LOG,),
}


def _build_default_catalog() -> dict[str, MetricDefinition]:
    defs: list[MetricDefinition] = [
        # --- Timing (15) ---
        _m(
            "clock_period", _C.TIMING, "ns", _TIME_UNITS, float, True,
            (_S.FINISH, _S.STA), (_S.SYNTHESIS, _S.FLOORPLAN, _S.POWER_PLANNING, _S.PLACEMENT, _S.CTS, _S.ROUTING),
            {_S.FINISH: (_R.FINISH_STA_RPT,), _S.STA: (_R.FINISH_STA_RPT,)},
            _A.STA_CONSTRAINED, _LEX_HALF_ULP, allow_zero=False, min_value=0.0,
            description="Target clock period constraint.",
        ),
        _m(
            "wns", _C.TIMING, "ns", _TIME_UNITS, float, True,
            (_S.FINISH, _S.STA), (_S.ROUTING,), _TIMING_AUTH, _A.SIGNOFF, _LEX_HALF_ULP,
            allow_negative=True, description="Setup Worst Negative Slack.",
        ),
        _m(
            "tns", _C.TIMING, "ns", _TIME_UNITS, float, True,
            (_S.FINISH, _S.STA), (_S.ROUTING,), _TIMING_AUTH, _A.SIGNOFF, _LEX_HALF_ULP,
            allow_negative=True, max_value=0.0, description="Setup Total Negative Slack.",
        ),
        _m(
            "hold_wns", _C.TIMING, "ns", _TIME_UNITS, float, True,
            (_S.FINISH, _S.STA), (),
            {_S.FINISH: (_R.SIGNOFF_JSON,), _S.STA: (_R.SIGNOFF_JSON,)},
            _A.STA_MIN, _LEX_HALF_ULP, allow_negative=True, description="Hold worst slack.",
        ),
        _m(
            "hold_tns", _C.TIMING, "ns", _TIME_UNITS, float, True,
            (_S.FINISH, _S.STA), (),
            {_S.FINISH: (_R.SIGNOFF_JSON,), _S.STA: (_R.SIGNOFF_JSON,)},
            _A.STA_MIN, _LEX_HALF_ULP, allow_negative=True, max_value=0.0, description="Hold Total Negative Slack.",
        ),
        _m(
            "critical_path_delay", _C.TIMING, "ns", _TIME_UNITS, float, True,
            (_S.FINISH, _S.STA), (),
            {_S.FINISH: (_R.FINISH_STA_RPT,), _S.STA: (_R.FINISH_STA_RPT,)},
            _A.STA_MAX, _LEX_HALF_ULP, allow_zero=False, min_value=0.0, description="Max path arrival delay.",
        ),
        _m(
            "clock_skew_setup", _C.TIMING, "ns", _TIME_UNITS, float, True,
            (_S.FINISH,), (_S.STA, _S.CTS),
            {_S.FINISH: (_R.SIGNOFF_JSON, _R.FINISH_STA_RPT)},
            _A.SIGNOFF,
            PrecisionPolicy(PrecisionSource.UNRESOLVED, notes="OD-01 cross-role sign convention unresolved"),
            allow_negative=True, unresolved=("OD-01",), description="Signoff setup clock skew.",
        ),
        _m(
            "clock_skew_hold", _C.TIMING, "ns", _TIME_UNITS, float, True,
            (_S.FINISH,), (_S.STA, _S.CTS),
            {_S.FINISH: (_R.SIGNOFF_JSON,)},
            _A.SIGNOFF, _LEX_HALF_ULP, allow_negative=True, description="Signoff hold clock skew.",
        ),
        *[
            _m(
                cnt_name, _C.TIMING, "count", _COUNT_UNITS, int, True,
                (_S.FINISH, _S.STA), (_S.ROUTING,), _TIMING_AUTH, _A.SIGNOFF, _EXACT_INT,
                min_value=0.0, description=f"Signoff {cnt_name.replace('_', ' ')}.",
            )
            for cnt_name in (
                "setup_violation_count",
                "hold_violation_count",
                "max_slew_violation_count",
                "max_cap_violation_count",
                "max_fanout_violation_count",
            )
        ],
        _m(
            "fmax_reg2reg_mhz", _C.TIMING, "MHz", _FREQ_UNITS, float, True,
            (_S.FINISH, _S.STA), (), _TIMING_AUTH, _A.STA_REG2REG, _LEX_HALF_ULP,
            allow_zero=False, min_value=0.0, description="Tool-reported internal register-to-register Fmax.",
        ),
        _m(
            "fmax_effective_mhz", _C.TIMING, "MHz", _FREQ_UNITS, float, True,
            (_S.FINISH, _S.STA), (), _TIMING_AUTH, _A.STA_CONSTRAINED, _CALC_1E4,
            allow_zero=False, min_value=0.0, description="Calculated WNS-constrained effective Fmax.",
        ),
        # --- Power (4) ---
        *[
            _m(
                pwr_name, _C.POWER, "mW", _POWER_UNITS, float, True,
                (_S.FINISH, _S.STA), (), _TIMING_AUTH, _A.SIGNOFF, _POWER_POLICY,
                min_value=0.0, description=f"Signoff {pwr_name.replace('_', ' ')} normalized to mW.",
            )
            for pwr_name in ("total_power", "internal_power", "switching_power", "leakage_power")
        ],
        # --- Area & Cell Counts (25) ---
        _m(
            "stdcell_area", _C.AREA, "um^2", _AREA_UNITS, float, False,
            (_S.SYNTHESIS, _S.FINISH), _SYNTH_TO_ROUTING, _SYNTH_JSON_AND_FINISH,
            _A.SIGNOFF, _CALC_1E6, min_value=0.0, description="Standard cell area (excluding fill cells).",
        ),
        _m(
            "stdcell_count", _C.AREA, "count", _COUNT_UNITS, int, False,
            (_S.SYNTHESIS, _S.FINISH), _SYNTH_TO_ROUTING,
            {_S.SYNTHESIS: (_R.SYNTH_JSON, _R.YOSYS_STAT), _S.FINISH: (_R.SIGNOFF_JSON,)},
            _A.SIGNOFF, _EXACT_INT, min_value=0.0, description="Standard cell count.",
        ),
        _m(
            "instance_area", _C.AREA, "um^2", _AREA_UNITS, float, False,
            (_S.SYNTHESIS, _S.FINISH), _SYNTH_TO_ROUTING, _SYNTH_JSON_AND_FINISH,
            _A.UNSPECIFIED,
            PrecisionPolicy(PrecisionSource.UNRESOLVED, notes="OD-02 filler-cell inclusion duplicate key"),
            min_value=0.0, unresolved=("OD-02",), description="Total design instance area.",
        ),
        _m(
            "instance_count", _C.AREA, "count", _COUNT_UNITS, int, False,
            (_S.SYNTHESIS, _S.FINISH), _SYNTH_TO_ROUTING, _SYNTH_JSON_AND_FINISH,
            _A.UNSPECIFIED, _EXACT_INT, min_value=0.0, description="Total physical instance count.",
        ),
        *[
            _m(
                y_name, _C.AREA, "um^2", _AREA_UNITS, float, False,
                (_S.SYNTHESIS,), (), {_S.SYNTHESIS: (_R.YOSYS_STAT,)},
                _A.SYNTHESIS_NETLIST, _CALC_1E4, min_value=0.0, description=f"Yosys {y_name}.",
            )
            for y_name in ("yosys_chip_area", "yosys_sequential_area", "yosys_combinational_area")
        ],
        _m(
            "sequential_cell_count", _C.AREA, "count", _COUNT_UNITS, int, False,
            (_S.SYNTHESIS, _S.FINISH), (),
            {_S.SYNTHESIS: (_R.YOSYS_STAT,), _S.FINISH: (_R.SIGNOFF_JSON,)},
            _A.SIGNOFF, _EXACT_INT, min_value=0.0, description="Sequential cell instance count.",
        ),
        _m(
            "combinational_cell_count", _C.AREA, "count", _COUNT_UNITS, int, False,
            (_S.SYNTHESIS,), (), {_S.SYNTHESIS: (_R.YOSYS_STAT,)},
            _A.SYNTHESIS_NETLIST, _EXACT_INT, min_value=0.0, description="Combinational cell instance count.",
        ),
        _m(
            "sequential_cell_area", _C.AREA, "um^2", _AREA_UNITS, float, False,
            (_S.FINISH,), (_S.CTS, _S.ROUTING), {_S.FINISH: (_R.SIGNOFF_JSON,)},
            _A.SIGNOFF, _CALC_1E4, min_value=0.0, description="Signoff sequential cell area.",
        ),
        *[
            _m(
                buf_cnt, _C.AREA, "count", _COUNT_UNITS, int, False,
                (_S.FINISH,), (_S.CTS, _S.ROUTING), {_S.FINISH: (_R.SIGNOFF_JSON,)},
                _A.SIGNOFF, _EXACT_INT, min_value=0.0, description=f"Signoff {buf_cnt}.",
            )
            for buf_cnt in ("timing_repair_buffer_count", "clock_buffer_count", "buffer_cell_count")
        ],
        *[
            _m(
                buf_area, _C.AREA, "um^2", _AREA_UNITS, float, False,
                (_S.FINISH,), (_S.CTS, _S.ROUTING), {_S.FINISH: (_R.SIGNOFF_JSON,)},
                _A.SIGNOFF, _CALC_1E4, min_value=0.0, description=f"Signoff {buf_area}.",
            )
            for buf_area in ("timing_repair_buffer_area", "clock_buffer_area", "buffer_area")
        ],
        _m(
            "macro_count", _C.AREA, "count", _COUNT_UNITS, int, False,
            (_S.SYNTHESIS, _S.FINISH), _SYNTH_TO_ROUTING, _SYNTH_JSON_AND_FINISH,
            _A.UNSPECIFIED, _EXACT_INT, min_value=0.0, description="Macro instance count.",
        ),
        _m(
            "macro_area", _C.AREA, "um^2", _AREA_UNITS, float, False,
            (_S.SYNTHESIS, _S.FINISH), _SYNTH_TO_ROUTING, _SYNTH_JSON_AND_FINISH,
            _A.UNSPECIFIED, _CALC_1E4, min_value=0.0, description="Macro instance area.",
        ),
        *[
            _m(
                p_cnt, _C.AREA, "count", _COUNT_UNITS, int, False,
                (_S.SYNTHESIS,), (*_SYNTH_TO_ROUTING, _S.FINISH), {_S.SYNTHESIS: (_R.SYNTH_JSON,)},
                _A.SYNTHESIS_NETLIST, _EXACT_INT, min_value=0.0, description=f"Synthesis {p_cnt}.",
            )
            for p_cnt in ("padcell_count", "cover_count")
        ],
        *[
            _m(
                p_area, _C.AREA, "um^2", _AREA_UNITS, float, False,
                (_S.SYNTHESIS,), (*_SYNTH_TO_ROUTING, _S.FINISH), {_S.SYNTHESIS: (_R.SYNTH_JSON,)},
                _A.SYNTHESIS_NETLIST, _CALC_1E4, min_value=0.0, description=f"Synthesis {p_area}.",
            )
            for p_area in ("padcell_area", "cover_area")
        ],
        *[
            _m(
                box_area, _C.AREA, "um^2", _AREA_UNITS, float, False,
                (_S.FINISH,), _SYNTH_TO_ROUTING, {_S.FINISH: (_R.SIGNOFF_JSON,)},
                _A.SIGNOFF, _CALC_1E4, min_value=0.0, description=f"Signoff {box_area}.",
            )
            for box_area in ("die_area", "core_area")
        ],
        _m(
            "post_route_design_area", _C.AREA, "um^2", _AREA_UNITS, float, False,
            (_S.ROUTING,), (_S.FINISH,), _ROUTE_LOG_AUTH,
            _A.DETAILED_ROUTE, PrecisionPolicy(PrecisionSource.UNRESOLVED, notes="TritonRoute stdout integer rounding"),
            min_value=0.0, description="Post-route stdout rounded design area.",
        ),
        # --- Physical (9) ---
        *[
            _m(
                net_metric, _C.PHYSICAL, "count", _COUNT_UNITS, int, False,
                (_S.SYNTHESIS, _S.FINISH), (_S.ROUTING,), _SYNTH_JSON_AND_FINISH,
                _A.UNSPECIFIED, _EXACT_INT, min_value=0.0, description=f"Design {net_metric}.",
            )
            for net_metric in ("net_count", "io_port_count")
        ],
        *[
            _m(
                geom_cnt, _C.PHYSICAL, "count", _COUNT_UNITS, int, False,
                (_S.FINISH,), _SYNTH_TO_ROUTING, {_S.FINISH: (_R.SIGNOFF_JSON,)},
                _A.SIGNOFF, _EXACT_INT, min_value=0.0, description=f"Signoff {geom_cnt}.",
            )
            for geom_cnt in ("row_count", "site_count")
        ],
        *[
            _m(
                util_name, _C.PHYSICAL, "%", _PCT_UNITS, float, False,
                (_S.FINISH,), _SYNTH_TO_ROUTING, {_S.FINISH: (_R.SIGNOFF_JSON,)},
                _A.SIGNOFF, _UTIL_ENG, min_value=0.0, max_value=100.0, description=f"Signoff {util_name}.",
            )
            for util_name in ("core_utilization", "stdcell_utilization")
        ],
        _m(
            "post_route_utilization", _C.PHYSICAL, "%", _PCT_UNITS, float, False,
            (_S.ROUTING,), (_S.FINISH,), _ROUTE_LOG_AUTH,
            _A.DETAILED_ROUTE, PrecisionPolicy(PrecisionSource.UNRESOLVED, notes="TritonRoute stdout integer percentage"),
            min_value=0.0, max_value=100.0, description="Post-route stdout rounded utilization.",
        ),
        _m(
            "wire_length", _C.PHYSICAL, "um", ("um", "m", "mm", "nm"), float, False,
            (_S.ROUTING,), (_S.FINISH,), _ROUTE_LOG_AUTH,
            _A.DETAILED_ROUTE, _CALC_1E4, min_value=0.0, description="TritonRoute routed wire length.",
        ),
        _m(
            "via_count", _C.PHYSICAL, "count", _COUNT_UNITS, int, False,
            (_S.ROUTING,), (_S.FINISH,), _ROUTE_LOG_AUTH,
            _A.DETAILED_ROUTE, _EXACT_INT, min_value=0.0, description="TritonRoute total via count.",
        ),
        # --- DRC / Antenna (3) ---
        _m(
            "route_drc_violations", _C.DRC, "count", _COUNT_UNITS, int, False,
            (_S.ROUTING,), (_S.FINISH,), _ROUTE_LOG_AUTH,
            _A.DETAILED_ROUTE, _EXACT_INT, min_value=0.0, description="TritonRoute detail-route violation count.",
        ),
        _m(
            "antenna_violations", _C.DRC, "count", _COUNT_UNITS, int, False,
            (_S.ROUTING,), (_S.FINISH,), _ROUTE_LOG_AUTH,
            _A.DETAILED_ROUTE, _EXACT_INT, min_value=0.0, description="GRT/DRT antenna violation count.",
        ),
        _m(
            "drc_violations", _C.DRC, "count", _COUNT_UNITS, int, None,
            (_S.DRC,), (_S.FINISH,), {},
            _A.SIGNOFF,
            PrecisionPolicy(PrecisionSource.UNRESOLVED, notes="OD-03 external GDS DRC parser not implemented"),
            min_value=0.0, unresolved=("OD-03",), description="External GDS signoff DRC violations (UNRESOLVED).",
        ),
    ]
    return {defn.name: defn for defn in defs}


class MetricDefinitionRegistry:
    """Immutable catalog mapping canonical metric names (plus dynamic clock patterns) to MetricDefinitions."""

    def __init__(self, definitions: Mapping[str, MetricDefinition] | None = None) -> None:
        raw = dict(_build_default_catalog() if definitions is None else definitions)
        self._definitions: Mapping[str, MetricDefinition] = MappingProxyType(raw)

    @property
    def definitions(self) -> Mapping[str, MetricDefinition]:
        """Read-only view of registered static metric definitions."""
        return self._definitions

    def names(self) -> tuple[str, ...]:
        """Return deterministically sorted metric definition names."""
        return tuple(sorted(self._definitions))

    def get(self, metric_name: str) -> MetricDefinition | None:
        """Resolve static metric name or dynamic `fmax_reg2reg_mhz:<clk>` pattern."""
        if metric_name in self._definitions:
            return self._definitions[metric_name]
        if metric_name.startswith(_DYNAMIC_REG2REG_PREFIX) and len(metric_name) > len(_DYNAMIC_REG2REG_PREFIX):
            return self._definitions.get("fmax_reg2reg_mhz")
        return None

    def __contains__(self, metric_name: object) -> bool:
        return isinstance(metric_name, str) and self.get(metric_name) is not None

    def __len__(self) -> int:
        return len(self._definitions)
