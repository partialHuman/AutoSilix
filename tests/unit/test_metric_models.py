"""Unit tests for M1.4a metrics schema, data models, calculation provenance, and SHA-256 validation."""

import json
from dataclasses import FrozenInstanceError

import pytest

from autosilix.metrics import (
    CalculationInput,
    MeasurementStatus,
    MetricCategory,
    MetricRecord,
    MetricsExtractor,
    MetricValue,
    RunMetricsManifest,
    compute_effective_fmax,
)
from autosilix.metrics.models import validate_sha256_hash

VALID_HASH_A = "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
VALID_HASH_B = "1234567890ABCDEF1234567890ABCDEF1234567890ABCDEF1234567890ABCDEF"


# =============================================================================
# 1. Enum Tests
# =============================================================================


def test_measurement_status_enum():
    """Verify all 6 approved measurement status tiers and string subclassing."""
    expected = {
        "MEASURED",
        "TOOL_REPORTED",
        "CALCULATED",
        "ESTIMATED",
        "UNAVAILABLE",
        "INVALID",
    }
    actual = {s.value for s in MeasurementStatus}
    assert actual == expected

    # String subclassing checks
    assert MeasurementStatus.MEASURED == "MEASURED"
    assert MeasurementStatus.UNAVAILABLE == "UNAVAILABLE"
    assert isinstance(MeasurementStatus.TOOL_REPORTED, str)


def test_metric_category_enum():
    """Verify all 6 metric category domains and string subclassing."""
    expected = {"timing", "area", "power", "physical", "drc", "flow"}
    actual = {c.value for c in MetricCategory}
    assert actual == expected
    assert MetricCategory.TIMING == "timing"
    assert isinstance(MetricCategory.POWER, str)


# =============================================================================
# 2. MetricValue Creation, Validation, and Invariants
# =============================================================================


def test_metric_value_creation_valid():
    """Verify creation of a valid MetricValue with full metadata."""
    mv = MetricValue(
        name="stdcell_area",
        category=MetricCategory.AREA,
        value=2313.47,
        unit="um^2",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="synthesis",
        source_file="reports/sky130hd/gcd/base/1_synth.json",
        source_file_sha256=VALID_HASH_A,
        source_key="synth__design__instance__area__stdcell",
        raw_value=2313.47,
        raw_unit="um^2",
        description="Standard cell area post-synthesis",
        notes="Extracted from 1_synth.json",
    )
    assert mv.name == "stdcell_area"
    assert mv.category == MetricCategory.AREA
    assert mv.value == 2313.47
    assert mv.unit == "um^2"
    assert mv.status == MeasurementStatus.TOOL_REPORTED
    assert mv.stage == "synthesis"
    assert mv.source_file == "reports/sky130hd/gcd/base/1_synth.json"
    assert mv.source_file_sha256 == VALID_HASH_A
    assert mv.extraction_timestamp is not None
    assert mv.is_reconstructed is False


def test_metric_value_string_coercion():
    """Verify category and status strings are coerced into enums."""
    mv = MetricValue(
        name="cell_count",
        category="area",  # type: ignore[arg-type]
        value=222,
        status="tool_reported",  # type: ignore[arg-type]
        stage="synthesis",
        source_file="1_synth.json",
    )
    assert mv.category == MetricCategory.AREA
    assert mv.status == MeasurementStatus.TOOL_REPORTED


def test_metric_value_invalid_status_and_category():
    """Verify invalid category or status values raise ValueError."""
    with pytest.raises(ValueError, match="Invalid metric category"):
        MetricValue(
            name="test",
            category="invalid_category",  # type: ignore[arg-type]
            value=1.0,
            status=MeasurementStatus.TOOL_REPORTED,
            stage="stage",
            source_file="file.json",
        )

    with pytest.raises(ValueError, match="Invalid measurement status"):
        MetricValue(
            name="test",
            category=MetricCategory.AREA,
            value=1.0,
            status="NON_EXISTENT_STATUS",  # type: ignore[arg-type]
            stage="stage",
            source_file="file.json",
        )


def test_metric_value_empty_required_fields():
    """Verify empty name, stage, or source_file raises ValueError."""
    with pytest.raises(ValueError, match="Metric name must be a non-empty string"):
        MetricValue(
            name="",
            category=MetricCategory.TIMING,
            value=1.0,
            status=MeasurementStatus.TOOL_REPORTED,
            stage="synth",
            source_file="rpt.json",
        )

    with pytest.raises(ValueError, match="Stage must be a non-empty string"):
        MetricValue(
            name="clk",
            category=MetricCategory.TIMING,
            value=1.0,
            status=MeasurementStatus.TOOL_REPORTED,
            stage="  ",
            source_file="rpt.json",
        )

    with pytest.raises(ValueError, match="requires source evidence"):
        MetricValue(
            name="clk",
            category=MetricCategory.TIMING,
            value=1.0,
            status=MeasurementStatus.TOOL_REPORTED,
            stage="synth",
            source_file="",
        )


# =============================================================================
# 3. Unavailable Metrics Validation Rules & Evidence Requirements
# =============================================================================


def test_unavailable_metric_without_source_file():
    """Requirement: UNAVAILABLE metrics permit source_file=None (do not fabricate 'N/A')."""
    mv = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=None,
        status=MeasurementStatus.UNAVAILABLE,
        stage="synthesis",
        source_file=None,
        notes="Timing analysis not performed at synthesis stage.",
    )
    assert mv.source_file is None
    assert mv.source_file_sha256 is None
    assert mv.value is None
    assert mv.status == MeasurementStatus.UNAVAILABLE


def test_unavailable_metric_without_source_hash():
    """Requirement: UNAVAILABLE metrics permit source_file_sha256=None."""
    mv = MetricValue.create_unavailable(
        name="total_power",
        category=MetricCategory.POWER,
        stage="synthesis",
        reason="Power dissipation is only measured at signoff after routing.",
    )
    assert mv.source_file_sha256 is None
    assert mv.source_file is None
    assert mv.value is None


