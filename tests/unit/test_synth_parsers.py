"""Unit tests for M1.4b synthesis parsers and area extraction.

Tests genuine M1.3c deliverables and synthetic edge cases for:
- OrfsSynthJsonParser (OpenROAD 1_synth.json)
- YosysLogParser / YosysStatParser (Yosys synth_stat.txt and 1_2_yosys.log)
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from autosilix.metrics.models import (
    MeasurementStatus,
    MetricCategory,
    MetricValue,
)
from autosilix.metrics.parsers import (
    BaseReportParser,
    OrfsSynthJsonParser,
    YosysLogParser,
    YosysStatParser,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "metrics"
GENUINE_DIR = FIXTURES_DIR / "m1_3c_synth"
SYNTHETIC_DIR = FIXTURES_DIR / "synthetic"

# Expected genuine M1.3c cryptographic hashes
GENUINE_JSON_SHA256 = "897e5bb3a4be24c642115b3dbdff1fee4f44dfb29954473157f4738ffe5e726e"
GENUINE_LOG_SHA256 = "0aeabe585cfadd33d15456a3099a50aed613ce8ae2b86c76aa69a38efb978f8b"
GENUINE_STAT_SHA256 = "1c7473f3496f00e3bd2353e125a4d5cb1179287e343f5f4a11f5227d9210a750"


# =============================================================================
# 1. BaseReportParser Interface & SHA-256 Tests
# =============================================================================


def test_base_parser_sha256_computation():
    """Verify BaseReportParser computes accurate SHA-256 hex digests."""
    json_path = GENUINE_DIR / "1_synth.json"
    computed_hash = BaseReportParser.compute_sha256(json_path)
    assert computed_hash == GENUINE_JSON_SHA256
    assert len(computed_hash) == 64

    # Nonexistent file raises FileNotFoundError
    with pytest.raises(FileNotFoundError):
        BaseReportParser.compute_sha256(Path("does_not_exist_file.txt"))


def test_base_parser_resolve_source_path():
    """Verify source path resolution with and without relative_to."""
    p = Path("C:/project/reports/synth.json")
    # Without relative_to
    assert BaseReportParser.resolve_source_path(p) == p.as_posix()

    # With relative_to
    base = Path("C:/project")
    resolved = BaseReportParser.resolve_source_path(p, relative_to=base)
    assert resolved == "reports/synth.json"


# =============================================================================
# 2. OrfsSynthJsonParser Genuine M1.3c Extraction
# =============================================================================


def test_genuine_openroad_json_parsing():
    """Verify exact metric extraction from genuine M1.3c 1_synth.json."""
    parser = OrfsSynthJsonParser()
    json_path = GENUINE_DIR / "1_synth.json"
    assert parser.can_parse(json_path) is True

    metrics = parser.parse(json_path, stage="synthesis")
    metric_map = {m.name: m for m in metrics}

    # 1. Standard cell area
    m_stdcell_area = metric_map["stdcell_area"]
    assert m_stdcell_area.category == MetricCategory.AREA
    assert m_stdcell_area.value == 2313.47
    assert m_stdcell_area.unit == "um^2"
    assert m_stdcell_area.status == MeasurementStatus.TOOL_REPORTED
    assert m_stdcell_area.source_file_sha256 == GENUINE_JSON_SHA256
    assert m_stdcell_area.parser_identity == "autosilix.parsers.synthesis.openroad_json"
    assert m_stdcell_area.parser_version == "1.0.0"
    assert m_stdcell_area.source_key == "synth__design__instance__area__stdcell"

    # 2. Standard cell count
    m_stdcell_count = metric_map["stdcell_count"]
    assert m_stdcell_count.category == MetricCategory.AREA
    assert m_stdcell_count.value == 222
    assert m_stdcell_count.unit == "count"
    assert m_stdcell_count.status == MeasurementStatus.TOOL_REPORTED
    assert m_stdcell_count.source_file_sha256 == GENUINE_JSON_SHA256

    # 3. Total instance area and count
    assert metric_map["instance_area"].value == 2313.47
    assert metric_map["instance_count"].value == 222

    # 4. Net count and I/O port count
    m_nets = metric_map["net_count"]
    assert m_nets.category == MetricCategory.PHYSICAL
    assert m_nets.value == 258
    assert m_nets.unit == "count"

    m_io = metric_map["io_port_count"]
    assert m_io.category == MetricCategory.PHYSICAL
    assert m_io.value == 54
    assert m_io.unit == "count"

    # 5. Macros (0 count and 0 area)
    assert metric_map["macro_count"].value == 0
    assert metric_map["macro_area"].value == 0.0

    # 6. Die and core area are not established at synthesis -> UNAVAILABLE
    m_die = metric_map["die_area"]
    assert m_die.status == MeasurementStatus.UNAVAILABLE
    assert m_die.value is None
    assert "not established at synthesis" in (m_die.notes or "")

    m_core = metric_map["core_area"]
    assert m_core.status == MeasurementStatus.UNAVAILABLE
    assert m_core.value is None


def test_orfs_json_can_parse_variants():
    """Verify can_parse matching on OpenROAD JSON patterns."""
    parser = OrfsSynthJsonParser()
    assert parser.can_parse(Path("1_synth.json")) is True
    assert parser.can_parse(Path("synth_metrics.json")) is True
    assert parser.can_parse(Path("run_1_synth.json")) is True
    assert parser.can_parse(Path("6_report.json")) is False
    assert parser.can_parse(Path("1_2_yosys.log")) is False


def test_orfs_json_deterministic_repeated_parsing():
    """Verify repeated parsing yields identical results without side effects."""
    parser = OrfsSynthJsonParser()
    json_path = GENUINE_DIR / "1_synth.json"
    res1 = parser.parse(json_path)
    res2 = parser.parse(json_path)

    assert len(res1) == len(res2)
    for m1, m2 in zip(res1, res2, strict=True):
        assert m1.name == m2.name
        assert m1.value == m2.value
        assert m1.status == m2.status
        assert m1.unit == m2.unit
        assert m1.source_file_sha256 == m2.source_file_sha256


# =============================================================================
# 3. YosysLogParser & YosysStatParser Genuine M1.3c Extraction
# =============================================================================


def test_genuine_yosys_stat_parsing():
    """Verify exact metric extraction from genuine M1.3c synth_stat.txt."""
    parser = YosysStatParser()
    stat_path = GENUINE_DIR / "synth_stat.txt"
    assert parser.can_parse(stat_path) is True

    metrics = parser.parse(stat_path, stage="synthesis")
    metric_map = {m.name: m for m in metrics}

    # 1. Total standard cell count (from design hierarchy section, including submodules)
    m_cells = metric_map["stdcell_count"]
    assert m_cells.value == 222
    assert m_cells.unit == "count"
    assert m_cells.status == MeasurementStatus.TOOL_REPORTED
    assert m_cells.source_file_sha256 == GENUINE_STAT_SHA256
    assert m_cells.parser_identity == "autosilix.parsers.synthesis.yosys"

    # 2. Sequential cell count (sum of dfxtp_1=3 and edfxtp_1=32)
    m_seq = metric_map["sequential_cell_count"]
    assert m_seq.value == 35
    assert m_seq.unit == "count"
    assert m_seq.status == MeasurementStatus.TOOL_REPORTED

    # 3. Combinational cell count (calculated: 222 - 35 = 187)
    m_comb = metric_map["combinational_cell_count"]
    assert m_comb.value == 187
    assert m_comb.unit == "count"
    assert m_comb.status == MeasurementStatus.CALCULATED
    assert m_comb.calculation_formula == "stdcell_count - sequential_cell_count"
    assert m_comb.calculation_method == "cell_count_subtraction_v1.0"
    assert isinstance(m_comb.calculation_inputs, tuple)
    assert len(m_comb.calculation_inputs) == 2
    assert m_comb.calculation_inputs[0].name == "stdcell_count"
    assert m_comb.calculation_inputs[0].value == 222
    assert m_comb.calculation_inputs[1].name == "sequential_cell_count"
    assert m_comb.calculation_inputs[1].value == 35

    # 4. Physical chip area from Yosys liberty mapping
    m_chip_area = metric_map["yosys_chip_area"]
    assert m_chip_area.value == pytest.approx(2313.4688, rel=1e-4)
    assert m_chip_area.unit == "um^2"
    assert m_chip_area.status == MeasurementStatus.TOOL_REPORTED

    # 5. Sequential area
    m_seq_area = metric_map["yosys_sequential_area"]
    assert m_seq_area.value == pytest.approx(1020.9792, rel=1e-4)
    assert m_seq_area.unit == "um^2"
    assert m_seq_area.status == MeasurementStatus.TOOL_REPORTED

    # 6. Combinational area
    m_comb_area = metric_map["yosys_combinational_area"]
    assert m_comb_area.value == pytest.approx(1292.4896, rel=1e-4)
    assert m_comb_area.unit == "um^2"
    assert m_comb_area.status == MeasurementStatus.TOOL_REPORTED


def test_genuine_yosys_log_without_inline_tables():
    """Verify YosysLogParser handles 1_2_yosys.log where statistics were redirected."""
    parser = YosysLogParser()
    log_path = GENUINE_DIR / "1_2_yosys.log"
    assert parser.can_parse(log_path) is True

    metrics = parser.parse(log_path, stage="synthesis")
    metric_map = {m.name: m for m in metrics}

    # When stats are redirected to synth_stat.txt, log emits UNAVAILABLE with clear diagnosis
    assert metric_map["stdcell_count"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["stdcell_count"].value is None
    assert "redirected to synth_stat.txt" in (metric_map["stdcell_count"].notes or "")

    assert metric_map["sequential_cell_count"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["sequential_cell_count"].value is None

    assert metric_map["combinational_cell_count"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["combinational_cell_count"].value is None

    assert metric_map["yosys_chip_area"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["yosys_chip_area"].value is None


def test_yosys_log_hierarchy_no_double_counting():
    """Verify parser extracts 222 total cells without summing unused architectures."""
    parser = YosysStatParser()
    stat_path = GENUINE_DIR / "synth_stat.txt"
    metrics = parser.parse(stat_path)
    metric_map = {m.name: m for m in metrics}

    # Genuine GCD has 222 cells. An erroneous sum across all modules would yield > 500.
    assert metric_map["stdcell_count"].value == 222
    assert metric_map["sequential_cell_count"].value == 35
    assert metric_map["combinational_cell_count"].value == 187


# =============================================================================
# 4. Synthetic Edge-Case & Error-Handling Tests
# =============================================================================


def test_missing_report_raises_filenotfound():
    """Verify both parsers raise FileNotFoundError on missing files."""
    json_parser = OrfsSynthJsonParser()
    yosys_parser = YosysLogParser()

    with pytest.raises(FileNotFoundError, match="not found"):
        json_parser.parse(Path("missing_file.json"))

    with pytest.raises(FileNotFoundError, match="not found"):
        yosys_parser.parse(Path("missing_file.txt"))


def test_malformed_json_raises_valueerror():
    """Verify OrfsSynthJsonParser raises ValueError on malformed JSON syntax."""
    parser = OrfsSynthJsonParser()
    with pytest.raises(ValueError, match="Malformed JSON"):
        parser.parse(SYNTHETIC_DIR / "malformed.json")


def test_unsupported_json_type_raises_valueerror():
    """Verify OrfsSynthJsonParser raises ValueError when JSON root is not an object."""
    parser = OrfsSynthJsonParser()
    with pytest.raises(ValueError, match="expected JSON object"):
        parser.parse(SYNTHETIC_DIR / "unsupported_type.json")


def test_empty_json_raises_valueerror():
    """Verify OrfsSynthJsonParser raises ValueError when JSON dictionary is empty."""
    parser = OrfsSynthJsonParser()
    with pytest.raises(ValueError, match="Unsupported or empty"):
        parser.parse(SYNTHETIC_DIR / "empty.json")


def test_missing_fields_json_emits_unavailable():
    """Verify OrfsSynthJsonParser emits UNAVAILABLE for missing metric fields."""
    parser = OrfsSynthJsonParser()
    metrics = parser.parse(SYNTHETIC_DIR / "missing_fields.json")
    metric_map = {m.name: m for m in metrics}

    # io_port_count was present in the JSON
    assert metric_map["io_port_count"].value == 54
    assert metric_map["io_port_count"].status == MeasurementStatus.TOOL_REPORTED

    # stdcell_area and stdcell_count were absent
    assert metric_map["stdcell_area"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["stdcell_area"].value is None
    assert "not found" in (metric_map["stdcell_area"].notes or "")

    assert metric_map["stdcell_count"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["stdcell_count"].value is None


def test_string_numbers_coerced_correctly():
    """Verify OrfsSynthJsonParser coerces string-encoded numbers to proper types."""
    parser = OrfsSynthJsonParser()
    metrics = parser.parse(SYNTHETIC_DIR / "string_numbers.json")
    metric_map = {m.name: m for m in metrics}

    assert metric_map["stdcell_area"].value == 2313.47
    assert isinstance(metric_map["stdcell_area"].value, float)

    assert metric_map["stdcell_count"].value == 222
    assert isinstance(metric_map["stdcell_count"].value, int)

    assert metric_map["io_port_count"].value == 54
    assert isinstance(metric_map["io_port_count"].value, int)


def test_empty_yosys_stat_raises_valueerror():
    """Verify YosysLogParser raises ValueError on empty stat file."""
    parser = YosysLogParser()
    with pytest.raises(ValueError, match="is empty"):
        parser.parse(SYNTHETIC_DIR / "empty_stat.txt")


def test_malformed_yosys_stat_raises_valueerror():
    """Verify YosysLogParser raises ValueError when file lacks statistics headers."""
    parser = YosysLogParser()
    with pytest.raises(ValueError, match="Unrecognized Yosys report format"):
        parser.parse(SYNTHETIC_DIR / "malformed_stat.txt")


def test_synthetic_flat_yosys_stat_parsing():
    """Verify YosysLogParser handles flat designs without submodule hierarchy."""
    parser = YosysLogParser()
    flat_path = SYNTHETIC_DIR / "flat_synth_stat.txt"
    metrics = parser.parse(flat_path)
    metric_map = {m.name: m for m in metrics}

    assert metric_map["stdcell_count"].value == 50
    assert metric_map["sequential_cell_count"].value == 10
    assert metric_map["combinational_cell_count"].value == 40
    assert metric_map["yosys_chip_area"].value == 350.5
    assert metric_map["yosys_sequential_area"].value == 120.0
    assert metric_map["yosys_combinational_area"].value == pytest.approx(230.5, rel=1e-4)


# =============================================================================
# 5. Serialization & Provenance Immutability Verification
# =============================================================================


def test_extracted_metrics_json_serialization_roundtrip():
    """Verify MetricValue objects produced by parsers serialize and round-trip via JSON."""
    parser = OrfsSynthJsonParser()
    metrics = parser.parse(GENUINE_DIR / "1_synth.json")

    for m in metrics:
        d = m.to_dict()
        assert isinstance(d, dict)
        assert d["name"] == m.name
        assert d["status"] == m.status.value

        # Roundtrip JSON string
        json_str = json.dumps(d)
        restored = MetricValue.from_dict(json.loads(json_str))
        assert restored.name == m.name
        assert restored.value == m.value
        assert restored.status == m.status
        assert restored.unit == m.unit
        assert restored.source_file_sha256 == m.source_file_sha256


# =============================================================================
# 6. Targeted Remediation Tests (R1 - R4: F-01 to F-04)
# =============================================================================


def test_json_numeric_overflow_and_non_finite_rejected():
    """Verify R1 (F-01/F-05): Infinity, NaN, booleans, and overflow are marked INVALID without crashing."""
    parser = OrfsSynthJsonParser()
    json_path = SYNTHETIC_DIR / "nan_inf_overflow.json"
    metrics = parser.parse(json_path)
    metric_map = {m.name: m for m in metrics}

    # 1. Integer conversion from Infinity raises OverflowError -> caught and marked INVALID
    m_stdcell_count = metric_map["stdcell_count"]
    assert m_stdcell_count.status == MeasurementStatus.INVALID
    assert m_stdcell_count.value is None
    assert "FAILED: invalid numeric value" in (m_stdcell_count.validation_status or "")

    # 2. Float conversion of NaN -> rejected as non-finite -> marked INVALID
    m_stdcell_area = metric_map["stdcell_area"]
    assert m_stdcell_area.status == MeasurementStatus.INVALID
    assert m_stdcell_area.value is None
    assert "Non-finite numeric value" in (m_stdcell_area.notes or "")

    # 3. Integer conversion of -Infinity -> caught and marked INVALID
    m_nets = metric_map["net_count"]
    assert m_nets.status == MeasurementStatus.INVALID
    assert m_nets.value is None

    # 4. Boolean values for integer/float metrics -> rejected as boolean -> marked INVALID
    m_io = metric_map["io_port_count"]
    assert m_io.status == MeasurementStatus.INVALID
    assert m_io.value is None
    assert "boolean" in (m_io.notes or "")

    m_macros = metric_map["macro_count"]
    assert m_macros.status == MeasurementStatus.INVALID
    assert m_macros.value is None

    # 5. Non-numeric string -> marked INVALID
    m_macro_area = metric_map["macro_area"]
    assert m_macro_area.status == MeasurementStatus.INVALID
    assert m_macro_area.value is None

    # 6. Die/Core area non-finite and booleans -> marked INVALID
    m_die = metric_map["die_area"]
    assert m_die.status == MeasurementStatus.INVALID
    assert m_die.value is None

    m_core = metric_map["core_area"]
    assert m_core.status == MeasurementStatus.INVALID
    assert m_core.value is None


def test_json_oversized_string_integer_overflow(tmp_path):
    """Verify R1 (F-01): Extremely oversized numbers convert to INVALID gracefully."""
    parser = OrfsSynthJsonParser()
    oversized_file = tmp_path / "oversized.json"
    oversized_file.write_text(
        json.dumps({
            "synth__design__instance__count__stdcell": "1e99999",
            "synth__design__instance__area__stdcell": "1e99999",
            "synth__design__nets": 10,
        }),
        encoding="utf-8",
    )
    metrics = parser.parse(oversized_file)
    metric_map = {m.name: m for m in metrics}

    # stdcell_count attempted int("1e99999") -> ValueError
    assert metric_map["stdcell_count"].status == MeasurementStatus.INVALID
    # stdcell_area attempted float("1e99999") -> OverflowError or inf -> INVALID
    assert metric_map["stdcell_area"].status == MeasurementStatus.INVALID
    # nets was valid
    assert metric_map["net_count"].value == 10
    assert metric_map["net_count"].status == MeasurementStatus.TOOL_REPORTED


def test_yosys_multi_module_top_selection():
    """Verify R2 (F-02): Multi-module report without hierarchy summary selects top module block."""
    parser = YosysLogParser()
    report_path = SYNTHETIC_DIR / "multi_module_stat.txt"
    metrics = parser.parse(report_path)
    metric_map = {m.name: m for m in metrics}

    # Must select my_top (100 cells), NOT trailing sub_helper (10 cells)
    assert metric_map["stdcell_count"].value == 100
    assert metric_map["stdcell_count"].status == MeasurementStatus.TOOL_REPORTED

    # Sequential cells from my_top: 20
    assert metric_map["sequential_cell_count"].value == 20
    assert metric_map["sequential_cell_count"].status == MeasurementStatus.TOOL_REPORTED

    # Combinational cells calculated: 100 - 20 = 80
    assert metric_map["combinational_cell_count"].value == 80
    assert metric_map["combinational_cell_count"].status == MeasurementStatus.CALCULATED

    # Chip area from my_top: 1000.0, NOT sub_helper (100.0)
    assert metric_map["yosys_chip_area"].value == 1000.0

    # Sequential area from my_top: 400.0 (R4 verified)
    assert metric_map["yosys_sequential_area"].value == 400.0

    # Combinational area: 1000.0 - 400.0 = 600.0
    assert metric_map["yosys_combinational_area"].value == 600.0


def test_yosys_submodule_with_sequential_name_not_counted_as_cell():
    """Verify R3 (F-03): Submodules named with sequential patterns are not falsely parsed as cells."""
    parser = YosysLogParser()
    stat_path = SYNTHETIC_DIR / "submod_dff_stat.txt"
    metrics = parser.parse(stat_path)
    metric_map = {m.name: m for m in metrics}

    # submod_dff_reg contains 'dff' but is a submodule, NOT a cell instance
    # Total cells: 20
    assert metric_map["stdcell_count"].value == 20
    # Sequential cells: only dfxtp_1 (10), NOT 20
    assert metric_map["sequential_cell_count"].value == 10
    # Combinational cells: 20 - 10 = 10
    assert metric_map["combinational_cell_count"].value == 10


def test_yosys_ambiguous_modules_emits_unavailable():
    """Verify R2 (F-02): Ambiguous multi-module report without designated top module emits UNAVAILABLE."""
    parser = YosysLogParser()
    stat_path = SYNTHETIC_DIR / "ambiguous_modules_stat.txt"
    metrics = parser.parse(stat_path)
    metric_map = {m.name: m for m in metrics}

    assert metric_map["stdcell_count"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["stdcell_count"].value is None
    assert "Ambiguous top module" in (metric_map["stdcell_count"].notes or "")

    assert metric_map["sequential_cell_count"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["combinational_cell_count"].status == MeasurementStatus.UNAVAILABLE
    assert metric_map["yosys_chip_area"].status == MeasurementStatus.UNAVAILABLE
