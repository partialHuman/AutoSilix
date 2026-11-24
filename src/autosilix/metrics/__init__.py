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

__all__ = [
    # M1.4a versioned models
    "CalculationInput",
    "MeasurementStatus",
    "MetricCategory",
    "MetricValue",
    "RunMetricsManifest",
    "compute_effective_fmax",
    # Legacy backward-compatibility exports
    "MetricRecord",
    "MetricsExtractor",
]
