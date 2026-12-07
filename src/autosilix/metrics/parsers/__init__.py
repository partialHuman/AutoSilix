"""AutoSilix EDA report and log parsers (M1.4)."""

from autosilix.metrics.parsers._common import PowerConsistencyResult, evaluate_power_consistency
from autosilix.metrics.parsers.base import BaseReportParser
from autosilix.metrics.parsers.finish_rpt import OpenSTAFinishParser
from autosilix.metrics.parsers.route_log import TritonRouteLogParser
from autosilix.metrics.parsers.signoff_json import OrfsSignoffJsonParser
from autosilix.metrics.parsers.synth_json import OrfsSynthJsonParser
from autosilix.metrics.parsers.yosys_log import YosysLogParser, YosysStatParser

__all__ = [
    "BaseReportParser",
    "OpenSTAFinishParser",
    "OrfsSignoffJsonParser",
    "OrfsSynthJsonParser",
    "PowerConsistencyResult",
    "TritonRouteLogParser",
    "YosysLogParser",
    "YosysStatParser",
    "evaluate_power_consistency",
]
