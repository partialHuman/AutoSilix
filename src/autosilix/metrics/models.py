"""Versioned PPA metrics schema and strongly-typed data models for AutoSilix (M1.4)."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

_SHA256_REGEX = re.compile(r"^[0-9a-fA-F]{64}$")


def validate_sha256_hash(hash_val: Any, field_name: str = "SHA-256 hash") -> None:
    """Validate that hash_val is a 64-character hexadecimal string when provided.

    Permits None when source evidence legitimately does not exist.
    Rejects malformed hashes (invalid length, non-hexadecimal characters).
    """
    if hash_val is None:
        return
    if not isinstance(hash_val, str):
        raise TypeError(f"{field_name} must be a string or None, got {type(hash_val).__name__}")
    if len(hash_val) != 64:
        raise ValueError(
            f"{field_name} must be exactly 64 hexadecimal characters, got length {len(hash_val)}: {hash_val!r}"
        )
    if not _SHA256_REGEX.match(hash_val):
        raise ValueError(
            f"{field_name} contains invalid non-hexadecimal characters: {hash_val!r}"
        )


class MeasurementStatus(str, Enum):
    """Measurement confidence tier and provenance classification.

    Follows approved AutoSilix M1.4 schema semantics. Missing metrics must
    never default to numerical zero and must use UNAVAILABLE.
    """

    MEASURED = "MEASURED"
    # Directly observed from physical lab hardware or cycle-accurate simulation.

    TOOL_REPORTED = "TOOL_REPORTED"
    # Extracted directly from official EDA tool JSON outputs, reports, or stdout logs.

    CALCULATED = "CALCULATED"
    # Computed deterministically from two or more tool-reported or specified values
    # via an explicit mathematical formula (e.g. effective Fmax, combinational count).

    ESTIMATED = "ESTIMATED"
    # Preliminary projection or pre-layout heuristic (e.g. wireload model before routing).

    UNAVAILABLE = "UNAVAILABLE"
    # The metric is valid in the schema but cannot be produced at the executed flow stage
    # (e.g. WNS during synthesis, or wirelength before detailed routing). Value is None.

    INVALID = "INVALID"
    # The report was present but the value failed plausibility validation or was corrupt.


class MetricCategory(str, Enum):
    """Categorization domain for physical design and implementation metrics."""

    TIMING = "timing"
    AREA = "area"
    POWER = "power"
    PHYSICAL = "physical"
    DRC = "drc"
    FLOW = "flow"


@dataclass(frozen=True)
class CalculationInput:
    """Snapshot of an input metric used in a deterministic calculation.

    Retains the exact value, unit, stable reference, evidence, and execution
    context (clock, corner, analysis_scope) used at calculation time for auditability.
    """

    name: str
    value: float | int | str
    unit: str
    source_metric: str | None = None
    source_file: str | None = None
    source_file_sha256: str | None = None
    stage: str | None = None
    clock: str | None = None
    corner: str | None = None
    analysis_scope: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("CalculationInput 'name' must be a non-empty string.")
        if self.value is None:
            raise ValueError(f"CalculationInput '{self.name}' must have a non-None value.")
        if not isinstance(self.unit, str) or not self.unit.strip():
            raise ValueError(f"CalculationInput '{self.name}' requires a non-empty unit string.")
        if self.source_file_sha256 is not None:
            validate_sha256_hash(
                self.source_file_sha256,
                field_name=f"CalculationInput '{self.name}' source_file_sha256",
            )

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "source_metric": self.source_metric,
            "source_file": self.source_file,
            "source_file_sha256": self.source_file_sha256,
            "stage": self.stage,
            "clock": self.clock,
            "corner": self.corner,
            "analysis_scope": self.analysis_scope,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CalculationInput:
        """Construct CalculationInput from dictionary."""
        if not isinstance(data, dict):
            raise TypeError(f"Expected dict for CalculationInput, got {type(data).__name__}")
        return cls(
            name=data.get("name", ""),
            value=data.get("value"),
            unit=data.get("unit", ""),
            source_metric=data.get("source_metric"),
            source_file=data.get("source_file"),
            source_file_sha256=data.get("source_file_sha256"),
            stage=data.get("stage"),
            clock=data.get("clock"),
            corner=data.get("corner"),
            analysis_scope=data.get("analysis_scope"),
        )

    @classmethod
    def from_metric(
        cls,
        metric: MetricValue,
        clock: str | None = None,
        corner: str | None = None,
        analysis_scope: str | None = None,
    ) -> CalculationInput:
        """Create a CalculationInput snapshot directly from a MetricValue record."""
        if metric.value is None:
            raise ValueError(
                f"Cannot create CalculationInput from unavailable metric '{metric.name}' with value=None."
            )
        return cls(
            name=metric.name,
            value=metric.value,
            unit=metric.unit or "-",
            source_metric=metric.name,
            source_file=metric.source_file,
            source_file_sha256=metric.source_file_sha256,
            stage=metric.stage,
            clock=clock,
            corner=corner,
            analysis_scope=analysis_scope,
        )


@dataclass
class MetricValue:
    """Strongly-typed individual metric with full provenance and confidence attribution.

    Enforces schema invariants:
    1. UNAVAILABLE metrics must have value=None (rejection of silent zeros).
    2. UNAVAILABLE metrics require a meaningful diagnostic reason in notes, validation_status,
       or description, but do not require source_file or source_file_sha256.
    3. Available metrics (MEASURED, TOOL_REPORTED, ESTIMATED) require value != None and source_file.
    4. CALCULATED metrics require value != None, a non-empty calculation_formula, a non-empty
       calculation_method, and at least one explicit calculation input in calculation_inputs.
    5. When supplied, SHA-256 hashes must be exactly 64 hexadecimal characters.
    """

    name: str
    category: MetricCategory
    value: float | int | str | None = None
    unit: str | None = None
    status: MeasurementStatus = MeasurementStatus.TOOL_REPORTED
    stage: str = "unknown"
    source_file: str | None = None
    source_file_sha256: str | None = None
    source_key: str | None = None
    parser_identity: str = "autosilix.metrics"
    parser_version: str = "1.0.0"
    raw_value: Any = None
    raw_unit: str | None = None
    extraction_timestamp: str | None = None
    description: str | None = None
    calculation_formula: str | None = None
    calculation_method: str | None = None
    calculation_inputs: tuple[CalculationInput, ...] | None = None
    notes: str | None = None
    is_reconstructed: bool = False
    validation_status: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Metric name must be a non-empty string.")

        # Coerce/validate category
        if isinstance(self.category, str):
            try:
                self.category = MetricCategory(self.category.lower())
            except ValueError:
                valid_cats = [e.value for e in MetricCategory]
                raise ValueError(
                    f"Invalid metric category: '{self.category}'. Expected one of: {valid_cats}"
                ) from None
        elif not isinstance(self.category, MetricCategory):
            raise ValueError(f"Category must be MetricCategory, got {type(self.category).__name__}")

        # Coerce/validate status
        if isinstance(self.status, str):
            try:
                self.status = MeasurementStatus(self.status.upper())
            except ValueError:
                valid_stats = [e.value for e in MeasurementStatus]
                raise ValueError(
                    f"Invalid measurement status: '{self.status}'. Expected one of: {valid_stats}"
                ) from None
        elif not isinstance(self.status, MeasurementStatus):
            raise ValueError(f"Status must be MeasurementStatus, got {type(self.status).__name__}")

        if not isinstance(self.stage, str) or not self.stage.strip():
            raise ValueError("Stage must be a non-empty string.")

        # Status-dependent value and evidence validation rules
        if self.status == MeasurementStatus.UNAVAILABLE:
            # Rule 1: UNAVAILABLE metrics must have value=None (rejection of implicit zero defaults)
            if self.value is not None:
                raise ValueError(
                    f"Metric '{self.name}' with status UNAVAILABLE must have value=None, "
                    f"got value={self.value!r}. Missing metrics must never be represented as zero."
                )
            # Rule 2: UNAVAILABLE metrics require a meaningful diagnostic reason
            has_reason = any(
                bool(s and s.strip()) for s in (self.notes, self.validation_status, self.description)
            )
            if not has_reason:
                raise ValueError(
                    f"Unavailable metric '{self.name}' requires a meaningful diagnostic reason "
                    "in notes, validation_status, or description."
                )
            # Source file is optional for UNAVAILABLE; if supplied, must be non-empty
            if self.source_file is not None and (
                not isinstance(self.source_file, str) or not self.source_file.strip()
            ):
                raise ValueError("Source file, when provided, must be a non-empty string.")

        elif self.status in (
            MeasurementStatus.MEASURED,
            MeasurementStatus.TOOL_REPORTED,
            MeasurementStatus.ESTIMATED,
        ):
            # Rule 3: Available measured/reported/estimated metrics require non-None value
            if self.value is None:
                raise ValueError(
                    f"Metric '{self.name}' with status '{self.status.value}' must provide a non-None value. "
                    "Use MeasurementStatus.UNAVAILABLE or INVALID if value is unmeasured or corrupt."
                )
            # Rule 4: Available metrics require source evidence (non-empty source_file)
            if (
                not self.source_file
                or not isinstance(self.source_file, str)
                or not self.source_file.strip()
            ):
                raise ValueError(
                    f"Metric '{self.name}' with status '{self.status.value}' requires source evidence "
                    "(non-empty source_file)."
                )

        elif self.status == MeasurementStatus.CALCULATED:
            # Rule 5: CALCULATED metrics require non-None value
            if self.value is None:
                raise ValueError(
                    f"Metric '{self.name}' with status 'CALCULATED' must provide a non-None value. "
                    "Use MeasurementStatus.UNAVAILABLE or INVALID if calculation inputs are missing."
                )
            # Rule 6: CALCULATED metrics require a non-empty calculation_formula
            if (
                not self.calculation_formula
                or not isinstance(self.calculation_formula, str)
                or not self.calculation_formula.strip()
            ):
                raise ValueError(
                    f"Calculated metric '{self.name}' requires a non-empty 'calculation_formula'."
                )
            # Rule 7: CALCULATED metrics require a non-empty calculation_method/version
            if (
                not self.calculation_method
                or not isinstance(self.calculation_method, str)
                or not self.calculation_method.strip()
            ):
                raise ValueError(
                    f"Calculated metric '{self.name}' requires a non-empty 'calculation_method' "
                    "(e.g. calculation method and version identifier)."
                )
            # Rule 8: CALCULATED metrics require at least one explicit calculation input
            if (
                not self.calculation_inputs
                or not isinstance(self.calculation_inputs, (list, tuple, Sequence))
                or isinstance(self.calculation_inputs, (str, bytes))
                or len(self.calculation_inputs) == 0
            ):
                raise ValueError(
                    f"Calculated metric '{self.name}' requires at least one explicit calculation input "
                    "in 'calculation_inputs'. A source file alone does not satisfy calculation input provenance."
                )
            converted_inputs: list[CalculationInput] = []
            for item in self.calculation_inputs:
                if isinstance(item, CalculationInput):
                    converted_inputs.append(item)
                elif isinstance(item, dict):
                    converted_inputs.append(CalculationInput.from_dict(item))
                else:
                    raise TypeError(
                        f"calculation_inputs must contain CalculationInput instances or dicts, got {type(item).__name__}"
                    )
            self.calculation_inputs = tuple(converted_inputs)

        elif self.status == MeasurementStatus.INVALID:
            # Rule 9: INVALID metrics preserve available failure evidence; if source_file provided, validate
            if self.source_file is not None and (
                not isinstance(self.source_file, str) or not self.source_file.strip()
            ):
                raise ValueError("Source file, when provided, must be a non-empty string.")

        # Non-calculated statuses may optionally carry calculation_inputs; validate if present
        if self.status != MeasurementStatus.CALCULATED and self.calculation_inputs is not None:
            if not isinstance(self.calculation_inputs, (list, tuple, Sequence)) or isinstance(
                self.calculation_inputs, (str, bytes)
            ):
                raise TypeError("calculation_inputs must be a sequence of CalculationInput or dicts.")
            converted_inputs = []
            for item in self.calculation_inputs:
                if isinstance(item, CalculationInput):
                    converted_inputs.append(item)
                elif isinstance(item, dict):
                    converted_inputs.append(CalculationInput.from_dict(item))
                else:
                    raise TypeError(
                        f"calculation_inputs must contain CalculationInput instances or dicts, got {type(item).__name__}"
                    )
            self.calculation_inputs = tuple(converted_inputs)

        # SHA-256 hash validation (when provided)
        validate_sha256_hash(
            self.source_file_sha256,
            field_name=f"Metric '{self.name}' source_file_sha256",
        )

        if self.extraction_timestamp is None:
            self.extraction_timestamp = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary matching manifest and report consumer expectations."""
        return {
            "name": self.name,
            "category": self.category.value,
            "value": self.value,
            "unit": self.unit,
            "status": self.status.value,
            "stage": self.stage,
            "source_file": self.source_file,
            "source_file_sha256": self.source_file_sha256,
            "source_key": self.source_key,
            "parser_identity": self.parser_identity,
            "parser_version": self.parser_version,
            "raw_value": self.raw_value,
            "raw_unit": self.raw_unit,
            "extraction_timestamp": self.extraction_timestamp,
            "description": self.description,
            "calculation_formula": self.calculation_formula,
            "calculation_method": self.calculation_method,
            "calculation_inputs": (
                [inp.to_dict() for inp in self.calculation_inputs]
                if self.calculation_inputs is not None
                else None
            ),
            "notes": self.notes,
            "is_reconstructed": self.is_reconstructed,
            "validation_status": self.validation_status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MetricValue:
        """Construct MetricValue from dictionary with robust validation and migration support."""
        if not isinstance(data, dict):
            raise TypeError(f"Expected dict, got {type(data).__name__}")

        name = data.get("name")
        if not name or not isinstance(name, str):
            raise ValueError("Metric dictionary missing required 'name' field.")

        cat_raw = data.get("category", MetricCategory.FLOW.value)
        status_raw = data.get("status")
        notes = data.get("notes")
        validation_status = data.get("validation_status")
        description = data.get("description")

        if status_raw is None:
            if data.get("value") is None:
                status_raw = MeasurementStatus.UNAVAILABLE.value
                if not (notes or validation_status or description):
                    notes = f"Unavailable: no value reported for '{name}'."
            else:
                status_raw = MeasurementStatus.TOOL_REPORTED.value

        calc_inputs_raw = data.get("calculation_inputs")
        calc_inputs = None
        if calc_inputs_raw is not None:
            calc_inputs = tuple(
                CalculationInput.from_dict(inp) if isinstance(inp, dict) else inp
                for inp in calc_inputs_raw
            )

        return cls(
            name=name,
            category=cat_raw,
            value=data.get("value"),
            unit=data.get("unit"),
            status=status_raw,
            stage=data.get("stage", "unknown"),
            source_file=data.get("source_file"),
            source_file_sha256=data.get("source_file_sha256"),
            source_key=data.get("source_key"),
            parser_identity=data.get("parser_identity", "autosilix.metrics"),
            parser_version=data.get("parser_version", "1.0.0"),
            raw_value=data.get("raw_value"),
            raw_unit=data.get("raw_unit"),
            extraction_timestamp=data.get("extraction_timestamp"),
            description=description,
            calculation_formula=data.get("calculation_formula"),
            calculation_method=data.get("calculation_method"),
            calculation_inputs=calc_inputs,
            notes=notes,
            is_reconstructed=data.get("is_reconstructed", False),
            validation_status=validation_status,
        )

    @classmethod
    def create_unavailable(
        cls,
        name: str,
        category: MetricCategory | str,
        stage: str,
        reason: str | None = None,
        unit: str | None = None,
        source_file: str | None = None,
        source_file_sha256: str | None = None,
        description: str | None = None,
        notes: str | None = None,
        parser_identity: str = "autosilix.metrics",
        parser_version: str = "1.0.0",
    ) -> MetricValue:
        """Factory method for creating an explicitly unavailable metric with value=None."""
        diag_reason = (
            reason or notes or description or f"Metric '{name}' is unavailable at stage '{stage}'."
        )
        diag_notes = notes or diag_reason
        return cls(
            name=name,
            category=category,
            value=None,
            unit=unit,
            status=MeasurementStatus.UNAVAILABLE,
            stage=stage,
            source_file=source_file,
            source_file_sha256=source_file_sha256,
            description=description,
            notes=diag_notes,
            validation_status=f"UNAVAILABLE: {diag_reason}",
            parser_identity=parser_identity,
            parser_version=parser_version,
        )

    @classmethod
    def create_fmax_reg2reg(
        cls,
        value: float | int,
        unit: str = "MHz",
        stage: str = "finish",
        source_file: str = "reports/finish/6_report.json",
        source_file_sha256: str | None = None,
        source_key: str = "finish__timing__fmax__clock:core_clock",
        raw_value: Any = None,
        raw_unit: str | None = "Hz",
        notes: str | None = None,
    ) -> MetricValue:
        """Create tool-reported internal register-to-register maximum frequency metric.

        fmax_reg2reg_mhz is independently available whenever OpenSTA evaluates
        internal paths, regardless of whether WNS or I/O timing closure is achieved.
        """
        reg2reg_notes = (
            "Internal register-to-register paths only; excludes I/O virtual clocks."
            if notes is None
            else f"Internal register-to-register paths only; excludes I/O virtual clocks. {notes}"
        )
        return cls(
            name="fmax_reg2reg_mhz",
            category=MetricCategory.TIMING,
            value=value,
            unit=unit,
            status=MeasurementStatus.TOOL_REPORTED,
            stage=stage,
            source_file=source_file,
            source_file_sha256=source_file_sha256,
            source_key=source_key,
            raw_value=raw_value,
            raw_unit=raw_unit,
            description="Tool-reported internal register-to-register maximum frequency",
            notes=reg2reg_notes,
            validation_status="PASSED",
        )

    @classmethod
    def compute_effective_fmax(
        cls,
        clock_period_ns: float | int | None,
        wns_ns: float | int | None,
        clock_name: str = "core_clock",
        wns_clock_name: str | None = None,
        corner: str = "typical",
        wns_corner: str | None = None,
        analysis_scope: str = "signoff",
        wns_analysis_scope: str | None = None,
        stage: str = "finish",
        source_file: str | None = "reports/finish/6_report.json",
        source_file_sha256: str | None = None,
        timing_analysis_valid: bool = True,
        notes: str | None = None,
    ) -> MetricValue:
        """Validate prerequisites and compute effective maximum frequency (fmax_effective_mhz).

        Prerequisites checked:
        1. Clock period and WNS evidence must both be available (non-None).
        2. Timing analysis and constraints must be valid.
        3. Clock period and WNS must share identical clock, corner, and analysis scope.
        4. Units must be normalized nanoseconds (T_period > 0).
        5. Effective period (T_period - WNS) must be strictly positive.

        If all prerequisites pass, emits CALCULATED metric with complete input snapshots
        recording exact values, units, and clock/corner/scope context for reproducibility.
        """
        metric_name = "fmax_effective_mhz"

        # Check 1: Explicit timing analysis validity (takes precedence over missing inputs when marked INVALID)
        if not timing_analysis_valid:
            diag = "Timing analysis or timing constraints marked invalid."
            return cls(
                name=metric_name,
                category=MetricCategory.TIMING,
                value=None,
                unit="MHz",
                status=MeasurementStatus.INVALID,
                stage=stage,
                source_file=source_file,
                source_file_sha256=source_file_sha256,
                calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
                description="Calculated effective maximum clock frequency accounting for WNS",
                notes=f"{notes} {diag}".strip() if notes else diag,
                validation_status=f"FAILED: {diag}",
            )

        # Check 2: Missing evidence -> UNAVAILABLE
        missing = []
        if clock_period_ns is None:
            missing.append("clock_period_ns")
        if wns_ns is None:
            missing.append("wns_ns")

        if missing:
            diag = f"Missing required timing evidence: {', '.join(missing)}."
            full_notes = f"{notes} {diag}".strip() if notes else diag
            return cls(
                name=metric_name,
                category=MetricCategory.TIMING,
                value=None,
                unit="MHz",
                status=MeasurementStatus.UNAVAILABLE,
                stage=stage,
                source_file=source_file,
                source_file_sha256=source_file_sha256,
                calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
                description="Calculated effective maximum clock frequency accounting for WNS",
                notes=full_notes,
                validation_status=f"UNAVAILABLE: {diag}",
            )

        # Check 3: Clock, corner, and scope compatibility
        if wns_clock_name is not None and wns_clock_name != clock_name:
            diag = (
                f"Clock mismatch: clock_period targets '{clock_name}' "
                f"but WNS targets '{wns_clock_name}'."
            )
            return cls(
                name=metric_name,
                category=MetricCategory.TIMING,
                value=None,
                unit="MHz",
                status=MeasurementStatus.INVALID,
                stage=stage,
                source_file=source_file,
                source_file_sha256=source_file_sha256,
                calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
                description="Calculated effective maximum clock frequency accounting for WNS",
                notes=f"{notes} {diag}".strip() if notes else diag,
                validation_status=f"FAILED: {diag}",
            )

        if wns_corner is not None and wns_corner != corner:
            diag = f"Corner mismatch: clock_period is '{corner}' but WNS is '{wns_corner}'."
            return cls(
                name=metric_name,
                category=MetricCategory.TIMING,
                value=None,
                unit="MHz",
                status=MeasurementStatus.INVALID,
                stage=stage,
                source_file=source_file,
                source_file_sha256=source_file_sha256,
                calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
                description="Calculated effective maximum clock frequency accounting for WNS",
                notes=f"{notes} {diag}".strip() if notes else diag,
                validation_status=f"FAILED: {diag}",
            )

        if wns_analysis_scope is not None and wns_analysis_scope != analysis_scope:
            diag = (
                f"Analysis scope mismatch: clock_period is '{analysis_scope}' "
                f"but WNS is '{wns_analysis_scope}'."
            )
            return cls(
                name=metric_name,
                category=MetricCategory.TIMING,
                value=None,
                unit="MHz",
                status=MeasurementStatus.INVALID,
                stage=stage,
                source_file=source_file,
                source_file_sha256=source_file_sha256,
                calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
                description="Calculated effective maximum clock frequency accounting for WNS",
                notes=f"{notes} {diag}".strip() if notes else diag,
                validation_status=f"FAILED: {diag}",
            )

        # Check 4: Positive target clock period
        if clock_period_ns <= 0:
            diag = f"Target clock period must be strictly positive, got {clock_period_ns} ns."
            return cls(
                name=metric_name,
                category=MetricCategory.TIMING,
                value=None,
                unit="MHz",
                status=MeasurementStatus.INVALID,
                stage=stage,
                source_file=source_file,
                source_file_sha256=source_file_sha256,
                calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
                description="Calculated effective maximum clock frequency accounting for WNS",
                notes=f"{notes} {diag}".strip() if notes else diag,
                validation_status=f"FAILED: {diag}",
            )

        # Check 5: Effective clock period strictly positive
        t_eff = float(clock_period_ns) - float(wns_ns)
        if t_eff <= 0:
            diag = (
                f"Effective clock period non-positive (T_eff = {t_eff:.4f} ns <= 0). "
                f"WNS ({wns_ns} ns) equals or exceeds target clock period ({clock_period_ns} ns)."
            )
            return cls(
                name=metric_name,
                category=MetricCategory.TIMING,
                value=None,
                unit="MHz",
                status=MeasurementStatus.INVALID,
                stage=stage,
                source_file=source_file,
                source_file_sha256=source_file_sha256,
                calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
                description="Calculated effective maximum clock frequency accounting for WNS",
                notes=f"{notes} {diag}".strip() if notes else diag,
                validation_status=f"FAILED: {diag}",
            )

        # All prerequisites passed: compute Fmax effective in MHz
        fmax_effective = round(1000.0 / t_eff, 4)
        calc_notes = (
            f"Calculated from clock_period={clock_period_ns} ns and WNS={wns_ns} ns "
            f"(T_eff={t_eff:.4f} ns). Clock: '{clock_name}', Corner: '{corner}'."
        )
        if notes:
            calc_notes = f"{notes} {calc_notes}"

        # Capture explicit calculation input snapshots for auditability
        input_clock = CalculationInput(
            name="clock_period_ns",
            value=float(clock_period_ns),
            unit="ns",
            source_metric="clock_period",
            stage=stage,
            clock=clock_name,
            corner=corner,
            analysis_scope=analysis_scope,
        )
        input_wns = CalculationInput(
            name="wns_ns",
            value=float(wns_ns),
            unit="ns",
            source_metric="worst_negative_slack",
            source_file=source_file,
            source_file_sha256=source_file_sha256,
            stage=stage,
            clock=clock_name,
            corner=corner,
            analysis_scope=analysis_scope,
        )

        return cls(
            name=metric_name,
            category=MetricCategory.TIMING,
            value=fmax_effective,
            unit="MHz",
            status=MeasurementStatus.CALCULATED,
            stage=stage,
            source_file=source_file,
            source_file_sha256=source_file_sha256,
            calculation_formula="1000.0 / (clock_period_ns - wns_ns)",
            calculation_method="sta_effective_fmax_v1.0",
            calculation_inputs=(input_clock, input_wns),
            description="Calculated effective maximum clock frequency accounting for WNS",
            notes=calc_notes,
            validation_status="PASSED",
        )


def compute_effective_fmax(
    clock_period_ns: float | int | None,
    wns_ns: float | int | None,
    clock_name: str = "core_clock",
    wns_clock_name: str | None = None,
    corner: str = "typical",
    wns_corner: str | None = None,
    analysis_scope: str = "signoff",
    wns_analysis_scope: str | None = None,
    stage: str = "finish",
    source_file: str | None = "reports/finish/6_report.json",
    source_file_sha256: str | None = None,
    timing_analysis_valid: bool = True,
    notes: str | None = None,
) -> MetricValue:
    """Convenience functional wrapper for MetricValue.compute_effective_fmax."""
    return MetricValue.compute_effective_fmax(
        clock_period_ns=clock_period_ns,
        wns_ns=wns_ns,
        clock_name=clock_name,
        wns_clock_name=wns_clock_name,
        corner=corner,
        wns_corner=wns_corner,
        analysis_scope=analysis_scope,
        wns_analysis_scope=wns_analysis_scope,
        stage=stage,
        source_file=source_file,
        source_file_sha256=source_file_sha256,
        timing_analysis_valid=timing_analysis_valid,
        notes=notes,
    )


@dataclass
class RunMetricsManifest:
    """Versioned container for all metrics extracted from a single execution run.

    Schema version: 2.0.0.
    """

    schema_version: str = "2.0.0"
    design_name: str = ""
    run_id: str = ""
    platform: str = ""
    stage: str = ""
    tool_backend: str = "orfs"
    orfs_commit: str = "64939f3717ad7c694199ba04cb98924b98022868"
    provenance_hash: str | None = None
    source_file_hashes: dict[str, str] = field(default_factory=dict)
    metrics: dict[str, MetricValue] = field(default_factory=dict)
    created_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.schema_version.startswith("2."):
            raise ValueError(f"Unsupported schema version: '{self.schema_version}'. Expected '2.x'.")

        if not isinstance(self.design_name, str) or not self.design_name.strip():
            raise ValueError("design_name must be a non-empty string.")

        if not isinstance(self.run_id, str) or not self.run_id.strip():
            raise ValueError("run_id must be a non-empty string.")

        # Validate any pre-populated source_file_hashes
        for path, h in self.source_file_hashes.items():
            validate_sha256_hash(h, field_name=f"source_file_hashes[{path!r}]")

        if self.created_at is None:
            self.created_at = datetime.now(timezone.utc).isoformat()

        # Ensure all items in metrics are MetricValue instances
        converted: dict[str, MetricValue] = {}
        for k, v in self.metrics.items():
            if isinstance(v, MetricValue):
                converted[k] = v
            elif isinstance(v, dict):
                converted[k] = MetricValue.from_dict(v)
            else:
                raise TypeError(f"Metric '{k}' must be MetricValue or dict, got {type(v).__name__}")
        self.metrics = converted

    def add_metric(self, metric: MetricValue) -> None:
        """Add or update a metric, automatically tracking source file SHA-256."""
        if not isinstance(metric, MetricValue):
            raise TypeError(f"Expected MetricValue, got {type(metric).__name__}")
        self.metrics[metric.name] = metric
        if metric.source_file_sha256 and metric.source_file:
            validate_sha256_hash(
                metric.source_file_sha256,
                field_name=f"Metric '{metric.name}' source_file_sha256",
            )
            self.source_file_hashes[metric.source_file] = metric.source_file_sha256

    def get_metric(self, name: str) -> MetricValue | None:
        """Retrieve a metric by name, or None if not found."""
        return self.metrics.get(name)

    def has_metric(self, name: str) -> bool:
        """Return True if metric exists in manifest."""
        return name in self.metrics

    def available_metrics(self) -> dict[str, MetricValue]:
        """Return subset of metrics with status not UNAVAILABLE and not INVALID."""
        return {
            k: v
            for k, v in self.metrics.items()
            if v.status not in (MeasurementStatus.UNAVAILABLE, MeasurementStatus.INVALID)
        }

    def unavailable_metrics(self) -> dict[str, MetricValue]:
        """Return subset of metrics with status UNAVAILABLE."""
        return {k: v for k, v in self.metrics.items() if v.status == MeasurementStatus.UNAVAILABLE}

    def invalid_metrics(self) -> dict[str, MetricValue]:
        """Return subset of metrics with status INVALID."""
        return {k: v for k, v in self.metrics.items() if v.status == MeasurementStatus.INVALID}

    def to_dict(self) -> dict[str, Any]:
        """Serialize manifest and all contained metrics to dictionary."""
        return {
            "schema_version": self.schema_version,
            "design_name": self.design_name,
            "run_id": self.run_id,
            "platform": self.platform,
            "stage": self.stage,
            "tool_backend": self.tool_backend,
            "orfs_commit": self.orfs_commit,
            "provenance_hash": self.provenance_hash,
            "created_at": self.created_at,
            "source_file_hashes": dict(self.source_file_hashes),
            "metadata": dict(self.metadata),
            "metrics": {k: v.to_dict() for k, v in self.metrics.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunMetricsManifest:
        """Construct RunMetricsManifest from serialized dictionary."""
        if not isinstance(data, dict):
            raise TypeError(f"Expected dict, got {type(data).__name__}")

        raw_metrics = data.get("metrics", {})
        parsed_metrics: dict[str, MetricValue] = {}
        for k, v in raw_metrics.items():
            if isinstance(v, MetricValue):
                parsed_metrics[k] = v
            elif isinstance(v, dict):
                # Ensure name is set if missing from inner dict
                if "name" not in v:
                    v["name"] = k
                parsed_metrics[k] = MetricValue.from_dict(v)

        return cls(
            schema_version=data.get("schema_version", "2.0.0"),
            design_name=data.get("design_name", ""),
            run_id=data.get("run_id", ""),
            platform=data.get("platform", ""),
            stage=data.get("stage", ""),
            tool_backend=data.get("tool_backend", "orfs"),
            orfs_commit=data.get("orfs_commit", "64939f3717ad7c694199ba04cb98924b98022868"),
            provenance_hash=data.get("provenance_hash"),
            source_file_hashes=dict(data.get("source_file_hashes", {})),
            metrics=parsed_metrics,
            created_at=data.get("created_at"),
            metadata=dict(data.get("metadata", {})),
        )

    def to_json(self, indent: int = 2) -> str:
        """Serialize manifest to JSON string."""
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_json(cls, json_str: str) -> RunMetricsManifest:
        """Deserialize manifest from JSON string."""
        return cls.from_dict(json.loads(json_str))
