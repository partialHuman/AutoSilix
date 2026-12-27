# AutoSilix Phase M1.4e — Architectural Decisions (`OD-E01` – `OD-E06`)

- **Document Identifier**: `M1_4E_ARCHITECTURAL_DECISIONS.md`
- **Document Version**: `Rev 1.1`
- **Closure Status**: **M1.4e COMPLETE & FROZEN (`6bba92919b38ecc0e5344238a6238121872f13ee`) — PUBLICATION PENDING SEPARATE AUTHORIZATION**
- **Original Governance Baseline**: `Rev 1.0` (`7cd17809d0bf4e636ae3bbcc4ee05f3e111d117d`, commit timestamp `2026-12-07 23:12:08 +0530`)
- **Repository**: `partialHuman/AutoSilix`
- **Development Branch**: `feat/m1-4e-workflow-metrics-integration`
- **Accepted Main Baseline**: `4462ce6dfd47fcaa9f394650fe39d714f091c794` (`PR #4` merged)
- **Preserved Experiment Branch**: `experiment/gcd-exp07-architecture-study` (`21461010fe4362fdf71aaf6feec948c95319cf9e`)
- **Frozen Upstream Contracts**: `M1_4D_DESIGN_SPECIFICATION.md` (`Rev 2.8`), `M1_4D_IMPLEMENTATION_PLAN.md` (`Rev 1.3`), Schema `v2.0.0`, `canon_typed_v1`, `PR4-F01` (`docker/path.py`), `325` unit tests (`341` non-gated CI tests).

> [!IMPORTANT]
> **Governance Closure Record (`Rev 1.1`):** All M1.4e production checkpoints (`M1.4e.1`–`M1.4e.4`) are formally closed and frozen at commit `6bba92919b38ecc0e5344238a6238121872f13ee`. Commit timestamps are recorded strictly as Git commit metadata and are **not** substituted for unverified approval timestamps. Native Linux `Python 3.10`–`3.13` CI and branch publication remain pending separate owner authorization.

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
- **Owner-Approved Clarification (`E3-P01` Alternative A, `M1.4e.3`):** Adapter execution always passes `mock=effective_mock` so real `OPENROAD` and `YOSYS` runs retain real legacy adapter behavior; canonical extraction (`MetricsCoordinator`) is restricted strictly to real `ORFS` (`not effective_mock and backend == ToolBackend.ORFS`).
- Real `ORFS` dispatches `get_adapter_for_stage(stage, backend="orfs")` and extracts via `MetricsCoordinator`.
- Legacy/non-ORFS execution dispatches legacy adapters (`backend=None`, `mock=effective_mock`) and extracts via `MetricsExtractor` (`metrics_extraction_status="LEGACY"`).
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

### `OD-E05` — Option C Execution, Extraction & Validation Outcome Separation (`E-G06a`, `E4-F02`, `E4-F04 Option A`, `E4-P02 Alternative S2`)
- `Manifest.finalize()` (`manifest.py:307-330`) remains strictly backend stage status (`PASS`/`FAIL`): empty `stages={}` yields `FAIL`; all-`SKIPPED` and all-`UNSUPPORTED` runs with non-empty `stages` yield backend `PASS` with `metrics_extraction_status="SKIPPED"`.
- Zero eligible canonical stages does not imply backend `FAIL` if stages passed/skipped/unsupported. Legacy extraction failure sets `metrics_extraction_status="FAILED"`. `strict_metrics` stays deferred.
- **CLI Visibility & Exception Classification (`M1.4e.4`–`CP1`):**
  - `cmd_status` is metadata-only (`Manifest.load()` only; never loads/verifies `metrics_manifest.json`) with additive recorded outcome fields (`Requested Endpoint`, `Metrics Extraction`, `Metrics Validation`, `Metrics Manifest`) omitted when `None` (`E4-F04 Option A`).
  - `cmd_status`, `cmd_report`, and `cmd_compare` enclose `try: locate_manifest(...) except FileNotFoundError: return 1` **inside** `try ... except AutoSilixError -> 1 ... except Exception -> 2`, so missing requested runs and `AutoSilixError` subclasses exit `1` while all unexpected operational errors exit `2` (`E4-F02`, `E4-P02 Alternative S2`).

### `OD-E06` — Option B `UNKNOWN` Provenance Input Boundary (`E-G07a`)
- M1.4e passes `orfs_commit=None` (`OrfsProvenanceStatus.UNKNOWN`) unconditionally (static `PINNED_ORFS_COMMIT` and Docker image digests are not treated as verified runtime commit evidence), `design_name=config.design.name`, `run_id=artifacts.run_id`, `platform=config.platform.name`, `tool_backend=config.toolchain.backend.value`, `corner_mode=CornerMode.SINGLE`, `corner=None`.

---

## 3. Retained Limitations & Deferred Scope (`Rev 1.1`)

- **Regression-coverage limitations (`M1.4e.4-CP1`):** `E4-CP1-R01`, `E4-CP1-R02`, `E4-CP1-R03`.
- **Audit/implementation limitations:** `E3-R01`–`E3-R05`, `CP1-R02`, `CP1-R03`, `CP2-R03`, `CP3-R01`.
- **Deferred decisions & milestones:** `OD-01`–`OD-03`, `strict_metrics`, provenance discovery, multi-corner execution, and `M1.5`.
- **Environment-gated verification (unexecuted locally; not counted as passed):** 4 Docker/ORFS-gated integration tests (`test_docker_integration.py` ×3, `test_orfs_smoke.py` ×1) and 1 `iverilog`-gated integration test (`test_rtl_simulation.py` ×1).
- **Publication gate:** Native Linux GitHub Actions matrix (`Python 3.10`–`3.13`), Ruff, RTL checks, and GitGuardian pending separate publication authorization.