def test_unavailable_metric_diagnostic_reason_required():
    """Requirement: UNAVAILABLE metrics require a meaningful diagnostic reason."""
    with pytest.raises(ValueError, match="requires a meaningful diagnostic reason"):
        MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=None,
            status=MeasurementStatus.UNAVAILABLE,
            stage="synthesis",
            source_file=None,
            notes=None,
            validation_status=None,
            description=None,
        )

    with pytest.raises(ValueError, match="requires a meaningful diagnostic reason"):
        MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=None,
            status=MeasurementStatus.UNAVAILABLE,
            stage="synthesis",
            source_file=None,
            notes="   ",
        )

    mv_desc = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=None,
        status=MeasurementStatus.UNAVAILABLE,
        stage="synthesis",
        description="WNS not generated in stage 1.",
    )
    assert mv_desc.status == MeasurementStatus.UNAVAILABLE

    mv_vs = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=None,
        status=MeasurementStatus.UNAVAILABLE,
        stage="synthesis",
        validation_status="UNAVAILABLE: Flow halted before routing",
    )
    assert mv_vs.status == MeasurementStatus.UNAVAILABLE


def test_rejection_of_unavailable_with_numeric_values():
    """Invariant: UNAVAILABLE metrics must have value=None and never 0, 0.0, or numbers."""
    with pytest.raises(ValueError, match="UNAVAILABLE must have value=None"):
        MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=0.0,
            status=MeasurementStatus.UNAVAILABLE,
            stage="synthesis",
            notes="Cannot default to zero",
        )

    with pytest.raises(ValueError, match="UNAVAILABLE must have value=None"):
        MetricValue(
            name="wns",
            category=MetricCategory.TIMING,
            value=0,
            status=MeasurementStatus.UNAVAILABLE,
            stage="synthesis",
            notes="Cannot default to zero",
        )

    with pytest.raises(ValueError, match="UNAVAILABLE must have value=None"):
        MetricValue(
            name="power",
            category=MetricCategory.POWER,
            value=12.5,
            status=MeasurementStatus.UNAVAILABLE,
            stage="synthesis",
            notes="Must be None",
        )


def test_rejection_of_available_metrics_without_required_evidence():
    """Requirement: Available metrics (MEASURED, TOOL_REPORTED, ESTIMATED) require source evidence."""
    # TOOL_REPORTED without source_file
    with pytest.raises(ValueError, match="requires source evidence"):
        MetricValue(
            name="stdcell_area",
            category=MetricCategory.AREA,
            value=2313.47,
            status=MeasurementStatus.TOOL_REPORTED,
            stage="synthesis",
            source_file=None,
        )

    with pytest.raises(ValueError, match="requires source evidence"):
        MetricValue(
            name="stdcell_area",
            category=MetricCategory.AREA,
            value=2313.47,
            status=MeasurementStatus.TOOL_REPORTED,
            stage="synthesis",
            source_file="   ",
        )

    # MEASURED without source_file
    with pytest.raises(ValueError, match="requires source evidence"):
        MetricValue(
            name="delay",
            category=MetricCategory.TIMING,
            value=1.5,
            status=MeasurementStatus.MEASURED,
            stage="lab",
            source_file=None,
        )

    # ESTIMATED without source_file
    with pytest.raises(ValueError, match="requires source evidence"):
        MetricValue(
            name="wire_est",
            category=MetricCategory.PHYSICAL,
            value=1000.0,
            status=MeasurementStatus.ESTIMATED,
            stage="floorplan",
            source_file=None,
        )


def test_rejection_of_none_value_for_reported_metrics():
    """Invariant: Active confidence tiers must provide a non-None value."""
    with pytest.raises(ValueError, match="must provide a non-None value"):
        MetricValue(
            name="stdcell_area",
            category=MetricCategory.AREA,
            value=None,
            status=MeasurementStatus.TOOL_REPORTED,
            stage="synthesis",
            source_file="1_synth.json",
        )

    with pytest.raises(ValueError, match="must provide a non-None value"):
        MetricValue(
            name="comb_cells",
            category=MetricCategory.AREA,
            value=None,
            status=MeasurementStatus.CALCULATED,
            stage="synthesis",
            calculation_formula="formula",
            calculation_method="method_v1",
            calculation_inputs=[CalculationInput(name="a", value=1, unit="count")],
        )


def test_unavailable_metric_factory():
    """Verify create_unavailable produces compliant UNAVAILABLE metric with value=None."""
    mv = MetricValue.create_unavailable(
        name="total_power",
        category=MetricCategory.POWER,
        stage="synthesis",
        unit="mW",
        reason="Power analysis requires routed layout and is unavailable at synthesis.",
    )
    assert mv.name == "total_power"
    assert mv.category == MetricCategory.POWER
    assert mv.value is None
    assert mv.unit == "mW"
    assert mv.status == MeasurementStatus.UNAVAILABLE
    assert mv.source_file is None
    assert mv.source_file_sha256 is None
    assert "unavailable at synthesis" in mv.notes


# =============================================================================
# 4. SHA-256 Validation Tests
# =============================================================================


def test_sha256_hash_validation_valid():
    """Verify valid 64-character hexadecimal hashes in lowercase, uppercase, and mixed case."""
    validate_sha256_hash(None)
    validate_sha256_hash("a" * 64)
    validate_sha256_hash("F" * 64)
    validate_sha256_hash(VALID_HASH_A)
    validate_sha256_hash(VALID_HASH_B)

    mv = MetricValue(
        name="area",
        category=MetricCategory.AREA,
        value=100.0,
        status=MeasurementStatus.TOOL_REPORTED,
        stage="synth",
        source_file="report.json",
        source_file_sha256=VALID_HASH_B,
    )
    assert mv.source_file_sha256 == VALID_HASH_B


def test_sha256_hash_validation_invalid_length():
    """Verify hashes with length != 64 are rejected."""
    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters, got length 63"):
        validate_sha256_hash("a" * 63)

    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters, got length 65"):
        validate_sha256_hash("a" * 65)

    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters, got length 32"):
        validate_sha256_hash("a" * 32)

    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters, got length 0"):
        validate_sha256_hash("")

    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters"):
        MetricValue(
            name="area",
            category=MetricCategory.AREA,
            value=100.0,
            status=MeasurementStatus.TOOL_REPORTED,
            stage="synth",
            source_file="report.json",
            source_file_sha256="short_hash",
        )


