"""Parser registry, canonical provenance hashing, and MetricsCoordinator (M1.4d.1 & M1.4d.4).

Implements:
- M1.4d.1: ParserRegistry, deterministic 5-step dispatch, and OrfsProvenanceStatus.
- M1.4d.4: Type-preserving canonical provenance hashing (canon_typed_v1), legacy hash
  verification, RFC 6901 lexical JSON pre-scan, non-mutating Pass 1b/1c clock_period
  reconciliation (R1-R8, OD-04 Option A), and MetricsCoordinator end-to-end orchestration.
"""

from __future__ import annotations

import fnmatch
import hashlib
import hmac
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path, PurePath
from typing import TYPE_CHECKING, Any, Literal

from autosilix.exceptions import MetricsExtractionError
from autosilix.metrics.definitions import (
    AnalysisScope,
    CanonicalStage,
    CornerIdentity,
    CornerKind,
    CornerMode,
    ExtractionContext,
    LexicalTokenKey,
    MetricDefinitionRegistry,
    MetricObservation,
    ReportRole,
    are_observations_stage_comparable,
    get_dag_ancestors,
    is_observation_stage_eligible,
    is_stage_aligned_via_backend,
    parse_canonical_stage,
    resolve_stage_authority_roles,
    select_authoritative_observation,
)
from autosilix.metrics.models import (
    MeasurementStatus,
    MetricValue,
    RunMetricsManifest,
)
from autosilix.metrics.normalizer import (
    MetricsNormalizer,
    escape_rfc6901,
    make_json_pointer,
    resolve_unit_factor,
)
from autosilix.metrics.parsers.base import PINNED_ORFS_COMMIT, BaseReportParser
from autosilix.metrics.parsers.finish_rpt import OpenSTAFinishParser
from autosilix.metrics.parsers.route_log import TritonRouteLogParser
from autosilix.metrics.parsers.signoff_json import OrfsSignoffJsonParser
from autosilix.metrics.parsers.synth_json import OrfsSynthJsonParser
from autosilix.metrics.parsers.yosys_log import YosysLogParser

if TYPE_CHECKING:
    from autosilix.metrics.validator import MetricsValidator

CANONICAL_HASH_VERSION: str = "canon_typed_v1"
_VOLATILE_HASH_KEYS: frozenset[str] = frozenset(
    {"provenance_hash", "created_at", "extraction_timestamp"}
)


class CanonicalHashCollisionError(ValueError):
    """Raised when distinct mapping keys collapse to identical canonical encoding under strict mode."""


class UnsupportedHashVersionError(ValueError):
    """Raised when verifying a manifest with an absent, legacy, or unsupported hash version."""


def _canon_json(encoded: Any) -> str:
    return json.dumps(
        encoded,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def _encode_typed(
    val: Any,
    *,
    relative_to: Path | None,
    reject_duplicate_canonical_keys: bool = False,
) -> Any:
    """Emit type-preserving AST nodes for deterministic canonical SHA-256 hashing (Rev 2.7 §9.1)."""
    if val is None:
        return ["none", None]
    if isinstance(val, bool):
        return ["bool", val]
    if isinstance(val, Enum):
        return [
            "enum",
            f"{type(val).__module__}.{type(val).__qualname__}",
            _encode_typed(
                val.value,
                relative_to=relative_to,
                reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
            ),
        ]
    if isinstance(val, int):
        return ["int", val]
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            raise ValueError(f"Non-finite float disallowed in canonical hash: {val!r}")
        return ["float", 0.0 if val == 0.0 else val]
    if isinstance(val, str):
        return ["str", val]
    if isinstance(val, PurePath):
        return ["path", BaseReportParser.resolve_source_path(Path(val), relative_to)]
    if isinstance(val, list):
        return [
            "list",
            [
                _encode_typed(
                    e,
                    relative_to=relative_to,
                    reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
                )
                for e in val
            ],
        ]
    if isinstance(val, tuple):
        return [
            "tuple",
            [
                _encode_typed(
                    e,
                    relative_to=relative_to,
                    reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
                )
                for e in val
            ],
        ]
    if isinstance(val, frozenset):
        encoded = [
            _encode_typed(
                e,
                relative_to=relative_to,
                reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
            )
            for e in val
        ]
        encoded.sort(key=_canon_json)
        return ["frozenset", encoded]
    if isinstance(val, set):
        encoded = [
            _encode_typed(
                e,
                relative_to=relative_to,
                reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
            )
            for e in val
        ]
        encoded.sort(key=_canon_json)
        return ["set", encoded]
    if isinstance(val, Mapping):
        entries: list[tuple[str, str, Any, Any]] = []
        for k, v in val.items():
            if type(k) is str and k in _VOLATILE_HASH_KEYS:
                continue
            ek = _encode_typed(
                k,
                relative_to=relative_to,
                reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
            )
            ev = _encode_typed(
                v,
                relative_to=relative_to,
                reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
            )
            entries.append((_canon_json(ek), _canon_json(ev), ek, ev))
        entries.sort(key=lambda item: (item[0], item[1]))
        if reject_duplicate_canonical_keys:
            for i in range(1, len(entries)):
                if entries[i][0] == entries[i - 1][0]:
                    raise CanonicalHashCollisionError(
                        f"Duplicate canonical mapping key encoding: {entries[i][0]}"
                    )
        return ["map", [[ek, ev] for _, _, ek, ev in entries]]
    raise TypeError(f"Unsupported type for canonical provenance hash: {type(val).__name__}")


def compute_canonical_provenance_hash(
    payload: Mapping[str, Any],
    *,
    relative_to: Path | None = None,
    reject_duplicate_canonical_keys: bool = False,
) -> str:
    """Compute deterministic SHA-256 provenance digest using canon_typed_v1 encoding."""
    encoded = _encode_typed(
        payload,
        relative_to=relative_to,
        reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
    )
    canonical = _canon_json(encoded)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_provenance_hash(
    manifest: RunMetricsManifest,
    *,
    relative_to: Path | None = None,
    strict_version: bool = True,
) -> str:
    """Verify manifest provenance_hash without silent fallback for legacy/unknown versions."""
    if manifest.provenance_hash is None:
        return "MISSING_HASH"
    version = manifest.metadata.get("provenance_hash_version")
    if version is None:
        if strict_version:
            raise UnsupportedHashVersionError(
                "Manifest lacks 'provenance_hash_version'; refusing silent canon_typed_v1 fallback."
            )
        return "LEGACY_UNVERSIONED"
    if version != CANONICAL_HASH_VERSION:
        if strict_version:
            raise UnsupportedHashVersionError(
                f"Unsupported provenance_hash_version: {version!r}; expected {CANONICAL_HASH_VERSION!r}."
            )
        return "UNSUPPORTED_VERSION"
    expected = compute_canonical_provenance_hash(manifest.to_dict(), relative_to=relative_to)
    return (
        "VERIFIED"
        if hmac.compare_digest(manifest.provenance_hash.lower(), expected.lower())
        else "MISMATCH"
    )

_HEX_40_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_GLOB_CHARS = frozenset({"*", "?", "["})


class AmbiguousParserError(MetricsExtractionError):
    """Raised when multiple parsers tie in explicit dispatch or match generic can_parse() fallback."""


class OrfsProvenanceStatus(str, Enum):
    """Cryptographic ORFS reference-commit verification classification (A-04)."""

    VERIFIED_MATCH = "verified_match"
    VERIFIED_MISMATCH = "verified_mismatch"
    MALFORMED = "malformed"
    UNKNOWN = "unknown"


def classify_orfs_provenance(
    orfs_commit: str | None,
    *,
    pinned_commit: str = PINNED_ORFS_COMMIT,
) -> OrfsProvenanceStatus:
    """Classify ORFS commit provenance; None/empty defaults safely to UNKNOWN."""
    if orfs_commit is None:
        return OrfsProvenanceStatus.UNKNOWN
    if not isinstance(orfs_commit, str):
        return OrfsProvenanceStatus.MALFORMED
    cleaned = orfs_commit.strip()
    if not cleaned or cleaned.lower() == "unknown":
        return OrfsProvenanceStatus.UNKNOWN
    if not _HEX_40_RE.match(cleaned):
        return OrfsProvenanceStatus.MALFORMED
    if cleaned.lower() == pinned_commit.lower():
        return OrfsProvenanceStatus.VERIFIED_MATCH
    return OrfsProvenanceStatus.VERIFIED_MISMATCH


def compute_pattern_specificity(pattern: str) -> int:
    """Return deterministic integer specificity rank for an explicit filename pattern.

    Exact patterns (no wildcard characters) strictly outrank glob patterns, and path-qualified
    patterns outrank basename-only patterns of the same tier.
    """
    if not isinstance(pattern, str) or not pattern.strip():
        raise ValueError("Parser filename pattern must be a non-empty string.")
    normalized = pattern.strip().replace("\\", "/")
    path_bonus = 10_000 if "/" in normalized else 0
    has_glob = any(ch in _GLOB_CHARS for ch in normalized)
    if not has_glob:
        return 1_000_000 + path_bonus + len(normalized) * 100
    wildcard_count = sum(1 for ch in normalized if ch in "*?")
    literal_count = len(normalized) - wildcard_count
    return 1_000 + path_bonus + literal_count * 100 - wildcard_count * 10


def _pattern_matches(pattern: str, file_path: Path) -> bool:
    """Match an explicit pattern case-insensitively against basename or POSIX path."""
    norm_pat = pattern.strip().replace("\\", "/").lower()
    if "/" in norm_pat:
        target = file_path.as_posix().lower()
        return fnmatch.fnmatchcase(target, norm_pat) or fnmatch.fnmatchcase(target, f"*/{norm_pat}")
    return fnmatch.fnmatchcase(file_path.name.lower(), norm_pat)


@dataclass(frozen=True)
class ParserRegistration:
    """Immutable parser registration record bound to role, stage, priority, and filename patterns."""

    parser: BaseReportParser
    parser_name: str
    report_role: ReportRole
    canonical_stage: CanonicalStage
    priority: int = 50
    filename_patterns: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.parser, BaseReportParser):
            raise TypeError(f"Expected BaseReportParser instance, got {type(self.parser).__name__}")
        if not isinstance(self.parser_name, str) or not self.parser_name.strip():
            raise ValueError("ParserRegistration requires a non-empty parser_name.")
        object.__setattr__(self, "parser_name", self.parser_name.strip())
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise TypeError("ParserRegistration 'priority' must be a non-boolean int.")
        if not isinstance(self.report_role, ReportRole):
            object.__setattr__(self, "report_role", ReportRole(self.report_role))
        if not isinstance(self.canonical_stage, CanonicalStage):
            object.__setattr__(self, "canonical_stage", parse_canonical_stage(self.canonical_stage))
        object.__setattr__(self, "filename_patterns", tuple(p.strip() for p in self.filename_patterns if p.strip()))
        for pat in self.filename_patterns:
            compute_pattern_specificity(pat)
        object.__setattr__(self, "aliases", tuple(a.strip() for a in self.aliases if a.strip()))


