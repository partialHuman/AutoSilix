"""TritonRoute detailed routing log parser (M1.4c).

Parses 5_2_route.log emitted by OpenROAD detailed_route (TritonRoute) at stage 5.
Extracts final routed wirelength, via count, final routing DRC violation count,
antenna violation count, and post-route stdout area/utilization summaries with
cryptographic SHA-256 provenance.
"""

from __future__ import annotations

import re
from pathlib import Path

from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue
from autosilix.metrics.parsers._common import build_invalid_metric, parse_finite_numeric
from autosilix.metrics.parsers.base import BaseReportParser

_RE_COMPLETE = re.compile(
    r"^\s*\[INFO DRT-0198\]\s+Complete detail routing\.\s*$",
    re.MULTILINE,
)
_RE_WIRE_LENGTH = re.compile(r"Total wire length\s*=\s*(\S+)\s*um\.?", re.MULTILINE)
_RE_VIA_COUNT = re.compile(r"Total number of vias\s*=\s*(\S+?)\.?\s*$", re.MULTILINE)
_RE_DRT_VIOLATIONS = re.compile(
    r"\[INFO DRT-0199\]\s+Number of violations\s*=\s*(\S+?)\.?\s*$",
    re.MULTILINE,
)
_RE_ANTENNA_VIOLATIONS = re.compile(
    r"\[INFO GRT-0012\]\s+Found\s+(\S+)\s+antenna violations\.?",
    re.MULTILINE,
)
_RE_DESIGN_AREA = re.compile(
    r"^\s*Design area\s+(\S+)\s+um\^2\s+(\S+)%\s+utilization\.?\s*$",
    re.MULTILINE,
)
_RE_LIBERTY_CORNER = re.compile(r"read_liberty\s+\S+?__([a-zA-Z0-9_]+)\.lib")