def test_sha256_hash_validation_invalid_characters():
    """Verify hashes with non-hexadecimal characters are rejected."""
    bad_hash_g = "g" * 64
    with pytest.raises(ValueError, match="contains invalid non-hexadecimal characters"):
        validate_sha256_hash(bad_hash_g)

    bad_hash_sym = ("a" * 63) + "!"
    with pytest.raises(ValueError, match="contains invalid non-hexadecimal characters"):
        validate_sha256_hash(bad_hash_sym)

    bad_hash_space = ("a" * 63) + " "
    with pytest.raises(ValueError, match="contains invalid non-hexadecimal characters"):
        validate_sha256_hash(bad_hash_space)

    with pytest.raises(TypeError, match="must be a string or None"):
        validate_sha256_hash(1234567890)  # type: ignore[arg-type]


def test_manifest_source_hash_validation():
    """Verify RunMetricsManifest validates hashes in source_file_hashes and add_metric."""
    manifest = RunMetricsManifest(
        design_name="gcd",
        run_id="run_1",
        platform="sky130hd",
        stage="finish",
        source_file_hashes={"report.json": VALID_HASH_A},
    )
    assert manifest.source_file_hashes["report.json"] == VALID_HASH_A

    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters"):
        RunMetricsManifest(
            design_name="gcd",
            run_id="run_1",
            platform="sky130hd",
            stage="finish",
            source_file_hashes={"report.json": "malformed_hash"},
        )

    bad_metric = MetricValue(
        name="area",
        category=MetricCategory.AREA,
        value=10.0,
        status=MeasurementStatus.TOOL_REPORTED,
        stage="synth",
        source_file="report.json",
        source_file_sha256=VALID_HASH_A,
    )
    object.__setattr__(bad_metric, "source_file_sha256", "invalid_length_hash")
    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters"):
        manifest.add_metric(bad_metric)

    unavail = MetricValue.create_unavailable(
        name="drc",
        category=MetricCategory.DRC,
        stage="synth",
        reason="DRC not run at synthesis",
    )
    manifest.add_metric(unavail)
    assert "N/A" not in manifest.source_file_hashes
    assert None not in manifest.source_file_hashes


# =============================================================================
# 5. Serialization, Deserialization & Round-Trip
# =============================================================================


def test_serialization_and_deserialization_of_unavailable_metrics():
    """Requirement: UNAVAILABLE metrics serialize with value: null, source_file: null,

    and preserve reason during round-trip deserialization without inventing evidence.
    """
    mv = MetricValue.create_unavailable(
        name="wns",
        category=MetricCategory.TIMING,
        stage="synthesis",
        reason="Static timing analysis not executed in stage 1.",
        unit="ns",
    )
    d = mv.to_dict()
    assert d["name"] == "wns"
    assert d["status"] == "UNAVAILABLE"
    assert d["value"] is None
    assert d["source_file"] is None
    assert d["source_file_sha256"] is None
    assert "Static timing analysis not executed" in d["notes"]

    json_str = json.dumps(d)
    parsed_json = json.loads(json_str)
    assert parsed_json["value"] is None
    assert parsed_json["source_file"] is None
    assert parsed_json["source_file_sha256"] is None

    restored = MetricValue.from_dict(d)
    assert restored.name == "wns"
    assert restored.status == MeasurementStatus.UNAVAILABLE
    assert restored.value is None
    assert restored.source_file is None
    assert restored.source_file_sha256 is None
    assert "Static timing analysis not executed" in restored.notes


def test_metric_value_roundtrip_dict():
    """Verify dictionary serialization and deserialization preserves all fields."""
    original = MetricValue(
        name="total_power",
        category=MetricCategory.POWER,
        value=2.8505,
        unit="mW",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="finish",
        source_file="reports/6_report.json",
        source_file_sha256=VALID_HASH_A,
        source_key="finish__power__total",
        raw_value=0.0028505,
        raw_unit="W",
        description="Total dissipated power",
        notes="Scaled from Watts to mW",
        is_reconstructed=False,
        validation_status="PASSED",
    )
    d = original.to_dict()
    assert d["name"] == "total_power"
    assert d["category"] == "power"
    assert d["status"] == "TOOL_REPORTED"
    assert d["value"] == 2.8505
    assert d["unit"] == "mW"
    assert d["raw_value"] == 0.0028505
    assert d["raw_unit"] == "W"

    restored = MetricValue.from_dict(d)
    assert restored.name == original.name
    assert restored.category == original.category
    assert restored.value == original.value
    assert restored.unit == original.unit
    assert restored.status == original.status
    assert restored.source_file == original.source_file
    assert restored.source_file_sha256 == original.source_file_sha256
    assert restored.raw_value == original.raw_value
    assert restored.raw_unit == original.raw_unit
    assert restored.validation_status == original.validation_status


def test_metric_value_from_legacy_dict():
    """Verify MetricValue.from_dict handles legacy schema dictionaries gracefully."""
    legacy_data = {
        "name": "cell_area",
        "value": 124.50,
        "unit": "um^2",
        "stage": "synthesis",
        "source_file": "reports/synthesis.rpt",
        "parser_version": "1.0.0",
    }
    mv = MetricValue.from_dict(legacy_data)
    assert mv.name == "cell_area"
    assert mv.value == 124.50
    assert mv.unit == "um^2"
    assert mv.status == MeasurementStatus.TOOL_REPORTED
    assert mv.category == MetricCategory.FLOW


def test_metric_value_from_legacy_unavailable_dict():
    """Verify legacy dictionary with value=None defaults to UNAVAILABLE."""
    legacy_data = {
        "name": "wire_length",
        "value": None,
        "unit": "um",
        "stage": "synthesis",
        "source_file": "N/A",
    }
    mv = MetricValue.from_dict(legacy_data)
    assert mv.name == "wire_length"
    assert mv.value is None
    assert mv.status == MeasurementStatus.UNAVAILABLE
    assert mv.notes is not None


# =============================================================================
# 6. Provenance, Historical Reconstruction & Evidence
# =============================================================================


