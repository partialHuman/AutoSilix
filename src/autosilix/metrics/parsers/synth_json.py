"""OpenROAD synthesis JSON report parser (M1.4b).

Parses 1_synth.json emitted by OpenROAD synth_odb.tcl at stage 1 (synthesis).
Extracts standard cell area, cell counts, total instance area/counts, net counts,
and I/O port counts with cryptographic SHA-256 provenance.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from autosilix.metrics.models import MeasurementStatus, MetricCategory, MetricValue
from autosilix.metrics.parsers.base import BaseReportParser


class OrfsSynthJsonParser(BaseReportParser):
    """Parser for OpenROAD flow synthesis metrics JSON reports (1_synth.json).

    Pinned to OpenROAD-flow-scripts reference commit: 64939f3717ad7c694199ba04cb98924b98022868.
    """

    PARSER_NAME: str = "autosilix.parsers.synthesis.openroad_json"
    PARSER_VERSION: str = "1.0.0"

    # Known metric key mappings for OpenROAD 1_synth.json
    _FIELD_DEFINITIONS: dict[str, dict[str, Any]] = {
        "synth__design__instance__area__stdcell": {
            "name": "stdcell_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "description": "Synthesis standard cell instance area",
        },
        "synth__design__instance__count__stdcell": {
            "name": "stdcell_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "description": "Synthesis standard cell instance count",
        },
        "synth__design__instance__area": {
            "name": "instance_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "description": "Synthesis total instance area",
        },
        "synth__design__instance__count": {
            "name": "instance_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "description": "Synthesis total instance count",
        },
        "synth__design__instance__count__macros": {
            "name": "macro_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "description": "Synthesis macro instance count",
        },
        "synth__design__instance__area__macros": {
            "name": "macro_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "description": "Synthesis macro instance area",
        },
        "synth__design__instance__count__padcells": {
            "name": "padcell_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "description": "Synthesis padcell instance count",
        },
        "synth__design__instance__area__padcells": {
            "name": "padcell_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "description": "Synthesis padcell instance area",
        },
        "synth__design__instance__count__cover": {
            "name": "cover_count",
            "category": MetricCategory.AREA,
            "unit": "count",
            "type": int,
            "description": "Synthesis cover cell instance count",
        },
        "synth__design__instance__area__cover": {
            "name": "cover_area",
            "category": MetricCategory.AREA,
            "unit": "um^2",
            "type": float,
            "description": "Synthesis cover cell instance area",
        },
        "synth__design__nets": {
            "name": "net_count",
            "category": MetricCategory.PHYSICAL,
            "unit": "count",
            "type": int,
            "description": "Synthesis design net count",
        },
        "synth__design__io": {
            "name": "io_port_count",
            "category": MetricCategory.PHYSICAL,
            "unit": "count",
            "type": int,
            "description": "Synthesis design I/O port count",
        },
    }

    def can_parse(self, file_path: Path) -> bool:
        """Return True if this parser handles the given file."""
        name = file_path.name.lower()
        return name == "1_synth.json" or (name.endswith(".json") and "synth" in name)

    def parse(
        self,
        file_path: Path,
        stage: str = "synthesis",
        relative_to: Path | None = None,
    ) -> list[MetricValue]:
        """Extract structured MetricValue objects from OpenROAD synthesis JSON."""
        file_path = Path(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"OpenROAD synthesis JSON report not found: {file_path}")

        sha256 = self.compute_sha256(file_path)
        source_file_str = self.resolve_source_path(file_path, relative_to)

        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            raise ValueError(f"Failed to read OpenROAD synthesis report '{file_path}': {e}") from e

        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"Malformed JSON in OpenROAD synthesis report '{file_path}': {e}"
            ) from e

        if not isinstance(data, dict):
            raise ValueError(
                f"Unsupported report structure in '{file_path}': expected JSON object, got {type(data).__name__}"
            )

        if len(data) == 0:
            raise ValueError(f"Unsupported or empty OpenROAD synthesis report in '{file_path}'")

        # Validate that this is indeed an ORFS synthesis report (or has at least one recognized key)
        has_any_key = any(k in data for k in self._FIELD_DEFINITIONS)
        has_synth_prefix = any(k.startswith("synth__") for k in data)
        if not (has_any_key or has_synth_prefix):
            raise ValueError(
                f"Unsupported schema in '{file_path}': no recognized OpenROAD synthesis metric keys found"
            )

        metrics: list[MetricValue] = []

        # 1. Extract defined metrics
        for key, defn in self._FIELD_DEFINITIONS.items():
            metric_name = defn["name"]
            category = defn["category"]
            unit = defn["unit"]
            target_type = defn["type"]
            description = defn["description"]

            if key not in data:
                # Key absent from report -> emit UNAVAILABLE
                metrics.append(
                    MetricValue.create_unavailable(
                        name=metric_name,
                        category=category,
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason=f"Key '{key}' not found in OpenROAD synthesis report.",
                        description=description,
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
                continue

            raw_val = data[key]
            if raw_val is None:
                metrics.append(
                    MetricValue.create_unavailable(
                        name=metric_name,
                        category=category,
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        reason=f"Key '{key}' has null value in OpenROAD synthesis report.",
                        description=description,
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                    )
                )
                continue

            try:
                if isinstance(raw_val, bool):
                    raise TypeError(f"Expected numeric value, got boolean: {raw_val}")
                coerced_val = target_type(raw_val)
                if isinstance(coerced_val, float) and (math.isnan(coerced_val) or math.isinf(coerced_val)):
                    raise ValueError(f"Non-finite numeric value: {coerced_val}")
                metrics.append(
                    MetricValue(
                        name=metric_name,
                        category=category,
                        value=coerced_val,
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
                    )
                )
            except (ValueError, TypeError, OverflowError) as e:
                # Value present but could not be parsed as valid finite expected type -> mark INVALID
                metrics.append(
                    MetricValue(
                        name=metric_name,
                        category=category,
                        value=None,
                        unit=unit,
                        status=MeasurementStatus.INVALID,
                        stage=stage,
                        source_file=source_file_str,
                        source_file_sha256=sha256,
                        source_key=key,
                        parser_identity=self.PARSER_NAME,
                        parser_version=self.PARSER_VERSION,
                        raw_value=raw_val,
                        raw_unit=unit,
                        description=description,
                        notes=f"Value {raw_val!r} failed conversion to valid {target_type.__name__}: {e}",
                        validation_status=f"FAILED: invalid numeric value: {e}",
                    )
                )

        # 2. Check die_area and core_area (in synthesis stage these are reported as 0 by synth_odb.tcl)
        # Per Rule 1 (No silent zeros), unplaced zero area must be reported as UNAVAILABLE
        for area_key, area_name in [
            ("synth__design__die__area", "die_area"),
            ("synth__design__core__area", "core_area"),
        ]:
            if area_key in data:
                val = data[area_key]
                if val is None:
                    metrics.append(
                        MetricValue.create_unavailable(
                            name=area_name,
                            category=MetricCategory.AREA,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            reason=f"Key '{area_key}' has null value in OpenROAD synthesis report.",
                            description=f"Synthesis {area_name.replace('_', ' ')}",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                        )
                    )
                    continue

                if isinstance(val, bool):
                    metrics.append(
                        MetricValue(
                            name=area_name,
                            category=MetricCategory.AREA,
                            value=None,
                            unit="um^2",
                            status=MeasurementStatus.INVALID,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key=area_key,
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=val,
                            raw_unit="um^2",
                            description=f"Synthesis {area_name.replace('_', ' ')}",
                            notes=f"Value {val!r} is a boolean, not a valid area measurement",
                            validation_status="FAILED: boolean value for area",
                        )
                    )
                    continue

                try:
                    fval = float(val)
                    if math.isnan(fval) or math.isinf(fval):
                        raise ValueError(f"Non-finite area value: {fval}")
                except (ValueError, TypeError, OverflowError) as e:
                    metrics.append(
                        MetricValue(
                            name=area_name,
                            category=MetricCategory.AREA,
                            value=None,
                            unit="um^2",
                            status=MeasurementStatus.INVALID,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key=area_key,
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=val,
                            raw_unit="um^2",
                            description=f"Synthesis {area_name.replace('_', ' ')}",
                            notes=f"Value {val!r} failed conversion to float: {e}",
                            validation_status=f"FAILED: invalid numeric value: {e}",
                        )
                    )
                    continue

                if fval == 0.0:
                    metrics.append(
                        MetricValue.create_unavailable(
                            name=area_name,
                            category=MetricCategory.AREA,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            reason=f"{area_name.replace('_', ' ').title()} not established at synthesis stage (unplaced die/core).",
                            description=f"Synthesis {area_name.replace('_', ' ')}",
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                        )
                    )
                else:
                    metrics.append(
                        MetricValue(
                            name=area_name,
                            category=MetricCategory.AREA,
                            value=fval,
                            unit="um^2",
                            status=MeasurementStatus.TOOL_REPORTED,
                            stage=stage,
                            source_file=source_file_str,
                            source_file_sha256=sha256,
                            source_key=area_key,
                            parser_identity=self.PARSER_NAME,
                            parser_version=self.PARSER_VERSION,
                            raw_value=val,
                            raw_unit="um^2",
                            description=f"Synthesis {area_name.replace('_', ' ')}",
                        )
                    )

        return metrics