@dataclass(frozen=True)
class ParserDispatchResult:
    """Outcome of the 5-step deterministic parser dispatch algorithm."""

    registration: ParserRegistration | None
    dispatch_mode: str  # "explicit_pattern" | "can_parse_fallback" | "unmatched"
    matched_pattern: str | None = None
    specificity: int | None = None
    filtered_candidates: tuple[str, ...] = ()


class ParserRegistry:
    """Deterministic registry and 5-step dispatcher for AutoSilix report parsers.

    Smallest integer `priority` wins (e.g., 10 beats 20). Any explicit `filename_patterns` match
    suppresses `can_parse()` fallback completely; when falling back to `can_parse()`, >= 2 matches
    always raise AmbiguousParserError regardless of differing priorities.
    """

    def __init__(self) -> None:
        self._registrations: list[ParserRegistration] = []
        self._aliases: dict[str, str] = {}

    def register(self, registration: ParserRegistration) -> None:
        """Register a parser entry and record any alias mappings."""
        for existing in self._registrations:
            if (
                existing.parser_name == registration.parser_name
                and existing.report_role == registration.report_role
                and existing.canonical_stage == registration.canonical_stage
            ):
                raise ValueError(
                    f"Duplicate registration for parser='{registration.parser_name}', "
                    f"role='{registration.report_role.value}', stage='{registration.canonical_stage.value}'."
                )
        self._registrations.append(registration)
        self._aliases[registration.parser_name] = registration.parser_name
        for alias in registration.aliases:
            if alias in self._aliases and self._aliases[alias] != registration.parser_name:
                raise ValueError(
                    f"Parser alias '{alias}' collides between '{self._aliases[alias]}' "
                    f"and '{registration.parser_name}'."
                )
            self._aliases[alias] = registration.parser_name

    def resolve_alias(self, name_or_alias: str) -> str:
        """Return canonical parser_name for a parser name or registered alias."""
        return self._aliases.get(name_or_alias, name_or_alias)

    def get_by_name(self, name_or_alias: str) -> tuple[ParserRegistration, ...]:
        """Return all registrations belonging to a canonical parser name or alias."""
        canonical = self.resolve_alias(name_or_alias)
        return tuple(reg for reg in self._registrations if reg.parser_name == canonical)

    def registrations(self) -> tuple[ParserRegistration, ...]:
        """Return deterministically sorted tuple of registered parser entries."""
        return tuple(
            sorted(
                self._registrations,
                key=lambda r: (r.parser_name, r.canonical_stage.value, r.report_role.value, r.priority),
            )
        )

    def resolve_parser(
        self,
        file_path: Path | str,
        *,
        report_role: ReportRole | None = None,
        canonical_stage: CanonicalStage | str | None = None,
    ) -> ParserDispatchResult:
        """Execute deterministic 5-step parser dispatch reconciled with Design Spec Sections 1 & 8.

        Steps:
            1. Filter registrations matching optional (report_role, canonical_stage).
            2. Sort candidates deterministically by canonical `parser_name`.
            3. Evaluate explicit `filename_patterns`; if any match, suppress `can_parse()`.
            4. Pick maximum `(specificity, -priority)` among explicit matches; raise
               AmbiguousParserError on any tie across distinct parsers.
            5. Only when zero explicit patterns match, evaluate `can_parse()` fallback across
               Step 2 candidates; raise AmbiguousParserError if >= 2 match regardless of
               priority; return unmatched if 0 match.
        """
        target = Path(file_path)
        stage_filter = parse_canonical_stage(canonical_stage) if canonical_stage is not None else None
        role_filter = (
            report_role if (report_role is None or isinstance(report_role, ReportRole)) else ReportRole(report_role)
        )

        # Step 1: Role/Stage filter
        candidates = [
            reg
            for reg in self._registrations
            if (role_filter is None or reg.report_role == role_filter)
            and (stage_filter is None or reg.canonical_stage == stage_filter)
        ]

        # Step 2: Deterministic canonical sort
        candidates.sort(key=lambda r: (r.parser_name, r.canonical_stage.value, r.report_role.value))
        candidate_names = tuple(r.parser_name for r in candidates)

        # Step 3: Evaluate explicit filename patterns (suppresses can_parse() when non-empty)
        explicit_hits: list[tuple[int, int, str, ParserRegistration]] = []
        for reg in candidates:
            matching_pats = [pat for pat in reg.filename_patterns if _pattern_matches(pat, target)]
            if not matching_pats:
                continue
            best_pat = max(matching_pats, key=compute_pattern_specificity)
            spec = compute_pattern_specificity(best_pat)
            explicit_hits.append((spec, -reg.priority, best_pat, reg))

        if explicit_hits:
            # Step 4: Select max (specificity, -priority); ties across candidates raise AmbiguousParserError
            best_rank = max((item[0], item[1]) for item in explicit_hits)
            top_hits = [item for item in explicit_hits if (item[0], item[1]) == best_rank]
            if len(top_hits) > 1:
                tied = sorted(f"{item[3].parser_name}({item[3].report_role.value})" for item in top_hits)
                raise AmbiguousParserError(
                    f"Ambiguous explicit parser match for '{target.name}' at rank "
                    f"(specificity={best_rank[0]}, priority={-best_rank[1]}): {tied}"
                )
            best_spec, _, matched_pat, winner = top_hits[0]
            return ParserDispatchResult(
                registration=winner,
                dispatch_mode="explicit_pattern",
                matched_pattern=matched_pat,
                specificity=best_spec,
                filtered_candidates=candidate_names,
            )

        # Step 5: Generic can_parse() fallback (ONLY when Step 3 yielded zero explicit pattern matches)
        fallback_hits = [reg for reg in candidates if reg.parser.can_parse(target)]
        if len(fallback_hits) >= 2:
            matched_desc = sorted(f"{reg.parser_name}(priority={reg.priority})" for reg in fallback_hits)
            raise AmbiguousParserError(
                f"Ambiguous can_parse() fallback match for '{target.name}': {matched_desc}. "
                "Add explicit filename_patterns to resolve safely."
            )
        if len(fallback_hits) == 1:
            return ParserDispatchResult(
                registration=fallback_hits[0],
                dispatch_mode="can_parse_fallback",
                matched_pattern=None,
                specificity=None,
                filtered_candidates=candidate_names,
            )
        return ParserDispatchResult(
            registration=None,
            dispatch_mode="unmatched",
            matched_pattern=None,
            specificity=None,
            filtered_candidates=candidate_names,
        )