def test_historical_reconstruction_metadata():
    """Verify historical imported metrics are demarcated with is_reconstructed=True."""
    mv = MetricValue(
        name="fmax_effective_mhz",
        category=MetricCategory.TIMING,
        value=346.29,
        unit="MHz",
        status=MeasurementStatus.CALCULATED,
        stage="finish",
        source_file="reports/m0_6/evidence/baseline_2p80_6_report.json",
        calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
        calculation_method="historical_reconstruction_v1.0",
        calculation_inputs=[
            CalculationInput(name="clock_period_ns", value=2.80, unit="ns"),
            CalculationInput(name="wns_ns", value=-0.0877, unit="ns"),
        ],
        is_reconstructed=True,
        notes="Reconstructed from historical M0.6 experiment data; not natively generated.",
    )
    assert mv.is_reconstructed is True
    d = mv.to_dict()
    assert d["is_reconstructed"] is True
    restored = MetricValue.from_dict(d)
    assert restored.is_reconstructed is True
    assert restored.calculation_method == "historical_reconstruction_v1.0"
    assert len(restored.calculation_inputs) == 2


# =============================================================================
# 7. Two Required Clarifications: Fmax Independent Availability & Validation
# =============================================================================


def test_independent_fmax_availability_when_wns_missing():
    """Clarification 1: fmax_reg2reg_mhz is independently available when its source metric

    exists, even if WNS is missing and effective Fmax is UNAVAILABLE.
    """
    fmax_reg2reg = MetricValue.create_fmax_reg2reg(
        value=363.42,
        unit="MHz",
        stage="finish",
        source_file="reports/6_report.json",
        source_key="finish__timing__fmax__clock:core_clock",
    )
    assert fmax_reg2reg.name == "fmax_reg2reg_mhz"
    assert fmax_reg2reg.status == MeasurementStatus.TOOL_REPORTED
    assert fmax_reg2reg.value == 363.42
    assert "Internal register-to-register paths only" in fmax_reg2reg.notes

    fmax_eff = compute_effective_fmax(
        clock_period_ns=2.80,
        wns_ns=None,  # WNS missing
    )
    assert fmax_eff.status == MeasurementStatus.UNAVAILABLE
    assert fmax_eff.value is None
    assert "Missing required timing evidence: wns_ns" in fmax_eff.notes

    manifest = RunMetricsManifest(
        design_name="gcd_sky130hd",
        run_id="run_test_001",
        platform="sky130hd",
        stage="finish",
    )
    manifest.add_metric(fmax_reg2reg)
    manifest.add_metric(fmax_eff)

    assert manifest.get_metric("fmax_reg2reg_mhz").status == MeasurementStatus.TOOL_REPORTED
    assert manifest.get_metric("fmax_reg2reg_mhz").value == 363.42
    assert manifest.get_metric("fmax_effective_mhz").status == MeasurementStatus.UNAVAILABLE
    assert manifest.get_metric("fmax_effective_mhz").value is None


def test_effective_fmax_calculation_valid():
    """Clarification 2 (Valid Calculation): Verify formula T_eff = T_period - WNS,

    F_eff = 1000.0 / T_eff. Retains explicit calculation inputs and context.
    """
    fmax_eff = compute_effective_fmax(
        clock_period_ns=2.80,
        wns_ns=-0.0877,
        clock_name="core_clock",
        corner="typical",
        analysis_scope="signoff",
        stage="finish",
        source_file="reports/6_report.json",
        source_file_sha256=VALID_HASH_A,
    )
    assert fmax_eff.name == "fmax_effective_mhz"
    assert fmax_eff.category == MetricCategory.TIMING
    assert fmax_eff.status == MeasurementStatus.CALCULATED
    assert fmax_eff.unit == "MHz"
    assert fmax_eff.value == pytest.approx(346.2964, rel=1e-4)
    assert fmax_eff.validation_status == "PASSED"
    assert "T_eff=2.8877 ns" in fmax_eff.notes
    assert fmax_eff.calculation_formula == "1000.0 / (clock_period_ns - wns_ns)"
    assert fmax_eff.calculation_method == "sta_effective_fmax_v1.0"
    assert fmax_eff.calculation_inputs is not None
    assert len(fmax_eff.calculation_inputs) == 2

    # Check clock_period input snapshot
    in_clk = fmax_eff.calculation_inputs[0]
    assert in_clk.name == "clock_period_ns"
    assert in_clk.value == 2.80
    assert in_clk.unit == "ns"
    assert in_clk.clock == "core_clock"
    assert in_clk.corner == "typical"
    assert in_clk.analysis_scope == "signoff"

    # Check wns input snapshot
    in_wns = fmax_eff.calculation_inputs[1]
    assert in_wns.name == "wns_ns"
    assert in_wns.value == -0.0877
    assert in_wns.unit == "ns"
    assert in_wns.clock == "core_clock"
    assert in_wns.corner == "typical"
    assert in_wns.analysis_scope == "signoff"
    assert in_wns.source_file_sha256 == VALID_HASH_A


def test_effective_fmax_missing_clock_period():
    """Verify compute_effective_fmax returns UNAVAILABLE when clock_period is missing."""
    fmax_eff = compute_effective_fmax(
        clock_period_ns=None,
        wns_ns=-0.05,
    )
    assert fmax_eff.status == MeasurementStatus.UNAVAILABLE
    assert fmax_eff.value is None
    assert "clock_period_ns" in fmax_eff.notes


def test_effective_fmax_clock_mismatch():
    """Verify compute_effective_fmax returns INVALID on clock name mismatch."""
    fmax_eff = compute_effective_fmax(
        clock_period_ns=2.80,
        wns_ns=-0.05,
        clock_name="core_clock",
        wns_clock_name="vclk_core_clock",
    )
    assert fmax_eff.status == MeasurementStatus.INVALID
    assert fmax_eff.value is None
    assert "Clock mismatch" in fmax_eff.validation_status


def test_effective_fmax_corner_mismatch():
    """Verify compute_effective_fmax returns INVALID on corner mismatch."""
    fmax_eff = compute_effective_fmax(
        clock_period_ns=2.80,
        wns_ns=-0.05,
        corner="typical",
        wns_corner="slow",
    )
    assert fmax_eff.status == MeasurementStatus.INVALID
    assert fmax_eff.value is None
    assert "Corner mismatch" in fmax_eff.validation_status


