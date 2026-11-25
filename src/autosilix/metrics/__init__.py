"""AutoSilix Metrics Subsystem.

Provides versioned PPA metrics data models, extraction, normalization, and provenance tracking.
"""

from autosilix.metrics.legacy import MetricRecord, MetricsExtractor
from autosilix.metrics.models import (
    CalculationInput,
    MeasurementStatus,
    MetricCategory,
    MetricValue,
    RunMetricsManifest,
    compute_effective_fmax,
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
    # Legacy backward-compatibility exports
    "MetricRecord",
    "MetricsExtractor",
]
