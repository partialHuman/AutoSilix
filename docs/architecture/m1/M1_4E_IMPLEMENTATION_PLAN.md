# AutoSilix Phase M1.4e — Phased Implementation Plan

- **Document Identifier**: `M1_4E_IMPLEMENTATION_PLAN.md`
- **Plan Version**: `Rev 1.1`
- **Closure Status**: **M1.4e COMPLETE & FROZEN (`6bba92919b38ecc0e5344238a6238121872f13ee`) — PUBLICATION PENDING SEPARATE AUTHORIZATION**
- **Governing Design Specification**: [M1_4E_DESIGN_SPECIFICATION.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/M1_4E_DESIGN_SPECIFICATION.md) (`Rev 1.1`)
- **Decision Register**: [M1_4E_ARCHITECTURAL_DECISIONS.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/M1_4E_ARCHITECTURAL_DECISIONS.md) (`Rev 1.1`)
- **Repository / Accepted Main**: `partialHuman/AutoSilix` / `4462ce6dfd47fcaa9f394650fe39d714f091c794`
- **Development Branch**: `feat/m1-4e-workflow-metrics-integration`

---

## 1. Approved Checkpoint Sequence & Ownership

| Checkpoint | Objective & Ownership | Dependencies | Exact File Scope | Frozen Files | Proposed Commit *(Requires Separate Authorization)* |
|---|---|---|---|---|---|
| **`M1.4e.0`** | Governance closure (`OD-E01–OD-E06`, `Rev 1.0` docs) | `4462ce6d` | `docs/architecture/m1/M1_4E_*.md` | All `src/`, `tests/` | `docs(metrics): approve M1.4e design specification and ADRs` *(Current)* |
| **`M1.4e.1`** | **Manifest integrity & persistence** (`E-REQ-03..06`, `E-G03a`, `E-G03b`, `E-G04`): additive fields, exact `"metrics_manifest.json"` link, `verify_provenance_hash(strict_version=True)`, `.tmp` cleanup & orphan preservation | `M1.4e.0` | `src/autosilix/manifest.py`, `tests/unit/test_manifest.py` | `M1.4d` modules, `artifacts.py` | `feat(manifest): add linked RunMetricsManifest v2.0.0 persistence (M1.4e.1)` |
| **`M1.4e.2`** | **Consumer rendering & comparison** (`E-REQ-07`, `E-REQ-08`, `E-G05a`, `E-G05b`): all 6 `MeasurementStatus` values, `source_file=None` guard, `v1 vs v2` suppression, `ESTIMATED` suppression, semantic gates & `incomparable_reason` | `M1.4e.1` | `src/autosilix/report.py`, `src/autosilix/compare.py`, `tests/unit/test_report.py`, `tests/unit/test_compare.py` | `M1.4d` modules | `feat(metrics): add v2.0.0 status-aware reporting and comparison (M1.4e.2)` |
| **`M1.4e.3`** | **Workflow lifecycle, backend dispatch & context** (`E-REQ-01..02`, `E-REQ-09..11`, `E-G01a`, `E-G06a`, `E-G07a`): Hybrid B/D, `effective_mock`, `orfs_commit=None`, orthogonal outcomes, legacy failure -> `"FAILED"` | `M1.4e.1` | `src/autosilix/workflow.py`, `tests/unit/test_workflow_metrics.py` | `adapters/*`, `config.py`, `M1.4d` modules | `feat(workflow): integrate MetricsCoordinator into WorkflowEngine (M1.4e.3)` |
| **`M1.4e.4`** | **CLI & offline E2E verification** (`E-REQ-12`): `cmd_run`/`status`/`report`/`compare`, exit codes, offline staged-ORFS E2E, legacy regression & independent audit | `M1.4e.2`, `M1.4e.3` | `src/autosilix/cli.py`, `tests/unit/test_cli.py`, `tests/integration/test_e2e_mock_flow.py`, `tests/integration/test_failure_injection.py` | `M1.4d` modules, `docker/path.py`, `eda/` | `feat(cli): surface v2.0.0 metrics manifest in CLI and E2E tests (M1.4e.4)` |

---

## 2. Requirement-to-Test Traceability Matrix