def test_effective_fmax_analysis_scope_mismatch():
    """Verify compute_effective_fmax returns INVALID on analysis scope mismatch."""
    fmax_eff = compute_effective_fmax(
        clock_period_ns=2.80,
        wns_ns=-0.05,
        analysis_scope="signoff",
        wns_analysis_scope="synthesis",
    )
    assert fmax_eff.status == MeasurementStatus.INVALID
    assert fmax_eff.value is None
    assert "Analysis scope mismatch" in fmax_eff.validation_status


def test_effective_fmax_timing_analysis_invalid():
    """Verify compute_effective_fmax returns INVALID when timing constraints are invalid."""
    fmax_eff = compute_effective_fmax(
        clock_period_ns=2.80,
        wns_ns=0.10,
        timing_analysis_valid=False,
    )
    assert fmax_eff.status == MeasurementStatus.INVALID
    assert fmax_eff.value is None
    assert "invalid" in fmax_eff.validation_status.lower()


def test_effective_fmax_non_positive_effective_period():
    """Verify compute_effective_fmax returns INVALID if T_period - WNS <= 0."""
    fmax_eff = compute_effective_fmax(
        clock_period_ns=1.0,
        wns_ns=1.5,
    )
    assert fmax_eff.status == MeasurementStatus.INVALID
    assert fmax_eff.value is None
    assert "non-positive" in fmax_eff.validation_status.lower()

    fmax_eff_zero = compute_effective_fmax(
        clock_period_ns=1.0,
        wns_ns=1.0,
    )
    assert fmax_eff_zero.status == MeasurementStatus.INVALID
    assert fmax_eff_zero.value is None


def test_effective_fmax_non_positive_target_period():
    """Verify compute_effective_fmax returns INVALID if target period <= 0."""
    fmax_eff = compute_effective_fmax(
        clock_period_ns=-2.0,
        wns_ns=0.0,
    )
    assert fmax_eff.status == MeasurementStatus.INVALID
    assert fmax_eff.value is None
    assert "strictly positive" in fmax_eff.validation_status.lower()


# =============================================================================
# 8. RunMetricsManifest Tests
# =============================================================================


def test_run_metrics_manifest_lifecycle():
    """Verify creation, add, get, filter methods, and SHA-256 tracking."""
    manifest = RunMetricsManifest(
        design_name="gcd_sky130hd",
        run_id="run_20261124_001",
        platform="sky130hd",
        stage="synthesis",
        tool_backend="orfs",
    )
    assert manifest.schema_version == "2.0.0"
    assert manifest.design_name == "gcd_sky130hd"

    m1 = MetricValue(
        name="stdcell_area",
        category=MetricCategory.AREA,
        value=2313.47,
        unit="um^2",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="synthesis",
        source_file="reports/1_synth.json",
        source_file_sha256=VALID_HASH_A,
    )
    m2 = MetricValue.create_unavailable(
        name="wns",
        category=MetricCategory.TIMING,
        stage="synthesis",
        unit="ns",
        reason="Timing analysis not yet run",
    )
    m3 = MetricValue(
        name="corrupt_metric",
        category=MetricCategory.POWER,
        value=None,
        status=MeasurementStatus.INVALID,
        stage="synthesis",
        source_file="bad.json",
        validation_status="FAILED: Corrupt format",
    )

    manifest.add_metric(m1)
    manifest.add_metric(m2)
    manifest.add_metric(m3)

    assert manifest.has_metric("stdcell_area")
    assert manifest.has_metric("wns")
    assert not manifest.has_metric("nonexistent")
    assert manifest.get_metric("stdcell_area") == m1

    assert manifest.source_file_hashes.get("reports/1_synth.json") == VALID_HASH_A
    assert None not in manifest.source_file_hashes

    avail = manifest.available_metrics()
    assert "stdcell_area" in avail
    assert "wns" not in avail
    assert "corrupt_metric" not in avail

    unavail = manifest.unavailable_metrics()
    assert "wns" in unavail
    assert len(unavail) == 1

    inval = manifest.invalid_metrics()
    assert "corrupt_metric" in inval
    assert len(inval) == 1


def test_run_metrics_manifest_roundtrip_json():
    """Verify complete JSON round-trip serialization of RunMetricsManifest."""
    manifest = RunMetricsManifest(
        design_name="gcd_sky130hd",
        run_id="run_roundtrip_test",
        platform="sky130hd",
        stage="finish",
        provenance_hash="prov_hash_123",
        metadata={"compiler": "gcc-11", "seed": 42},
    )
    manifest.add_metric(
        MetricValue(
            name="total_power",
            category=MetricCategory.POWER,
            value=2.85,
            unit="mW",
            status=MeasurementStatus.TOOL_REPORTED,
            stage="finish",
            source_file="6_report.json",
            source_file_sha256=VALID_HASH_B,
        )
    )

    json_str = manifest.to_json()
    parsed_json = json.loads(json_str)
    assert parsed_json["schema_version"] == "2.0.0"
    assert parsed_json["design_name"] == "gcd_sky130hd"
    assert "total_power" in parsed_json["metrics"]

    restored = RunMetricsManifest.from_json(json_str)
    assert restored.schema_version == "2.0.0"
    assert restored.design_name == "gcd_sky130hd"
    assert restored.run_id == "run_roundtrip_test"
    assert restored.provenance_hash == "prov_hash_123"
    assert restored.metadata["seed"] == 42
    assert restored.has_metric("total_power")
    assert restored.get_metric("total_power").value == 2.85
    assert restored.get_metric("total_power").status == MeasurementStatus.TOOL_REPORTED


def test_run_metrics_manifest_schema_validation():
    """Verify RunMetricsManifest rejects incompatible schema versions or empty names."""
    with pytest.raises(ValueError, match="Unsupported schema version"):
        RunMetricsManifest(
            schema_version="1.0.0",
            design_name="gcd",
            run_id="run_1",
            platform="sky130hd",
            stage="synth",
        )

    with pytest.raises(ValueError, match="design_name must be a non-empty string"):
        RunMetricsManifest(
            design_name="",
            run_id="run_1",
            platform="sky130hd",
            stage="synth",
        )

    with pytest.raises(ValueError, match="run_id must be a non-empty string"):
        RunMetricsManifest(
            design_name="gcd",
            run_id="",
            platform="sky130hd",
            stage="synth",
        )


