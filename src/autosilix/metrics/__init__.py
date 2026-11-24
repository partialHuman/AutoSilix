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
    OrfsSynthJsonParser,
    YosysLogParser,
    YosysStatParser,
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
    # Legacy backward-compatibility exports
    "MetricRecord",
    "MetricsExtractor",
]
