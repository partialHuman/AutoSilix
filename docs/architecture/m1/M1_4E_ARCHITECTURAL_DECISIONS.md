# AutoSilix Phase M1.4e — Architectural Decisions (`OD-E01` – `OD-E06`)

- **Document Identifier**: `M1_4E_ARCHITECTURAL_DECISIONS.md`
- **Document Version**: `Rev 1.0`
- **Approval Date**: `2026-12-07`
- **Governance Status**: **APPROVED BASELINE (`M1.4e.0`) — PRODUCTION IMPLEMENTATION NOT YET AUTHORIZED** *(Each implementation checkpoint `M1.4e.1`–`M1.4e.4` requires separate explicit project-owner authorization.)*
- **Repository**: `partialHuman/AutoSilix`
- **Development Branch**: `feat/m1-4e-workflow-metrics-integration`
- **Accepted Main Baseline**: `4462ce6dfd47fcaa9f394650fe39d714f091c794` (`PR #4` merged)
- **Preserved Experiment Branch**: `experiment/gcd-exp07-architecture-study` (`21461010fe4362fdf71aaf6feec948c95319cf9e`)
- **Frozen Upstream Contracts**: `M1_4D_DESIGN_SPECIFICATION.md` (`Rev 2.8`), `M1_4D_IMPLEMENTATION_PLAN.md` (`Rev 1.3`), Schema `v2.0.0`, `canon_typed_v1`, `PR4-F01` (`docker/path.py`), `325` unit tests (`341` non-gated CI tests).

> [!IMPORTANT]
> **Project-Owner Approval Record (2026-12-07):**
> *"I explicitly approve the following M1.4e Rev 0.3 architectural decisions: OD-E01 — Hybrid B/D; OD-E02 — Option B; OD-E03 — Option B; OD-E04 — Option B — Conservative comparison; OD-E05 — Option C; OD-E06 — Option B — UNKNOWN provenance. Authorize M1.4e.0 governance closure only, subject to final complete-document verification. No production implementation is authorized."*

---

## 1. Approved Decision Register (`OD-E01` – `OD-E06`)

| ID | Topic | Approved Decision |
|---|---|---|
| **OD-E01** | Workflow extraction lifecycle (`E-G01a`) | **Approved: Hybrid B/D** — preserve `requested_workflow_endpoint = stages_to_run[-1]`; map `STAGE_ORDER` (all 11 stages are canonical; unknown stages raise `ValidationError`); `executed_stages` = `StageState.PASS` stages only; extract at `passed_canonical_stages[-1]` with `strict_dag=False` (`STAGE-DAG-01` recorded in `dag_diagnostics`); if `0` pass, explicitly `SKIPPED` (no `executed_stages=None` fallback). |
| **OD-E02** | Backend dispatch & mock compatibility (`E-G02`) | **Approved: Option B** — `effective_mock = mock or (backend == ToolBackend.MOCK)`; real ORFS (`not effective_mock`) uses `ORFSAdapter` + `MetricsCoordinator`; legacy mock uses legacy adapters + `MetricsExtractor` (`LEGACY`). |
| **OD-E03** | Linked manifest persistence & integrity (`E-G03a`, `E-G03b`) | **Approved: Option B** — exact `"metrics_manifest.json"` link; separate field lifecycles (`requested_workflow_endpoint`, `metrics_extraction_status`, and canonical ref fields set only after atomic replace); mandatory `verify_provenance_hash(strict_version=True) == "VERIFIED"` on load; missing original source artifacts do not invalidate historical manifests. |
| **OD-E04** | Consumer semantics, cross-schema & `ESTIMATED` (`E-G05a`, `E-G05b`) | **Approved: Option B — Conservative Comparison** — render all 6 `MeasurementStatus` values; suppress cross-schema `v1 vs v2` numeric deltas (`incomparable_reason="schema_mismatch"`); suppress numeric deltas involving `ESTIMATED` (`incomparable_reason="estimated_status"`). |
| **OD-E05** | Outcome & CLI failure separation (`E-G06a`) | **Approved: Option C** — `manifest.status` (`PASS`/`FAIL`) stays backend stage outcome; `metrics_extraction_status` in `{"SUCCESS", "SKIPPED", "FAILED", "LEGACY"}`; legacy extraction failure is `"FAILED"`; `strict_metrics` deferred. |
| **OD-E06** | Provenance input boundary (`E-G07a`) | **Approved: Option B — UNKNOWN Provenance** — pass `orfs_commit=None` (`OrfsProvenanceStatus.UNKNOWN`) unconditionally in M1.4e (`ORFSAdapter` only writes static `PINNED_ORFS_COMMIT`), `CornerMode.SINGLE`, `corner=None`. |

---

## 2. Detailed Approved Decision Contracts

### `OD-E01` — Hybrid B/D Workflow Extraction Lifecycle (`E-G01a`)
- **Verified Stage Inventory**: `STAGE_ORDER` (`stages.py`) contains 11 stages (`rtl_simulation`, `synthesis`, `floorplan`, `power_planning`, `placement`, `cts`, `routing`, `sta`, `drc`, `lvs`, `gds_export`), all valid `CanonicalStage` members.
- **Unknown/Invalid Stage Identifiers**: `parse_canonical_stage(s)` raises `ValidationError` (no silent filtering).
- **Empty `stages_to_run`**: `requested_workflow_endpoint = None`, `metrics_extraction_status = "SKIPPED"`, `manifest.status = "FAIL"` (`manifest.py:89-90`).
- **Missing DAG Prerequisites (`fail_fast=False`)**: `WorkflowEngine` constructs `ExtractionContext(..., strict_dag=False)`. `_find_missing_prerequisites` (`definitions.py:369-386`) records `STAGE-DAG-01` (`ERROR`, `FAILED`) in `context.dag_diagnostics` without crashing.
- **Context Construction Failure**: Any `ValidationError` raised by `ExtractionContext(...)` sets `metrics_extraction_status = "FAILED"`, appends to `manifest.errors`, and leaves canonical ref fields `None`.
- **Failed / Skipped / Unsupported Stage Artifacts**: Excluded from `executed_stages` (only `StageState.PASS` included), so `is_observation_stage_eligible` (`definitions.py:420-428`) strictly rejects their artifacts. No `executed_stages=None` fallback is used in workflow-controlled extraction.