# =============================================================================
# 9. Backward Compatibility with Existing Consumers
# =============================================================================


def test_backward_compatibility_manifest_format():
    """Verify to_dict format conforms to expectations of Manifest.metrics consumers."""
    mv = MetricValue(
        name="stdcell_area",
        category=MetricCategory.AREA,
        value=2313.47,
        unit="um^2",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="synthesis",
        source_file="1_synth.json",
    )
    d = mv.to_dict()

    assert "value" in d
    assert "unit" in d
    assert "stage" in d
    assert "source_file" in d
    assert d["value"] == 2313.47
    assert d["unit"] == "um^2"


def test_backward_compatibility_legacy_imports():
    """Verify legacy classes MetricRecord and MetricsExtractor are importable and functional."""
    rec = MetricRecord(
        name="test_legacy",
        value=10.0,
        unit="ns",
        stage="synthesis",
        source_file="synthesis.rpt",
    )
    assert rec.name == "test_legacy"
    assert rec.to_dict()["value"] == 10.0

    assert hasattr(MetricsExtractor, "extract_all")


# =============================================================================
# 10. Explicit Calculation Input Provenance Tests (M1.4a Corrective Pass 2)
# =============================================================================


def test_calculated_metric_with_complete_input_snapshots():
    """Requirement 1: Valid calculated metric with complete input snapshots."""
    input_total = CalculationInput(
        name="stdcell_count",
        value=222,
        unit="count",
        source_metric="stdcell_count",
        source_file="1_synth.json",
        source_file_sha256=VALID_HASH_A,
        stage="synthesis",
    )
    input_seq = CalculationInput(
        name="sequential_cell_count",
        value=35,
        unit="count",
        source_metric="sequential_cell_count",
        source_file="1_2_yosys.log",
        stage="synthesis",
    )

    mv = MetricValue(
        name="combinational_cell_count",
        category=MetricCategory.AREA,
        value=187,
        unit="count",
        status=MeasurementStatus.CALCULATED,
        stage="synthesis",
        calculation_formula="stdcell_count - sequential_cell_count",
        calculation_method="cell_subtraction_v1.0",
        calculation_inputs=[input_total, input_seq],
    )
    assert mv.status == MeasurementStatus.CALCULATED
    assert mv.calculation_formula == "stdcell_count - sequential_cell_count"
    assert mv.calculation_method == "cell_subtraction_v1.0"
    assert len(mv.calculation_inputs) == 2
    assert mv.calculation_inputs[0].name == "stdcell_count"
    assert mv.calculation_inputs[0].value == 222
    assert mv.calculation_inputs[0].unit == "count"
    assert mv.calculation_inputs[1].name == "sequential_cell_count"
    assert mv.calculation_inputs[1].value == 35


def test_calculated_metric_with_stable_input_references():
    """Requirement 2: Valid calculated metric with stable input references via from_metric."""
    parent_metric = MetricValue(
        name="clock_period",
        category=MetricCategory.TIMING,
        value=2.80,
        unit="ns",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="synthesis",
        source_file="constraint.sdc",
        source_file_sha256=VALID_HASH_A,
    )
    snapshot = CalculationInput.from_metric(
        parent_metric,
        clock="core_clock",
        corner="typical",
        analysis_scope="signoff",
    )
    assert snapshot.name == "clock_period"
    assert snapshot.source_metric == "clock_period"
    assert snapshot.value == 2.80
    assert snapshot.unit == "ns"
    assert snapshot.source_file == "constraint.sdc"
    assert snapshot.source_file_sha256 == VALID_HASH_A
    assert snapshot.clock == "core_clock"


def test_rejection_of_formula_without_input_provenance():
    """Requirement 3: Rejection of formula without input provenance.

    A source report by itself must not satisfy the calculation-input requirement.
    """
    # Formula provided, but calculation_inputs is None
    with pytest.raises(ValueError, match="requires at least one explicit calculation input"):
        MetricValue(
            name="comb_cells",
            category=MetricCategory.AREA,
            value=187,
            status=MeasurementStatus.CALCULATED,
            stage="synthesis",
            calculation_formula="stdcell_count - sequential_cell_count",
            calculation_method="method_v1",
            calculation_inputs=None,
        )

    # Formula provided, but calculation_inputs is empty list
    with pytest.raises(ValueError, match="requires at least one explicit calculation input"):
        MetricValue(
            name="comb_cells",
            category=MetricCategory.AREA,
            value=187,
            status=MeasurementStatus.CALCULATED,
            stage="synthesis",
            calculation_formula="stdcell_count - sequential_cell_count",
            calculation_method="method_v1",
            calculation_inputs=[],
        )

    # Source file provided, but no calculation_inputs
    with pytest.raises(ValueError, match="requires a non-empty 'calculation_formula'"):
        MetricValue(
            name="comb_cells",
            category=MetricCategory.AREA,
            value=187,
            status=MeasurementStatus.CALCULATED,
            stage="synthesis",
            source_file="report.json",
            calculation_formula=None,
            calculation_method="method_v1",
            calculation_inputs=[CalculationInput(name="x", value=1, unit="count")],
        )


def test_rejection_of_input_without_units():
    """Requirement 4: Rejection of input without units."""
    with pytest.raises(ValueError, match="requires a non-empty unit string"):
        CalculationInput(
            name="clk",
            value=2.80,
            unit="",
        )

    with pytest.raises(ValueError, match="requires a non-empty unit string"):
        CalculationInput(
            name="clk",
            value=2.80,
            unit="   ",
        )

    with pytest.raises(ValueError, match="requires a non-empty unit string"):
        CalculationInput(
            name="clk",
            value=2.80,
            unit=None,  # type: ignore[arg-type]
        )


