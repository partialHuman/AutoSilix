"""Unit tests for M1.4a metrics schema, data models, unavailable metrics, and SHA-256 validation."""

import json

import pytest

from autosilix.metrics import (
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
    # Reject when notes, validation_status, and description are all None or empty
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

    # Acceptance with description
    mv_desc = MetricValue(
        name="wns",
        category=MetricCategory.TIMING,
        value=None,
        status=MeasurementStatus.UNAVAILABLE,
        stage="synthesis",
        description="WNS not generated in stage 1.",
    )
    assert mv_desc.status == MeasurementStatus.UNAVAILABLE

    # Acceptance with validation_status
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
    """Requirement: Available metrics (MEASURED, TOOL_REPORTED, ESTIMATED) require source evidence

    and CALCULATED metrics require calculation evidence.
    """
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

    # CALCULATED without formula or source_file
    with pytest.raises(ValueError, match="requires calculation evidence"):
        MetricValue(
            name="comb_cells",
            category=MetricCategory.AREA,
            value=187,
            status=MeasurementStatus.CALCULATED,
            stage="synthesis",
            source_file=None,
            calculation_formula=None,
        )

    # CALCULATED with calculation_formula and no source_file succeeds
    calc_ok = MetricValue(
        name="comb_cells",
        category=MetricCategory.AREA,
        value=187,
        status=MeasurementStatus.CALCULATED,
        stage="synthesis",
        calculation_formula="stdcell_count - sequential_cell_count",
    )
    assert calc_ok.status == MeasurementStatus.CALCULATED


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
    # Functional validator test
    validate_sha256_hash(None)
    validate_sha256_hash("a" * 64)
    validate_sha256_hash("F" * 64)
    validate_sha256_hash(VALID_HASH_A)
    validate_sha256_hash(VALID_HASH_B)

    # MetricValue integration test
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
    # 63 characters
    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters, got length 63"):
        validate_sha256_hash("a" * 63)

    # 65 characters
    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters, got length 65"):
        validate_sha256_hash("a" * 65)

    # 32 characters (MD5 length)
    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters, got length 32"):
        validate_sha256_hash("a" * 32)

    # Empty string
    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters, got length 0"):
        validate_sha256_hash("")

    # In MetricValue constructor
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
    # Non-hex characters like 'g', 'z', symbols, spaces
    bad_hash_g = "g" * 64
    with pytest.raises(ValueError, match="contains invalid non-hexadecimal characters"):
        validate_sha256_hash(bad_hash_g)

    bad_hash_sym = ("a" * 63) + "!"
    with pytest.raises(ValueError, match="contains invalid non-hexadecimal characters"):
        validate_sha256_hash(bad_hash_sym)

    bad_hash_space = ("a" * 63) + " "
    with pytest.raises(ValueError, match="contains invalid non-hexadecimal characters"):
        validate_sha256_hash(bad_hash_space)

    # Non-string type
    with pytest.raises(TypeError, match="must be a string or None"):
        validate_sha256_hash(1234567890)  # type: ignore[arg-type]


def test_manifest_source_hash_validation():
    """Verify RunMetricsManifest validates hashes in source_file_hashes and add_metric."""
    # Successful initialization with valid hash
    manifest = RunMetricsManifest(
        design_name="gcd",
        run_id="run_1",
        platform="sky130hd",
        stage="finish",
        source_file_hashes={"report.json": VALID_HASH_A},
    )
    assert manifest.source_file_hashes["report.json"] == VALID_HASH_A

    # Rejection on malformed hash in constructor
    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters"):
        RunMetricsManifest(
            design_name="gcd",
            run_id="run_1",
            platform="sky130hd",
            stage="finish",
            source_file_hashes={"report.json": "malformed_hash"},
        )

    # Rejection on malformed hash in add_metric
    bad_metric = MetricValue(
        name="area",
        category=MetricCategory.AREA,
        value=10.0,
        status=MeasurementStatus.TOOL_REPORTED,
        stage="synth",
        source_file="report.json",
        source_file_sha256=VALID_HASH_A,
    )
    # Tamper with internal attribute directly to test add_metric boundary check
    object.__setattr__(bad_metric, "source_file_sha256", "invalid_length_hash")
    with pytest.raises(ValueError, match="must be exactly 64 hexadecimal characters"):
        manifest.add_metric(bad_metric)

    # Adding unavailable metric without hash does not pollute source_file_hashes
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

    # JSON round-trip
    json_str = json.dumps(d)
    parsed_json = json.loads(json_str)
    assert parsed_json["value"] is None
    assert parsed_json["source_file"] is None
    assert parsed_json["source_file_sha256"] is None

    # Deserialization from dict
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

    # Deserialization round-trip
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
    assert mv.category == MetricCategory.FLOW  # default fallback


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
        is_reconstructed=True,
        notes="Reconstructed from historical M0.6 experiment data; not natively generated.",
    )
    assert mv.is_reconstructed is True
    d = mv.to_dict()
    assert d["is_reconstructed"] is True
    restored = MetricValue.from_dict(d)
    assert restored.is_reconstructed is True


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

    # In synthesis or partial timing without WNS:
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

    F_eff = 1000.0 / T_eff.
    Target period 2.80 ns, WNS -0.0877 ns -> T_eff = 2.8877 ns -> F_eff = 346.2964 MHz.
    """
    fmax_eff = compute_effective_fmax(
        clock_period_ns=2.80,
        wns_ns=-0.0877,
        clock_name="core_clock",
        corner="typical",
        analysis_scope="signoff",
        stage="finish",
        source_file="reports/6_report.json",
    )
    assert fmax_eff.name == "fmax_effective_mhz"
    assert fmax_eff.category == MetricCategory.TIMING
    assert fmax_eff.status == MeasurementStatus.CALCULATED
    assert fmax_eff.unit == "MHz"
    assert fmax_eff.value == pytest.approx(346.2964, rel=1e-4)
    assert fmax_eff.validation_status == "PASSED"
    assert "T_eff=2.8877 ns" in fmax_eff.notes
    assert fmax_eff.calculation_formula == "1000.0 / (clock_period_ns - wns_ns)"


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
        wns_clock_name="vclk_core_clock",  # Mismatch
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
        wns_corner="slow",  # Mismatch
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
        wns_analysis_scope="synthesis",  # Mismatch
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

    # SHA-256 registration check
    assert manifest.source_file_hashes.get("reports/1_synth.json") == VALID_HASH_A
    # Unavailable metric does not register None in source_file_hashes
    assert None not in manifest.source_file_hashes

    # Category and status subset filtering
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
            schema_version="1.0.0",  # Requires 2.x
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
    """Verify to_dict format conforms to expectations of Manifest.metrics consumers

    (RunComparator, ReportGenerator: requires value, unit, stage, source_file).
    """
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
