"""OpenROAD signoff JSON report parser (M1.4c).

Parses 6_report.json emitted by OpenROAD report_metrics.tcl at stage 6 (finish).
Extracts timing, power (normalized to mW), physical utilization, placed die/core
area, signoff cell breakdowns, and derived buffer totals with SHA-256 provenance.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from autosilix.metrics.models import (
    CalculationInput,
    MeasurementStatus,
    MetricCategory,
    MetricValue,
)
from autosilix.metrics.parsers._common import (
    PowerConsistencyResult,
    build_invalid_metric,
    evaluate_power_consistency,
    normalize_power_to_mw,
    parse_finite_numeric,
)
from autosilix.metrics.parsers.base import BaseReportParser

_CLOCK_FMAX_KEY_RE = re.compile(r"^finish__timing__fmax__clock:(.+)$")
_CORNER_KEY_RE = re.compile(r"__corner:((?:[^_]|_(?!_))+)(?=__|$)")


class OrfsSignoffJsonParser(BaseReportParser):
    """Parser for OpenROAD flow signoff metrics JSON reports (6_report.json).

    Pinned to OpenROAD-flow-scripts reference commit: 64939f3717ad7c694199ba04cb98924b98022868.
    """

    PARSER_NAME: str = "autosilix.parsers.signoff.openroad_json"
    PARSER_VERSION: str = "1.0.0"

    # Timing & DRV scalar definitions
    _TIMING_FIELDS: dict[str, dict[str, Any]] = {
        "finish__timing__setup__ws": {
            "name": "wns",
            "unit": "ns",
            "type": float,
            "non_negative": False,
            "description": "Signoff setup Worst Negative Slack (WNS) across all path groups",
        },
        "finish__timing__setup__tns": {
            "name": "tns",
            "unit": "ns",
            "type": float,
            "non_negative": False,
            "description": "Signoff setup Total Negative Slack (TNS) across all endpoints",
        },
        "finish__timing__hold__ws": {
            "name": "hold_wns",
            "unit": "ns",
            "type": float,
            "non_negative": False,
            "description": "Signoff hold worst slack across all path groups",
        },
        "finish__timing__hold__tns": {
            "name": "hold_tns",
            "unit": "ns",
            "type": float,
            "non_negative": False,
            "description": "Signoff hold Total Negative Slack (TNS)",
        },
        "finish__clock__skew__setup": {
            "name": "clock_skew_setup",
            "unit": "ns",
            "type": float,
            "non_negative": False,
            "description": "Signoff setup clock skew",
        },
        "finish__clock__skew__hold": {
            "name": "clock_skew_hold",
            "unit": "ns",
            "type": float,
            "non_negative": False,
            "description": "Signoff hold clock skew",
        },
        "finish__timing__drv__setup_violation_count": {
            "name": "setup_violation_count",
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff setup violation count",
        },
        "finish__timing__drv__hold_violation_count": {
            "name": "hold_violation_count",
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff hold violation count",
        },
        "finish__timing__drv__max_slew": {
            "name": "max_slew_violation_count",
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff max slew DRV violation count",
        },
        "finish__timing__drv__max_cap": {
            "name": "max_cap_violation_count",
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff max capacitance DRV violation count",
        },
        "finish__timing__drv__max_fanout": {
            "name": "max_fanout_violation_count",
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff max fanout DRV violation count",
        },
    }

    # Power keys (reported by OpenROAD in Watts; normalized to mW)
    _POWER_FIELDS: dict[str, dict[str, Any]] = {
        "finish__power__total": {
            "name": "total_power",
            "description": "Signoff total power normalized to mW",
        },
        "finish__power__internal__total": {
            "name": "internal_power",
            "description": "Signoff internal cell power normalized to mW",
        },
        "finish__power__switching__total": {
            "name": "switching_power",
            "description": "Signoff net switching power normalized to mW",
        },
        "finish__power__leakage__total": {
            "name": "leakage_power",
            "description": "Signoff static leakage power normalized to mW",
        },
    }

    # Physical & Signoff Area scalar keys
    _AREA_AND_PHYSICAL_FIELDS: dict[str, dict[str, Any]] = {
        "finish__design__instance__area__stdcell": {
            "name": "stdcell_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "non_negative": True,
            "description": "Signoff placed/routed standard cell area (excludes fill cells)",
        },
        "finish__design__instance__count__stdcell": {
            "name": "stdcell_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff placed/routed standard cell count (excludes fill cells)",
        },
        "finish__design__instance__area": {
            "name": "instance_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "non_negative": True,
            "description": "Signoff design instance area reported by OpenROAD",
        },
        "finish__design__instance__count": {
            "name": "instance_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff total physical instance count (including tap/fill cells)",
        },
        "finish__design__instance__count__class:sequential_cell": {
            "name": "sequential_cell_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff sequential cell instance count",
        },
        "finish__design__instance__area__class:sequential_cell": {
            "name": "sequential_cell_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "non_negative": True,
            "description": "Signoff sequential cell instance area",
        },
        "finish__design__instance__count__class:timing_repair_buffer": {
            "name": "timing_repair_buffer_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff timing repair buffer cell count",
        },
        "finish__design__instance__area__class:timing_repair_buffer": {
            "name": "timing_repair_buffer_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "non_negative": True,
            "description": "Signoff timing repair buffer cell area",
        },
        "finish__design__instance__count__class:clock_buffer": {
            "name": "clock_buffer_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff clock tree buffer cell count",
        },
        "finish__design__instance__area__class:clock_buffer": {
            "name": "clock_buffer_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "non_negative": True,
            "description": "Signoff clock tree buffer cell area",
        },
        "finish__design__instance__count__macros": {
            "name": "macro_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff macro instance count",
        },
        "finish__design__instance__area__macros": {
            "name": "macro_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "non_negative": True,
            "description": "Signoff macro instance area",
        },
        "finish__design__die__area": {
            "name": "die_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "non_negative": True,
            "description": "Signoff die bounding-box area",
        },
        "finish__design__core__area": {
            "name": "core_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "non_negative": True,
            "description": "Signoff core placement area",
        },
        "finish__design__nets": {
            "name": "net_count",
            "category": MetricCategory.PHYSICAL,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff routed design net count",
        },
        "finish__design__io": {
            "name": "io_port_count",
            "category": MetricCategory.PHYSICAL,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff design I/O port count",
        },
        "finish__design__rows": {
            "name": "row_count",
            "category": MetricCategory.PHYSICAL,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff standard cell site row count",
        },
        "finish__design__sites": {
            "name": "site_count",
            "category": MetricCategory.PHYSICAL,
            "unit": "count",
            "type": int,
            "non_negative": True,
            "description": "Signoff standard cell placement site count",
        },
    }

    def __init__(self) -> None:
        self.last_power_consistency: PowerConsistencyResult | None = None

    def can_parse(self, file_path: Path) -> bool:
        """Return True if this parser handles OpenROAD signoff JSON reports."""
        name = file_path.name.lower()
        return name == "6_report.json" or (name.endswith(".json") and "6_report" in name)

    @staticmethod
    def _detect_corner(data: dict[str, Any], override: str | None) -> str:
        """Determine corner context from caller override or JSON corner keys."""
        if override is not None and override.strip():
            return override.strip()
        corners: list[str] = []
        for k in sorted(data):
            m = _CORNER_KEY_RE.search(k)
            if m and m.group(1) not in corners:
                corners.append(m.group(1))
        if len(corners) == 1:
            return corners[0]
        if len(corners) > 1:
            return corners[0]
        return "default"

    def parse(
        self,
        file_path: Path,
        stage: str = "finish",
        relative_to: Path | None = None,
        *,
        clock_period_ns: float | int | None = None,
        clock_name: str | None = None,
        corner: str | None = None,
        analysis_scope: str = "signoff",
        timing_analysis_valid: bool = True,
        power_unit_override: str | None = None,
        power_consistency_tolerance_mw: float = 1e-3,
    ) -> list[MetricValue]:
        """Extract structured MetricValue objects from OpenROAD signoff JSON (6_report.json)."""
        file_path = Path(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"OpenROAD signoff JSON report not found: {file_path}")

        sha256 = self.compute_sha256(file_path)
        source_file_str = self.resolve_source_path(file_path, relative_to)

        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            raise ValueError(f"Failed to read OpenROAD signoff report '{file_path}': {e}") from e

        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            raise ValueError(f"Malformed JSON in OpenROAD signoff report '{file_path}': {e}") from e

        if not isinstance(data, dict):
            raise ValueError(
                f"Unsupported report structure in '{file_path}': expected JSON object, got {type(data).__name__}"
            )
        if len(data) == 0:
            raise ValueError(f"Unsupported or empty OpenROAD signoff report in '{file_path}'")

        recognized_keys = (
            set(self._TIMING_FIELDS) | set(self._POWER_FIELDS) | set(self._AREA_AND_PHYSICAL_FIELDS)
        )
        has_any_key = any(k in recognized_keys for k in data)
        has_finish_prefix = any(k.startswith("finish__") for k in data)
        if not (has_any_key or has_finish_prefix):
            raise ValueError(
                f"Unsupported schema in '{file_path}': no recognized OpenROAD signoff metric keys found"
            )

        resolved_corner = self._detect_corner(data, corner)
        context_note = f"Corner: '{resolved_corner}', Scope: '{analysis_scope}'."

        metrics: list[MetricValue] = []
        metric_by_name: dict[str, MetricValue] = {}

        # 1. Extract timing scalars
        for key, defn in self._TIMING_FIELDS.items():
            mv = self._extract_scalar(
                data=data,
                key=key,
                metric_name=defn["name"],
                category=MetricCategory.TIMING,
                unit=defn["unit"],
                target_type=defn["type"],
                non_negative=defn["non_negative"],
                description=defn["description"],
                stage=stage,
                source_file_str=source_file_str,
                sha256=sha256,
                extra_note=context_note,
            )
            metrics.append(mv)
            metric_by_name[mv.name] = mv

        # 2. Extract clock-specific and primary reg2reg Fmax
        clock_fmax_metrics, detected_clocks = self._extract_reg2reg_fmax(
            data=data,
            stage=stage,
            source_file_str=source_file_str,
            sha256=sha256,
            clock_name=clock_name,
            corner=resolved_corner,
            analysis_scope=analysis_scope,
        )
        metrics.extend(clock_fmax_metrics)
        for mv in clock_fmax_metrics:
            metric_by_name[mv.name] = mv

        # 3. Handle clock_period and fmax_effective_mhz
        effective_metrics = self._extract_effective_fmax_metrics(
            wns_metric=metric_by_name.get("wns"),
            detected_clocks=detected_clocks,
            clock_period_ns=clock_period_ns,
            clock_name=clock_name,
            corner=resolved_corner,
            analysis_scope=analysis_scope,
            timing_analysis_valid=timing_analysis_valid,
            stage=stage,
            source_file_str=source_file_str,
            sha256=sha256,
        )
        metrics.extend(effective_metrics)

        # 4. Extract power metrics (normalized to mW) + conditional consistency validation
        raw_power_unit = power_unit_override if power_unit_override is not None else "W"
        power_map: dict[str, MetricValue] = {}
        power_contexts: dict[str, tuple[str | None, str | None]] = {}
        for key, defn in self._POWER_FIELDS.items():
            mv = self._extract_power_scalar(
                data=data,
                key=key,
                metric_name=defn["name"],
                raw_unit=raw_power_unit,
                description=defn["description"],
                stage=stage,
                source_file_str=source_file_str,
                sha256=sha256,
                context_note=context_note,
            )
            metrics.append(mv)
            power_map[mv.name] = mv
            power_contexts[mv.name] = (resolved_corner, analysis_scope)

        self.last_power_consistency = evaluate_power_consistency(
            power_map,
            tolerance_mw=power_consistency_tolerance_mw,
            component_contexts=power_contexts,
        )

        # 5. Extract area, cell class counts, and physical metrics
        for key, defn in self._AREA_AND_PHYSICAL_FIELDS.items():
            mv = self._extract_scalar(
                data=data,
                key=key,
                metric_name=defn["name"],
                category=defn["category"],
                unit=defn["unit"],
                target_type=defn["type"],
                non_negative=defn["non_negative"],
                description=defn["description"],
                stage=stage,
                source_file_str=source_file_str,
                sha256=sha256,
                extra_note=context_note,
            )
            metrics.append(mv)
            metric_by_name[mv.name] = mv

        # Utilization ratios (ratio -> percentage)
        for util_key, util_name, desc in [
            (
                "finish__design__instance__utilization",
                "core_utilization",
                "Signoff core area utilization percentage",
            ),
            (
                "finish__design__instance__utilization__stdcell",
                "stdcell_utilization",
                "Signoff standard cell area utilization percentage",
            ),
        ]:
            mv_util = self._extract_utilization(
                data=data,
                key=util_key,
                metric_name=util_name,
                description=desc,
                stage=stage,
                source_file_str=source_file_str,
                sha256=sha256,
                context_note=context_note,
            )
            metrics.append(mv_util)

        # Derived buffer metrics (timing_repair_buffer + clock_buffer)
        metrics.append(
            self._compute_derived_sum(
                name="buffer_cell_count",
                unit="count",
                first=metric_by_name.get("timing_repair_buffer_count"),
                second=metric_by_name.get("clock_buffer_count"),
                formula="timing_repair_buffer_count + clock_buffer_count",
                method="buffer_cell_summation_v1.0",
                description="Signoff total buffer count (timing repair + clock tree buffers)",
                stage=stage,
                source_file_str=source_file_str,
                sha256=sha256,
            )
        )
        metrics.append(
            self._compute_derived_sum(
                name="buffer_area",
                unit="um^2",
                first=metric_by_name.get("timing_repair_buffer_area"),
                second=metric_by_name.get("clock_buffer_area"),
                formula="timing_repair_buffer_area + clock_buffer_area",
                method="buffer_area_summation_v1.0",
                description="Signoff total buffer area (timing repair + clock tree buffers)",
                stage=stage,
                source_file_str=source_file_str,
                sha256=sha256,
            )
        )

        # Explicitly mark metrics not present in 6_report.json as UNAVAILABLE
        metrics.append(
            MetricValue.create_unavailable(
                name="wire_length",
                category=MetricCategory.PHYSICAL,
                unit="um",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason="OpenROAD 6_report.json does not include routed wirelength (available in 5_2_route.log).",
                description="Signoff routed wirelength",
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        )
        metrics.append(
            MetricValue.create_unavailable(
                name="drc_violations",
                category=MetricCategory.DRC,
                unit="count",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason="OpenROAD 6_report.json reports flow tool errors rather than physical DRC violations.",
                description="Signoff physical DRC violation count",
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        )

        return metrics

    def _extract_scalar(
        self,
        *,
        data: dict[str, Any],
        key: str,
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
        if key not in data:
            return MetricValue.create_unavailable(
                name=metric_name,
                category=category,
                unit=unit,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason=f"Key '{key}' not found in OpenROAD signoff report.",
                description=description,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        raw_val = data[key]
        if raw_val is None:
            return MetricValue.create_unavailable(
                name=metric_name,
                category=category,
                unit=unit,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason=f"Key '{key}' has null value in OpenROAD signoff report.",
                description=description,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        try:
            coerced = parse_finite_numeric(raw_val, target_type)
            if non_negative and coerced < 0:
                raise ValueError(f"Negative value {coerced} invalid for non-negative metric '{metric_name}'")
        except (ValueError, TypeError, OverflowError) as e:
            return build_invalid_metric(
                name=metric_name,
                category=category,
                unit=unit,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                source_key=key,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
                raw_value=raw_val,
                raw_unit=unit,
                description=description,
                reason=f"Value {raw_val!r} failed validation for {metric_name}: {e}",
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
            source_key=key,
            parser_identity=self.PARSER_NAME,
            parser_version=self.PARSER_VERSION,
            raw_value=raw_val,
            raw_unit=unit,
            description=description,
            notes=extra_note,
        )

    def _extract_power_scalar(
        self,
        *,
        data: dict[str, Any],
        key: str,
        metric_name: str,
        raw_unit: str,
        description: str,
        stage: str,
        source_file_str: str,
        sha256: str,
        context_note: str,
    ) -> MetricValue:
        if key not in data:
            return MetricValue.create_unavailable(
                name=metric_name,
                category=MetricCategory.POWER,
                unit="mW",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason=f"Key '{key}' not found in OpenROAD signoff report.",
                description=description,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        raw_val = data[key]
        if raw_val is None:
            return MetricValue.create_unavailable(
                name=metric_name,
                category=MetricCategory.POWER,
                unit="mW",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason=f"Key '{key}' has null value in OpenROAD signoff report.",
                description=description,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        try:
            norm_mw, numeric_raw, canon_unit = normalize_power_to_mw(raw_val, raw_unit)
        except (ValueError, TypeError, OverflowError) as e:
            return build_invalid_metric(
                name=metric_name,
                category=MetricCategory.POWER,
                unit="mW",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                source_key=key,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
                raw_value=raw_val,
                raw_unit=raw_unit,
                description=description,
                reason=f"Invalid power metric '{key}': {e}",
            )

        return MetricValue(
            name=metric_name,
            category=MetricCategory.POWER,
            value=norm_mw,
            unit="mW",
            status=MeasurementStatus.TOOL_REPORTED,
            stage=stage,
            source_file=source_file_str,
            source_file_sha256=sha256,
            source_key=key,
            parser_identity=self.PARSER_NAME,
            parser_version=self.PARSER_VERSION,
            raw_value=numeric_raw,
            raw_unit=canon_unit,
            description=description,
            notes=f"Normalized from {numeric_raw} {canon_unit} to {norm_mw} mW. {context_note}",
        )

    def _extract_utilization(
        self,
        *,
        data: dict[str, Any],
        key: str,
        metric_name: str,
        description: str,
        stage: str,
        source_file_str: str,
        sha256: str,
        context_note: str,
    ) -> MetricValue:
        if key not in data or data[key] is None:
            return MetricValue.create_unavailable(
                name=metric_name,
                category=MetricCategory.PHYSICAL,
                unit="%",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason=f"Utilization key '{key}' is absent or null.",
                description=description,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        raw_val = data[key]
        try:
            ratio = float(parse_finite_numeric(raw_val, float))
            if ratio < 0.0 or ratio > 1.0:
                raise ValueError(f"Utilization ratio {ratio} outside expected [0.0, 1.0] bounds")
        except (ValueError, TypeError, OverflowError) as e:
            return build_invalid_metric(
                name=metric_name,
                category=MetricCategory.PHYSICAL,
                unit="%",
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                source_key=key,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
                raw_value=raw_val,
                raw_unit="ratio",
                description=description,
                reason=f"Invalid utilization value: {e}",
            )

        return MetricValue(
            name=metric_name,
            category=MetricCategory.PHYSICAL,
            value=round(ratio * 100.0, 4),
            unit="%",
            status=MeasurementStatus.TOOL_REPORTED,
            stage=stage,
            source_file=source_file_str,
            source_file_sha256=sha256,
            source_key=key,
            parser_identity=self.PARSER_NAME,
            parser_version=self.PARSER_VERSION,
            raw_value=raw_val,
            raw_unit="ratio",
            description=description,
            notes=f"Scaled from ratio {ratio}. {context_note}",
        )

    def _extract_reg2reg_fmax(
        self,
        *,
        data: dict[str, Any],
        stage: str,
        source_file_str: str,
        sha256: str,
        clock_name: str | None,
        corner: str,
        analysis_scope: str,
    ) -> tuple[list[MetricValue], list[str]]:
        out: list[MetricValue] = []
        clock_entries: list[tuple[str, str, Any]] = []
        for k in sorted(data.keys()):
            m = _CLOCK_FMAX_KEY_RE.match(k)
            if m:
                clock_entries.append((m.group(1), k, data[k]))

        detected_clocks = [c for c, _, _ in clock_entries]
        per_clock_metrics: dict[str, MetricValue] = {}

        for clk, key, raw_val in clock_entries:
            if raw_val is None:
                mv = MetricValue.create_unavailable(
                    name=f"fmax_reg2reg_mhz:{clk}" if len(clock_entries) > 1 else "fmax_reg2reg_mhz",
                    category=MetricCategory.TIMING,
                    unit="MHz",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=f"Key '{key}' has null value.",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            else:
                try:
                    hz = float(parse_finite_numeric(raw_val, float))
                    if hz <= 0.0:
                        raise ValueError(f"Register-to-register frequency must be > 0 Hz, got {hz}")
                    mhz = round(hz / 1e6, 4)
                    mv = MetricValue(
                        name=f"fmax_reg2reg_mhz:{clk}" if len(clock_entries) > 1 else "fmax_reg2reg_mhz",
                        category=MetricCategory.TIMING,
                        value=mhz,
                        unit="MHz",
                        status=MeasurementStatus.TOOL_REPORTED,
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        source_key=key,
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                        raw_value=hz,
                        raw_unit="Hz",
                        description=f"Tool-reported internal register-to-register maximum frequency for clock '{clk}'",
                        notes=(
                            f"Internal register-to-register paths only; excludes I/O virtual clocks. "
                            f"Clock: '{clk}', Corner: '{corner}', Scope: '{analysis_scope}'."
                        ),
                        validation_status="PASSED",
                    )
                except (ValueError, TypeError, OverflowError) as e:
                    mv = build_invalid_metric(
                        name=f"fmax_reg2reg_mhz:{clk}" if len(clock_entries) > 1 else "fmax_reg2reg_mhz",
                        category=MetricCategory.TIMING,
                        unit="MHz",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        source_key=key,
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                        raw_value=raw_val,
                        raw_unit="Hz",
                        description="Tool-reported internal register-to-register maximum frequency",
                        reason=f"Invalid fmax value in '{key}': {e}",
                    )
            per_clock_metrics[clk] = mv
            out.append(mv)

        if len(clock_entries) == 1:
            single_clk = clock_entries[0][0]
            if clock_name is not None and clock_name != single_clk:
                out.append(
                    MetricValue.create_unavailable(
                        name=f"fmax_reg2reg_mhz:{clock_name}",
                        category=MetricCategory.TIMING,
                        unit="MHz",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason=f"Requested clock '{clock_name}' not found in report (available: '{single_clk}').",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
            return out, detected_clocks

        if len(clock_entries) > 1:
            if clock_name and clock_name in per_clock_metrics:
                chosen = per_clock_metrics[clock_name]
                out.append(replace(chosen, name="fmax_reg2reg_mhz"))
            elif clock_name:
                out.append(
                    MetricValue.create_unavailable(
                        name="fmax_reg2reg_mhz",
                        category=MetricCategory.TIMING,
                        unit="MHz",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason=f"Requested clock '{clock_name}' not found among clocks: {detected_clocks}.",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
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
                            f"Multiple clocks present ({', '.join(detected_clocks)}); specify 'clock_name' "
                            "to select primary fmax_reg2reg_mhz without ambiguity."
                        ),
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
            return out, detected_clocks

        # Fallback to global finish__timing__fmax if no per-clock key exists
        if "finish__timing__fmax" in data and data["finish__timing__fmax"] is not None:
            raw_val = data["finish__timing__fmax"]
            try:
                hz = float(parse_finite_numeric(raw_val, float))
                if hz <= 0.0:
                    raise ValueError(f"Frequency must be > 0 Hz, got {hz}")
                out.append(
                    MetricValue(
                        name="fmax_reg2reg_mhz",
                        category=MetricCategory.TIMING,
                        value=round(hz / 1e6, 4),
                        unit="MHz",
                        status=MeasurementStatus.TOOL_REPORTED,
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        source_key="finish__timing__fmax",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                        raw_value=hz,
                        raw_unit="Hz",
                        description="Tool-reported internal register-to-register maximum frequency",
                        notes=f"Internal register-to-register paths only. Corner: '{corner}', Scope: '{analysis_scope}'.",
                        validation_status="PASSED",
                    )
                )
            except (ValueError, TypeError, OverflowError) as e:
                out.append(
                    build_invalid_metric(
                        name="fmax_reg2reg_mhz",
                        category=MetricCategory.TIMING,
                        unit="MHz",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        source_key="finish__timing__fmax",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                        raw_value=raw_val,
                        raw_unit="Hz",
                        description="Tool-reported internal register-to-register maximum frequency",
                        reason=f"Invalid fmax value in 'finish__timing__fmax': {e}",
                    )
                )
        else:
            out.append(
                MetricValue.create_unavailable(
                    name="fmax_reg2reg_mhz",
                    category=MetricCategory.TIMING,
                    unit="MHz",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason="No tool-reported register-to-register Fmax key found in 6_report.json.",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
        return out, detected_clocks

    def _extract_effective_fmax_metrics(
        self,
        *,
        wns_metric: MetricValue | None,
        detected_clocks: list[str],
        clock_period_ns: float | int | None,
        clock_name: str | None,
        corner: str,
        analysis_scope: str,
        timing_analysis_valid: bool,
        stage: str,
        source_file_str: str,
        sha256: str,
    ) -> list[MetricValue]:
        out: list[MetricValue] = []
        resolved_clock = clock_name or (detected_clocks[0] if len(detected_clocks) == 1 else "core_clock")
        wns_clock = (
            detected_clocks[0]
            if len(detected_clocks) == 1
            else (clock_name if clock_name in detected_clocks else None)
        )

        # Target clock period: 6_report.json does not contain target clock period natively
        valid_period_ns: float | None = None
        if clock_period_ns is None:
            out.append(
                MetricValue.create_unavailable(
                    name="clock_period",
                    category=MetricCategory.TIMING,
                    unit="ns",
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason="OpenROAD 6_report.json does not report target SDC clock period (see 6_finish.rpt or SDC).",
                    description="Target clock period",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
        else:
            try:
                p_float = float(parse_finite_numeric(clock_period_ns, float))
                valid_period_ns = p_float
            except (ValueError, TypeError, OverflowError) as e:
                out.append(
                    build_invalid_metric(
                        name="clock_period",
                        category=MetricCategory.TIMING,
                        unit="ns",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        source_key="clock_period_ns (caller context)",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                        raw_value=clock_period_ns,
                        raw_unit="ns",
                        description="Target clock period",
                        reason=f"Invalid target clock period: {e}",
                    )
                )
                out.append(
                    build_invalid_metric(
                        name="fmax_effective_mhz",
                        category=MetricCategory.TIMING,
                        unit="MHz",
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        source_key="clock_period_ns - wns_ns",
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                        raw_value=clock_period_ns,
                        raw_unit="ns",
                        description="Calculated effective maximum clock frequency accounting for WNS",
                        reason=f"Cannot compute effective Fmax: invalid clock_period_ns ({e})",
                    )
                )
                return out

        wns_val: float | None = None
        wns_valid = timing_analysis_valid
        extra_note = None
        if wns_metric is not None:
            if wns_metric.status == MeasurementStatus.INVALID:
                wns_valid = False
                extra_note = f"Input WNS failed validation: {wns_metric.notes}"
            elif wns_metric.value is not None:
                wns_val = float(wns_metric.value)

        # If multiple clocks in report and caller provided clock_period_ns without disambiguating or clock missing
        if len(detected_clocks) > 1 and (not clock_name or clock_name not in detected_clocks):
            wns_valid = False
            ambig_note = (
                f"Ambiguous clock context: 6_report.json has clocks {detected_clocks}, "
                f"target clock '{clock_name}' cannot be paired unambiguously with global WNS."
            )
            extra_note = f"{extra_note} {ambig_note}".strip() if extra_note else ambig_note

        fmax_eff = MetricValue.compute_effective_fmax(
            clock_period_ns=valid_period_ns,
            wns_ns=wns_val,
            clock_name=resolved_clock,
            wns_clock_name=wns_clock or resolved_clock,
            corner=corner,
            wns_corner=corner,
            analysis_scope=analysis_scope,
            wns_analysis_scope=analysis_scope,
            stage=stage,
            source_file=source_file_str,
            source_file_sha256=sha256,
            timing_analysis_valid=wns_valid,
            notes=extra_note,
        )
        out.append(
            replace(fmax_eff, parser_identity=self.PARSER_NAME, parser_version=self.PARSER_VERSION)
        )
        return out

    def _compute_derived_sum(
        self,
        *,
        name: str,
        unit: str,
        first: MetricValue | None,
        second: MetricValue | None,
        formula: str,
        method: str,
        description: str,
        stage: str,
        source_file_str: str,
        sha256: str,
    ) -> MetricValue:
        if (
            first is None
            or second is None
            or first.value is None
            or second.value is None
            or first.status in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID)
            or second.status in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID)
        ):
            return MetricValue.create_unavailable(
                name=name,
                category=MetricCategory.AREA,
                unit=unit,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                reason=f"Cannot calculate '{name}': missing or invalid input buffer metrics.",
                description=description,
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
            )
        total = first.value + second.value  # type: ignore[operator]
        if isinstance(total, float):
            total = round(total, 4)
        return MetricValue(
            name=name,
            category=MetricCategory.AREA,
            value=total,
            unit=unit,
            status=MeasurementStatus.CALCULATED,
            stage=stage,
            source_file=source_file_str,
            source_file_sha256=sha256,
            calculation_formula=formula,
            calculation_method=method,
            calculation_inputs=(
                CalculationInput.from_metric(first),
                CalculationInput.from_metric(second),
            ),
            parser_identity=self.PARSER_NAME,
            parser_version=self.PARSER_VERSION,
            description=description,
        )
