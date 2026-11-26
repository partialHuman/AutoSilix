"""Parser registry, deterministic 5-step dispatch, and ORFS provenance classification (M1.4d.1).

Implements the M1.4d.1 ParserRegistry slice of M1_4D_DESIGN_SPECIFICATION.md (Rev 2.6)
and M1_4D_IMPLEMENTATION_PLAN.md (Rev 1.1). Coordinator, canonical hashing, and
MetricsRegistry orchestration are deferred to M1.4d.4.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from autosilix.exceptions import MetricsExtractionError
from autosilix.metrics.definitions import (
    CanonicalStage,
    ReportRole,
    parse_canonical_stage,
)
from autosilix.metrics.parsers.base import PINNED_ORFS_COMMIT, BaseReportParser
from autosilix.metrics.parsers.finish_rpt import OpenSTAFinishParser
from autosilix.metrics.parsers.route_log import TritonRouteLogParser
from autosilix.metrics.parsers.signoff_json import OrfsSignoffJsonParser
from autosilix.metrics.parsers.synth_json import OrfsSynthJsonParser
from autosilix.metrics.parsers.yosys_log import YosysLogParser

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