def build_default_parser_registry() -> ParserRegistry:
    """Create a ParserRegistry pre-populated with all verified M1.4b/c ORFS parsers."""
    registry = ParserRegistry()
    synth_json = OrfsSynthJsonParser()
    yosys = YosysLogParser()
    signoff_json = OrfsSignoffJsonParser()
    finish_rpt = OpenSTAFinishParser()
    route_log = TritonRouteLogParser()

    registry.register(
        ParserRegistration(
            parser=synth_json,
            parser_name=synth_json.PARSER_NAME,
            report_role=ReportRole.SYNTH_JSON,
            canonical_stage=CanonicalStage.SYNTHESIS,
            priority=10,
            filename_patterns=("1_synth.json", "*synth*.json"),
        )
    )
    registry.register(
        ParserRegistration(
            parser=yosys,
            parser_name=yosys.PARSER_NAME,
            report_role=ReportRole.YOSYS_STAT,
            canonical_stage=CanonicalStage.SYNTHESIS,
            priority=10,
            filename_patterns=("synth_stat.txt", "*synth_stat*", "*.stat"),
            aliases=("YosysStatParser", "autosilix.parsers.synthesis.yosys_stat"),
        )
    )
    registry.register(
        ParserRegistration(
            parser=yosys,
            parser_name=yosys.PARSER_NAME,
            report_role=ReportRole.YOSYS_LOG,
            canonical_stage=CanonicalStage.SYNTHESIS,
            priority=20,
            filename_patterns=("1_2_yosys.log", "*yosys*.log"),
            aliases=("YosysLogParser",),
        )
    )
    registry.register(
        ParserRegistration(
            parser=signoff_json,
            parser_name=signoff_json.PARSER_NAME,
            report_role=ReportRole.SIGNOFF_JSON,
            canonical_stage=CanonicalStage.FINISH,
            priority=10,
            filename_patterns=("6_report.json", "*6_report*.json"),
        )
    )
    registry.register(
        ParserRegistration(
            parser=finish_rpt,
            parser_name=finish_rpt.PARSER_NAME,
            report_role=ReportRole.FINISH_STA_RPT,
            canonical_stage=CanonicalStage.FINISH,
            priority=10,
            filename_patterns=("6_finish.rpt", "*6_finish*.rpt", "*finish*.rpt"),
        )
    )
    registry.register(
        ParserRegistration(
            parser=route_log,
            parser_name=route_log.PARSER_NAME,
            report_role=ReportRole.DETAIL_ROUTE_LOG,
            canonical_stage=CanonicalStage.ROUTING,
            priority=10,
            filename_patterns=("5_2_route.log", "*5_2_route*.log", "*route*.log"),
        )
    )
    return registry



# ---------------------------------------------------------------------------
# M1.4d.4 — Lexical Pre-Scan, Clock-Period Reconciliation & MetricsCoordinator
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _ClockPeriodCandidate:
    """Internal Pass 1b wrapper keeping original observation distinct from canonical ns value."""

    observation: MetricObservation
    normalized_ns: float
    source_location: str | None
    ordinal_index: int


@dataclass(frozen=True)
class _ReconciliationOutcome:
    """Result of Pass 1c deterministic R1-R8 clock_period reconciliation."""

    clock_period_ns: float | None
    timing_analysis_valid: bool
    representative: _ClockPeriodCandidate | None
    corroborating_evidence: tuple[dict[str, Any], ...]
    disagreements: tuple[dict[str, Any], ...]
    conflicts: tuple[dict[str, Any], ...]
    ineligible: tuple[dict[str, Any], ...]
    diagnostics: tuple[dict[str, Any], ...]
    enrichment_provenance: dict[str, Any] | None


def _build_observation_id(
    *,
    canonical_stage: CanonicalStage,
    report_role: ReportRole,
    parser_name: str,
    sha256: str,
    canonical_source_path: str,
    metric_name: str,
    source_location: str | None,
    ordinal_index: int,
) -> str:
    """Construct collision-safe observation_id using canon_typed_v1 canonical encoding (D4-R02)."""
    identity_tuple = (
        canonical_stage.value,
        report_role.value,
        parser_name,
        sha256,
        canonical_source_path,
        metric_name,
        source_location,
        ordinal_index,
    )
    return _canon_json(_encode_typed(identity_tuple, relative_to=None))


@dataclass(frozen=True)
class _ArtifactStageSelectionResult:
    """Result of strict DAG-maximal artifact-stage selection (OD-05)."""

    status: Literal["unique", "ambiguous", "empty"]
    winning_stage: CanonicalStage | None
    ambiguous_stages: tuple[CanonicalStage, ...] = ()


def _serialize_conflict_observation(obs: MetricObservation) -> dict[str, Any]:
    """Serialize full non-redundant observation evidence for selection conflict metadata."""
    m = obs.metric
    return {
        "observation_id": obs.observation_id,
        "canonical_stage": obs.canonical_stage.value,
        "report_role": obs.report_role.value,
        "analysis_scope": obs.analysis_scope.value,
        "corner": {
            "name": obs.corner.name,
            "kind": obs.corner.kind.value,
        },
        "parser_name": obs.parser_name,
        "source_file": m.source_file,
        "source_file_sha256": m.source_file_sha256,
        "source_key": m.source_key,
        "source_json_pointer": obs.source_json_pointer,
        "category": m.category.value,
        "value": m.value,
        "unit": m.unit,
        "raw_value": m.raw_value,
        "raw_unit": m.raw_unit,
        "status": m.status.value,
        "calculation_inputs": [ci.to_dict() for ci in (m.calculation_inputs or ())],
        "notes": m.notes,
        "validation_status": m.validation_status,
    }


