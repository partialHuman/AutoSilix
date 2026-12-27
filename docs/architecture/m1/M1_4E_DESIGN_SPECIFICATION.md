# AutoSilix Phase M1.4e — WorkflowEngine & Legacy Metrics Integration Design Specification

- **Document Identifier**: `M1_4E_DESIGN_SPECIFICATION.md`
- **Document Version**: `Rev 1.1`
- **Governance Status**: **M1.4e COMPLETE & FROZEN (`6bba92919b38ecc0e5344238a6238121872f13ee`) — PUBLICATION PENDING SEPARATE AUTHORIZATION**
- **Original Governance Baseline**: `Rev 1.0` (`7cd17809d0bf4e636ae3bbcc4ee05f3e111d117d`, commit timestamp `2026-12-07 23:12:08 +0530`)
- **Repository**: `partialHuman/AutoSilix`
- **Development Branch**: `feat/m1-4e-workflow-metrics-integration`
- **Accepted Main Baseline**: `4462ce6dfd47fcaa9f394650fe39d714f091c794` (`PR #4` merged)
- **Upstream Frozen Specifications**: `M1_4D_DESIGN_SPECIFICATION.md` (`Rev 2.8`), `M1_4D_IMPLEMENTATION_PLAN.md` (`Rev 1.3`), Schema `v2.0.0`, `canon_typed_v1`, `PR4-F01` (`docker/path.py`)

> [!IMPORTANT]
> **M1.4e Closure (`Rev 1.1`):** All four production checkpoints (`M1.4e.1`–`M1.4e.4`) are implemented, independently audited, and frozen at `6bba92919b38ecc0e5344238a6238121872f13ee`. Reconciles `E-REQ-02` (`E3-P01` Alternative A), Row 5 `Manifest.finalize()` semantics, and `E-REQ-12` (`E4-F02`, `E4-F04 Option A`, `E4-P02 Alternative S2`). Commit timestamps are not substituted for unverified approval timestamps.

---

## 1. Scope & Frozen Boundaries
- **Editable Scope (`M1.4e`)**: `src/autosilix/manifest.py`, `src/autosilix/report.py`, `src/autosilix/compare.py`, `src/autosilix/workflow.py`, `src/autosilix/cli.py`.
- **Frozen (`Do Not Modify`)**: All `src/autosilix/metrics/*` modules (`models.py`, `definitions.py`, `normalizer.py`, `validator.py`, `registry.py`, `legacy.py`, `__init__.py`, `parsers/*`), `config.py`, `adapters/*`, `docker/*`, `eda/`, historical reports/fixtures, and M1.4d governance documents.

---

## 2. Normative Requirements (`Approved Governance Baseline`)

