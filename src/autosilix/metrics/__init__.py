"""AutoSilix Metrics Subsystem.

Provides versioned PPA metrics data models, extraction, normalization, and provenance tracking.
"""

from autosilix.metrics.definitions import (
    AnalysisScope,
    CanonicalStage,
    CornerIdentity,
    CornerKind,
    CornerMode,
    ExtractionContext,
    LexicalTokenKey,
    MetricDefinition,
    MetricDefinitionRegistry,
    MetricObservation,
    PrecisionPolicy,
    PrecisionSource,
    ReportRole,
)
from autosilix.metrics.legacy import MetricRecord, MetricsExtractor
from autosilix.metrics.models import (
    CalculationInput,
    MeasurementStatus,
    MetricCategory,
    MetricValue,
    RunMetricsManifest,
    compute_effective_fmax,
)
from autosilix.metrics.normalizer import (
    MetricsNormalizer,
    NormalizationBatchResult,
    NormalizationDiagnostic,
    NormalizationMappingResult,
)
from autosilix.metrics.parsers import (
    BaseReportParser,
    OpenSTAFinishParser,
    OrfsSignoffJsonParser,
    OrfsSynthJsonParser,
    PowerConsistencyResult,
    TritonRouteLogParser,
    YosysLogParser,
    YosysStatParser,
    evaluate_power_consistency,
)
from autosilix.metrics.registry import (
    CANONICAL_HASH_VERSION,
    AmbiguousParserError,
    CanonicalHashCollisionError,
    MetricsCoordinator,
    OrfsProvenanceStatus,
    ParserRegistration,
    ParserRegistry,
    UnsupportedHashVersionError,
    build_default_parser_registry,
    classify_orfs_provenance,
    compute_canonical_provenance_hash,
    verify_provenance_hash,
)
from autosilix.metrics.validator import (
    MetricsValidator,
    ToleranceTier,
    ValidationDisposition,
    ValidationFinding,
    ValidationOutcome,
    ValidationReport,
    ValidationSeverity,
    ValidationStatus,
)

__all__ = [
    # M1.4a versioned models
    "CalculationInput",
    "MeasurementStatus",
    "MetricCategory",
    "MetricValue",
    "RunMetricsManifest",
    "compute_effective_fmax",
    # M1.4b synthesis parsers
    "BaseReportParser",
    "OrfsSynthJsonParser",
    "YosysLogParser",
    "YosysStatParser",
    # M1.4c signoff parsers
    "OpenSTAFinishParser",
    "OrfsSignoffJsonParser",
    "PowerConsistencyResult",
    "TritonRouteLogParser",
    "evaluate_power_consistency",
    # M1.4d.1 definitions and parser registry
    "AnalysisScope",
    "AmbiguousParserError",
    "CanonicalStage",
    "CornerIdentity",
    "CornerKind",
    "CornerMode",
    "ExtractionContext",
    "LexicalTokenKey",
    "MetricDefinition",
    "MetricDefinitionRegistry",
    "MetricObservation",
    "OrfsProvenanceStatus",
    "ParserRegistration",
    "ParserRegistry",
    "PrecisionPolicy",
    "PrecisionSource",
    "ReportRole",
    "build_default_parser_registry",
    "classify_orfs_provenance",
    # M1.4d.2 normalizer
    "MetricsNormalizer",
    "NormalizationBatchResult",
    "NormalizationDiagnostic",
    "NormalizationMappingResult",
    # M1.4d.3 validator
    "MetricsValidator",
    "ToleranceTier",
    "ValidationDisposition",
    "ValidationFinding",
    "ValidationOutcome",
    "ValidationReport",
    "ValidationSeverity",
    "ValidationStatus",
    # M1.4d.4 coordinator & canonical provenance hashing
    "CANONICAL_HASH_VERSION",
    "CanonicalHashCollisionError",
    "MetricsCoordinator",
    "UnsupportedHashVersionError",
    "compute_canonical_provenance_hash",
    "verify_provenance_hash",
    # Legacy backward-compatibility exports
    "MetricRecord",
    "MetricsExtractor",
]