def _select_winning_artifact_stage(
    stage_pool: Sequence[MetricObservation],
    context: ExtractionContext,
) -> _ArtifactStageSelectionResult:
    """Select unique winning artifact stage via strict DAG maximality (OD-05)."""
    if not stage_pool:
        return _ArtifactStageSelectionResult(status="empty", winning_stage=None, ambiguous_stages=())
    distinct_stages = {obs.canonical_stage for obs in stage_pool}
    if context.requested_stage in distinct_stages:
        return _ArtifactStageSelectionResult(
            status="unique",
            winning_stage=context.requested_stage,
            ambiguous_stages=(),
        )
    aligned_stages = {
        st
        for st in distinct_stages
        if is_stage_aligned_via_backend(st, context.requested_stage, context.tool_backend)
    }
    candidates = aligned_stages if aligned_stages else distinct_stages
    maximal = tuple(
        sorted(
            (
                st
                for st in candidates
                if not any(st in get_dag_ancestors(other) for other in candidates if other != st)
            ),
            key=lambda s: s.value,
        )
    )
    if len(maximal) == 1:
        return _ArtifactStageSelectionResult(status="unique", winning_stage=maximal[0], ambiguous_stages=())
    return _ArtifactStageSelectionResult(status="ambiguous", winning_stage=None, ambiguous_stages=maximal)


def _discover_report_files(run_dir: Path) -> list[tuple[str, Path]]:
    """Deterministically discover report/log files sorted by canonical POSIX-relative path."""
    subdirs = [run_dir / name for name in ("logs", "reports", "results") if (run_dir / name).is_dir()]
    roots = subdirs if subdirs else [run_dir]
    seen: set[Path] = set()
    discovered: list[tuple[str, Path]] = []
    for root in roots:
        for file_path in root.rglob("*"):
            if not file_path.is_file():
                continue
            resolved = file_path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            canon_path = BaseReportParser.resolve_source_path(file_path, run_dir)
            discovered.append((canon_path, file_path))
    discovered.sort(key=lambda item: item[0])
    return discovered


