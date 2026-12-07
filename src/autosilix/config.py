"""Configuration loading, validation, path resolution, and schema enforcement."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from autosilix.exceptions import ConfigurationError, ValidationError

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Enums and Value Objects for Schema v2.0
# ---------------------------------------------------------------------------

class ExecutionMode(str, Enum):
    DOCKER = "docker"
    NATIVE = "native"
    WSL = "wsl"


class ToolBackend(str, Enum):
    ORFS = "orfs"
    OPENROAD = "openroad"
    YOSYS = "yosys"
    MOCK = "mock"


@dataclass
class ProportionalIOConfig:
    enabled: bool = True
    input_delay_pct: float = 0.20
    output_delay_pct: float = 0.20

    def __post_init__(self) -> None:
        if not (0.0 <= self.input_delay_pct < 1.0):
            raise ValidationError(f"input_delay_pct must be in [0.0, 1.0), got {self.input_delay_pct}")
        if not (0.0 <= self.output_delay_pct < 1.0):
            raise ValidationError(f"output_delay_pct must be in [0.0, 1.0), got {self.output_delay_pct}")


@dataclass
class VirtualClockConfig:
    enabled: bool = True
    name: str | None = None


@dataclass
class TimingConfig:
    clock_period_ns: float
    clock_name: str = "core_clock"
    clock_port: str = "clk"
    clock_uncertainty_ns: float = 0.05
    clock_latency_ns: float | None = None
    proportional_io: ProportionalIOConfig = field(default_factory=ProportionalIOConfig)
    virtual_clock: VirtualClockConfig = field(default_factory=VirtualClockConfig)
    custom_sdc_path: str | None = None

    def __post_init__(self) -> None:
        if self.clock_period_ns <= 0.0:
            raise ValidationError(f"clock_period_ns must be positive, got {self.clock_period_ns}")
        if self.clock_uncertainty_ns < 0.0:
            raise ValidationError(f"clock_uncertainty_ns must be non-negative, got {self.clock_uncertainty_ns}")
        if self.clock_latency_ns is not None and self.clock_latency_ns < 0.0:
            raise ValidationError(f"clock_latency_ns must be non-negative, got {self.clock_latency_ns}")
        if self.virtual_clock.enabled and not self.virtual_clock.name:
            self.virtual_clock.name = f"vclk_{self.clock_name}"


@dataclass
class PhysicalConfig:
    core_utilization: float = 0.40
    core_aspect_ratio: float = 1.0
    core_margin_um: float = 10.0
    die_area: list[float] | None = None
    core_area: list[float] | None = None
    density_target: float | None = None
    routing_layer_adjustments: dict[str, float] = field(default_factory=dict)

    @property
    def core_margin(self) -> float:
        """Backwards compatibility alias for core_margin_um."""
        return self.core_margin_um

    def __post_init__(self) -> None:
        if not (0.01 <= self.core_utilization <= 0.99):
            raise ValidationError(f"core_utilization must be in [0.01, 0.99], got {self.core_utilization}")
        if self.core_aspect_ratio <= 0.0:
            raise ValidationError(f"core_aspect_ratio must be positive, got {self.core_aspect_ratio}")
        if self.core_margin_um < 0.0:
            raise ValidationError(f"core_margin_um must be non-negative, got {self.core_margin_um}")


@dataclass
class PlatformConfig:
    name: str = "sky130hd"
    standard_cell_variant: str = "sky130_fd_sc_hd"
    tech_lef: str | None = None
    pdk_root: str | None = None


@dataclass
class DockerConfig:
    image: str = "openroad/orfs:latest"
    image_digest: str = "sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347"
    container_workspace: str = "/workspace"
    orfs_root: str = "/OpenROAD-flow-scripts"
    extra_volumes: dict[str, str] = field(default_factory=dict)
    environment: dict[str, str] = field(default_factory=dict)


@dataclass
class ToolchainConfig:
    backend: ToolBackend = ToolBackend.ORFS
    execution_mode: ExecutionMode = ExecutionMode.DOCKER
    docker: DockerConfig = field(default_factory=DockerConfig)
    threads: int = 8
    timeout_seconds: int = 3600
    clean_build: bool = False

    def __post_init__(self) -> None:
        if self.threads < 1:
            raise ValidationError(f"threads must be >= 1, got {self.threads}")
        if self.timeout_seconds < 1:
            raise ValidationError(f"timeout_seconds must be >= 1, got {self.timeout_seconds}")


@dataclass
class DesignConfig:
    name: str
    top_module: str
    sources: list[str]
    tb_files: list[str] = field(default_factory=list)
    include_dirs: list[str] = field(default_factory=list)
    defines: dict[str, str] = field(default_factory=dict)
    constraints_file: str | None = None

    @property
    def rtl_files(self) -> list[str]:
        """Backwards compatibility alias for sources."""
        return self.sources

    def __post_init__(self) -> None:
        if not self.name or not isinstance(self.name, str):
            raise ValidationError("Design name must be a non-empty string")
        if not self.top_module or not isinstance(self.top_module, str):
            raise ValidationError("Design top_module must be a non-empty string")
        if not self.sources or not isinstance(self.sources, list):
            raise ValidationError("Design sources must be a non-empty list of file paths")


# ---------------------------------------------------------------------------
# Legacy v1.0 Compatibility Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class PDKConfig:
    name: str
    variant: str = "sky130_fd_sc_hd"
    std_cell_library: str = "sky130_fd_sc_hd"
    pdk_root: str = "/usr/local/share/pdk"


@dataclass
class ConstraintsConfig:
    clock_period: float = 10.0
    clock_port: str = "clk"
    clock_uncertainty: float = 0.25
    input_delay: float = 2.0
    output_delay: float = 2.0
    time_unit: str = "ns"
    cap_unit: str = "pF"
    clock_latency: float | None = None


@dataclass
class SynthesisConfig:
    strategy: str = "AREA"
    flatten: bool = True
    abc_clock_period: float = 10000.0


@dataclass
class FlowConfig:
    stages: list[str] = field(
        default_factory=lambda: [
            "rtl_simulation",
            "synthesis",
            "floorplan",
            "power_planning",
            "placement",
            "cts",
            "routing",
            "sta",
            "gds_export",
        ]
    )
    timeouts: dict[str, int] = field(
        default_factory=lambda: {
            "rtl_simulation": 120,
            "synthesis": 300,
            "floorplan": 180,
            "power_planning": 180,
            "placement": 300,
            "cts": 300,
            "routing": 600,
            "sta": 180,
            "drc": 300,
            "lvs": 300,
            "gds_export": 180,
        }
    )
    fail_fast: bool = True


# ---------------------------------------------------------------------------
# AutoSilixConfig Root Model
# ---------------------------------------------------------------------------

@dataclass
class AutoSilixConfig:
    schema_version: str
    design: DesignConfig
    platform: PlatformConfig
    timing: TimingConfig
    physical: PhysicalConfig = field(default_factory=PhysicalConfig)
    toolchain: ToolchainConfig = field(default_factory=ToolchainConfig)
    flow: FlowConfig = field(default_factory=FlowConfig)
    config_path: str | None = None
    raw_dict: dict[str, Any] = field(default_factory=dict)
    config_hash: str = ""
    extra_fields: dict[str, Any] = field(default_factory=dict)

    # Backwards compatibility properties for v1 consumers
    @property
    def pdk(self) -> PDKConfig:
        return PDKConfig(
            name=self.platform.name,
            variant=self.platform.standard_cell_variant,
            std_cell_library=self.platform.standard_cell_variant,
            pdk_root=self.platform.pdk_root or "/usr/local/share/pdk",
        )

    @property
    def constraints(self) -> ConstraintsConfig:
        in_del = self.timing.clock_period_ns * self.timing.proportional_io.input_delay_pct
        out_del = self.timing.clock_period_ns * self.timing.proportional_io.output_delay_pct
        return ConstraintsConfig(
            clock_period=self.timing.clock_period_ns,
            clock_port=self.timing.clock_port,
            clock_uncertainty=self.timing.clock_uncertainty_ns,
            input_delay=in_del,
            output_delay=out_del,
            clock_latency=self.timing.clock_latency_ns,
        )

    @property
    def synthesis(self) -> SynthesisConfig:
        return SynthesisConfig()

    def get_stage_timeout(self, stage_name: str) -> int:
        return self.flow.timeouts.get(stage_name, 300)


# ---------------------------------------------------------------------------
# Configuration Loader & Migration Engine
# ---------------------------------------------------------------------------

class ConfigManager:
    """Loads, validates, and migrates AutoSilix configurations."""

    SUPPORTED_VERSIONS = {"1.0", "1.0.0", "2.0"}

    @staticmethod
    def get_schema_path() -> Path:
        """Locate schemas/config.schema.json relative to repository root."""
        cur = Path(__file__).resolve().parent
        for _ in range(4):
            candidate = cur / "schemas" / "config.schema.json"
            if candidate.exists():
                return candidate
            cur = cur.parent
        return Path("schemas/config.schema.json").resolve()

    @classmethod
    def load_schema(cls) -> dict[str, Any]:
        schema_path = cls.get_schema_path()
        if not schema_path.exists():
            raise ConfigurationError(
                f"Configuration JSON schema not found at {schema_path}",
                details="Verify repository structure contains schemas/config.schema.json",
            )
        try:
            with open(schema_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            raise ConfigurationError(f"Failed to parse config schema: {e}") from e

    @classmethod
    def load(
        cls,
        config_path: str | Path,
        workspace_root: str | Path | None = None,
    ) -> AutoSilixConfig:
        path = Path(config_path).resolve()
        if not path.is_file():
            raise ConfigurationError(f"Configuration file not found: {path}")

        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
                raw_dict = yaml.safe_load(content)
        except yaml.YAMLError as e:
            raise ConfigurationError(f"Malformed YAML in {path}: {e}") from e
        except Exception as e:
            raise ConfigurationError(f"Failed to read config file {path}: {e}") from e

        if not isinstance(raw_dict, dict):
            raise ConfigurationError(f"Configuration at {path} must be a YAML dictionary")

        config_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        base_dir = Path(workspace_root).resolve() if workspace_root else path.parent
        if not workspace_root and "configs" in path.parts:
            idx = path.parts.index("configs")
            base_dir = Path(*path.parts[:idx])

        # Version Detection & Routing
        raw_version = raw_dict.get("schema_version")
        if raw_version is not None:
            version_str = str(raw_version)
            if version_str not in cls.SUPPORTED_VERSIONS:
                raise ValidationError(
                    f"Unsupported schema version '{version_str}'. Supported versions: {sorted(cls.SUPPORTED_VERSIONS)}"
                )

        # Detect whether legacy v1 format
        is_legacy = (raw_version in ("1.0", "1.0.0")) or (raw_version is None)

        if is_legacy:
            return cls._load_and_migrate_v1(
                raw_dict=raw_dict,
                base_dir=base_dir,
                config_path=str(path),
                config_hash=config_hash,
            )
        else:
            return cls._load_v2(
                raw_dict=raw_dict,
                base_dir=base_dir,
                config_path=str(path),
                config_hash=config_hash,
            )

    @classmethod
    def _load_and_migrate_v1(
        cls,
        raw_dict: dict[str, Any],
        base_dir: Path,
        config_path: str,
        config_hash: str,
    ) -> AutoSilixConfig:
        """Validates v1 structure, emits migration notice, and migrates in-memory."""
        # If schema file exists and raw_dict has v1 structure, validate with jsonschema
        schema_path = cls.get_schema_path()
        if schema_path.exists() and "design" in raw_dict and "schema_version" in raw_dict:
            schema = cls.load_schema()
            validator = jsonschema.Draft202012Validator(schema)
            errors = list(validator.iter_errors(raw_dict))
            if errors:
                err_msgs = [f"  - {err.json_path}: {err.message}" for err in errors]
                raise ValidationError(
                    "Configuration validation failed:\n" + "\n".join(err_msgs),
                    details=str(errors[0].message),
                )

        # Extract or infer design metadata
        if "design" in raw_dict and isinstance(raw_dict["design"], dict):
            d_raw = raw_dict["design"]
            name = d_raw.get("name", raw_dict.get("design_name", "unnamed_design"))
            top_module = d_raw.get("top_module", name)
            sources = d_raw.get("rtl_files", d_raw.get("sources", []))
            tb_files = d_raw.get("tb_files", [])
            constraints_file = d_raw.get("constraints_file")
        elif "design_name" in raw_dict:
            name = raw_dict["design_name"]
            top_module = raw_dict.get("top_module", name)
            sources = raw_dict.get("sources", raw_dict.get("rtl_files", []))
            tb_files = raw_dict.get("tb_files", [])
            constraints_file = raw_dict.get("constraints_file")
        else:
            raise ValidationError("Missing required design specification (expected 'design' or 'design_name')")

        if not sources:
            raise ValidationError("Missing required design sources (expected non-empty 'rtl_files' or 'sources')")

        logger.info(f"Migrating legacy v1.0 configuration in-memory for '{name}'")

        # Resolve paths
        resolved_sources = [cls._resolve_path(f, base_dir) for f in sources]
        resolved_tb = [cls._resolve_path(f, base_dir) for f in tb_files]
        resolved_sdc = cls._resolve_path(constraints_file, base_dir) if constraints_file else None

        # Verify RTL files exist
        for s in resolved_sources:
            if not Path(s).is_file():
                raise ConfigurationError(
                    f"RTL source file declared in configuration not found: {s}",
                    details=f"Resolved against base path: {base_dir}",
                )

        design_cfg = DesignConfig(
            name=name,
            top_module=top_module,
            sources=resolved_sources,
            tb_files=resolved_tb,
            constraints_file=resolved_sdc,
        )

        # Platform / PDK
        p_raw = raw_dict.get("pdk", {})
        if isinstance(p_raw, str):
            pdk_name = p_raw
            variant = "sky130_fd_sc_hd"
            pdk_root = None
        elif isinstance(p_raw, dict):
            pdk_name = p_raw.get("name", "sky130hd")
            variant = p_raw.get("variant", p_raw.get("std_cell_library", "sky130_fd_sc_hd"))
            pdk_root = p_raw.get("pdk_root")
        else:
            pdk_name = "sky130hd"
            variant = "sky130_fd_sc_hd"
            pdk_root = None

        platform_cfg = PlatformConfig(
            name=pdk_name,
            standard_cell_variant=variant,
            pdk_root=pdk_root,
        )

        # Timing / Constraints
        c_raw = raw_dict.get("constraints", {})
        if isinstance(c_raw, dict):
            period = float(c_raw.get("clock_period", raw_dict.get("clock_period", 10.0)))
            port = str(c_raw.get("clock_port", raw_dict.get("clock_port", "clk")))
            uncertainty = float(c_raw.get("clock_uncertainty", 0.05))
        else:
            period = float(raw_dict.get("clock_period", 10.0))
            port = str(raw_dict.get("clock_port", "clk"))
            uncertainty = 0.05

        timing_cfg = TimingConfig(
            clock_name="core_clock",
            clock_port=port,
            clock_period_ns=period,
            clock_uncertainty_ns=uncertainty,
            proportional_io=ProportionalIOConfig(enabled=True, input_delay_pct=0.20, output_delay_pct=0.20),
            virtual_clock=VirtualClockConfig(enabled=True, name="vclk_core_clock"),
            custom_sdc_path=resolved_sdc,
        )

        # Physical
        phys_raw = raw_dict.get("physical", {})
        if isinstance(phys_raw, dict):
            util = float(phys_raw.get("core_utilization", raw_dict.get("target_density", 0.35)))
            aspect = float(phys_raw.get("core_aspect_ratio", 1.0))
            margin = float(phys_raw.get("core_margin", 10.0))
            die_area = phys_raw.get("die_area")
            core_area = phys_raw.get("core_area")
        else:
            util = float(raw_dict.get("target_density", 0.35))
            aspect = 1.0
            margin = 10.0
            die_area = None
            core_area = None

        physical_cfg = PhysicalConfig(
            core_utilization=util,
            core_aspect_ratio=aspect,
            core_margin_um=margin,
            die_area=die_area,
            core_area=core_area,
        )

        # Toolchain
        toolchain_cfg = ToolchainConfig(
            backend=ToolBackend.ORFS,
            execution_mode=ExecutionMode.DOCKER,
            threads=8,
            timeout_seconds=3600,
        )

        # Flow
        f_raw = raw_dict.get("flow", {})
        flow_cfg = FlowConfig(
            stages=f_raw.get("stages", FlowConfig().stages),
            timeouts=f_raw.get("timeouts", FlowConfig().timeouts),
            fail_fast=bool(f_raw.get("fail_fast", True)),
        )

        # Check for unknown fields to preserve and warn
        known_v1_keys = {
            "schema_version", "design", "design_name", "top_module", "sources", "rtl_files",
            "tb_files", "constraints_file", "pdk", "constraints", "clock_period", "clock_port",
            "physical", "target_density", "synthesis", "flow",
        }
        extra_fields = {}
        for k, v in raw_dict.items():
            if k not in known_v1_keys:
                logger.warning(f"Unknown field '{k}' preserved in configuration")
                extra_fields[k] = v

        return AutoSilixConfig(
            schema_version="2.0",
            design=design_cfg,
            platform=platform_cfg,
            timing=timing_cfg,
            physical=physical_cfg,
            toolchain=toolchain_cfg,
            flow=flow_cfg,
            config_path=config_path,
            raw_dict=raw_dict,
            config_hash=config_hash,
            extra_fields=extra_fields,
        )

    @classmethod
    def _load_v2(
        cls,
        raw_dict: dict[str, Any],
        base_dir: Path,
        config_path: str,
        config_hash: str,
    ) -> AutoSilixConfig:
        """Loads and strictly validates schema v2.0."""
        # 1. Design
        d_raw = raw_dict.get("design")
        if not d_raw or not isinstance(d_raw, dict):
            raise ValidationError("Schema v2.0 requires a 'design' dictionary")

        name = d_raw.get("name")
        top_module = d_raw.get("top_module")
        sources = d_raw.get("sources", d_raw.get("rtl_files", []))
        if not sources:
            raise ValidationError("Design 'sources' must be a non-empty list of paths")

        resolved_sources = [cls._resolve_path(f, base_dir) for f in sources]
        resolved_tb = [cls._resolve_path(f, base_dir) for f in d_raw.get("tb_files", [])]
        resolved_sdc = cls._resolve_path(d_raw.get("constraints_file"), base_dir) if d_raw.get("constraints_file") else None

        for s in resolved_sources:
            if not Path(s).is_file():
                raise ConfigurationError(
                    f"RTL source file declared in configuration not found: {s}",
                    details=f"Resolved against base path: {base_dir}",
                )

        design_cfg = DesignConfig(
            name=name,
            top_module=top_module,
            sources=resolved_sources,
            tb_files=resolved_tb,
            include_dirs=[cls._resolve_path(d, base_dir) for d in d_raw.get("include_dirs", [])],
            defines=d_raw.get("defines", {}),
            constraints_file=resolved_sdc,
        )

        # 2. Platform
        p_raw = raw_dict.get("platform", {})
        platform_cfg = PlatformConfig(
            name=p_raw.get("name", "sky130hd"),
            standard_cell_variant=p_raw.get("standard_cell_variant", "sky130_fd_sc_hd"),
            tech_lef=cls._resolve_path(p_raw.get("tech_lef"), base_dir) if p_raw.get("tech_lef") else None,
            pdk_root=cls._resolve_path(p_raw.get("pdk_root"), base_dir) if p_raw.get("pdk_root") else None,
        )

        # 3. Timing
        t_raw = raw_dict.get("timing")
        if not t_raw or not isinstance(t_raw, dict):
            raise ValidationError("Schema v2.0 requires a 'timing' dictionary")

        period = t_raw.get("clock_period_ns")
        if period is None:
            raise ValidationError("Timing configuration requires 'clock_period_ns'")

        pio_raw = t_raw.get("proportional_io", {})
        pio_cfg = ProportionalIOConfig(
            enabled=bool(pio_raw.get("enabled", True)),
            input_delay_pct=float(pio_raw.get("input_delay_pct", 0.20)),
            output_delay_pct=float(pio_raw.get("output_delay_pct", 0.20)),
        )

        vclk_raw = t_raw.get("virtual_clock", {})
        vclk_cfg = VirtualClockConfig(
            enabled=bool(vclk_raw.get("enabled", True)),
            name=vclk_raw.get("name"),
        )

        latency_val = t_raw.get("clock_latency_ns")
        latency = float(latency_val) if latency_val is not None else None

        timing_cfg = TimingConfig(
            clock_name=t_raw.get("clock_name", "core_clock"),
            clock_port=t_raw.get("clock_port", "clk"),
            clock_period_ns=float(period),
            clock_uncertainty_ns=float(t_raw.get("clock_uncertainty_ns", 0.05)),
            clock_latency_ns=latency,
            proportional_io=pio_cfg,
            virtual_clock=vclk_cfg,
            custom_sdc_path=cls._resolve_path(t_raw.get("custom_sdc_path"), base_dir) if t_raw.get("custom_sdc_path") else None,
        )

        # 4. Physical
        phys_raw = raw_dict.get("physical", {})
        physical_cfg = PhysicalConfig(
            core_utilization=float(phys_raw.get("core_utilization", 0.40)),
            core_aspect_ratio=float(phys_raw.get("core_aspect_ratio", 1.0)),
            core_margin_um=float(phys_raw.get("core_margin_um", 10.0)),
            die_area=phys_raw.get("die_area"),
            core_area=phys_raw.get("core_area"),
            density_target=float(phys_raw["density_target"]) if phys_raw.get("density_target") is not None else None,
            routing_layer_adjustments=phys_raw.get("routing_layer_adjustments", {}),
        )

        # 5. Toolchain
        tc_raw = raw_dict.get("toolchain", {})
        dock_raw = tc_raw.get("docker", {})
        docker_cfg = DockerConfig(
            image=dock_raw.get("image", "openroad/orfs:latest"),
            image_digest=dock_raw.get("image_digest", "sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347"),
            container_workspace=dock_raw.get("container_workspace", "/workspace"),
            orfs_root=dock_raw.get("orfs_root", "/OpenROAD-flow-scripts"),
            extra_volumes=dock_raw.get("extra_volumes", {}),
            environment=dock_raw.get("environment", {}),
        )

        backend_str = tc_raw.get("backend", "orfs")
        try:
            backend = ToolBackend(backend_str)
        except ValueError:
            raise ValidationError(f"Invalid tool backend '{backend_str}'. Valid: {[b.value for b in ToolBackend]}")

        mode_str = tc_raw.get("execution_mode", "docker")
        try:
            mode = ExecutionMode(mode_str)
        except ValueError:
            raise ValidationError(f"Invalid execution mode '{mode_str}'. Valid: {[m.value for m in ExecutionMode]}")

        toolchain_cfg = ToolchainConfig(
            backend=backend,
            execution_mode=mode,
            docker=docker_cfg,
            threads=int(tc_raw.get("threads", 8)),
            timeout_seconds=int(tc_raw.get("timeout_seconds", 3600)),
            clean_build=bool(tc_raw.get("clean_build", False)),
        )

        # Flow
        f_raw = raw_dict.get("flow", {})
        flow_cfg = FlowConfig(
            stages=f_raw.get("stages", FlowConfig().stages),
            timeouts=f_raw.get("timeouts", FlowConfig().timeouts),
            fail_fast=bool(f_raw.get("fail_fast", True)),
        )

        # Extra fields preservation and warning
        known_v2_keys = {"schema_version", "design", "platform", "timing", "physical", "toolchain", "flow"}
        extra_fields = {}
        for k, v in raw_dict.items():
            if k not in known_v2_keys:
                logger.warning(f"Unknown field '{k}' preserved in configuration")
                extra_fields[k] = v

        return AutoSilixConfig(
            schema_version="2.0",
            design=design_cfg,
            platform=platform_cfg,
            timing=timing_cfg,
            physical=physical_cfg,
            toolchain=toolchain_cfg,
            flow=flow_cfg,
            config_path=config_path,
            raw_dict=raw_dict,
            config_hash=config_hash,
            extra_fields=extra_fields,
        )

    @staticmethod
    def _resolve_path(file_path: str | None, base_dir: Path) -> str | None:
        if file_path is None:
            return None
        p = Path(file_path)
        if p.is_absolute():
            return str(p)
        rel = (base_dir / p).resolve()
        if rel.exists():
            return str(rel)
        cwd_p = Path(file_path).resolve()
        if cwd_p.exists():
            return str(cwd_p)
        return str(rel)


def load_config(
    config_path: str | Path,
    workspace_root: str | Path | None = None,
) -> AutoSilixConfig:
    """Convenience function to load and validate an AutoSilix configuration."""
    return ConfigManager.load(config_path, workspace_root=workspace_root)
