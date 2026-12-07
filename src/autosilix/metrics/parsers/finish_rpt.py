"""OpenSTA signoff timing and power report parser (M1.4c).

Parses 6_finish.rpt generated at ORFS stage 6 (finish).
Extracts WNS, TNS, critical path delay/slack, setup/hold/DRV violation counts,
clock period, tool-reported register-to-register Fmax, calculated effective Fmax,
and OpenSTA report_power breakdown normalized to mW with SHA-256 provenance.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from autosilix.metrics.models import (
    MeasurementStatus,
    MetricCategory,
    MetricValue,
)
from autosilix.metrics.parsers._common import (
    PowerConsistencyResult,
    build_invalid_metric,
    compute_half_ulp_mw,
    evaluate_power_consistency,
    normalize_power_to_mw,
    parse_finite_numeric,
)
from autosilix.metrics.parsers.base import BaseReportParser

_SECTION_HEADER_RE = re.compile(
    r"^={10,}\s*\r?\nfinish\s+([^\r\n]+?)\s*\r?\n-{10,}\s*$",
    re.MULTILINE,
)

_RE_CLOCK_MIN_PERIOD = re.compile(
    r"^\s*(\S+)\s+period_min\s*=\s*(\S+)\s+fmax\s*=\s*(\S+)\s*$",
    re.MULTILINE,
)

_RE_POWER_UNIT = re.compile(r"Power\s*\(([^)]+)\)", re.IGNORECASE)
_RE_POWER_TOTAL = re.compile(
    r"^\s*Total\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+\S+)?\s*$",
    re.MULTILINE,
)

_RE_PATH_START = re.compile(r"Startpoint:\s+\S+.*?clocked by\s+([^\)\s]+)", re.DOTALL)
_RE_PATH_END = re.compile(r"Endpoint:\s+\S+.*?clocked by\s+([^\)\s]+)", re.DOTALL)
_RE_PATH_GROUP = re.compile(r"^\s*Path Group:\s*(\S+)", re.MULTILINE)
_RE_PATH_TYPE = re.compile(r"^\s*Path Type:\s*(\S+)", re.MULTILINE)
_RE_CAPTURE_CLOCK_RISE = re.compile(
    r"([+-]?\d+(?:\.\d+)?)\s+clock\s+(\S+)\s+\(rise edge\)"
)
_RE_PATH_SLACK = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s+slack\s+\((MET|VIOLATED)\)", re.MULTILINE)
_RE_SETUP_SKEW = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s+setup skew", re.MULTILINE)


class OpenSTAFinishParser(BaseReportParser):
    """Parser for OpenSTA signoff timing and power reports (6_finish.rpt).

    Pinned to OpenROAD-flow-scripts reference commit: 64939f3717ad7c694199ba04cb98924b98022868.
    """

    PARSER_NAME: str = "autosilix.parsers.signoff.opensta_finish"
    PARSER_VERSION: str = "1.0.0"

    def __init__(self) -> None:
        self.last_power_consistency: PowerConsistencyResult | None = None

    def can_parse(self, file_path: Path) -> bool:
        """Return True if this parser handles OpenSTA finish report files."""
        name = file_path.name.lower()
        return name == "6_finish.rpt" or (name.endswith(".rpt") and "finish" in name)

    @staticmethod
    def _split_sections(content: str) -> dict[str, str]:
        """Split OpenSTA 6_finish.rpt into named sections."""
        sections: dict[str, str] = {}
        matches = list(_SECTION_HEADER_RE.finditer(content))
        for i, m in enumerate(matches):
            sec_name = m.group(1).strip()
            body_start = m.end()
            body_end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            sections[sec_name] = content[body_start:body_end].strip()
        return sections

    @staticmethod
    def _parse_max_path_blocks(body: str) -> list[dict[str, Any]]:
        """Extract structured info from report_checks -path_delay max path blocks."""
        blocks = re.split(r"(?=Startpoint:)", body)
        parsed: list[dict[str, Any]] = []
        for blk in blocks:
            if "Startpoint:" not in blk:
                continue
            m_type = _RE_PATH_TYPE.search(blk)
            if not m_type or m_type.group(1).lower() != "max":
                continue

            m_start = _RE_PATH_START.search(blk)
            m_end = _RE_PATH_END.search(blk)
            m_group = _RE_PATH_GROUP.search(blk)
            m_slack = _RE_PATH_SLACK.search(blk)

            launch_clk = m_start.group(1) if m_start else None
            end_clk = m_end.group(1) if m_end else None
            path_group = m_group.group(1) if m_group else None
            slack_val = float(m_slack.group(1)) if m_slack else None

            # Capture clock edge lies between 'data arrival time' and 'data required time'
            arrival_idx = blk.find("data arrival time")
            capture_period: float | None = None
            capture_clk: str | None = end_clk
            if arrival_idx != -1:
                capture_section = blk[arrival_idx:]
                m_cap = _RE_CAPTURE_CLOCK_RISE.search(capture_section)
                if m_cap:
                    capture_period = float(m_cap.group(1))
                    capture_clk = m_cap.group(2)

            parsed.append(
                {
                    "launch_clock": launch_clk,
                    "capture_clock": capture_clk,
                    "path_group": path_group,
                    "capture_period_ns": capture_period,
                    "slack_ns": slack_val,
                }
            )
        return parsed

    def parse(
        self,
        file_path: Path,
        stage: str = "finish",
        relative_to: Path | None = None,
        *,
        clock_name: str | None = None,
        clock_period_ns: float | int | None = None,
        corner: str = "default",
        analysis_scope: str = "signoff",
        wns_clock_name: str | None = None,
        wns_corner: str | None = None,
        wns_analysis_scope: str | None = None,
        timing_analysis_valid: bool = True,
        power_unit_override: str | None = None,
        power_consistency_tolerance_mw: float | None = None,
    ) -> list[MetricValue]:
        """Extract timing and power metrics from OpenSTA 6_finish.rpt."""
        file_path = Path(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"OpenSTA finish report not found: {file_path}")

        sha256 = self.compute_sha256(file_path)
        source_file_str = self.resolve_source_path(file_path, relative_to)

        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            raise ValueError(f"Failed to read OpenSTA finish report '{file_path}': {e}") from e

        if not content.strip():
            raise ValueError(f"OpenSTA finish report is empty: '{file_path}'")

        sections = self._split_sections(content)
        if not sections:
            raise ValueError(
                f"Unrecognized OpenSTA finish report format: no 'finish ...' sections found in '{file_path}'"
            )

        context_note = f"Corner: '{corner}', Scope: '{analysis_scope}'."
        metrics: list[MetricValue] = []

        # 1. Parse max timing paths for clock periods & worst path context
        max_paths: list[dict[str, Any]] = []
        for sec_k, sec_v in sections.items():
            if sec_k.startswith("report_checks") and "max" in sec_k and "min" not in sec_k:
                max_paths.extend(self._parse_max_path_blocks(sec_v))

        # 2. Extract TNS
        metrics.append(
            self._extract_single_token_section(
                sections=sections,
                section_key="report_tns",
                pattern=r"tns\s+max\s+(\S+)",
                metric_name="tns",
                category=MetricCategory.TIMING,
                unit="ns",
                target_type=float,
                non_negative=False,
                description="OpenSTA signoff setup Total Negative Slack (TNS)",
                stage=stage,
                source_file_str=source_file_str,
                sha256=sha256,
                extra_note=context_note,
            )
        )

        # 3. Extract WNS (preferring 4-decimal critical path slack when present & consistent)
        wns_metric, wns_val, wns_valid = self._extract_wns(
            sections=sections,
            stage=stage,
            source_file_str=source_file_str,
            sha256=sha256,
            extra_note=context_note,
        )
        metrics.append(wns_metric)

        # 4. Critical path delay & DRV / timing violation counts
        metrics.append(
            self._extract_single_token_section(
                sections=sections,
                section_key="critical path delay",
                pattern=r"^([+-]?\S+)\s*$",
                metric_name="critical_path_delay",
                category=MetricCategory.TIMING,
                unit="ns",
                target_type=float,
                non_negative=True,
                description="OpenSTA signoff critical path data arrival delay",
                stage=stage,
                source_file_str=source_file_str,
                sha256=sha256,
                extra_note=context_note,
            )
        )

        for sec_key, rx_pat, m_name, desc in [
            ("setup_violation_count", r"setup violation count\s+(\S+)", "setup_violation_count", "OpenSTA setup violation count"),
            ("hold_violation_count", r"hold violation count\s+(\S+)", "hold_violation_count", "OpenSTA hold violation count"),
            ("max_slew_violation_count", r"max slew violation count\s+(\S+)", "max_slew_violation_count", "OpenSTA max slew violation count"),
            ("max_cap_violation_count", r"max cap violation count\s+(\S+)", "max_cap_violation_count", "OpenSTA max capacitance violation count"),
            ("max_fanout_violation_count", r"max fanout violation count\s+(\S+)", "max_fanout_violation_count", "OpenSTA max fanout violation count"),
        ]:
            metrics.append(
                self._extract_single_token_section(
                    sections=sections,
                    section_key=sec_key,
                    pattern=rx_pat,
                    metric_name=m_name,
                    category=MetricCategory.TIMING,
                    unit="count",
                    target_type=int,
                    non_negative=True,
                    description=desc,
                    stage=stage,
                    source_file_str=source_file_str,
                    sha256=sha256,
                    extra_note=context_note,
                )
            )

        # 5. Clock skew
        if "report_clock_skew" in sections:
            m_skew = _RE_SETUP_SKEW.search(sections["report_clock_skew"])
            if m_skew:
                try:
                    skew_val = float(parse_finite_numeric(m_skew.group(1), float))
                    metrics.append(
                        MetricValue(
                            name="clock_skew_setup",
                            category=MetricCategory.TIMING,
                            value=skew_val,
                            unit="ns",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="finish report_clock_skew (setup skew)",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=m_skew.group(1),
                            raw_unit="ns",
                            description="OpenSTA setup clock skew",
                            notes=context_note,
                        )
                    )
                except (ValueError, TypeError, OverflowError) as e:
                    metrics.append(
                        build_invalid_metric(
                            name="clock_skew_setup",
                            category=MetricCategory.TIMING,
                            unit="ns",
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key="finish report_clock_skew",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=m_skew.group(1),
                            raw_unit="ns",
                            description="OpenSTA setup clock skew",
                            reason=f"Invalid clock skew value: {e}",
                        )
                    )

        # 6. Register-to-register Fmax (from finish report_clock_min_period)
        reg2reg_metrics, physical_clocks = self._extract_reg2reg_fmax(
            sections=sections,
            stage=stage,
            source_file_str=source_file_str,
            sha256=sha256,
            clock_name=clock_name,
            corner=corner,
            analysis_scope=analysis_scope,
        )
        metrics.extend(reg2reg_metrics)

        # 7. Target clock period and effective Fmax
        clock_and_fmax_eff = self._extract_clock_period_and_effective_fmax(
            max_paths=max_paths,
            physical_clocks=physical_clocks,
            wns_val=wns_val,
            wns_valid=wns_valid and timing_analysis_valid,
            clock_name=clock_name,
            clock_period_ns=clock_period_ns,
            corner=corner,
            analysis_scope=analysis_scope,
            wns_clock_name=wns_clock_name,
            wns_corner=wns_corner,
            wns_analysis_scope=wns_analysis_scope,
            stage=stage,
            source_file_str=source_file_str,
            sha256=sha256,
        )
        metrics.extend(clock_and_fmax_eff)

        # 8. OpenSTA report_power extraction + unit normalization + consistency check
        power_metrics = self._extract_power(
            sections=sections,
            stage=stage,
            source_file_str=source_file_str,
            sha256=sha256,
            corner=corner,
            analysis_scope=analysis_scope,
            power_unit_override=power_unit_override,
            tolerance_override_mw=power_consistency_tolerance_mw,
        )
        metrics.extend(power_metrics)

        return metrics

    def _extract_single_token_section(
        self,
        *,
        sections: dict[str, str],
        section_key: str,
        pattern: str,
        metric_name: str,
        category: MetricCategory,
        unit: str,
        target_type: type[int] | type[float],
        non_negative: bool,
        description: str,
        stage: str,
        source_file_str: str,
        sha256: str,
        extra_note: str,
    ) -> MetricValue:
        if section_key not in sections:
            return MetricValue.create_unavailable(
                name=metric_name,
                category=category,
                unit=unit,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason=f"Section 'finish {section_key}' not present in OpenSTA finish report.",
                description=description,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        body = sections[section_key]
        m = re.search(pattern, body, re.MULTILINE)
        if not m:
            return MetricValue.create_unavailable(
                name=metric_name,
                category=category,
                unit=unit,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason=f"Could not extract value from 'finish {section_key}' section.",
                description=description,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        raw_tok = m.group(1)
        try:
            coerced = parse_finite_numeric(raw_tok, target_type)
            if non_negative and coerced < 0:
                raise ValueError(f"Negative value {coerced} invalid for '{metric_name}'")
        except (ValueError, TypeError, OverflowError) as e:
            return build_invalid_metric(
                name=metric_name,
                category=category,
                unit=unit,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                source_key=f"finish {section_key}",
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
                raw_value=raw_tok,
                raw_unit=unit,
                description=description,
                reason=f"Invalid numeric token {raw_tok!r} in 'finish {section_key}': {e}",
            )

        return MetricValue(
            name=metric_name,
            category=category,
            value=coerced,
            unit=unit,
            status=MeasurementStatus.TOOL_REPORTED,
            stage=stage,
            source_file=source_file_str,
            source_file_sha256=sha256,
            source_key=f"finish {section_key}",
            parser_identity=self.PARSER_NAME,
            parser_version=self.PARSER_VERSION,
            raw_value=raw_tok,
            raw_unit=unit,
            description=description,
            notes=extra_note,
        )

    def _extract_wns(
        self,
        *,
        sections: dict[str, str],
        stage: str,
        source_file_str: str,
        sha256: str,
        extra_note: str,
    ) -> tuple[MetricValue, float | None, bool]:
        """Extract WNS prioritizing unclamped 4-decimal critical path slack."""
        candidates: list[tuple[str, str]] = []
        if "critical path slack" in sections:
            m = re.search(r"^\s*(\S+)\s*$", sections["critical path slack"], re.MULTILINE)
            if m:
                candidates.append(("finish critical path slack", m.group(1)))
        if "report_worst_slack" in sections:
            m = re.search(r"worst\s+slack\s+max\s+(\S+)", sections["report_worst_slack"])
            if m:
                candidates.append(("finish report_worst_slack (max)", m.group(1)))
        if "report_wns" in sections:
            m = re.search(r"wns\s+max\s+(\S+)", sections["report_wns"])
            if m:
                candidates.append(("finish report_wns (max)", m.group(1)))

        if not candidates:
            mv = MetricValue.create_unavailable(
                name="wns",
                category=MetricCategory.TIMING,
                unit="ns",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason="No WNS or worst setup slack section found in OpenSTA finish report.",
                description="Signoff setup Worst Negative Slack (WNS)",
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
            return mv, None, True

        src_key, raw_tok = candidates[0]
        try:
            wns_val = float(parse_finite_numeric(raw_tok, float))
        except (ValueError, TypeError, OverflowError) as e:
            mv = build_invalid_metric(
                name="wns",
                category=MetricCategory.TIMING,
                unit="ns",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                source_key=src_key,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
                raw_value=raw_tok,
                raw_unit="ns",
                description="Signoff setup Worst Negative Slack (WNS)",
                reason=f"Invalid WNS token {raw_tok!r} in '{src_key}': {e}",
            )
            return mv, None, False

        mv = MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=wns_val,
            unit="ns",
            status=MeasurementStatus.TOOL_REPORTED,
            stage=stage,
            source_file=source_file_str,
            source_file_sha256=sha256,
            source_key=src_key,
            parser_identity=self.PARSER_NAME,
            parser_version=self.PARSER_VERSION,
            raw_value=raw_tok,
            raw_unit="ns",
            description="Signoff setup Worst Negative Slack (WNS) across all path groups",
            notes=f"Extracted from '{src_key}'. {extra_note}",
        )
        return mv, wns_val, True

    def _extract_reg2reg_fmax(
        self,
        *,
        sections: dict[str, str],
        stage: str,
        source_file_str: str,
        sha256: str,
        clock_name: str | None,
        corner: str,
        analysis_scope: str,
    ) -> tuple[list[MetricValue], list[str]]:
        out: list[MetricValue] = []
        if "report_clock_min_period" not in sections:
            out.append(
                MetricValue.create_unavailable(
                    name="fmax_reg2reg_mhz",
                    category=MetricCategory.TIMING,
                    unit="MHz",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason="Section 'finish report_clock_min_period' missing in OpenSTA finish report.",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
            return out, []

        body = sections["report_clock_min_period"]
        phys_entries: list[tuple[str, str, str]] = []
        virtual_only_clocks: list[str] = []

        for m in _RE_CLOCK_MIN_PERIOD.finditer(body):
            clk, p_tok, f_tok = m.group(1), m.group(2), m.group(3)
            if f_tok.lower() in ("inf", "+inf") or p_tok in ("0", "0.0", "0.00"):
                # Virtual clocks have no physical reg2reg launch/capture paths -> period_min=0, fmax=inf
                virtual_only_clocks.append(clk)
                continue
            phys_entries.append((clk, p_tok, f_tok))

        physical_clocks = [c for c, _, _ in phys_entries]
        if not phys_entries:
            out.append(
                MetricValue.create_unavailable(
                    name="fmax_reg2reg_mhz",
                    category=MetricCategory.TIMING,
                    unit="MHz",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=(
                        "No finite register-to-register clock paths found in report_clock_min_period "
                        f"(virtual/unconstrained clocks: {virtual_only_clocks})."
                    ),
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
            return out, []

        per_clock_metrics: dict[str, MetricValue] = {}
        for clk, _, f_tok in phys_entries:
            metric_id = "fmax_reg2reg_mhz" if len(phys_entries) == 1 else f"fmax_reg2reg_mhz:{clk}"
            try:
                f_mhz = float(parse_finite_numeric(f_tok, float))
                if f_mhz <= 0.0:
                    raise ValueError(f"Register-to-register fmax must be > 0 MHz, got {f_mhz}")
                mv = MetricValue(
                    name=metric_id,
                    category=MetricCategory.TIMING,
                    value=f_mhz,
                    unit="MHz",
                    status=MeasurementStatus.TOOL_REPORTED,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key=f"finish report_clock_min_period ({clk})",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=f_tok,
                    raw_unit="MHz",
                    description=f"Tool-reported internal register-to-register maximum frequency for '{clk}'",
                    notes=(
                        f"Internal register-to-register paths only; excludes I/O virtual clocks. "
                        f"Clock: '{clk}', Corner: '{corner}', Scope: '{analysis_scope}'."
                    ),
                    validation_status="PASSED",
                )
            except (ValueError, TypeError, OverflowError) as e:
                mv = build_invalid_metric(
                    name=metric_id,
                    category=MetricCategory.TIMING,
                    unit="MHz",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key=f"finish report_clock_min_period ({clk})",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=f_tok,
                    raw_unit="MHz",
                    description="Tool-reported internal register-to-register maximum frequency",
                    reason=f"Invalid fmax value {f_tok!r} for clock '{clk}': {e}",
                )
            per_clock_metrics[clk] = mv
            out.append(mv)

        if len(phys_entries) > 1:
            if clock_name and clock_name in per_clock_metrics:
                out.append(replace(per_clock_metrics[clock_name], name="fmax_reg2reg_mhz"))
            else:
                out.append(
                    MetricValue.create_unavailable(
                        name="fmax_reg2reg_mhz",
                        category=MetricCategory.TIMING,
                        unit="MHz",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason=(
                            f"Multiple physical clocks found ({', '.join(physical_clocks)}); "
                            "specify 'clock_name' to select primary fmax_reg2reg_mhz."
                        ),
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )

        return out, physical_clocks

    def _extract_clock_period_and_effective_fmax(
        self,
        *,
        max_paths: list[dict[str, Any]],
        physical_clocks: list[str],
        wns_val: float | None,
        wns_valid: bool,
        clock_name: str | None,
        clock_period_ns: float | int | None,
        corner: str,
        analysis_scope: str,
        wns_clock_name: str | None,
        wns_corner: str | None,
        wns_analysis_scope: str | None,
        stage: str,
        source_file_str: str,
        sha256: str,
    ) -> list[MetricValue]:
        out: list[MetricValue] = []

        # Collect periods per normalized physical clock from max path checks
        periods_by_clk: dict[str, set[float]] = {}
        worst_path_clk: str | None = None
        worst_path_slack: float | None = None

        for p in max_paths:
            cap_clk = p["capture_clock"]
            launch_clk = p["launch_clock"]
            period = p["capture_period_ns"]
            slack = p["slack_ns"]

            # Associate virtual I/O clock 'vclk_<clk>' back to its physical launch clock '<clk>'
            effective_clk = cap_clk
            if cap_clk and launch_clk and cap_clk == f"vclk_{launch_clk}":
                effective_clk = launch_clk

            if effective_clk and period is not None and period > 0:
                periods_by_clk.setdefault(effective_clk, set()).add(period)

            if slack is not None and (worst_path_slack is None or slack < worst_path_slack):
                worst_path_slack = slack
                worst_path_clk = effective_clk

        resolved_clock = clock_name
        if resolved_clock is None:
            if len(physical_clocks) == 1:
                resolved_clock = physical_clocks[0]
            elif worst_path_clk is not None and len(periods_by_clk) == 1:
                resolved_clock = worst_path_clk
            elif len(periods_by_clk) == 1:
                resolved_clock = next(iter(periods_by_clk))

        # Determine target clock_period_ns
        extracted_period_ns: float | None = None
        period_invalid_reason: str | None = None

        if clock_period_ns is not None:
            try:
                extracted_period_ns = float(parse_finite_numeric(clock_period_ns, float))
            except (ValueError, TypeError, OverflowError) as e:
                period_invalid_reason = f"Invalid caller-supplied clock_period_ns: {e}"
        elif resolved_clock and resolved_clock in periods_by_clk:
            clk_periods = periods_by_clk[resolved_clock]
            if len(clk_periods) == 1:
                extracted_period_ns = next(iter(clk_periods))
            else:
                period_invalid_reason = (
                    f"Inconsistent target clock periods found for clock '{resolved_clock}': {sorted(clk_periods)}"
                )
        elif not periods_by_clk:
            extracted_period_ns = None
        else:
            # Multiple distinct clocks found without disambiguation
            extracted_period_ns = None

        if period_invalid_reason:
            out.append(
                build_invalid_metric(
                    name="clock_period",
                    category=MetricCategory.TIMING,
                    unit="ns",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key="finish report_checks (capture clock rise edge)",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=clock_period_ns,
                    raw_unit="ns",
                    description="Target clock period",
                    reason=period_invalid_reason,
                )
            )
            fmax_eff = MetricValue.compute_effective_fmax(
                clock_period_ns=extracted_period_ns,
                wns_ns=wns_val,
                clock_name=resolved_clock or "core_clock",
                wns_clock_name=wns_clock_name or worst_path_clk or resolved_clock or "core_clock",
                corner=corner,
                wns_corner=wns_corner or corner,
                analysis_scope=analysis_scope,
                wns_analysis_scope=wns_analysis_scope or analysis_scope,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                timing_analysis_valid=False,
                notes=period_invalid_reason,
            )
            out.append(
                replace(fmax_eff, parser_identity=self.PARSER_NAME, parser_version=self.PARSER_VERSION)
            )
            return out

        if extracted_period_ns is None:
            reason = (
                "Multiple distinct clock periods present; specify 'clock_name' to disambiguate."
                if len(periods_by_clk) > 1
                else "Target clock period not found in OpenSTA report_checks -path_delay max."
            )
            out.append(
                MetricValue.create_unavailable(
                    name="clock_period",
                    category=MetricCategory.TIMING,
                    unit="ns",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    description="Target clock period",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
        elif extracted_period_ns <= 0:
            out.append(
                build_invalid_metric(
                    name="clock_period",
                    category=MetricCategory.TIMING,
                    unit="ns",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key="finish report_checks (capture clock rise edge)",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=extracted_period_ns,
                    raw_unit="ns",
                    description="Target clock period",
                    reason=f"Target clock period must be positive, got {extracted_period_ns} ns",
                )
            )
        else:
            out.append(
                MetricValue(
                    name="clock_period",
                    category=MetricCategory.TIMING,
                    value=extracted_period_ns,
                    unit="ns",
                    status=MeasurementStatus.TOOL_REPORTED,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key=f"finish report_checks (clock '{resolved_clock}')",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=extracted_period_ns,
                    raw_unit="ns",
                    description=f"Target clock period for clock '{resolved_clock}'",
                    notes=f"Clock: '{resolved_clock}', Corner: '{corner}', Scope: '{analysis_scope}'.",
                )
            )

        effective_target_clk = resolved_clock or "core_clock"
        effective_wns_clk = wns_clock_name or worst_path_clk or effective_target_clk
        period_is_invalid = extracted_period_ns is not None and extracted_period_ns <= 0
        eff_timing_valid = wns_valid and not period_is_invalid
        eff_notes = (
            f"Target clock period non-positive ({extracted_period_ns} ns)."
            if period_is_invalid
            else None
        )

        fmax_eff = MetricValue.compute_effective_fmax(
            clock_period_ns=extracted_period_ns,
            wns_ns=wns_val,
            clock_name=effective_target_clk,
            wns_clock_name=effective_wns_clk,
            corner=corner,
            wns_corner=wns_corner or corner,
            analysis_scope=analysis_scope,
            wns_analysis_scope=wns_analysis_scope or analysis_scope,
            stage=stage,
            source_file=source_file_str,
            source_file_sha256=sha256,
            timing_analysis_valid=eff_timing_valid,
            notes=eff_notes,
        )
        out.append(
            replace(fmax_eff, parser_identity=self.PARSER_NAME, parser_version=self.PARSER_VERSION)
        )
        return out

    def _extract_power(
        self,
        *,
        sections: dict[str, str],
        stage: str,
        source_file_str: str,
        sha256: str,
        corner: str,
        analysis_scope: str,
        power_unit_override: str | None,
        tolerance_override_mw: float | None,
    ) -> list[MetricValue]:
        out: list[MetricValue] = []
        power_names = [
            ("internal_power", "OpenSTA internal cell power normalized to mW"),
            ("switching_power", "OpenSTA net switching power normalized to mW"),
            ("leakage_power", "OpenSTA static leakage power normalized to mW"),
            ("total_power", "OpenSTA total power normalized to mW"),
        ]

        if "report_power" not in sections:
            for name, desc in power_names:
                out.append(
                    MetricValue.create_unavailable(
                        name=name,
                        category=MetricCategory.POWER,
                        unit="mW",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason="Section 'finish report_power' not found in OpenSTA finish report.",
                        description=desc,
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
            self.last_power_consistency = evaluate_power_consistency(
                {n: m for n, m in zip([x[0] for x in power_names], out, strict=True)}
            )
            return out

        body = sections["report_power"]
        m_unit = _RE_POWER_UNIT.search(body)
        detected_unit = power_unit_override if power_unit_override is not None else (m_unit.group(1).strip() if m_unit else "W")

        m_tot = _RE_POWER_TOTAL.search(body)
        if not m_tot:
            for name, desc in power_names:
                out.append(
                    MetricValue.create_unavailable(
                        name=name,
                        category=MetricCategory.POWER,
                        unit="mW",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason="Total summary row not found in 'finish report_power' table.",
                        description=desc,
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
            self.last_power_consistency = evaluate_power_consistency(
                {n: m for n, m in zip([x[0] for x in power_names], out, strict=True)}
            )
            return out

        raw_tokens = [m_tot.group(1), m_tot.group(2), m_tot.group(3), m_tot.group(4)]
        context_note = f"Corner: '{corner}', Scope: '{analysis_scope}'."

        power_map: dict[str, MetricValue] = {}
        power_contexts: dict[str, tuple[str | None, str | None]] = {}
        ulp_sum_mw = 0.0

        for (name, desc), tok in zip(power_names, raw_tokens, strict=True):
            try:
                norm_mw, numeric_raw, canon_unit = normalize_power_to_mw(tok, detected_unit)
                ulp_sum_mw += compute_half_ulp_mw(tok, detected_unit)
                mv = MetricValue(
                    name=name,
                    category=MetricCategory.POWER,
                    value=norm_mw,
                    unit="mW",
                    status=MeasurementStatus.TOOL_REPORTED,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key=f"finish report_power (Total.{name.replace('_power', '')})",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=numeric_raw,
                    raw_unit=canon_unit,
                    description=desc,
                    notes=f"Normalized from {tok} {canon_unit} to {norm_mw} mW. {context_note}",
                )
            except (ValueError, TypeError, OverflowError) as e:
                mv = build_invalid_metric(
                    name=name,
                    category=MetricCategory.POWER,
                    unit="mW",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key="finish report_power (Total)",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=tok,
                    raw_unit=detected_unit,
                    description=desc,
                    reason=f"Invalid power entry {tok!r} ({detected_unit}): {e}",
                )
            out.append(mv)
            power_map[name] = mv
            power_contexts[name] = (corner, analysis_scope)

        effective_tol = (
            tolerance_override_mw
            if tolerance_override_mw is not None
            else max(1e-3, ulp_sum_mw)
        )
        self.last_power_consistency = evaluate_power_consistency(
            power_map,
            tolerance_mw=effective_tol,
            component_contexts=power_contexts,
        )
        return out