### `OD-E02` — Option B Backend & Mock Dispatch (`E-G02`)
- `effective_mock = self.mock or (self.config.toolchain.backend == ToolBackend.MOCK)` prevents `ToolBackend.MOCK` with `mock=False` from ever launching real tools.
- Real ORFS (`not effective_mock` and `ToolBackend.ORFS`) dispatches `get_adapter_for_stage(stage, backend="orfs")` and extracts via `MetricsCoordinator`.
- Legacy mock (`effective_mock`) dispatches legacy adapters (`backend=None`, `mock=True`) and extracts via `MetricsExtractor` (`metrics_extraction_status="LEGACY"`).
- No file-presence-based extractor selection or silent dual extraction.

### `OD-E03` — Option B Linked Manifest Persistence & Integrity (`E-G03a`, `E-G03b`)
- `requested_workflow_endpoint`: Set when `stages_to_run` is non-empty (`stages_to_run[-1]`, else `None`), retained regardless of extraction outcome.
- `metrics_extraction_status`: Set to `"SUCCESS"`, `"FAILED"`, `"SKIPPED"`, or `"LEGACY"` according to actual outcome; does not require `metrics_manifest.json` persistence for `FAILED`, `SKIPPED`, or `LEGACY`.
- Canonical reference fields (`metrics_manifest_path`, `metrics_schema_version`, `metrics_provenance_hash`, `metrics_validation_status`): Default to `None`; populated **only** after `metrics_manifest.json` atomic replacement succeeds; remain `None` for `FAILED`, `SKIPPED`, and `LEGACY`.
- `Manifest.metrics`: `{}` on canonical runs; populated legacy dict on successful `LEGACY` runs; `{}` on legacy extraction failure (`metrics_extraction_status = "FAILED"`). Historical `v1.0.0` manifests lacking these fields remain readable (`None`).
- `Manifest.load_metrics_manifest(manifest_path)` distinguishes:
  1. **Reference hash equality**: `manifest["metrics_provenance_hash"] == loaded.provenance_hash`
  2. **Canonical content verification**: `verify_provenance_hash(loaded, relative_to=run_dir, strict_version=True) == "VERIFIED"` (`registry.py:210-236`), detecting canonical content tampering even when both stored hashes agree.
  3. **Original source-artifact verification**: `verify_provenance_hash` hashes `loaded.to_dict()`, not raw source files on disk — missing original source artifacts do not reject otherwise valid historical manifests.
- Rejects with `ManifestError` (no silent legacy fallback): unsafe path (`!= "metrics_manifest.json"`, absolute, `..`, symlink escape), missing/corrupt JSON, invalid `RunMetricsManifest.from_json` schema, `schema_version != "2.0.0"`, `run_id`/`design_name` mismatch, `metrics_schema_version` / `metrics_validation_status` / `metrics_provenance_hash` mismatch, `verify_provenance_hash != "VERIFIED"`, and inconsistent partial linked fields.

### `OD-E04` — Option B Conservative Comparison & Consumer Semantics (`E-G05a`, `E-G05b`)
- All 6 `MeasurementStatus` values (`MEASURED`, `TOOL_REPORTED`, `CALCULATED`, `ESTIMATED`, `UNAVAILABLE`, `INVALID`) are renderable.
- Cross-schema `v1 vs v2` displays both schemas and suppresses numeric deltas (`incomparable_reason="schema_mismatch"`). No invented aliases.
- `ESTIMATED` values render in reports and suppress numeric deltas (`incomparable_reason="estimated_status"`).
- `incomparable_reason` precedence: `missing_metric` → `schema_mismatch` → `invalid_status` → `unavailable_status` → `estimated_status` → `non_finite_or_bool` → `unit_mismatch` → `stage_mismatch` → `scope_mismatch` → `corner_mismatch`. Zero baseline (`val_a == 0`) computes `delta` and sets `pct_change = None`. Different `provenance_hash` alone never blocks comparison.

### `OD-E05` — Option C Execution, Extraction & Validation Outcome Separation (`E-G06a`)
- `Manifest.finalize()` (`manifest.py:69-92`) remains strictly backend stage status (`PASS`/`FAIL`). Zero eligible canonical stages does not imply backend `FAIL` if stages `PASS`ed. Legacy extraction failure sets `metrics_extraction_status="FAILED"`. `strict_metrics` stays deferred.

### `OD-E06` — Option B `UNKNOWN` Provenance Input Boundary (`E-G07a`)
- M1.4e passes `orfs_commit=None` (`OrfsProvenanceStatus.UNKNOWN`) unconditionally (static `PINNED_ORFS_COMMIT` and Docker image digests are not treated as verified runtime commit evidence), `design_name=config.design.name`, `run_id=artifacts.run_id`, `platform=config.platform.name`, `tool_backend=config.toolchain.backend.value`, `corner_mode=CornerMode.SINGLE`, `corner=None`.