| ID | Normative Requirement |
|---|---|
| **E-REQ-01** | **Hybrid B/D Lifecycle (`OD-E01`)**: Record `requested_workflow_endpoint = self.stages_to_run[-1]` (`None` if empty). Validate every `self.stages_to_run` entry via `parse_canonical_stage` (unknown stage raises `ValidationError`; all 11 `STAGE_ORDER` stages are canonical). Collect `passed_canonical_stages` strictly from `StageState.PASS` stages. If empty, skip coordinator (`metrics_extraction_status="SKIPPED"`, no `executed_stages=None` fallback). Otherwise call `MetricsCoordinator.extract` with `requested_stage=passed_canonical_stages[-1]`, `executed_stages=tuple(passed_canonical_stages)`, `strict_dag=False` (`STAGE-DAG-01` preserved in `dag_diagnostics`). |
| **E-REQ-02** | **Backend & Mock Dispatch (`OD-E02`, `E3-P01` Alt A)**: `effective_mock = self.mock or (self.config.toolchain.backend == ToolBackend.MOCK)`. Adapter execution always passes `mock=effective_mock`. When `not effective_mock and backend == ToolBackend.ORFS`, dispatch `get_adapter_for_stage(stage, backend="orfs")` + `MetricsCoordinator`. Otherwise dispatch legacy adapters (`backend=None`, `mock=effective_mock`) + `MetricsExtractor` (`OPENROAD`/`YOSYS` with `mock=False` retain real legacy adapter behavior). |
| **E-REQ-03** | **Atomic Linked Persistence (`OD-E03`)**: Serialize `RunMetricsManifest.to_json()`, write atomically to `run_dir / "metrics_manifest.json"` (`.tmp` → `replace()`, unlink `.tmp` on failure) before `Manifest.finalize()`. Keep `Manifest.metrics == {}` on canonical runs. |
| **E-REQ-04** | **Separate Field Lifecycles (`OD-E03`, `E-G03a`)**: `requested_workflow_endpoint` set whenever `stages_to_run` is non-empty; `metrics_extraction_status` (`"SUCCESS"|"FAILED"|"SKIPPED"|"LEGACY"`) set per actual outcome (legacy failure -> `"FAILED"`); canonical ref fields (`metrics_manifest_path="metrics_manifest.json"`, `metrics_schema_version="2.0.0"`, `metrics_provenance_hash`, `metrics_validation_status`) populated **only** after `metrics_manifest.json` atomic replacement succeeds (else `None`). Historical `v1.0.0` manifests lacking these fields remain readable (`None`). |
| **E-REQ-05** | **Strict Linked-Manifest Integrity (`OD-E03`, `E-G03b`)**: `Manifest.load_metrics_manifest` returns `None` iff `metrics_manifest_path is None` (and all other canonical ref fields are `None`; inconsistent partial ref fields raise `ManifestError`). Rejects with `ManifestError` (no silent legacy fallback): path != `"metrics_manifest.json"`, symlink escape, missing/corrupt JSON, invalid `RunMetricsManifest.from_json`, `schema_version != "2.0.0"`, `run_id`/`design_name` mismatch, `metrics_provenance_hash` / `metrics_validation_status` / `metrics_schema_version` mismatch, or `verify_provenance_hash(loaded, relative_to=run_dir, strict_version=True) != "VERIFIED"`. Missing raw source artifacts on disk do **not** fail `verify_provenance_hash`. |
| **E-REQ-06** | **Two-File Failure Recovery (`E-G04`)**: If `manifest.json` write fails after `metrics_manifest.json` succeeds, preserve `metrics_manifest.json` as recoverable evidence; `ArtifactManager.initialize_run_dir(overwrite=False)` prevents accidental reuse. |
| **E-REQ-07** | **Status-Aware Reporting (`OD-E04`)**: `ReportGenerator` renders all 6 `MeasurementStatus` values (`MEASURED`, `TOOL_REPORTED`, `CALCULATED`, `ESTIMATED`, `UNAVAILABLE`, `INVALID`), guards `source_file=None` (`"-"`), renders `value=None` (`"N/A"`/`"INVALID"`), and surfaces `validation_status`, `provenance_hash`, and `OD-06` omitted diagnostics in Markdown, JSON, and CSV. |
| **E-REQ-08** | **Semantic & Cross-Schema Comparison (`OD-E04`, `E-G05a`, `E-G05b`)**: `RunComparator` compares `v1 vs v1` and `v2 vs v2`; `v1 vs v2` suppresses numeric deltas (`incomparable_reason="schema_mismatch"`). `ESTIMATED` values suppress numeric deltas (`incomparable_reason="estimated_status"`). Valid statuses (`MEASURED`, `TOOL_REPORTED`, `CALCULATED`, or legacy unflagged) require finite non-bool `int|float`, matching `unit`, `stage`, `analysis_scope`, and `corner` (`CornerMode.MULTI` without resolved corner -> `corner_mismatch`). Zero baseline (`val_a == 0`) computes `delta`, sets `pct_change=None`. Different `provenance_hash` alone never blocks comparison. |
| **E-REQ-09** | **Outcome Separation (`OD-E05`, `E-G06a`)**: `Manifest.finalize()` sets `manifest.status` (`PASS`/`FAIL`) strictly from backend stages; `metrics_extraction_status` and `metrics_validation_status` remain orthogonal; `strict_metrics` deferred. |
| **E-REQ-10** | **Provenance Input Boundary (`OD-E06`, `E-G07a`)**: Pass `orfs_commit=None` (`UNKNOWN`), `design_name=config.design.name`, `run_id=artifacts.run_id`, `platform=config.platform.name`, `tool_backend=config.toolchain.backend.value`, `corner_mode=CornerMode.SINGLE`, `corner=None`. |
| **E-REQ-11** | **Empty-Pool Fidelity (`E-G08`)**: Do not hardcode `56`; empty directory yields catalog `UNAVAILABLE`, `val_status=PASSED`, `selection_diagnostics=[]` (distinct from `SEL-ALL-UNAVAILABLE-01`). |
| **E-REQ-12** | **Legacy & CLI Compatibility (`E4-F02`, `E4-F04 Option A`, `E4-P02 Alternative S2`)**: `legacy.py` and `metrics/__init__.py` remain frozen. `cmd_report` uses `ReportGenerator.load_report_inputs()` and passes `metrics_manifest`. `cmd_status` is metadata-only (`Manifest.load()` only) with additive recorded fields. `cmd_run` preserves exit codes (`0` `PASS`, `1` `FAIL`/`AutoSilixError`, `2` unexpected `Exception`). `cmd_status`, `cmd_report`, and `cmd_compare` enclose `locate_manifest` `FileNotFoundError` (`1`) inside `AutoSilixError` (`1`) / unexpected `Exception` (`2`). |