| Req ID | Decision | Upstream Contract | Checkpoint | File Scope | Planned Regression Tests | Acceptance Criterion |
|---|---|---|---|---|---|---|
| `E-REQ-01` | `OD-E01` | `stages.py`, `definitions.py:340,420` | `M1.4e.3` | `workflow.py` | `test_workflow_hybrid_bd_full_partial_empty_unsupported_and_noncanonical` | `PASS`-only `executed_stages`; `0` pass -> `SKIPPED`; unknown stage -> `ValidationError`; `STAGE-DAG-01` preserved |
| `E-REQ-02` | `OD-E02` | `config.py:31`, `adapters/__init__.py:12` | `M1.4e.3` | `workflow.py` | `test_workflow_backend_mock_matrix_all_6_cases` | `ToolBackend.MOCK` + `mock=False` enforces `effective_mock=True`; ORFS `mock=False` uses `MetricsCoordinator` |
| `E-REQ-03` | `OD-E03` | `models.py` `v2.0.0` | `M1.4e.1` | `manifest.py` | `test_linked_manifest_atomic_write_and_empty_canonical_metrics` | Atomic `.tmp` -> `replace`; `Manifest.metrics == {}` on canonical runs |
| `E-REQ-04` | `OD-E03` | `manifest.py` `v1.0.0` | `M1.4e.1` | `manifest.py` | `test_additive_field_lifecycles_and_legacy_failure_status` | Ref fields `None` unless persistence succeeds; legacy failure -> `"FAILED"`; historical `v1` readable |
| `E-REQ-05` | `OD-E03` | `registry.py:210` (`canon_typed_v1`) | `M1.4e.1` | `manifest.py` | `test_load_metrics_manifest_rejects_tampered_unsafe_missing_and_allows_missing_sources` | `verify_provenance_hash == "VERIFIED"` enforced; tampered content rejected; missing raw sources allowed |
| `E-REQ-06` | `OD-E03` | `artifacts.py:49` | `M1.4e.1` | `manifest.py` | `test_two_file_persistence_tmp_cleanup_and_orphan_recovery` | `.tmp` cleaned on metrics write error; orphan `metrics_manifest.json` preserved on `manifest.json` error |
| `E-REQ-07` | `OD-E04` | `models.py` (`MeasurementStatus`) | `M1.4e.2` | `report.py` | `test_report_generator_all_6_statuses_none_source_and_od06` | Zero `TypeError` on `source_file=None`; all 6 statuses + `ESTIMATED` + `OD-06` rendered |
| `E-REQ-08` | `OD-E04` | `models.py`, `definitions.py` | `M1.4e.2` | `compare.py` | `test_comparator_cross_schema_estimated_corner_unit_zero_baseline_and_hash_independence` | `v1 vs v2` (`schema_mismatch`), `ESTIMATED` (`estimated_status`), unit/stage/scope/corner gates, `val_a==0` |
| `E-REQ-09` | `OD-E05` | `manifest.py:69` | `M1.4e.3` | `workflow.py` | `test_workflow_orthogonal_backend_extraction_and_validation_outcomes` | `manifest.status` independent of `metrics_extraction_status` / `metrics_validation_status` |
| `E-REQ-10` | `OD-E06` | `orfs.py:254`, `registry.py:1088` | `M1.4e.3` | `workflow.py` | `test_workflow_passes_orfs_commit_none_and_single_corner` | `orfs_commit=None -> UNKNOWN`; `CornerMode.SINGLE`, `corner=None` |
| `E-REQ-11` | `OD-E01` | `registry.py:1346` | `M1.4e.3` | `workflow.py` | `test_workflow_zero_artifact_extraction_no_sel_all_unavail` | Empty pool != `SEL-ALL-UNAVAILABLE-01`; no hardcoded `56` |
| `E-REQ-12` | `OD-E02..05` | `legacy.py`, `cli.py` | `M1.4e.4` | `cli.py`, tests | `test_cli_exit_codes_and_legacy_325_unit_baseline` | `cmd_run` (`0`/`1`/`2`), `cmd_report`/`compare` (`1` on `ManifestError`); all 325 existing unit tests pass |

---

## 3. Completed Checkpoint History & Verified Final Regression Baseline (`Rev 1.1`)

All timestamps below are verified **Git commit timestamps** (`+0530`), not substituted for unverified approval timestamps:

| Checkpoint | Final Commit SHA | Commit Timestamp | Status |
|---|---|---|---|
| `M1.4e.0` | `7cd17809d0bf4e636ae3bbcc4ee05f3e111d117d` | `2026-12-07 23:12:08 +0530` | Closed |
| `M1.4e.1` (`+CP1, +CP2`) | `4b7c90ec0460817e4bcd5d211f0adecaf0c7ba40` | `2026-12-08 15:04:24 +0530` | Closed |
| `M1.4e.2` (`+CP1, +CP2, +CP3`) | `80a6d836d94331701c64074c40868e6a3f89bb92` | `2026-12-23 17:09:27 +0530` | Closed |
| `M1.4e.3` | `fdeb871e6cb0d7265613a93785599767635f63e2` | `2026-12-25 19:51:48 +0530` | Closed |
| `M1.4e.4` (`+CP1`) | `6bba92919b38ecc0e5344238a6238121872f13ee` | `2026-12-27 17:18:58 +0530` | Closed & Frozen |

- **Verified Local Final Baseline (`Python 3.14.7`, Windows 11):** `460` unit tests passed (`24` CLI, `30` workflow, `57` manifest, `16` report, `23` compare), `12` integration tests passed, `5` environment-gated skips (4 Docker/ORFS, 1 `iverilog` — not counted as passed), Ruff and `git diff --check` exit `0`.
- **Retained Limitations:** `E4-CP1-R01`–`E4-CP1-R03`, `E3-R01`–`E3-R05`, `CP1-R02`, `CP1-R03`, `CP2-R03`, `CP3-R01`, deferred `OD-01`–`OD-03`.
- **Pending Publication Gates:** Independent review of this governance closure commit, followed by separately authorized push/PR and green native Linux CI (`Python 3.10`–`3.13`), Ruff, RTL checks, and GitGuardian.
