"""Yosys synthesis log and statistics report parser (M1.4b).

Parses Yosys statistics deliverables:
- reports/{platform}/{design}/{variant}/synth_stat.txt (primary detailed statistics)
- logs/{platform}/{design}/{variant}/1_2_yosys.log (execution log)

Extracts:
- Total standard cell counts (including submodule hierarchy)
- Sequential flip-flop counts and sequential cell area
- Combinational cell counts (calculated via subtraction with provenance)
- Module chip area and breakdown
- Structural wire and port counts
"""

from __future__ import annotations

import re
from pathlib import Path

from autosilix.metrics.models import (
    CalculationInput,
    MeasurementStatus,
    MetricCategory,
    MetricValue,
)
from autosilix.metrics.parsers.base import BaseReportParser

# Regex for Yosys chip area for top/sub modules
_RE_CHIP_AREA = re.compile(
    r"Chip area for (?:top )?module ['\\]?([^':]+)['\\]?:\s*([0-9.]+)",
    re.MULTILINE,
)

# Regex for sequential area breakdown
_RE_SEQ_AREA = re.compile(
    r"of which used for sequential elements:\s*([0-9.]+)\s*\(([0-9.]+)%\)",
    re.MULTILINE,
)

# Regex for 4-column cell rows in Yosys stat tables:
# Count_w_submod  Area_w_submod  Local_count  Local_area  Item_name
_RE_4COL_ROW = re.compile(
    r"^\s*(\d+)\s+([0-9.E+-]+|-)\s+(\d+|-)\s+([0-9.E+-]+|-)\s+(\S+)\s*$",
    re.MULTILINE,
)

# Regex for 2-column cell rows in flat Yosys stat tables:
# Item_name  Count
_RE_2COL_ROW = re.compile(
    r"^\s*([a-zA-Z0-9_]+)\s+(\d+)\s*$",
    re.MULTILINE,
)

# Regex for simple total cells in flat stat output:
_RE_FLAT_NUM_CELLS = re.compile(
    r"Number of cells:\s*(\d+)",
    re.MULTILINE,
)

# Standard cell sequential flip-flop patterns
_SEQUENTIAL_PATTERNS = (
    "dfxtp",
    "edfxtp",
    "dff",
    "dlatch",
    "dfbbp",
    "dfstp",
    "edfxbp",
)


def is_sequential_cell(cell_name: str) -> bool:
    """Return True if cell_name is a recognized sequential standard cell."""
    name_lower = cell_name.lower()
    return any(pat in name_lower for pat in _SEQUENTIAL_PATTERNS)