class TritonRouteLogParser(BaseReportParser):
    """Parser for OpenROAD TritonRoute detailed routing logs (5_2_route.log).

    Pinned to OpenROAD-flow-scripts reference commit: 64939f3717ad7c694199ba04cb98924b98022868.
    """

    PARSER_NAME: str = "autosilix.parsers.signoff.tritonroute_log"
    PARSER_VERSION: str = "1.0.0"

    def can_parse(self, file_path: Path) -> bool:
        """Return True if this parser handles TritonRoute detailed routing log files."""
        name = file_path.name.lower()
        return name == "5_2_route.log" or (name.endswith(".log") and "route" in name)

    def parse(
        self,
        file_path: Path,
        stage: str = "route",
        relative_to: Path | None = None,
        *,
        corner: str | None = None,
        analysis_scope: str = "detailed_route",
    ) -> list[MetricValue]:
        """Extract physical and routing DRC metrics from TritonRoute 5_2_route.log."""
        file_path = Path(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"TritonRoute log file not found: {file_path}")

        sha256 = self.compute_sha256(file_path)
        source_file_str = self.resolve_source_path(file_path, relative_to)

        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            raise ValueError(f"Failed to read TritonRoute log '{file_path}': {e}") from e

        if not content.strip():
            raise ValueError(f"TritonRoute log file is empty: '{file_path}'")

        has_route_markers = any(
            tok in content
            for tok in (
                "[INFO DRT-",
                "Complete detail routing",
                "Total wire length",
                "Total number of vias",
                "detailed_route",
            )
        )
        if not has_route_markers:
            raise ValueError(
                f"Unrecognized TritonRoute log format: missing detailed routing markers in '{file_path}'"
            )

        resolved_corner = corner
        if not resolved_corner:
            m_corner = _RE_LIBERTY_CORNER.search(content)
            resolved_corner = m_corner.group(1) if m_corner else "default"
        context_note = f"Corner: '{resolved_corner}', Scope: '{analysis_scope}'."

        metrics: list[MetricValue] = []

        # Determine authoritative final routing completion evidence
        m_comp = _RE_COMPLETE.search(content)
        routing_completed = m_comp is not None
        final_block = content[m_comp.end() :] if m_comp is not None else ""

        # 1. Routed Wire Length (um)
        if not routing_completed:
            metrics.append(
                MetricValue.create_unavailable(
                    name="wire_length",
                    category=MetricCategory.PHYSICAL,
                    unit="um",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=(
                        "TritonRoute detailed routing never reached completion marker "
                        "'Complete detail routing.'; intermediate unconverged wirelength excluded."
                    ),
                    description="Final detailed-routed total wirelength",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
        else:
            wl_matches = list(_RE_WIRE_LENGTH.finditer(final_block))
            if not wl_matches:
                metrics.append(
                    MetricValue.create_unavailable(
                        name="wire_length",
                        category=MetricCategory.PHYSICAL,
                        unit="um",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason="Total wire length not found in TritonRoute completion summary.",
                        description="Final detailed-routed total wirelength",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
            else:
                raw_tok = wl_matches[-1].group(1)
                try:
                    fval = float(parse_finite_numeric(raw_tok, float))
                    if fval < 0.0:
                        raise ValueError(f"Wirelength cannot be negative: {fval} um")
                    wl_val: int | float = int(fval) if fval.is_integer() and "." not in raw_tok else fval
                    metrics.append(
                        MetricValue(
                            name="wire_length",
                            category=MetricCategory.PHYSICAL,
                            value=wl_val,
                            unit="um",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="Total wire length (post-Complete detail routing)",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_tok,
                            raw_unit="um",
                            description="Final detailed-routed total wirelength from TritonRoute",
                            notes=f"Extracted from post-completion routing summary. {context_note}",
                        )
                    )
                except (ValueError, TypeError, OverflowError) as e:
                    metrics.append(
                        build_invalid_metric(
                            name="wire_length",
                            category=MetricCategory.PHYSICAL,
                            unit="um",
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="Total wire length",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_tok,
                            raw_unit="um",
                            description="Final detailed-routed total wirelength",
                            reason=f"Invalid wirelength token {raw_tok!r}: {e}",
                        )
                    )

        # 2. Via Count
        if not routing_completed:
            metrics.append(
                MetricValue.create_unavailable(
                    name="via_count",
                    category=MetricCategory.PHYSICAL,
                    unit="count",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason="Detail routing did not reach completion summary; final via count unavailable.",
                    description="Final detailed-routed via count",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
        else:
            via_matches = list(_RE_VIA_COUNT.finditer(final_block))
            if not via_matches:
                metrics.append(
                    MetricValue.create_unavailable(
                        name="via_count",
                        category=MetricCategory.PHYSICAL,
                        unit="count",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason="Total number of vias not found in TritonRoute completion summary.",
                        description="Final detailed-routed via count",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
            else:
                raw_via = via_matches[-1].group(1)
                try:
                    via_val = int(parse_finite_numeric(raw_via, int))
                    if via_val < 0:
                        raise ValueError(f"Via count cannot be negative: {via_val}")
                    metrics.append(
                        MetricValue(
                            name="via_count",
                            category=MetricCategory.PHYSICAL,
                            value=via_val,
                            unit="count",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="Total number of vias",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_via,
                            raw_unit="count",
                            description="Final detailed-routed total via count from TritonRoute",
                            notes=context_note,
                        )
                    )
                except (ValueError, TypeError, OverflowError) as e:
                    metrics.append(
                        build_invalid_metric(
                            name="via_count",
                            category=MetricCategory.PHYSICAL,
                            unit="count",
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="Total number of vias",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_via,
                            raw_unit="count",
                            description="Final detailed-routed total via count",
                            reason=f"Invalid via count token {raw_via!r}: {e}",
                        )
                    )

        # 3. Routing DRC Violations (from final iteration DRT-0199)
        if not routing_completed:
            metrics.append(
                MetricValue.create_unavailable(
                    name="route_drc_violations",
                    category=MetricCategory.DRC,
                    unit="count",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason="TritonRoute detailed routing did not complete; intermediate iteration DRC violations excluded.",
                    description="Detailed-routing DRC violation count from TritonRoute final iteration",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
        else:
            drt_matches = list(_RE_DRT_VIOLATIONS.finditer(content))
            if not drt_matches:
                metrics.append(
                    MetricValue.create_unavailable(
                        name="route_drc_violations",
                        category=MetricCategory.DRC,
                        unit="count",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason="Final TritonRoute [INFO DRT-0199] violation summary not found in log.",
                        description="Detailed-routing DRC violation count from TritonRoute",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
            else:
                raw_drc = drt_matches[-1].group(1)
                try:
                    drc_val = int(parse_finite_numeric(raw_drc, int))
                    if drc_val < 0:
                        raise ValueError(f"DRC violation count cannot be negative: {drc_val}")
                    metrics.append(
                        MetricValue(
                            name="route_drc_violations",
                            category=MetricCategory.DRC,
                            value=drc_val,
                            unit="count",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="[INFO DRT-0199] Number of violations (final iteration)",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_drc,
                            raw_unit="count",
                            description="Detailed-routing DRC violation count from TritonRoute final iteration",
                            notes=f"Router-internal DRC only (excludes external KLayout/Magic signoff DRC). {context_note}",
                        )
                    )
                except (ValueError, TypeError, OverflowError) as e:
                    metrics.append(
                        build_invalid_metric(
                            name="route_drc_violations",
                            category=MetricCategory.DRC,
                            unit="count",
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="[INFO DRT-0199] Number of violations",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_drc,
                            raw_unit="count",
                            description="Detailed-routing DRC violation count",
                            reason=f"Invalid routing DRC violation count {raw_drc!r}: {e}",
                        )
                    )

        # 4. Antenna Violations (GRT-0012)
        if not routing_completed:
            metrics.append(
                MetricValue.create_unavailable(
                    name="antenna_violations",
                    category=MetricCategory.DRC,
                    unit="count",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason="TritonRoute detailed routing did not complete; final antenna violation count unavailable.",
                    description="Post-route net antenna violation count",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
        else:
            ant_matches = list(_RE_ANTENNA_VIOLATIONS.finditer(final_block))
            if not ant_matches:
                metrics.append(
                    MetricValue.create_unavailable(
                        name="antenna_violations",
                        category=MetricCategory.DRC,
                        unit="count",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason="Antenna violation check [INFO GRT-0012] not found in route log.",
                        description="Post-route antenna violation count",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
            else:
                raw_ant = ant_matches[-1].group(1)
                try:
                    ant_val = int(parse_finite_numeric(raw_ant, int))
                    if ant_val < 0:
                        raise ValueError(f"Antenna violation count cannot be negative: {ant_val}")
                    metrics.append(
                        MetricValue(
                            name="antenna_violations",
                            category=MetricCategory.DRC,
                            value=ant_val,
                            unit="count",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="[INFO GRT-0012] antenna violations",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_ant,
                            raw_unit="count",
                            description="Post-route net antenna violation count",
                            notes=context_note,
                        )
                    )
                except (ValueError, TypeError, OverflowError) as e:
                    metrics.append(
                        build_invalid_metric(
                            name="antenna_violations",
                            category=MetricCategory.DRC,
                            unit="count",
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="[INFO GRT-0012] antenna violations",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_ant,
                            raw_unit="count",
                            description="Post-route antenna violation count",
                            reason=f"Invalid antenna violation count {raw_ant!r}: {e}",
                        )
                    )

        # 5. Post-route stdout area & utilization (explicitly distinguished from 6_report.json / synthesis)
        if not routing_completed:
            metrics.append(
                MetricValue.create_unavailable(
                    name="post_route_design_area",
                    category=MetricCategory.AREA,
                    unit="um^2",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason="TritonRoute detailed routing did not complete; post-route area unavailable.",
                    description="Post-route design cell area",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
            metrics.append(
                MetricValue.create_unavailable(
                    name="post_route_utilization",
                    category=MetricCategory.PHYSICAL,
                    unit="%",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason="TritonRoute detailed routing did not complete; post-route utilization unavailable.",
                    description="Post-route core utilization",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
        else:
            m_area = _RE_DESIGN_AREA.search(final_block)
            if m_area:
                raw_area_tok, raw_util_tok = m_area.group(1), m_area.group(2)
                try:
                    area_val = float(parse_finite_numeric(raw_area_tok, float))
                    if area_val < 0.0:
                        raise ValueError(f"Post-route area cannot be negative: {area_val}")
                    metrics.append(
                        MetricValue(
                            name="post_route_design_area",
                            category=MetricCategory.AREA,
                            value=area_val,
                            unit="um^2",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="Design area (TritonRoute stdout summary)",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_area_tok,
                            raw_unit="um^2",
                            description="Rounded post-route design cell area reported by TritonRoute stdout",
                            notes=(
                                "Post-route rounded stdout value distinct from synthesis yosys_chip_area "
                                f"and authoritative signoff stdcell_area in 6_report.json. {context_note}"
                            ),
                        )
                    )
                except (ValueError, TypeError, OverflowError) as e:
                    metrics.append(
                        build_invalid_metric(
                            name="post_route_design_area",
                            category=MetricCategory.AREA,
                            unit="um^2",
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="Design area",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_area_tok,
                            raw_unit="um^2",
                            description="Post-route design cell area",
                            reason=f"Invalid post-route area {raw_area_tok!r}: {e}",
                        )
                    )

                try:
                    util_val = float(parse_finite_numeric(raw_util_tok, float))
                    if util_val < 0.0 or util_val > 100.0:
                        raise ValueError(f"Post-route utilization {util_val}% outside [0, 100]%")
                    metrics.append(
                        MetricValue(
                            name="post_route_utilization",
                            category=MetricCategory.PHYSICAL,
                            value=util_val,
                            unit="%",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="utilization (TritonRoute stdout summary)",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_util_tok,
                            raw_unit="%",
                            description="Rounded post-route core utilization reported by TritonRoute stdout",
                            notes=(
                                "Post-route rounded stdout value distinct from high-precision core_utilization "
                                f"in 6_report.json. {context_note}"
                            ),
                        )
                    )
                except (ValueError, TypeError, OverflowError) as e:
                    metrics.append(
                        build_invalid_metric(
                            name="post_route_utilization",
                            category=MetricCategory.PHYSICAL,
                            unit="%",
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="utilization",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=raw_util_tok,
                            raw_unit="%",
                            description="Post-route utilization",
                            reason=f"Invalid post-route utilization {raw_util_tok!r}: {e}",
                        )
                    )

        return metrics