def _prescan_json_lexical_tokens(
    file_path: Path,
    *,
    sha256: str,
    canonical_source_path: str,
) -> tuple[dict[LexicalTokenKey, str], dict[str, Any] | None]:
    """Pre-scan JSON artifact capturing last-wins RFC 6901 lexical numeric string tokens (B-04)."""
    try:
        text = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return {}, {
            "code": "LEX-SCAN-FAILED-01",
            "severity": "WARNING",
            "disposition": "SKIPPED",
            "message": f"Failed reading JSON '{canonical_source_path}' for lexical scan: {exc}",
            "source_file": canonical_source_path,
        }

    tokens: dict[LexicalTokenKey, str] = {}

    def _walk(node: Any, pointer: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                child_ptr = f"{pointer}/{escape_rfc6901(str(k))}"
                _walk(v, child_ptr)
        elif isinstance(node, list):
            for idx, elem in enumerate(node):
                _walk(elem, f"{pointer}/{idx}")
        elif isinstance(node, str) and pointer:
            tokens[LexicalTokenKey(sha256, canonical_source_path, pointer)] = node
        elif isinstance(node, int) and not isinstance(node, bool) and pointer:
            tokens[LexicalTokenKey(sha256, canonical_source_path, pointer)] = str(node)

    def _pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        # Standard dict preserves last-wins duplicate sibling keys matching json.loads()
        out: dict[str, Any] = {}
        for k, v in pairs:
            out[k] = v
        return out

    try:
        parsed = json.loads(text, parse_float=str, object_pairs_hook=_pairs_hook)
    except ValueError as exc:
        return {}, {
            "code": "LEX-SCAN-FAILED-01",
            "severity": "WARNING",
            "disposition": "SKIPPED",
            "message": f"Malformed JSON '{canonical_source_path}' during lexical scan: {exc}",
            "source_file": canonical_source_path,
        }

    _walk(parsed, "")
    return tokens, None


def _candidate_record(cand: _ClockPeriodCandidate, *, reason: str | None = None) -> dict[str, Any]:
    m = cand.observation.metric
    rec: dict[str, Any] = {
        "value": m.value,
        "unit": m.unit,
        "normalized_ns": cand.normalized_ns,
        "raw_value": m.raw_value,
        "raw_unit": m.raw_unit,
        "status": m.status.value,
        "report_role": cand.observation.report_role.value,
        "canonical_stage": cand.observation.canonical_stage.value,
        "source_file": m.source_file,
        "source_file_sha256": m.source_file_sha256,
        "source_location": cand.source_location,
        "ordinal_index": cand.ordinal_index,
    }
    if reason is not None:
        rec["reason"] = reason
    return rec


def _reconcile_clock_period(
    pass1_observations: Sequence[MetricObservation],
    *,
    context: ExtractionContext,
    definitions: MetricDefinitionRegistry,
    ordinal_by_obs_id: Mapping[str, int],
    clock_name: str = "core_clock",
) -> _ReconciliationOutcome:
    """Execute Pass 1b non-mutating ns normalization and Pass 1c R1-R8 reconciliation."""
    clk_defn = definitions.get("clock_period")
    calc_abs_tol = clk_defn.precision_policy.calc_abs_tol if clk_defn is not None else 1e-4

    eligible_cands: list[_ClockPeriodCandidate] = []
    ineligible_records: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []

    for obs in pass1_observations:
        if obs.metric_name != "clock_period":
            continue
        m = obs.metric
        src_loc = obs.source_json_pointer or m.source_key
        ordinal = ordinal_by_obs_id.get(obs.observation_id, 0)

        def _record_ineligible(reason: str, severity: str = "INFO") -> None:
            ineligible_records.append(
                {
                    "value": m.value,
                    "unit": m.unit,
                    "raw_value": m.raw_value,
                    "raw_unit": m.raw_unit,
                    "status": m.status.value,
                    "report_role": obs.report_role.value,
                    "canonical_stage": obs.canonical_stage.value,
                    "source_file": m.source_file,
                    "source_file_sha256": m.source_file_sha256,
                    "source_location": src_loc,
                    "reason": reason,
                }
            )
            diagnostics.append(
                {
                    "code": "ENRICH-INELIGIBLE-01",
                    "severity": severity,
                    "disposition": "SKIPPED",
                    "message": f"Ineligible clock_period candidate from '{m.source_file}': {reason}",
                }
            )

        if m.status not in (MeasurementStatus.TOOL_REPORTED, MeasurementStatus.MEASURED):
            _record_ineligible(f"ineligible_status:{m.status.value}")
            continue

        if not is_observation_stage_eligible(obs.canonical_stage, context):
            _record_ineligible(f"stage_ineligible:{obs.canonical_stage.value}")
            continue

        if context.corner is not None and obs.corner.name != context.corner.name:
            _record_ineligible(f"corner_mismatch:{obs.corner.name}!={context.corner.name}")
            continue

        if context.corner_mode == CornerMode.MULTI and context.corner is None and obs.corner.kind == CornerKind.MULTIPLE:
            _record_ineligible("ambiguous_multi_corner")
            continue

        if obs.analysis_scope not in (AnalysisScope.STA_CONSTRAINED, AnalysisScope.SIGNOFF, AnalysisScope.UNSPECIFIED):
            _record_ineligible(f"incompatible_scope:{obs.analysis_scope.value}")
            continue

        if isinstance(m.value, bool) or not isinstance(m.value, (int, float)) or not math.isfinite(float(m.value)):
            _record_ineligible("non_finite_or_non_numeric", severity="WARNING")
            continue

        try:
            factor = resolve_unit_factor(m.unit, "ns")
        except ValueError as exc:
            _record_ineligible(f"invalid_or_unsupported_unit:{exc}", severity="WARNING")
            continue

        norm_ns = float(m.value) * factor
        if not math.isfinite(norm_ns) or norm_ns <= 0.0:
            _record_ineligible(f"non_positive_or_overflow_ns:{norm_ns}", severity="WARNING")
            continue

        eligible_cands.append(
            _ClockPeriodCandidate(
                observation=obs,
                normalized_ns=norm_ns,
                source_location=src_loc,
                ordinal_index=ordinal,
            )
        )

    # R1: Empty eligible candidates
    if not eligible_cands:
        return _ReconciliationOutcome(
            clock_period_ns=None,
            timing_analysis_valid=True,
            representative=None,
            corroborating_evidence=(),
            disagreements=(),
            conflicts=(),
            ineligible=tuple(ineligible_records),
            diagnostics=tuple(diagnostics),
            enrichment_provenance=None,
        )

    # Partition by resolved stage authority (Section 5.2 Rules 1-3)
    ranked: list[tuple[int, _ClockPeriodCandidate]] = []
    unlisted: list[_ClockPeriodCandidate] = []
    for cand in eligible_cands:
        assert clk_defn is not None
        listed_roles, _ = resolve_stage_authority_roles(
            clk_defn,
            requested_stage=context.requested_stage,
            artifact_stage=cand.observation.canonical_stage,
        )
        if cand.observation.report_role in listed_roles:
            ranked.append((listed_roles.index(cand.observation.report_role), cand))
        else:
            unlisted.append(cand)

    if ranked:
        min_rank = min(r for r, _ in ranked)
        top_candidates = [c for r, c in ranked if r == min_rank]
        lower_candidates = [c for r, c in ranked if r > min_rank] + unlisted
    else:
        top_candidates = unlisted
        lower_candidates = []

    # D4-R04 deterministic representative sort with total tie-breaker
    sorted_top = sorted(
        top_candidates,
        key=lambda c: (
            c.observation.metric.source_file or "",
            c.source_location or "",
            c.ordinal_index,
            c.observation.canonical_stage.value,
            c.observation.report_role.value,
            c.observation.parser_name,
            c.observation.metric.source_file_sha256 or "",
            c.observation.observation_id,
        ),
    )
    top_rep = sorted_top[0]
    top_val = top_rep.normalized_ns
    top_vals = [c.normalized_ns for c in sorted_top]
    top_agree = (max(top_vals) - min(top_vals)) <= calc_abs_tol

    # R2 (Case 3b): Equal-authority top disagreement
    if not top_agree:
        conflicts = tuple(_candidate_record(c) for c in (sorted_top + lower_candidates))
        diagnostics.append(
            {
                "code": "ENRICH-CONFLICT-01",
                "severity": "ERROR",
                "disposition": "FAILED",
                "message": (
                    f"Equal-authority clock_period conflict: values={top_vals} ns "
                    f"exceed calc_abs_tol={calc_abs_tol}."
                ),
            }
        )
        return _ReconciliationOutcome(
            clock_period_ns=None,
            timing_analysis_valid=False,
            representative=None,
            corroborating_evidence=(),
            disagreements=(),
            conflicts=conflicts,
            ineligible=tuple(ineligible_records),
            diagnostics=tuple(diagnostics),
            enrichment_provenance=None,
        )

    lower_agree = [c for c in lower_candidates if abs(c.normalized_ns - top_val) <= calc_abs_tol]
    lower_disagree = [c for c in lower_candidates if abs(c.normalized_ns - top_val) > calc_abs_tol]
    top_shas = {c.observation.metric.source_file_sha256 for c in sorted_top}

    disagree_records = tuple(_candidate_record(c) for c in lower_disagree)
    if lower_disagree:
        diagnostics.append(
            {
                "code": "ENRICH-DISAGREE-LOWER-AUTH-01",
                "severity": "WARNING",
                "disposition": "PASSED" if len(top_shas) < 2 else "SKIPPED",
                "message": (
                    f"Lower-authority clock_period candidate(s) disagree with top authority "
                    f"({top_val} ns from '{top_rep.observation.metric.source_file}')."
                ),
            }
        )

    # R3 / R4 (Case 2b): Multi-SHA equal-authority corroboration -> OD-04 Option A deferral
    if len(top_shas) >= 2:
        corrob = tuple(_candidate_record(c) for c in (sorted_top + lower_agree))
        diagnostics.append(
            {
                "code": "ENRICH-CORROB-MULTI-SRC-01",
                "severity": "WARNING",
                "disposition": "SKIPPED",
                "message": (
                    "Equal-authority corroborating clock_period inputs span multiple SHA-256 "
                    "digests; deferring fmax_effective_mhz enrichment per OD-04 Option A."
                ),
            }
        )
        return _ReconciliationOutcome(
            clock_period_ns=None,
            timing_analysis_valid=True,
            representative=None,
            corroborating_evidence=corrob,
            disagreements=disagree_records,
            conflicts=(),
            ineligible=tuple(ineligible_records),
            diagnostics=tuple(diagnostics),
            enrichment_provenance=None,
        )

    # R5–R8: Single SHA-256 at top authority -> top_rep enriches CalculationInput
    rep_key = (
        top_rep.observation.metric.source_file,
        top_rep.observation.metric.source_file_sha256,
        top_rep.source_location,
    )
    extra_top = [
        c
        for c in sorted_top[1:]
        if (c.observation.metric.source_file, c.observation.metric.source_file_sha256, c.source_location) != rep_key
    ]
    corrob_list = extra_top + lower_agree
    corrob_records = tuple(_candidate_record(c) for c in corrob_list)

    if corrob_records:
        diagnostics.append(
            {
                "code": "ENRICH-CORROB-01",
                "severity": "INFO",
                "disposition": "PASSED",
                "message": (
                    f"Corroborating clock_period evidence ({len(corrob_records)} candidate(s)) "
                    f"agrees with representative {top_val} ns."
                ),
            }
        )
    elif not lower_disagree:
        diagnostics.append(
            {
                "code": "ENRICH-EXACT-01",
                "severity": "INFO",
                "disposition": "PASSED",
                "message": f"Selected unique clock_period {top_val} ns from '{top_rep.observation.metric.source_file}'.",
            }
        )

    return _ReconciliationOutcome(
        clock_period_ns=top_val,
        timing_analysis_valid=True,
        representative=top_rep,
        corroborating_evidence=corrob_records,
        disagreements=disagree_records,
        conflicts=(),
        ineligible=tuple(ineligible_records),
        diagnostics=tuple(diagnostics),
        enrichment_provenance=_candidate_record(top_rep),
    )


class MetricsCoordinator:
    """End-to-end deterministic orchestrator for M1.4 metrics extraction, normalization, and validation."""

    def __init__(
        self,
        *,
        parser_registry: ParserRegistry | None = None,
        definitions: MetricDefinitionRegistry | None = None,
        normalizer: MetricsNormalizer | None = None,
        validator: MetricsValidator | None = None,
        fail_on_parse_error: bool = False,
    ) -> None:
        self._parser_registry = parser_registry if parser_registry is not None else build_default_parser_registry()
        self._definitions = definitions if definitions is not None else MetricDefinitionRegistry()
        self._normalizer = normalizer
        self._validator = validator
        self._fail_on_parse_error = fail_on_parse_error

    def extract_for_stage(
        self,
        run_dir: Path | str,
        stage: CanonicalStage | str,
        *,
        design_name: str,
        run_id: str,
        platform: str = "",
        orfs_commit: str | None = None,
        executed_stages: tuple[CanonicalStage, ...] | None = None,
        corner_mode: CornerMode = CornerMode.SINGLE,
        corner: CornerIdentity | None = None,
        strict_definitions: bool = False,
        strict_dag: bool = False,
        is_reconstructed: bool = False,
        reject_duplicate_canonical_keys: bool = False,
    ) -> RunMetricsManifest:
        """Extract, normalize, validate, and hash metrics for a target CanonicalStage."""
        ctx = ExtractionContext(
            requested_stage=parse_canonical_stage(stage),
            orfs_commit=orfs_commit,
            executed_stages=executed_stages,
            strict_dag=strict_dag,
            corner_mode=corner_mode,
            corner=corner,
            strict_definitions=strict_definitions,
        )
        return self.extract(
            run_dir,
            ctx,
            design_name=design_name,
            run_id=run_id,
            platform=platform,
            is_reconstructed=is_reconstructed,
            reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
        )

    def extract_all(
        self,
        run_dir: Path | str,
        *,
        design_name: str,
        run_id: str,
        platform: str = "",
        orfs_commit: str | None = None,
        corner_mode: CornerMode = CornerMode.SINGLE,
        corner: CornerIdentity | None = None,
        strict_definitions: bool = False,
        is_reconstructed: bool = False,
        reject_duplicate_canonical_keys: bool = False,
    ) -> RunMetricsManifest:
        """Extract all available metrics targeting CanonicalStage.FINISH."""
        return self.extract_for_stage(
            run_dir,
            CanonicalStage.FINISH,
            design_name=design_name,
            run_id=run_id,
            platform=platform,
            orfs_commit=orfs_commit,
            corner_mode=corner_mode,
            corner=corner,
            strict_definitions=strict_definitions,
            is_reconstructed=is_reconstructed,
            reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
        )

    def extract(
        self,
        run_dir: Path | str,
        context: ExtractionContext,
        *,
        design_name: str,
        run_id: str,
        platform: str = "",
        is_reconstructed: bool = False,
        reject_duplicate_canonical_keys: bool = False,
    ) -> RunMetricsManifest:
        """Execute full deterministic M1.4d extraction pipeline and assemble RunMetricsManifest."""
        root = Path(run_dir)
        normalizer = (
            self._normalizer
            if self._normalizer is not None
            else MetricsNormalizer(self._definitions, strict_definitions=context.strict_definitions)
        )
        if self._validator is not None:
            validator = self._validator
        else:
            from autosilix.metrics.validator import MetricsValidator

            validator = MetricsValidator(self._definitions, strict_definitions=context.strict_definitions)

        # Step 2: Deterministic discovery and SHA-256 caching
        discovered = _discover_report_files(root)
        source_file_hashes: dict[str, str] = {}
        canonical_path_by_sha: dict[str, str] = {}
        lexical_tokens: dict[LexicalTokenKey, str] = {}
        extraction_diags: list[dict[str, Any]] = []

        file_records: list[tuple[str, Path, str, ParserDispatchResult]] = []
        for canon_path, file_path in discovered:
            sha256 = BaseReportParser.compute_sha256(file_path)
            source_file_hashes[canon_path] = sha256
            canonical_path_by_sha.setdefault(sha256, canon_path)

            if file_path.suffix.lower() == ".json":
                toks, scan_diag = _prescan_json_lexical_tokens(
                    file_path, sha256=sha256, canonical_source_path=canon_path
                )
                lexical_tokens.update(toks)
                if scan_diag is not None:
                    extraction_diags.append(scan_diag)

            dispatch = self._parser_registry.resolve_parser(file_path)
            if dispatch.registration is None:
                extraction_diags.append(
                    {
                        "code": "PARSE-UNMATCHED-01",
                        "severity": "INFO",
                        "disposition": "SKIPPED",
                        "message": f"No parser matched '{canon_path}'; skipping.",
                        "source_file": canon_path,
                    }
                )
                continue
            file_records.append((canon_path, file_path, sha256, dispatch))

        # Step 4 (Pass 1a): Parse all non-SIGNOFF_JSON reports
        pass1_obs: list[MetricObservation] = []
        signoff_records: list[tuple[str, Path, str, ParserDispatchResult]] = []
        ordinal_by_obs_id: dict[str, int] = {}

        for canon_path, file_path, sha256, dispatch in file_records:
            reg = dispatch.registration
            assert reg is not None
            if reg.report_role == ReportRole.SIGNOFF_JSON:
                signoff_records.append((canon_path, file_path, sha256, dispatch))
                continue
            parsed_obs = self._parse_to_observations(
                reg=reg,
                file_path=file_path,
                canon_path=canon_path,
                sha256=sha256,
                run_dir=root,
                context=context,
                reconciliation=None,
                extraction_diags=extraction_diags,
                ordinal_by_obs_id=ordinal_by_obs_id,
            )
            pass1_obs.extend(parsed_obs)

        # Step 5-6 (Pass 1b/1c): Non-mutating clock_period normalization & R1-R8 reconciliation
        reconciliation = _reconcile_clock_period(
            pass1_obs,
            context=context,
            definitions=self._definitions,
            ordinal_by_obs_id=ordinal_by_obs_id,
        )

        # Step 7 (Pass 2): Parse SIGNOFF_JSON with reconciled clock_period_ns & timing_analysis_valid
        pass2_obs: list[MetricObservation] = []
        for canon_path, file_path, sha256, dispatch in signoff_records:
            reg = dispatch.registration
            assert reg is not None
            parsed_obs = self._parse_to_observations(
                reg=reg,
                file_path=file_path,
                canon_path=canon_path,
                sha256=sha256,
                run_dir=root,
                context=context,
                reconciliation=reconciliation,
                extraction_diags=extraction_diags,
                ordinal_by_obs_id=ordinal_by_obs_id,
            )
            pass2_obs.extend(parsed_obs)

        all_extracted_obs = pass1_obs + pass2_obs

        # Step 8: Batch normalization (single normalization pass over original observations)
        batch = normalizer.normalize_observations(
            all_extracted_obs,
            lexical_tokens=lexical_tokens,
            canonical_source_path_by_sha=canonical_path_by_sha,
        )

        # Step 9: Stage eligibility, comparability & authority selection
        obs_by_name: dict[str, list[MetricObservation]] = {}
        for obs in batch.observations:
            obs_by_name.setdefault(obs.metric_name, []).append(obs)

        selected_metrics: dict[str, MetricValue] = {}
        selected_obs_id_by_name: dict[str, str] = {}
        alternate_metadata: dict[str, list[dict[str, Any]]] = {}
        conflict_metadata: dict[str, list[dict[str, Any]]] = {}
        selection_diags: list[dict[str, Any]] = []
        ineligible_obs_meta: list[dict[str, Any]] = []

        for metric_name in sorted(obs_by_name.keys()):
            candidates = obs_by_name[metric_name]
            eligible = [o for o in candidates if is_observation_stage_eligible(o.canonical_stage, context)]
            for o in candidates:
                if o not in eligible:
                    ineligible_obs_meta.append(
                        {"metric_name": metric_name, "observation_id": o.observation_id, "stage": o.canonical_stage.value}
                    )
            if not eligible:
                continue

            active_eligible = [o for o in eligible if o.metric.status != MeasurementStatus.UNAVAILABLE]
            non_unavail_stages = [o.canonical_stage for o in active_eligible]
            defn = self._definitions.get(metric_name)

            if not are_observations_stage_comparable(non_unavail_stages, context):
                sorted_active = sorted(
                    active_eligible,
                    key=lambda o: (o.canonical_stage.value, o.observation_id),
                )
                cand_stage_names = sorted({s.value for s in non_unavail_stages})
                selection_diags.append(
                    {
                        "code": "SEL-AMBIG-STAGE-01",
                        "severity": "ERROR",
                        "disposition": "FAILED",
                        "message": f"Incomparable stages for '{metric_name}': {cand_stage_names}",
                        "metric_name": metric_name,
                        "candidate_stages": cand_stage_names,
                    }
                )
                conflict_metadata[metric_name] = [_serialize_conflict_observation(o) for o in sorted_active]
                first_m = sorted_active[0].metric
                selected_metrics[metric_name] = MetricValue(
                    name=metric_name,
                    category=defn.category if defn is not None else first_m.category,
                    value=None,
                    unit=defn.canonical_unit if defn is not None else first_m.unit,
                    status=MeasurementStatus.INVALID,
                    stage=context.requested_stage.value,
                    source_file=None,
                    source_file_sha256=None,
                    notes="Incomparable multi-stage candidates (SEL-AMBIG-STAGE-01).",
                    validation_status="FAILED: SEL-AMBIG-STAGE-01",
                )
                continue

            if not active_eligible:
                sorted_unavail = sorted(
                    eligible,
                    key=lambda o: (o.canonical_stage.value, o.observation_id),
                )
                if defn is not None:
                    selection_diags.append(
                        {
                            "code": "SEL-ALL-UNAVAILABLE-01",
                            "severity": "INFO",
                            "disposition": "SKIPPED",
                            "message": (
                                f"All {len(sorted_unavail)} eligible observation(s) for '{metric_name}' "
                                "have status UNAVAILABLE; metric remains UNAVAILABLE."
                            ),
                            "metric_name": metric_name,
                        }
                    )
                    alternate_metadata[metric_name] = [
                        {
                            **_serialize_conflict_observation(alt),
                            "reason": "unavailable_candidate_excluded",
                        }
                        for alt in sorted_unavail
                    ]
                    continue

                combos = sorted(
                    {(o.metric.category, o.metric.unit) for o in sorted_unavail},
                    key=lambda cu: (cu[0].value, "" if cu[1] is None else cu[1]),
                )
                if len(combos) == 1:
                    common_cat, common_unit = combos[0]
                    selection_diags.append(
                        {
                            "code": "SEL-ALL-UNAVAILABLE-01",
                            "severity": "INFO",
                            "disposition": "SKIPPED",
                            "message": (
                                f"All {len(sorted_unavail)} eligible observation(s) for unregistered metric "
                                f"'{metric_name}' have status UNAVAILABLE; metric remains UNAVAILABLE."
                            ),
                            "metric_name": metric_name,
                        }
                    )
                    alternate_metadata[metric_name] = [
                        {
                            **_serialize_conflict_observation(alt),
                            "reason": "unavailable_candidate_excluded",
                        }
                        for alt in sorted_unavail
                    ]
                    selected_metrics[metric_name] = MetricValue(
                        name=metric_name,
                        category=common_cat,
                        value=None,
                        unit=common_unit,
                        status=MeasurementStatus.UNAVAILABLE,
                        stage=context.requested_stage.value,
                        source_file=None,
                        source_file_sha256=None,
                        notes=f"All eligible observations for unregistered metric '{metric_name}' have status UNAVAILABLE.",
                    )
                    continue

                conflicting_defs = [{"category": cat.value, "unit": unit} for cat, unit in combos]
                selection_diags.append(
                    {
                        "code": "SEL-UNREGISTERED-DEFINITION-CONFLICT-01",
                        "severity": "ERROR",
                        "disposition": "FAILED",
                        "message": (
                            f"Conflicting category/unit declarations for unregistered UNAVAILABLE metric "
                            f"'{metric_name}': {conflicting_defs}"
                        ),
                        "metric_name": metric_name,
                        "conflicting_definitions": conflicting_defs,
                    }
                )
                conflict_metadata[metric_name] = [_serialize_conflict_observation(o) for o in sorted_unavail]
                continue

            stage_sel = _select_winning_artifact_stage(active_eligible, context)
            if stage_sel.status != "unique" or stage_sel.winning_stage is None:
                ambig_names = [s.value for s in stage_sel.ambiguous_stages]
                sorted_active = sorted(
                    active_eligible,
                    key=lambda o: (o.canonical_stage.value, o.observation_id),
                )
                selection_diags.append(
                    {
                        "code": "SEL-AMBIG-STAGE-01",
                        "severity": "ERROR",
                        "disposition": "FAILED",
                        "message": f"Ambiguous incomparable maximal artifact stages for '{metric_name}': {ambig_names}",
                        "metric_name": metric_name,
                        "candidate_stages": ambig_names,
                    }
                )
                conflict_metadata[metric_name] = [_serialize_conflict_observation(o) for o in sorted_active]
                first_m = sorted_active[0].metric
                selected_metrics[metric_name] = MetricValue(
                    name=metric_name,
                    category=defn.category if defn is not None else first_m.category,
                    value=None,
                    unit=defn.canonical_unit if defn is not None else first_m.unit,
                    status=MeasurementStatus.INVALID,
                    stage=context.requested_stage.value,
                    source_file=None,
                    source_file_sha256=None,
                    notes="Ambiguous incomparable maximal artifact stages (SEL-AMBIG-STAGE-01).",
                    validation_status="FAILED: SEL-AMBIG-STAGE-01",
                )
                continue

            art_stage = stage_sel.winning_stage
            at_stage = [o for o in eligible if o.canonical_stage == art_stage]

            if defn is None:
                # Preserve active unregistered metric deterministically when strict_definitions=False
                active_at_stage = [o for o in at_stage if o.metric.status != MeasurementStatus.UNAVAILABLE]
                chosen = sorted(active_at_stage, key=lambda o: o.observation_id)[0]
                selected_metrics[metric_name] = chosen.metric
                selected_obs_id_by_name[metric_name] = chosen.observation_id
                continue

            sel = select_authoritative_observation(
                defn,
                at_stage,
                requested_stage=context.requested_stage,
                artifact_stage=art_stage,
                strict_definitions=context.strict_definitions,
            )
            for d in sel.diagnostics:
                selection_diags.append(
                    {
                        "code": d.code,
                        "severity": d.severity,
                        "disposition": d.disposition,
                        "message": d.message,
                        "metric_name": d.metric_name,
                    }
                )
            if sel.alternate_observations:
                alternate_metadata[metric_name] = [
                    {
                        "observation_id": alt.observation_id,
                        "report_role": alt.report_role.value,
                        "source_file": alt.metric.source_file,
                        "reason": reason,
                    }
                    for alt, reason in sel.alternate_observations
                ]
            if sel.conflict_observations:
                conflict_metadata[metric_name] = [
                    {
                        "observation_id": c.observation_id,
                        "report_role": c.report_role.value,
                        "value": c.metric.value,
                        "status": c.metric.status.value,
                        "source_file": c.metric.source_file,
                    }
                    for c in sel.conflict_observations
                ]
                first_c = sel.conflict_observations[0].metric
                selected_metrics[metric_name] = MetricValue(
                    name=metric_name,
                    category=first_c.category,
                    value=None,
                    unit=first_c.unit,
                    status=MeasurementStatus.INVALID,
                    stage=art_stage.value,
                    source_file=first_c.source_file,
                    source_file_sha256=first_c.source_file_sha256,
                    notes="Conflicting top-authority observations (SEL-CONFLICT-01).",
                    validation_status="FAILED: SEL-CONFLICT-01",
                )
            elif sel.winning_observation is not None:
                win = sel.winning_observation
                selected_metrics[metric_name] = win.metric
                selected_obs_id_by_name[metric_name] = win.observation_id

        # Step 10: Four-layer validation BEFORE catalog UNAVAILABLE backfill (D4-F02)
        orfs_prov = classify_orfs_provenance(context.orfs_commit)
        val_report = validator.validate_batch(
            batch,
            orfs_provenance=orfs_prov,
            corner_mode=context.corner_mode,
            resolved_corner=context.corner,
            requested_stage=context.requested_stage,
            executed_stages=context.executed_stages,
            tool_backend=context.tool_backend,
            timing_analysis_valid=reconciliation.timing_analysis_valid,
            strict_dag=context.strict_dag,
        )

        # Reflect validation-invalidated winners into selected_metrics without mutating original observations
        for metric_name, obs_id in selected_obs_id_by_name.items():
            if obs_id in val_report.invalidated_observation_ids:
                orig_m = selected_metrics[metric_name]
                selected_metrics[metric_name] = replace(
                    orig_m,
                    status=MeasurementStatus.INVALID,
                    value=None,
                    validation_status="FAILED: Invalidated by MetricsValidator",
                )

        # Step 11: UNAVAILABLE backfill (A-08) & manifest assembly
        for defn_name in self._definitions.names():
            if defn_name not in selected_metrics:
                defn = self._definitions.get(defn_name)
                assert defn is not None
                selected_metrics[defn_name] = MetricValue(
                    name=defn_name,
                    category=defn.category,
                    value=None,
                    unit=defn.canonical_unit,
                    status=MeasurementStatus.UNAVAILABLE,
                    stage=context.requested_stage.value,
                    notes=f"Metric '{defn_name}' not reported by extracted artifacts at stage '{context.requested_stage.value}'.",
                )

        if is_reconstructed:
            selected_metrics = {
                k: replace(v, is_reconstructed=True) for k, v in selected_metrics.items()
            }

        # P-04 Case 2b: ensure fmax_effective_mhz has calculation_inputs=() when deferred
        if (
            any(d.get("code") == "ENRICH-CORROB-MULTI-SRC-01" for d in reconciliation.diagnostics)
            and "fmax_effective_mhz" in selected_metrics
            and selected_metrics["fmax_effective_mhz"].status == MeasurementStatus.UNAVAILABLE
        ):
            selected_metrics["fmax_effective_mhz"] = replace(
                selected_metrics["fmax_effective_mhz"],
                calculation_inputs=(),
            )

        metadata: dict[str, Any] = {
            "provenance_hash_version": CANONICAL_HASH_VERSION,
            "orfs_provenance_status": orfs_prov.value,
            "validation_status": val_report.status.value,
            "validation_counts": dict(val_report.counts),
            "validation_findings": [f.to_dict() for f in val_report.findings],
            "extraction_diagnostics": extraction_diags,
            "normalization_diagnostics": [
                {
                    "code": d.code,
                    "severity": d.severity,
                    "message": d.message,
                    "metric_name": d.metric_name,
                    "observation_id": d.observation_id,
                }
                for d in batch.diagnostics
            ],
            "selection_diagnostics": selection_diags,
            "enrichment_diagnostics": list(reconciliation.diagnostics),
        }
        if reconciliation.enrichment_provenance is not None:
            metadata["enrichment_provenance"] = {"clock_period": reconciliation.enrichment_provenance}
        if reconciliation.corroborating_evidence:
            metadata["corroborating_evidence"] = {"clock_period": list(reconciliation.corroborating_evidence)}
        if reconciliation.disagreements:
            metadata["enrichment_disagreements"] = {"clock_period": list(reconciliation.disagreements)}
        if reconciliation.conflicts:
            metadata["enrichment_conflicts"] = {"clock_period": list(reconciliation.conflicts)}
        if reconciliation.ineligible:
            metadata["ineligible_enrichment_candidates"] = {"clock_period": list(reconciliation.ineligible)}
        if alternate_metadata:
            metadata["alternate_observations"] = alternate_metadata
        if conflict_metadata:
            metadata["selection_conflicts"] = conflict_metadata
        if ineligible_obs_meta:
            metadata["ineligible_observations"] = ineligible_obs_meta

        manifest = RunMetricsManifest(
            schema_version="2.0.0",
            design_name=design_name,
            run_id=run_id,
            platform=platform,
            stage=context.requested_stage.value,
            tool_backend=context.tool_backend,
            orfs_commit=context.orfs_commit if context.orfs_commit is not None else PINNED_ORFS_COMMIT,
            provenance_hash=None,
            source_file_hashes=source_file_hashes,
            metrics=selected_metrics,
            metadata=metadata,
        )
        manifest.provenance_hash = compute_canonical_provenance_hash(
            manifest.to_dict(),
            relative_to=root,
            reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
        )
        return manifest

    def _parse_to_observations(
        self,
        *,
        reg: ParserRegistration,
        file_path: Path,
        canon_path: str,
        sha256: str,
        run_dir: Path,
        context: ExtractionContext,
        reconciliation: _ReconciliationOutcome | None,
        extraction_diags: list[dict[str, Any]],
        ordinal_by_obs_id: dict[str, int],
    ) -> list[MetricObservation]:
        try:
            if reg.report_role == ReportRole.SIGNOFF_JSON and isinstance(reg.parser, OrfsSignoffJsonParser):
                clk_ns = reconciliation.clock_period_ns if reconciliation is not None else None
                timing_valid = reconciliation.timing_analysis_valid if reconciliation is not None else True
                corner_arg = context.corner.name if context.corner is not None else None
                metrics_list = reg.parser.parse(
                    file_path,
                    stage=reg.canonical_stage.value,
                    relative_to=run_dir,
                    clock_period_ns=clk_ns,
                    timing_analysis_valid=timing_valid,
                    corner=corner_arg,
                )
            else:
                metrics_list = reg.parser.parse(
                    file_path,
                    stage=reg.canonical_stage.value,
                    relative_to=run_dir,
                )
        except (ValueError, OSError, UnicodeDecodeError) as exc:
            if self._fail_on_parse_error:
                raise MetricsExtractionError(
                    f"Parser '{reg.parser_name}' failed on '{canon_path}': {exc}"
                ) from exc
            extraction_diags.append(
                {
                    "code": "PARSE-ERROR-01",
                    "severity": "ERROR",
                    "disposition": "FAILED",
                    "message": f"Parser '{reg.parser_name}' failed on '{canon_path}': {exc}",
                    "source_file": canon_path,
                }
            )
            return []

        observations: list[MetricObservation] = []
        is_json = file_path.suffix.lower() == ".json"
        for ordinal_idx, mv in enumerate(metrics_list):
            # Enrich CalculationInput("clock_period_ns") with representative provenance (D4-R07)
            if (
                mv.name == "fmax_effective_mhz"
                and mv.calculation_inputs
                and reconciliation is not None
                and reconciliation.representative is not None
            ):
                rep_m = reconciliation.representative.observation.metric
                updated_inputs = tuple(
                    replace(
                        inp,
                        source_file=rep_m.source_file,
                        source_file_sha256=rep_m.source_file_sha256,
                    )
                    if inp.name == "clock_period_ns"
                    else inp
                    for inp in mv.calculation_inputs
                )
                mv = replace(mv, calculation_inputs=updated_inputs)

            src_ptr = make_json_pointer(mv.source_key) if (is_json and mv.source_key) else None
            src_loc = src_ptr or mv.source_key
            obs_id = _build_observation_id(
                canonical_stage=reg.canonical_stage,
                report_role=reg.report_role,
                parser_name=reg.parser_name,
                sha256=sha256,
                canonical_source_path=canon_path,
                metric_name=mv.name,
                source_location=src_loc,
                ordinal_index=ordinal_idx,
            )
            ordinal_by_obs_id[obs_id] = ordinal_idx
            scope = AnalysisScope.SIGNOFF
            if reg.report_role == ReportRole.SYNTH_JSON or reg.report_role == ReportRole.YOSYS_STAT:
                scope = AnalysisScope.SYNTHESIS_NETLIST
            elif reg.report_role == ReportRole.DETAIL_ROUTE_LOG:
                scope = AnalysisScope.DETAILED_ROUTE

            defn = self._definitions.get(mv.name)
            if defn is not None and defn.default_scope != AnalysisScope.UNSPECIFIED:
                scope = defn.default_scope

            corner_obj = context.corner if context.corner is not None else CornerIdentity("default", CornerKind.DEFAULT)
            observations.append(
                MetricObservation(
                    observation_id=obs_id,
                    metric_name=mv.name,
                    metric=mv,
                    canonical_stage=reg.canonical_stage,
                    report_role=reg.report_role,
                    analysis_scope=scope,
                    corner=corner_obj,
                    parser_name=reg.parser_name,
                    source_json_pointer=src_ptr,
                )
            )
        return observations