class YosysLogParser(BaseReportParser):
    """Parser for Yosys synthesis logs and statistics reports.

    Pinned to OpenROAD-flow-scripts reference commit: 64939f3717ad7c694199ba04cb98924b98022868.
    """

    PARSER_NAME: str = "autosilix.parsers.synthesis.yosys"
    PARSER_VERSION: str = "1.0.0"

    def can_parse(self, file_path: Path) -> bool:
        """Return True if this parser handles the given file."""
        name = file_path.name.lower()
        if name in ("synth_stat.txt", "1_2_yosys.log"):
            return True
        if name.endswith(".stat") or name.endswith(".rpt"):
            return True
        if "yosys" in name and name.endswith(".log"):
            return True
        if "stat" in name and (name.endswith(".txt") or name.endswith(".log")):
            return True
        return False

    def parse(
        self,
        file_path: Path,
        stage: str = "synthesis",
        relative_to: Path | None = None,
    ) -> list[MetricValue]:
        """Extract structured MetricValue objects from Yosys statistics reports."""
        file_path = Path(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"Yosys statistics report not found: {file_path}")

        sha256 = self.compute_sha256(file_path)
        source_file_str = self.resolve_source_path(file_path, relative_to)

        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            raise ValueError(f"Failed to read Yosys report '{file_path}': {e}") from e

        if not content.strip():
            raise ValueError(f"Yosys statistics report is empty: {file_path}")

        # Check whether this report contains a recognized Yosys header or statistics section
        has_stats_header = (
            "Printing statistics" in content
            or "=== " in content
            or "Chip area for" in content
            or "Number of cells" in content
            or bool(re.search(r"^Yosys \d+\.", content, re.MULTILINE))
        )
        if not has_stats_header:
            raise ValueError(
                f"Unrecognized Yosys report format: missing statistics section in '{file_path}'"
            )

        # Handle ORFS 1_2_yosys.log where stats are redirected to synth_stat.txt
        has_inline_tables = "=== " in content or "Chip area for" in content or "Number of cells:" in content
        if not has_inline_tables:
            reason = (
                f"Yosys execution log '{file_path.name}' contains no inline statistics table; "
                "statistics are redirected to synth_stat.txt in the ORFS flow."
            )
            return [
                MetricValue.create_unavailable(
                    name="stdcell_count",
                    category=MetricCategory.AREA,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    description="Synthesis standard cell count from Yosys",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                ),
                MetricValue.create_unavailable(
                    name="sequential_cell_count",
                    category=MetricCategory.AREA,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    description="Synthesis sequential flip-flop count from Yosys",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                ),
                MetricValue.create_unavailable(
                    name="combinational_cell_count",
                    category=MetricCategory.AREA,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    description="Synthesis combinational cell count from Yosys",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                ),
                MetricValue.create_unavailable(
                    name="yosys_chip_area",
                    category=MetricCategory.AREA,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    description="Synthesis chip area from Yosys",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                ),
            ]

        # Parse inline statistics table
        return self._parse_statistics_content(
            content=content,
            file_path=file_path,
            source_file_str=source_file_str,
            sha256=sha256,
            stage=stage,
        )

    def _parse_statistics_content(
        self,
        content: str,
        file_path: Path,
        source_file_str: str,
        sha256: str,
        stage: str,
    ) -> list[MetricValue]:
        metrics: list[MetricValue] = []

        # 1. Extract Chip Area and Sequential Area
        # Find all Chip area matches
        chip_area_matches = list(_RE_CHIP_AREA.finditer(content))

        top_chip_area: float | None = None
        top_seq_area: float | None = None
        top_module_name: str | None = None
        is_ambiguous_top: bool = False

        if chip_area_matches:
            # Prefer top module match if explicitly tagged with "top module"
            top_match = None
            for m in reversed(chip_area_matches):
                full_line = content[m.start() : m.end()]
                if "top module" in full_line:
                    top_match = m
                    break
            if top_match is None:
                if len(chip_area_matches) == 1:
                    top_match = chip_area_matches[0]
                else:
                    is_ambiguous_top = True

            if top_match is not None:
                top_module_name = top_match.group(1).lstrip("\\")
                try:
                    top_chip_area = float(top_match.group(2))
                except (ValueError, TypeError, OverflowError):
                    top_chip_area = None

                # R4: Scope sequential area extraction strictly to top_match's text block
                sub_content = content[top_match.end() :]
                next_boundary = re.search(r"(?:^===|\s*Chip area for )", sub_content, re.MULTILINE)
                block_end = next_boundary.start() if next_boundary else len(sub_content)
                block_text = sub_content[:block_end]

                m_seq = _RE_SEQ_AREA.search(block_text)
                if m_seq:
                    try:
                        top_seq_area = float(m_seq.group(1))
                    except (ValueError, TypeError, OverflowError):
                        top_seq_area = None

        if top_chip_area is not None:
            metrics.append(
                MetricValue(
                    name="yosys_chip_area",
                    category=MetricCategory.AREA,
                    value=round(top_chip_area, 4),
                    unit="um^2",
                    status=MeasurementStatus.TOOL_REPORTED,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key="Chip area for top module",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=top_chip_area,
                    raw_unit="um^2",
                    description=f"Synthesis chip area for module '{top_module_name}' from Yosys tech mapping",
                )
            )
        else:
            reason = (
                "Ambiguous top module: multiple modules present in Yosys report but no designated top module found."
                if is_ambiguous_top
                else "Could not extract chip area from Yosys report."
            )
            metrics.append(
                MetricValue.create_unavailable(
                    name="yosys_chip_area",
                    category=MetricCategory.AREA,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )

        if top_seq_area is not None:
            metrics.append(
                MetricValue(
                    name="yosys_sequential_area",
                    category=MetricCategory.AREA,
                    value=round(top_seq_area, 4),
                    unit="um^2",
                    status=MeasurementStatus.TOOL_REPORTED,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key="of which used for sequential elements",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=top_seq_area,
                    raw_unit="um^2",
                    description="Synthesis sequential element area from Yosys",
                )
            )

        if top_chip_area is not None and top_seq_area is not None:
            comb_area = round(top_chip_area - top_seq_area, 4)
            metrics.append(
                MetricValue(
                    name="yosys_combinational_area",
                    category=MetricCategory.AREA,
                    value=comb_area,
                    unit="um^2",
                    status=MeasurementStatus.TOOL_REPORTED,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    source_key="Chip area - sequential area",
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                    raw_value=comb_area,
                    raw_unit="um^2",
                    description="Synthesis combinational area from Yosys tech mapping",
                )
            )

        # 2. Extract Cell Counts (avoiding double-counting across hierarchy)
        # Check if "=== design hierarchy ===" section is present
        hierarchy_idx = content.find("=== design hierarchy ===")
        target_section: str
        is_ambiguous_cells: bool = False

        if hierarchy_idx != -1:
            target_section = content[hierarchy_idx:]
        else:
            # R2: Hierarchy summary is absent.
            # Select explicitly identified top-module statistics block if known.
            top_mod_sec = None
            if top_module_name:
                top_mod_sec = re.search(
                    rf"^===\s*\\?{re.escape(top_module_name)}\s*===$", content, re.MULTILINE
                )

            if top_mod_sec:
                # Section starts at top_mod_sec.start() and ends at next "=== " or EOF
                next_section = re.search(r"^=== ", content[top_mod_sec.end() :], re.MULTILINE)
                if next_section:
                    target_section = content[top_mod_sec.start() : top_mod_sec.end() + next_section.start()]
                else:
                    target_section = content[top_mod_sec.start() :]
            else:
                module_sections = list(re.finditer(r"^=== (.*?) ===$", content, re.MULTILINE))
                if len(module_sections) == 1:
                    target_section = content[module_sections[0].start() :]
                elif len(module_sections) == 0:
                    target_section = content
                else:
                    # Multiple modules present, no hierarchy section, and designated top module not identified
                    is_ambiguous_cells = True
                    target_section = ""

        total_cells: int | None = None
        seq_cell_count: int = 0

        # Attempt 1: 4-column table parsing (ORFS hierarchical format)
        # R3: Restrict scanning strictly to inside the cell table
        in_cell_table = False
        for line in target_section.splitlines():
            line_str = line.strip()
            if not line_str:
                continue

            parts = line_str.split()
            # Check for total cells row: e.g. "222 2.31E+03 120 1.62E+03 cells"
            if len(parts) >= 2 and parts[-1] == "cells":
                try:
                    total_cells = int(parts[0])
                except (ValueError, TypeError, OverflowError):
                    pass
                in_cell_table = True
                continue

            # Stop scanning cells at submodules, Chip area, or section header
            if (
                (len(parts) >= 2 and parts[-1] == "submodules")
                or line_str.startswith("Chip area")
                or line_str.startswith("===")
            ):
                in_cell_table = False
                continue

            # Only scan individual cell rows if inside the cell table
            if in_cell_table:
                m4 = _RE_4COL_ROW.match(line)
                if m4:
                    try:
                        count_w_submod = int(m4.group(1))
                    except (ValueError, TypeError, OverflowError):
                        continue
                    item_name = m4.group(5)
                    # Ignore non-cell structural items
                    if item_name in ("wires", "wire", "bits", "ports", "memories", "processes", "cells", "submodules"):
                        continue
                    if is_sequential_cell(item_name):
                        seq_cell_count += count_w_submod

        # Attempt 2: 2-column flat table format (simple Yosys stat output)
        if total_cells is None and not is_ambiguous_cells:
            in_flat_cells = False
            for line in target_section.splitlines():
                line_str = line.strip()
                if not line_str:
                    continue

                m_flat = _RE_FLAT_NUM_CELLS.search(line_str)
                if m_flat:
                    try:
                        total_cells = int(m_flat.group(1))
                    except (ValueError, TypeError, OverflowError):
                        pass
                    in_flat_cells = True
                    continue

                if line_str.startswith("Chip area") or line_str.startswith("==="):
                    in_flat_cells = False
                    continue

                if in_flat_cells:
                    m2 = _RE_2COL_ROW.match(line)
                    if m2:
                        c_name = m2.group(1)
                        try:
                            c_cnt = int(m2.group(2))
                        except (ValueError, TypeError, OverflowError):
                            continue
                        if is_sequential_cell(c_name):
                            seq_cell_count += c_cnt

        # Emit cell counts
        if total_cells is not None:
            metric_total = MetricValue(
                name="stdcell_count",
                category=MetricCategory.AREA,
                value=total_cells,
                unit="count",
                status=MeasurementStatus.TOOL_REPORTED,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                source_key="cells (count including submodules)",
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
                raw_value=total_cells,
                raw_unit="count",
                description="Total standard cell count from Yosys tech mapping (including submodules)",
            )
            metrics.append(metric_total)

            metric_seq = MetricValue(
                name="sequential_cell_count",
                category=MetricCategory.AREA,
                value=seq_cell_count,
                unit="count",
                status=MeasurementStatus.TOOL_REPORTED,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                source_key="sequential flip-flops (count including submodules)",
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
                raw_value=seq_cell_count,
                raw_unit="count",
                description="Sequential flip-flop cell count from Yosys tech mapping",
            )
            metrics.append(metric_seq)

            # Combinational cell count is calculated deterministically
            comb_cells = total_cells - seq_cell_count
            input_total = CalculationInput(
                name="stdcell_count",
                value=total_cells,
                unit="count",
                source_metric="stdcell_count",
                source_file=source_file_str,
                source_file_sha256=sha256,
                stage=stage,
            )
            input_seq = CalculationInput(
                name="sequential_cell_count",
                value=seq_cell_count,
                unit="count",
                source_metric="sequential_cell_count",
                source_file=source_file_str,
                source_file_sha256=sha256,
                stage=stage,
            )

            metric_comb = MetricValue(
                name="combinational_cell_count",
                category=MetricCategory.AREA,
                value=comb_cells,
                unit="count",
                status=MeasurementStatus.CALCULATED,
                stage=stage,
                source_file=source_file_str,
                source_file_sha256=sha256,
                calculation_formula="stdcell_count - sequential_cell_count",
                calculation_method="cell_count_subtraction_v1.0",
                calculation_inputs=[input_total, input_seq],
                parser_identity=self.PARSER_NAME,
                parser_version=self.PARSER_VERSION,
                description="Combinational cell count computed from total and sequential cells",
            )
            metrics.append(metric_comb)
        else:
            reason = (
                "Ambiguous top module: multiple modules present in Yosys report but no design hierarchy or designated top module section found."
                if is_ambiguous_cells
                else "Could not determine total cell count from Yosys statistics table."
            )
            metrics.append(
                MetricValue.create_unavailable(
                    name="stdcell_count",
                    category=MetricCategory.AREA,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
            metrics.append(
                MetricValue.create_unavailable(
                    name="sequential_cell_count",
                    category=MetricCategory.AREA,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )
            metrics.append(
                MetricValue.create_unavailable(
                    name="combinational_cell_count",
                    category=MetricCategory.AREA,
                    stage=stage,
                    source_file=source_file_str,
                    source_file_sha256=sha256,
                    reason=reason,
                    parser_identity=self.PARSER_NAME,
                    parser_version=self.PARSER_VERSION,
                )
            )

        return metrics


# Convenient alias for explicit semantics
YosysStatParser = YosysLogParser