def test_rejection_of_missing_calculation_method():
    """Requirement 5: Rejection of missing calculation method/version."""
    valid_input = CalculationInput(name="a", value=1.0, unit="ns")

    with pytest.raises(ValueError, match="requires a non-empty 'calculation_method'"):
        MetricValue(
            name="fmax",
            category=MetricCategory.TIMING,
            value=350.0,
            status=MeasurementStatus.CALCULATED,
            stage="finish",
            calculation_formula="1000.0 / T_eff",
            calculation_method=None,
            calculation_inputs=[valid_input],
        )

    with pytest.raises(ValueError, match="requires a non-empty 'calculation_method'"):
        MetricValue(
            name="fmax",
            category=MetricCategory.TIMING,
            value=350.0,
            status=MeasurementStatus.CALCULATED,
            stage="finish",
            calculation_formula="1000.0 / T_eff",
            calculation_method="   ",
            calculation_inputs=[valid_input],
        )


def test_preservation_of_input_values_through_json_roundtrip():
    """Requirement 6: Preservation of input values through JSON round-trip."""
    input_1 = CalculationInput(
        name="clock_period_ns",
        value=2.80,
        unit="ns",
        source_metric="clock_period",
        stage="finish",
        clock="core_clock",
        corner="typical",
        analysis_scope="signoff",
    )
    input_2 = CalculationInput(
        name="wns_ns",
        value=-0.0877,
        unit="ns",
        source_metric="worst_negative_slack",
        source_file="6_report.json",
        source_file_sha256=VALID_HASH_A,
        stage="finish",
        clock="core_clock",
        corner="typical",
        analysis_scope="signoff",
    )

    original = MetricValue(
        name="fmax_effective_mhz",
        category=MetricCategory.TIMING,
        value=346.2964,
        unit="MHz",
        status=MeasurementStatus.CALCULATED,
        stage="finish",
        source_file="6_report.json",
        source_file_sha256=VALID_HASH_A,
        calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
        calculation_method="sta_effective_fmax_v1.0",
        calculation_inputs=[input_1, input_2],
    )

    d = original.to_dict()
    assert d["calculation_method"] == "sta_effective_fmax_v1.0"
    assert d["calculation_formula"] == "1000.0 / (clock_period_ns - wns_ns)"
    assert len(d["calculation_inputs"]) == 2
    assert d["calculation_inputs"][0]["value"] == 2.80
    assert d["calculation_inputs"][1]["value"] == -0.0877

    # JSON round-trip
    json_str = json.dumps(d)
    restored = MetricValue.from_dict(json.loads(json_str))

    assert restored.name == original.name
    assert restored.value == original.value
    assert restored.status == MeasurementStatus.CALCULATED
    assert restored.calculation_method == "sta_effective_fmax_v1.0"
    assert len(restored.calculation_inputs) == 2
    assert restored.calculation_inputs[0].name == "clock_period_ns"
    assert restored.calculation_inputs[0].value == 2.80
    assert restored.calculation_inputs[0].unit == "ns"
    assert restored.calculation_inputs[0].clock == "core_clock"
    assert restored.calculation_inputs[1].name == "wns_ns"
    assert restored.calculation_inputs[1].value == -0.0877
    assert restored.calculation_inputs[1].source_file_sha256 == VALID_HASH_A


def test_preservation_of_clock_corner_scope_context():
    """Requirement 7: Preservation of clock, corner, and analysis scope context."""
    inp = CalculationInput(
        name="param",
        value=1.5,
        unit="V",
        clock="clk_core",
        corner="slow_corner_0.9V",
        analysis_scope="sta_signoff",
    )
    d = inp.to_dict()
    assert d["clock"] == "clk_core"
    assert d["corner"] == "slow_corner_0.9V"
    assert d["analysis_scope"] == "sta_signoff"

    restored = CalculationInput.from_dict(d)
    assert restored.clock == "clk_core"
    assert restored.corner == "slow_corner_0.9V"
    assert restored.analysis_scope == "sta_signoff"


def test_backward_compatibility_for_non_calculated_metrics():
    """Requirement 8: Backward compatibility for non-calculated metrics."""
    # TOOL_REPORTED metrics do not require calculation_inputs or calculation_method
    m_reported = MetricValue(
        name="area",
        category=MetricCategory.AREA,
        value=100.0,
        unit="um^2",
        status=MeasurementStatus.TOOL_REPORTED,
        stage="synth",
        source_file="synth.json",
    )
    assert m_reported.calculation_inputs is None
    assert m_reported.calculation_method is None

    # UNAVAILABLE metrics do not require calculation_inputs
    m_unavail = MetricValue.create_unavailable(
        name="wns",
        category=MetricCategory.TIMING,
        stage="synth",
        reason="Not run",
    )
    assert m_unavail.calculation_inputs is None
    assert m_unavail.calculation_method is None


def test_existing_effective_fmax_behavior():
    """Requirement 9: compute_effective_fmax records calculation input provenance."""
    fmax = compute_effective_fmax(
        clock_period_ns=2.50,
        wns_ns=-0.05,
        clock_name="core_clock",
        corner="typical",
        analysis_scope="signoff",
        stage="finish",
        source_file="6_report.json",
        source_file_sha256=VALID_HASH_A,
    )
    assert fmax.status == MeasurementStatus.CALCULATED
    assert fmax.value == pytest.approx(1000.0 / (2.50 - (-0.05)), rel=1e-4)
    assert fmax.calculation_method == "sta_effective_fmax_v1.0"
    assert len(fmax.calculation_inputs) == 2
    assert fmax.calculation_inputs[0].name == "clock_period_ns"
    assert fmax.calculation_inputs[0].value == 2.50
    assert fmax.calculation_inputs[1].name == "wns_ns"
    assert fmax.calculation_inputs[1].value == -0.05


def test_independent_reg2reg_fmax_availability():
    """Requirement 10: Independent register-to-register Fmax availability."""
    fmax_r2r = MetricValue.create_fmax_reg2reg(
        value=385.0,
        unit="MHz",
        stage="finish",
        source_file="6_report.json",
    )
    assert fmax_r2r.status == MeasurementStatus.TOOL_REPORTED
    assert fmax_r2r.value == 385.0
    assert fmax_r2r.calculation_inputs is None


# =============================================================================
# 10. Calculation Input Provenance Immutability Hardening
# =============================================================================