---

## 3. Field-Presence & Outcome-State Matrix (`E-G03a`, `E-G06a`)

| Scenario | Stage States | `manifest.status` | `metrics_extraction_status` | `metrics_validation_status` | Canonical Ref Fields | `Manifest.metrics` | Errors / Warnings | Persisted Files | `cmd_run` Exit |
|---|---|---|---|---|---|---|---|---|---|
| 1. Canonical PASS + Valid | `PASS` | `PASS` | `"SUCCESS"` | `"PASSED"` | Populated | `{}` | None | `manifest.json` + `metrics_manifest.json` | `0` |
| 2. Legacy `mock=True` PASS | `PASS` | `PASS` | `"LEGACY"` | `None` | `None` | Legacy dict | None | `manifest.json` | `0` |
| 3. Legacy extraction failure | `PASS` | `PASS` | `"FAILED"` | `None` | `None` | `{}` | Error in `errors` | `manifest.json` | `0` |
| 4. Empty workflow (`stages=[]`) | `{}` | `FAIL` | `"SKIPPED"` | `None` | `None` | `{}` | Empty stages | `manifest.json` | `1` |
| 5. All-skipped / all-unsupported (`0` `PASS`) | `SKIPPED`/`UNSUPPORTED` | `PASS` *(per `Manifest.finalize()`)* | `"SKIPPED"` | `None` | `None` | `{}` | Warning if `UNSUPPORTED` | `manifest.json` | `0` |
| 6. Context construction `ValidationError` | `PASS` | `PASS` | `"FAILED"` | `None` | `None` | `{}` | Error in `errors` | `manifest.json` | `0` |
| 7. Canonical extraction exception | `PASS` | `PASS` | `"FAILED"` | `None` | `None` | `{}` | Error in `errors` | `manifest.json` | `0` |
| 8. Canonical persistence `OSError` | `PASS` | `PASS` | `"FAILED"` | `None` | `None` | `{}` | Error in `errors` (`.tmp` unlinked) | `manifest.json` | `0` |
| 9. Validator `FAILED` | `PASS` | `PASS` | `"SUCCESS"` | `"FAILED"` | Populated | `{}` | Warning in `warnings` | Both manifests | `0` |
| 10. Metric `INVALID` (`OD-05`) + Validator `PASSED` | `PASS` | `PASS` | `"SUCCESS"` | `"PASSED"` | Populated | `{}` | `SEL-AMBIG-STAGE-01` | Both manifests | `0` |
| 11. `OD-06` omission | `PASS` | `PASS` | `"SUCCESS"` | Validator status | Populated | `{}` | `SEL-UNREGISTERED-DEFINITION-CONFLICT-01` | Both manifests | `0` |
| 12. `manifest.json` write `OSError` | — | — | — | — | — | — | `OSError` raised | Orphaned `metrics_manifest.json` | `2` |
| 13. Linked manifest load failure (`cmd_report`/`compare`) | — | — | — | — | — | — | `ManifestError` raised | Existing on disk | `1` (`report`/`compare`) |
| 14. `ReportGenerator` failure | `PASS` | `PASS` | `"SUCCESS"` | `"PASSED"` | Populated | `{}` | Exception raised | Both manifests | `2` |

---

## 4. Deferred Decisions & Separate Checkpoint Authorization

- **Deferred (`OD-01–OD-03`)**: `clock_skew_setup` sign convention, `instance_area` filler policy, external GDS signoff DRC (`M1.5`), and `strict_metrics` CLI flag.
- **Retained Limitations (`Rev 1.1`)**: `E4-CP1-R01`–`E4-CP1-R03`, `E3-R01`–`E3-R05`, `CP1-R02`, `CP1-R03`, `CP2-R03`, `CP3-R01`, 4 Docker/ORFS-gated integration tests, 1 `iverilog`-gated integration test, and pending native Linux `Python 3.10`–`3.13` CI.
- **Publication Gate**: Branch push, PR, native Linux CI, and merge require separate explicit project-owner authorization.