def test_calculation_input_frozen_immutability():
    """Verify CalculationInput is a frozen dataclass preventing attribute reassignment."""
    inp = CalculationInput(
        name="clock_period",
        value=2.80,
        unit="ns",
        source_metric="clock_period",
        source_file="6_report.json",
        source_file_sha256=VALID_HASH_A,
        stage="finish",
        clock="core_clock",
        corner="typical",
        analysis_scope="signoff",
    )
    # Reassigning any attribute must raise FrozenInstanceError
    with pytest.raises(FrozenInstanceError):
        inp.value = 999.0  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        inp.unit = "GHz"  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        inp.source_file = "modified.json"  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        inp.source_file_sha256 = VALID_HASH_B  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        inp.clock = "other_clock"  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        del inp.value  # type: ignore[misc]

    # Verify original values remain intact
    assert inp.value == 2.80
    assert inp.unit == "ns"
    assert inp.clock == "core_clock"


def test_metric_value_calculation_inputs_stored_as_immutable_tuple():
    """Verify MetricValue.calculation_inputs is normalized and stored as an immutable tuple."""
    inp1 = CalculationInput(name="t_clk", value=2.5, unit="ns")
    inp2 = CalculationInput(name="wns", value=-0.1, unit="ns")

    # Pass as list
    mv = MetricValue(
        name="fmax_effective_mhz",
        category=MetricCategory.TIMING,
        value=384.6154,
        unit="MHz",
        status=MeasurementStatus.CALCULATED,
        stage="finish",
        calculation_formula="1000.0 / (t_clk - wns)",
        calculation_method="sta_effective_fmax_v1.0",
        calculation_inputs=[inp1, inp2],
    )
    assert isinstance(mv.calculation_inputs, tuple)
    assert len(mv.calculation_inputs) == 2
    assert mv.calculation_inputs[0] == inp1
    assert mv.calculation_inputs[1] == inp2

    # Attempting list mutation methods must raise AttributeError
    with pytest.raises(AttributeError):
        mv.calculation_inputs.append(inp1)  # type: ignore[attr-defined]

    with pytest.raises(AttributeError):
        mv.calculation_inputs.pop()  # type: ignore[attr-defined]

    with pytest.raises(AttributeError):
        mv.calculation_inputs.clear()  # type: ignore[attr-defined]

    # Item assignment must raise TypeError
    with pytest.raises(TypeError):
        mv.calculation_inputs[0] = inp2  # type: ignore[index]


def test_caller_reference_aliasing_and_defensive_copies():
    """Verify modifying caller list or references does not mutate MetricValue.calculation_inputs."""
    inp1 = CalculationInput(name="t_clk", value=2.5, unit="ns")
    inp2 = CalculationInput(name="wns", value=-0.1, unit="ns")
    caller_list = [inp1, inp2]

    mv = MetricValue(
        name="fmax_effective_mhz",
        category=MetricCategory.TIMING,
        value=384.6154,
        unit="MHz",
        status=MeasurementStatus.CALCULATED,
        stage="finish",
        calculation_formula="1000.0 / (t_clk - wns)",
        calculation_method="sta_effective_fmax_v1.0",
        calculation_inputs=caller_list,
    )

    # Caller mutates the list they passed
    inp3 = CalculationInput(name="extra", value=0.0, unit="ns")
    caller_list.append(inp3)
    caller_list[0] = inp3

    # MetricValue tuple must remain completely unchanged
    assert len(mv.calculation_inputs) == 2
    assert mv.calculation_inputs[0] == inp1
    assert mv.calculation_inputs[1] == inp2


def test_serialization_and_deserialization_immutability_isolation():
    """Verify dictionary mutation after to_dict() or before/after from_dict() has zero side effects."""
    inp1 = CalculationInput(
        name="clock_period_ns",
        value=2.80,
        unit="ns",
        source_metric="clock_period",
        stage="finish",
        clock="core_clock",
        corner="typical",
        analysis_scope="signoff",
    )
    mv = MetricValue(
        name="fmax_effective_mhz",
        category=MetricCategory.TIMING,
        value=357.1429,
        unit="MHz",
        status=MeasurementStatus.CALCULATED,
        stage="finish",
        calculation_formula="1000.0 / clock_period_ns",
        calculation_method="simple_fmax_v1.0",
        calculation_inputs=[inp1],
    )

    # to_dict produces ordinary list for JSON array compatibility
    d = mv.to_dict()
    assert isinstance(d["calculation_inputs"], list)

    # Caller mutates the dictionary returned by to_dict()
    d["calculation_inputs"].append({"name": "tampered", "value": 999.0, "unit": "GHz"})
    d["calculation_inputs"][0]["value"] = 0.001

    # Original metric instance remains pristine
    assert len(mv.calculation_inputs) == 1
    assert mv.calculation_inputs[0].value == 2.80

    # Deserialization creates an immutable tuple
    clean_dict = mv.to_dict()
    restored = MetricValue.from_dict(clean_dict)
    assert isinstance(restored.calculation_inputs, tuple)
    assert len(restored.calculation_inputs) == 1
    assert restored.calculation_inputs[0].value == 2.80

    # Mutating the clean_dict after deserialization does not affect restored metric
    clean_dict["calculation_inputs"].clear()
    assert len(restored.calculation_inputs) == 1


def test_effective_fmax_provenance_immutability():
    """Verify compute_effective_fmax produces frozen inputs and an immutable tuple."""
    fmax = compute_effective_fmax(
        clock_period_ns=2.50,
        wns_ns=-0.05,
        clock_name="core_clock",
        corner="typical",
        analysis_scope="signoff",
        stage="finish",
        source_file="6_report.json",
        source_file_sha256=VALID_HASH_A,
    )
    assert fmax.status == MeasurementStatus.CALCULATED
    assert isinstance(fmax.calculation_inputs, tuple)
    assert len(fmax.calculation_inputs) == 2

    # Inputs inside tuple must be frozen
    for inp in fmax.calculation_inputs:
        assert isinstance(inp, CalculationInput)
        with pytest.raises(FrozenInstanceError):
            inp.value = 123.0  # type: ignore[misc]

    # Tuple cannot be appended to
    with pytest.raises(AttributeError):
        fmax.calculation_inputs.append(fmax.calculation_inputs[0])  # type: ignore[attr-defined]
