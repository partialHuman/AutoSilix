# AutoSilix Phase M1.4d — Phased Implementation Plan

- **Document Identifier**: `M1_4D_IMPLEMENTATION_PLAN.md`
- **Plan Version**: `Rev 1.3` *(Final M1.4d Closure — OD-05 Option 1 & OD-06 Option A)*
- **Authorization Status**: **CLOSED / ACCEPTED — M1.4d COMPLETE (M1.4e NOT AUTHORIZED)** *(M1.4d.1–M1.4d.4 (`3970bd71..4a0fd97f`), CP1 (`47de16ed`), and CP2 (`4a0fd97f`) are technically accepted (independent final audit verdict: **ACCEPT**; 310/310 unit tests, 34/34 registry tests, 20/20 CP2 tests, Ruff, and `git diff --check` passed; cumulative `3970bd71..4a0fd97f` diff: 4 files changed, 2570 insertions(+), 6 deletions(-); frozen schema `v2.0.0`, `canon_typed_v1`, and frozen modules preserved). Authorization history: CP2 implementation and commit `4a0fd97f` were reported before a separate explicit execution approval appeared in the review conversation, and the resulting implementation subsequently passed independent technical acceptance. M1.4e remains outside authorized scope; push/PR/merge/release have not occurred and are not authorized.)*
- **Governing Design Specification**: [M1_4D_DESIGN_SPECIFICATION.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/M1_4D_DESIGN_SPECIFICATION.md) (`Rev 2.8`)
- **Repository**: `partialHuman/AutoSilix` (`C:\Users\User\Documents\Projects\AutoSilix`)
- **Verified Branch**: `experiment/gcd-exp07-architecture-study`
- **Verified Baseline HEAD**: `6e6e4228ae30a792d457eaf90fcc752fc38c6265` (`6e6e422 fix(metrics): anchor TritonRoute completion check to standalone DRT-0198 record`)
- **Pinned ORFS Reference Commit**: `64939f3717ad7c694199ba04cb98924b98022868`

> [!IMPORTANT]
> **M1.4d FINAL CLOSURE (`Rev 1.3`):** M1.4d.1–M1.4d.4 (`3970bd71..4a0fd97f`), CP1 (`47de16ed`), and CP2 (`4a0fd97f`) are technically accepted (independent final audit verdict: **ACCEPT**; 310/310 unit tests, 34/34 registry tests, 20/20 CP2 tests, Ruff, and `git diff --check` passed; cumulative `3970bd71..4a0fd97f` diff: 4 files changed, 2570 insertions(+), 6 deletions(-); frozen schema `v2.0.0`, `canon_typed_v1`, and frozen modules preserved). Authorization history: CP2 implementation and commit `4a0fd97f` were reported before a separate explicit execution approval appeared in the review conversation, and the resulting implementation subsequently passed independent technical acceptance. M1.4e remains outside authorized scope; push/PR/merge/release have not occurred and are not authorized.

---

## Document Revision History

| Revision | Date | Summary of Plan Revisions |
|---|---|---|
| **Rev 1.0** | 2026-11-26 | Initial four-phase M1.4d implementation plan aligned to accepted design specification `Rev 2.6`. |
| **Rev 1.1** | 2026-11-27 | Addressed independent review findings **P-01–P-04**: (**P-01**) explicitly reconciled Section 8's compressed 4-bullet summary against Section 1's 5-step `ParserRegistry` dispatch sequence; (**P-02**) audited the Windows `rg` tool-invocation exit code 1 vs actual read-only historical M0.5/M0.6 file inventories (`reports/m0_5`, `reports/m0_6`, `experiments/gcd/m0_5`, `experiments/gcd/m0_6`) distinguishing genuine raw ORFS files, curated fixture gaps, schema v1.0 summaries, and valid offline tests; (**P-03**) codified strict governance gates required before choosing `OD-04` Option B (revised spec + `Rev 2.6` impact assessment + independent review + explicit user approval); (**P-04**) added hard failure assertions for `OD-04` Case 2b multi-source corroboration coverage and explicitly framed Option A selections for `OD-01`–`OD-04` as unapproved recommendations. *(Approved for M1.4d.1; `46-metric` count and `DAG edge symmetry` test wording later superseded by Rev 1.2.)* |
| **Rev 1.2** | 2026-11-27 | Documentation-only **F-02** / **R-01** reconciliation: corrected stated static metric catalog count from `46` to `56` (`15` timing, `4` power, `25` area, `9` physical, `3` DRC) across Sections 2 and 3; replaced obsolete `DAG edge symmetry vs stages.py` test wording in `M1.4d.1` (`Section 3`) with directed DAG dependency consistency and prerequisite parity against `stages.py`; updated governing specification reference to `Rev 2.7`; preserved historical `Rev 1.0–Rev 1.1` records, `OD-01–OD-04` dispositions, M1.4d.2 requirements, and M1.4d.2+ authorization boundary unchanged. |
| **Rev 1.3** | 2026-12-07 | **OD-05 (Option 1), OD-06 (Option A) & CP2 Amendment**: Added CP2 corrective plan strictly scoped to `src/autosilix/metrics/registry.py` and `tests/unit/test_metrics_registry.py` (preserving `MetricsCoordinator` as sole orchestration class, `CANONICAL_HASH_VERSION="canon_typed_v1"`, `_VOLATILE_HASH_KEYS`, and frozen `__init__.py` for CP2); specified `_ArtifactStageSelectionResult` (`empty`/`unique`/`ambiguous`), deterministic all-`UNAVAILABLE` handling + **OD-06 Option A** (`SEL-UNREGISTERED-DEFINITION-CONFLICT-01` conservative omission for conflicting unregistered `UNAVAILABLE` category/unit declarations), `INVALID` + `SEL-AMBIG-STAGE-01` validator/backfill separation, nonvolatile-input determinism with controlled volatile fields, full observation evidence retention, and proposed commit `fix(metrics): resolve ambiguous stage and unavailable definition selection` (not yet authorized). |

---

## 1. Baseline Verification & Repository State

Read-only verification at plan authoring time confirmed:

| Check | Verified Result | Notes |
|---|---|---|
| **Git Branch** | `experiment/gcd-exp07-architecture-study` | Matches expected baseline. |
| **Git HEAD** | `6e6e4228ae30a792d457eaf90fcc752fc38c6265` | Matches expected M1.4c F-02 remediation HEAD. |
| **Tracked Working Tree Diff** | Empty (`git diff --stat` produced zero lines) | Zero modified tracked files prior to this planning doc. |
| **Accepted Design Spec** | [M1_4D_DESIGN_SPECIFICATION.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/M1_4D_DESIGN_SPECIFICATION.md) (`Rev 2.6`) | Present at expected path; declares `**DESIGN SPECIFICATION ONLY — IMPLEMENTATION NOT AUTHORIZED**`. Untouched by this plan. |
| **Preserved Untracked Artifacts** | `AutoSilix_Claude_Review.zip`, `EXP06_REVIEW_REPORT.md`, `docs/architecture/`, `eda/`, `exp06_review.patch` | All preserved intact without clean, reset, stash, deletion, or bulk staging. |

---

## 2. Scope, Module Inventory & Non-Goals (`M1.4d` vs `M1.4e`)

### 2.1 Verified Existing vs. Proposed Repository Modules

Every path below distinguishes verified existing files from proposed M1.4d additions:

| Module / Directory | Status | Role Relative to M1.4d |
|---|---|---|
| [models.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/models.py) | `[Existing — Preserve]` | Schema `v2.0.0`: `MeasurementStatus`, `MetricCategory`, frozen `CalculationInput` (single `source_file`/`source_file_sha256` slot), `MetricValue` (`is_reconstructed`, `compute_effective_fmax`), `RunMetricsManifest`, `validate_sha256_hash`. Unmodified in M1.4d unless **OD-04** schema change is explicitly approved before `M1.4d.4`. |
| [base.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/base.py) | `[Existing — Preserve]` | `PINNED_ORFS_COMMIT`, `BaseReportParser` ABC (`compute_sha256`, `resolve_source_path`). |
| [_common.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/_common.py) | `[Existing — Preserve]` | `PowerConsistencyResult`, `parse_finite_numeric`, `normalize_power_unit_label`, `normalize_power_to_mw`, `compute_half_ulp_mw`, `build_invalid_metric`, `evaluate_power_consistency`. |
| [synth_json.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/synth_json.py), [yosys_log.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/yosys_log.py) | `[Existing — Preserve]` | `OrfsSynthJsonParser`, `YosysLogParser`, `YosysStatParser`. Registered in `ParserRegistry` without changing parser internals. |
| [signoff_json.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/signoff_json.py), [finish_rpt.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/finish_rpt.py), [route_log.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/route_log.py) | `[Existing — Preserve]` | `OrfsSignoffJsonParser` (`clock_period_ns`, `timing_analysis_valid`, `_detect_corner`), `OpenSTAFinishParser`, `TritonRouteLogParser`. Registered in `ParserRegistry` without changing parser internals. |
| [stages.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/stages.py) | `[Existing — Read-Only Reference]` | Source of AutoSilix workflow stage names (`STAGE_ORDER`, `STAGE_DEPENDENCIES`). |
| [orfs.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/adapters/orfs.py) | `[Existing — Read-Only Reference]` | Source of `PINNED_ORFS_COMMIT` and `STAGE_TO_ORFS_TARGET` backend execution equivalence (`sta`/`gds_export`/`finish` -> `"finish"`, `power_planning` -> `"floorplan"`, `routing` -> `"route"`). |
| [exceptions.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/exceptions.py) | `[Existing — Read-Only Reference]` | `AutoSilixError`, `ValidationError`, `MetricsExtractionError` (`M1.4d` subclasses `ValidationError` / `MetricsExtractionError` cleanly). |
| [legacy.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/legacy.py), [workflow.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/workflow.py) | `[Existing — M1.4e Boundary]` | `MetricsExtractor` / `WorkflowEngine` remain untouched during all four M1.4d subphases. |
| [__init__.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/__init__.py) | `[Existing — Additive Export in M1.4d.4]` | Currently exports M1.4a–c + legacy symbols; gains additive M1.4d public exports in `M1.4d.4` only. |
| `src/autosilix/metrics/definitions.py` | `[Proposed — M1.4d.1]` | Canonical DAG, backend target equivalence, `ReportRole`, `ScopeType`/`AnalysisScope`, `CornerIdentity`/`CornerMode`, `LexicalTokenKey`, `PrecisionPolicy`, `MetricObservation`, immutable `MetricDefinition` (`MappingProxyType`), 56-metric `MetricDefinitionRegistry`, requested-vs-artifact stage authority resolver. |
| `src/autosilix/metrics/registry.py` | `[Proposed — M1.4d.1 & M1.4d.4]` | `M1.4d.1`: `ParserRegistry`, `ParserRegistration`, `AmbiguousParserError`, `OrfsProvenanceStatus`, deterministic 5-step dispatch. `M1.4d.4`: `MetricsCoordinator`, `MetricsRegistry`, `CanonicalHashCollisionError`, `_canon_json`, `_encode_typed`, `clock_period` reconciliation. |
| `src/autosilix/metrics/normalizer.py` | `[Proposed — M1.4d.2]` | `MetricsNormalizer`, `NormalizationResult`, `(value, unit)` idempotent scaling, lexical precision retention, `strict_definitions` mapping behavior, batch non-discarding diagnostics. |
| `src/autosilix/metrics/validator.py` | `[Proposed — M1.4d.3]` | `MetricsValidator`, `ValidationStatus`, `ValidationSeverity`, `ValidationDisposition`, `ValidationFinding`, `ToleranceTier`, 4-layer rule engine (`TIM-INTRA-01`, `TIM-XREF-01`, scoped OpenSTA count equivalence, `XM-*`, `CornerMode` isolation). |
| Existing unit/fixture suites (`tests/unit/test_metric_models.py`, `test_synth_parsers.py`, `test_signoff_parsers.py`, `test_metrics.py`, `tests/fixtures/metrics/m1_3c_synth/*`, `m0_6_signoff/*`) | `[Existing — Preserve & Regress]` | Verified regression anchors; existing fixtures reused read-only in `M1.4d.4`. |
| `tests/unit/test_metrics_definitions_and_parser_registry.py` | `[Proposed — M1.4d.1]` | Phase 1 unit & adversarial tests. |
| `tests/unit/test_metrics_normalizer.py` | `[Proposed — M1.4d.2]` | Phase 2 unit & adversarial tests. |
| `tests/unit/test_metrics_validator.py` | `[Proposed — M1.4d.3]` | Phase 3 unit & adversarial tests. |
| `tests/unit/test_metrics_registry.py`, `tests/fixtures/metrics/synthetic/coordinator/*` | `[Proposed — M1.4d.4]` | Phase 4 coordinator, canonical hash, reconciliation, historical reconstruction boundary & end-to-end fixture tests. |

### 2.2 Explicit Non-Goals (Scope Guardrails)
- **No M1.4e Integration**: Do **not** modify `WorkflowEngine` ([workflow.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/workflow.py)), `Manifest v1.0.0` ([manifest.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/manifest.py)), `RunComparator` ([compare.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/compare.py)), `ReportGenerator` ([report.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/report.py)), `cli.py`, or `legacy.py` in M1.4d.
- **No Parser Rewrites**: Do **not** alter `OrfsSynthJsonParser`, `YosysLogParser`, `OrfsSignoffJsonParser`, `OpenSTAFinishParser`, `TritonRouteLogParser`, `base.py`, or `_common.py`.
- **No Unapproved `models.py` Changes**: `models.py` stays frozen at `v2.0.0` unless the user explicitly approves an **OD-04** schema extension prior to `M1.4d.4`.
- **No Live EDA or Docker Execution**: All M1.4d tests execute offline against curated `m1_3c_synth`, `m0_6_signoff`, historical `reports/m0_5/`/`reports/m0_6/`, and synthetic fixtures.

---

## 3. Phased Implementation Breakdown

---

### Phase `M1.4d.1` — Core Models & Parser Registry

#### Scope & Design Responsibilities (`Rev 2.6` Sections 4, 5, 6, 8)
1. **Execution-Aware Stage DAG & Attribution**:
   - `CanonicalStage` enum covering AutoSilix stages plus `FINISH` (`RTL_SIMULATION` -> `SYNTHESIS` -> `FLOORPLAN` -> `POWER_PLANNING` -> `PLACEMENT` -> `CTS` -> `ROUTING` -> incomparable sibling leaves `STA`, `FINISH`, `DRC`, `LVS`, `GDS_EXPORT`).
   - `CANONICAL_STAGE_DEPENDENCIES` preserving zero sibling-to-sibling edges (neither `STA -> FINISH`, `FINISH -> DRC`, nor `DRC -> LVS`).
   - `BACKEND_TARGET_EQUIVALENCE` derived directly from `STAGE_TO_ORFS_TARGET` (`sta`, `gds_export`, `finish` -> `"finish"`; `power_planning` -> `"floorplan"`; `routing` -> `"route"`).
   - `ExtractionContext` with `executed_stages` validation: unknown stage / duplicate stage / missing `requested_stage` when `executed_stages is not None` -> raise `ValidationError`; skipped prerequisite -> raise `ValidationError` when `strict_dag=True`, else emit `ValidationFinding("STAGE-DAG-01", "stage", ERROR, FAILED)` cleanly without inventing execution.
   - Observation attribution & eligibility rule: `MetricObservation.canonical_stage` permanently retains actual `artifact_execution_stage`; eligibility permits `O.canonical_stage == requested_stage`, DAG ancestor in `executed_stages`, or declared shared backend ORFS target under `tool_backend == "orfs"`, while excluding unrelated sibling leaves (`DRC`, `LVS`). Incomparable multi-stage non-`UNAVAILABLE` candidates trigger `SEL-AMBIG-STAGE-01` (`INVALID`).
2. **Immutable Metric Definitions & 56-Metric Catalog**:
   - `MetricDefinition` (`@dataclass(frozen=True)`) coercing `authoritative_roles_by_stage` in `__post_init__` into `types.MappingProxyType` over deduplicated `tuple[ReportRole, ...]` (raising `ValueError` on duplicate role in a stage tuple).
   - Complete 56-metric static catalog (+ `fmax_reg2reg_mhz:<clk>` pattern) matching Section 6 of `Rev 2.7` exactly (`15` timing, `4` power, `25` area, `9` physical, `3` DRC), including `UNRESOLVED` markers for `OD-01` (`clock_skew_setup`), `OD-02` (`instance_area`), stdout integer uncertainty (`post_route_design_area`, `post_route_utilization`), and `OD-03` (`drc_violations`, `authoritative_roles_by_stage={}`, `corner_dependent=None`).
3. **Requested-Stage vs. Artifact-Stage Authority (`Rev 2.4 F-03`)**:
   - Strict Rules 1–3 at winning artifact stage $S^*$: nonempty `authoritative_roles_by_stage[requested_stage]` governs unconditionally even when `art_roles` differs (`STA` selects `FINISH_STA_RPT` whereas `FINISH` selects `SIGNOFF_JSON` on `wns` from identical `FINISH` reports); fallback to `art_roles` iff `req_roles` is empty (`GDS_EXPORT` -> `FINISH` on `die_area`); `listed_roles = ()` otherwise -> Case B unlisted-role policy (`SEL-UNLISTED-ROLE-ALT-01`, `SEL-UNLISTED-ROLE-STRICT-01`, `SEL-UNLISTED-ROLE-FALLBACK-01`, `SEL-NO-STAGE-AUTH-01`). `MetricObservation.canonical_stage` is never rewritten.
4. **Typed Analysis Scope, Corner Identity & Lexical Token Identity**:
   - `ScopeType` / `AnalysisScope` orthogonal to `ReportRole` and `CanonicalStage`.
   - `CornerIdentity`, `CornerMode` (`SINGLE`/`MULTI`), and per-metric `corner_dependent: bool | None` (never derived from `MetricCategory`).
   - `LexicalTokenKey(source_file_sha256, canonical_source_path, json_pointer)` and `PrecisionPolicy` / `PrecisionSource`.
5. **Deterministic 5-Step `ParserRegistry` Dispatch (`P-01` Reconciled with `Rev 2.6` §§1 & 8)**:
   - `ParserRegistration`, `ParserRegistry`, `AmbiguousParserError`, `OrfsProvenanceStatus` (`VERIFIED_MATCH`, `VERIFIED_MISMATCH`, `MALFORMED`, `UNKNOWN` default for `None`).
   - Reconciling `Rev 2.6` §1 ("5-step file resolution") with `Rev 2.6` §8 (which compressed filtering, sorting, pattern matching, and winner/tie selection under a combined "Step 1–3" label before "Step 4 (`can_parse()` fallback)"), the full deterministic **5-step sequence** is:
     - **Step 1 — Role/Stage Filter**: Filter `ParserRegistration` entries matching `(report_role, canonical_stage)`.
     - **Step 2 — Deterministic Order**: Sort candidate registrations lexicographically by canonical `parser_name` (resolving alias entries such as `YosysStatParser` deterministically).
     - **Step 3 — Explicit Pattern Evaluation (`filename_patterns`)**: Evaluate explicit glob/filename patterns across sorted candidates; any explicit match completely suppresses generic `can_parse()` fallback.
     - **Step 4 — Specificity/Priority Selection & Tie Rejection**: Among Step 3 matches, pick maximum `(specificity, -priority)` where smallest integer `priority` wins (`10` > `20`); if $\ge 2$ distinct parsers tie on `(specificity, priority)`, raise `AmbiguousParserError`.
     - **Step 5 — Generic `can_parse()` Fallback & Unmatched Outcome**: Invoked **iff zero explicit patterns matched in Step 3**; if $\ge 2$ candidates match via `can_parse()`, **ALWAYS raise `AmbiguousParserError`** regardless of equal or differing `priority`; if exactly 1 matches, dispatch it; if 0 match, return `None` and record an unmatched-artifact diagnostic.

#### Exact Modules, Sequence & Dependencies
- **Dependencies**: Existing M1.4a–c modules (`models.py`, `parsers/base.py`, `stages.py`, `adapters/orfs.py`, `exceptions.py`). Zero dependencies on M1.4d.2–4.
- **Files**:
  - New: `src/autosilix/metrics/definitions.py`
  - New: `src/autosilix/metrics/registry.py` *(Phase 1 slice: `OrfsProvenanceStatus`, `AmbiguousParserError`, `ParserRegistration`, `ParserRegistry`)*
  - New: `tests/unit/test_metrics_definitions_and_parser_registry.py`
- **Implementation Sequence**:
  1. Define enums/value types (`CanonicalStage`, `ReportRole`, `AnalysisScope`, `CornerIdentity`, `CornerMode`, `LexicalTokenKey`, `PrecisionPolicy`, `MetricObservation`) and DAG / `BACKEND_TARGET_EQUIVALENCE` tables.
  2. Implement `MetricDefinition` immutability (`MappingProxyType` + `__post_init__`), `MetricDefinitionRegistry` (all 56 static metrics + `<clk>` lookup), and requested-vs-artifact authority resolution helpers.
  3. Implement `ParserRegistry`, `OrfsProvenanceStatus`, alias mappings (`YosysStatParser`), and 5-step deterministic dispatcher; pre-register M1.4b/c default parsers cleanly without circular imports.
  4. Write unit and adversarial tests covering every invariant.
- **Public API Changes**: Internal/module-level exports inside `definitions.py` and `registry.py`; `src/autosilix/metrics/__init__.py` remains unchanged until `M1.4d.4`.

#### Verification, Acceptance Gate & Rollback (`M1.4d.1`)
- **Tests (`test_metrics_definitions_and_parser_registry.py`)**:
  - Unit: Directed DAG dependency consistency and prerequisite parity against `stages.py` (verifying irreflexivity, antisymmetry, acyclicity, and zero sibling edges); `MappingProxyType` mutation rejection (`TypeError` on `defn.authoritative_roles_by_stage[...]=...`); duplicate role rejection in `MetricDefinition`; catalog completeness (56 static metrics + `fmax_reg2reg_mhz:clk2`); requested vs artifact authority tests (`wns` under `STA` vs `FINISH`, `die_area` under `GDS_EXPORT`, unchanged `MetricObservation.canonical_stage`); `can_parse()` suppression when explicit pattern matches; alias registration parity.
  - Adversarial: Duplicate/missing/out-of-order `executed_stages`; sibling leak (`DRC`/`LVS` rejected under `STA`/`FINISH`); incomparable multi-stage conflict (`SEL-AMBIG-STAGE-01`); tied explicit `(specificity, priority)` raising `AmbiguousParserError`; $\ge 2$ `can_parse()` matches with *different* `priority` STILL raising `AmbiguousParserError`; malformed/unpinned ORFS commit defaulting to `UNKNOWN`.
- **Measurable Acceptance Criteria**:
  1. 100% of new tests pass (`pytest tests/unit/test_metrics_definitions_and_parser_registry.py`) and 100% of existing tests pass unmodified.
  2. Mutation attempts on any catalog `MetricDefinition.authoritative_roles_by_stage` fail cleanly.
  3. Zero sibling DAG edges exist in `CANONICAL_STAGE_DEPENDENCIES`; all 56 static catalog entries explicitly declare `corner_dependent` (`True`/`False`/`None`).
- **Atomic Commit Boundary**: `feat(metrics): add definitions catalog, DAG authority models, and parser registry (M1.4d.1)`
- **Independent Review Gate**: Clean `pytest` run output + static verification that `models.py`, existing parsers, `workflow.py`, and `__init__.py` have zero diff.
- **Risks & Rollback**: *Risk*: `ParserRegistry` pattern specificity misclassifies an existing M1.4b/c fixture filename (e.g., `synth_stat.txt` vs `1_2_yosys.log`). *Mitigation*: Assert dispatch against every existing filename in `tests/fixtures/metrics/`. *Rollback*: Single-commit revert removes new files with zero impact on M1.4a–c.

---

### Phase `M1.4d.2` — Normalizer

#### Scope & Design Responsibilities (`Rev 2.6` Sections 5.4, 10)
1. **Observation Preservation Across Stages**:
   - Preserve `MetricObservation` identity fields (`observation_id`, `canonical_stage`, `report_role`, `analysis_scope`, `corner`, `parser_name`, `source_json_pointer`) verbatim across normalization.
   - Maintain raw evidence (`MetricValue.raw_value`, `MetricValue.raw_unit`) untouched on normalized `MetricValue` replacements.
2. **Idempotent `(value, unit)` Scaling & Lexical Precision Retention**:
   - Normalize canonical metric units deterministically (`W..pW -> mW`, `Hz..GHz -> MHz`, `s..fs -> ns`, `ratio -> %`, `m^2..nm^2 -> um^2`, integers exact).
   - Idempotency keyed strictly by `(metric.value, metric.unit)` + accepted target unit matching `MetricDefinition`.
   - Enforce `PrecisionPolicy` lexical discipline (`B-04`): capture `LexicalTokenKey` precision only when verified `str` literal matches expectations (`trailing zeros`, scientific notation, explicit sign preserved from `str` token or `verified_lexical_tokens[(sha256, canonical_path, json_pointer)]`); reject falling back to `str(float)` when pre-rounded Python `float` has no lexical token (`derive_source_half_ulp -> None`).
3. **Normalization API & Non-Discarding Batch Diagnostics**:
   - `MetricsNormalizer(definitions: MetricDefinitionRegistry, *, strict_definitions: bool = False)` exposing:
     - `normalize_observation(obs, lexical_tokens=...) -> tuple[MetricObservation, list[NormalizationDiagnostic]]`
     - `normalize_observations(observations, lexical_tokens=...) -> NormalizationBatchResult` (never silently discards entries; preserves order/provenance)
     - `normalize_mapping(metrics_by_name, *, strict_definitions=...) -> NormalizationMappingResult`
   - Narrow exception handling (`A-05`): catch only explicit conversion/type/unit errors (`ValueError`, `TypeError`, `ArithmeticError`, `OverflowError`, `KeyError`), emitting deterministic `INVALID` / diagnostics without swallowing unexpected programming/system errors.
4. **Strict vs Non-Strict Behavior & Unknown Metrics**:
   - Mapping-key mismatch (`dict_key != metric.name`): when `strict_definitions=False`, preserve key and attach explicit key-mismatch warning; when `strict_definitions=True`, raise `ValidationError`.
   - Unknown metric names (`metric_name not in definitions`): preserved verbatim with raw values and explicit informational/warning diagnostic (`A-02`) when `strict_definitions=False`, or flagged/rejected cleanly per strict policy without silent dropping.
5. **Deterministic Projection & `UNAVAILABLE` / `INVALID` Handling**:
   - `MeasurementStatus.UNAVAILABLE` keeps `value=None` across all stages/projections (never coerced to `0` or `0.0`).
   - `MeasurementStatus.INVALID` retains its invalid status and diagnostic notes (`value=None`) cleanly without re-normalizing into `TOOL_REPORTED`.

#### Exact Modules, Sequence & Dependencies
- **Dependencies**: `M1.4d.1` (`definitions.py`), M1.4a–c (`models.py`, `parsers/_common.py`, `exceptions.py`). Zero dependencies on M1.4d.3–4.
- **Files**:
  - New: `src/autosilix/metrics/normalizer.py`
  - New: `tests/unit/test_metrics_normalizer.py`
- **Implementation Sequence**:
  1. Implement deterministic unit conversion tables & idempotency guard (`_scale_value`, `(value, unit)` identity check).
  2. Implement `LexicalTokenKey` lookup helper (`derive_source_half_ulp`) matching RFC 6901 pointers without `str(float)` guessing.
  3. Implement `MetricsNormalizer` single-observation, batch-list, and mapping entrypoints + narrow exception boundaries and `strict_definitions` toggle.
  4. Add comprehensive unit and adversarial test suite.
- **Public API Changes**: Internal/module exports inside `normalizer.py`; package `__init__.py` untouched until `M1.4d.4`.

#### Verification, Acceptance Gate & Rollback (`M1.4d.2`)
- **Tests (`test_metrics_normalizer.py`)**:
  - Unit: All canonical unit conversions (`W/uW/nW/pW/kW -> mW`, `Hz/kHz/GHz -> MHz`, `s/ms/us/ps/fs -> ns`, `ratio <-> %`, `m^2/nm^2 -> um^2`); double-application idempotency asserting exact equality of normalized value/unit and unchanged `raw_value`/`raw_unit`; nested duplicate JSON key disambiguation via `(sha256, path, json_pointer)`; preservation of unknown metrics (`A-02`); preservation of `UNAVAILABLE` (`value is None`) and `INVALID`.
  - Adversarial: Trailing zero lexical tokens (`"1.00"` vs `"1.0"`), scientific notation (`"3.63418e+08"`), explicit signed tokens (`"-0.0877"`), pre-rounded Python `float` returning `half_ulp = None`; bool/NaN/Inf rejection producing `INVALID` rather than crashing; `normalize_mapping` key mismatch (`strict_definitions=False` warning vs `True` `ValidationError`).
- **Measurable Acceptance Criteria**:
  1. `normalize_observation(normalize_observation(obs)[0])[0]` equals the first normalized observation identically.
  2. Zero `UNAVAILABLE` inputs ever acquire numeric values (`0` or `0.0`).
  3. Duplicate nested JSON leaf names at distinct RFC 6901 pointers resolve distinct lexical tokens with zero ambiguity.
  4. `pytest tests/unit/test_metrics_normalizer.py` and all prior suites pass 100%.
- **Atomic Commit Boundary**: `feat(metrics): implement observation-preserving metrics normalizer (M1.4d.2)`
- **Independent Review Gate**: Passing test logs verifying idempotency, lexical pointer resolution, narrow exception handling, and zero side edits to parsers/`models.py`.
- **Risks & Rollback**: *Risk*: IEEE-754 scaling introduces spurious `.0000000001` noise breaks idempotency or cross-report tolerance. *Mitigation*: Key idempotency on `(value, unit)` already in `canonical_unit`, normalize zero `-0.0 -> 0.0`, and reuse `_common.normalize_power_to_mw` formatting policy. *Rollback*: Clean single-commit revert.

---

### Phase `M1.4d.3` — Validation Engine

#### Scope & Design Responsibilities (`Rev 2.6` Sections 5.3, 7, and OD-01..03)
1. **Orthogonal Validation Status, Severity & Disposition (`R4`)**:
   - Implement `ValidationSeverity` (`INFO`, `WARNING`, `ERROR`), `ValidationDisposition` (`PASSED`, `FAILED`, `SKIPPED`), canonical `ValidationStatus`, and immutable `ValidationFinding(code, layer, severity, disposition, message, metric_names, context)`.
   - Preserve all findings cleanly in structured `ValidationReport` / `manifest.metadata["validation_findings"]` without dropping skipped/warning diagnostics.
2. **Four-Layer Validation Pipeline**:
   - **Layer 1 — Schema & Domain**: Enforce `allow_negative`, `allow_zero`, `[min_value, max_value]`, integer vs float finite domains, and expected units from `MetricDefinition`.
   - **Layer 2 — Stage-Aware**: Verify metric stage alignment (`expected_stages`, `optional_stages`), stage DAG integrity flags, and **OD-03** external GDS DRC conservative handling (`UNRESOLVED` / `SKIPPED`).
   - **Layer 3 — Intra-Report**:
     - `TIM-INTRA-01`: TNS `<= 0`, slack consistency within single reports, and slack-vs-violation-count checks guarded whenever rounded `wns`/`tns` falls within `[-half_ulp, +half_ulp]` (or `half_ulp is None`).
     - Power consistency (`evaluate_power_consistency` semantics): requires all 4 components (`total_power`, `internal_power`, `switching_power`, `leakage_power`) valid, normalized in `mW`, matching `(corner, analysis_scope)`, within `1e-3 mW`; partial components emit `(INFO/WARNING, SKIPPED)` **without invalidating valid individual components**.
   - **Layer 4 — Cross-Report, Precision Tiers & Geometry/Resource**:
     - `TIM-XREF-01`: Cross-role (`SIGNOFF_JSON` vs `FINISH_STA_RPT`) continuous comparison using `ToleranceTier.ROUNDING` conservative additive bound `allowed_diff = half_ulp_A + half_ulp_B + calc_abs_tol` (`B-03`); emits `(INFO, SKIPPED)` when either side lacks verified lexical string precision (`B-04` returns `None`). Engineering bounds remain under `ToleranceTier.ENGINEERING`.
     - Scoped OpenSTA Count Equivalence (`C-03`): Enforces exact integer equality across `SIGNOFF_JSON` and `FINISH_STA_RPT` on `setup_violation_count`, `hold_violation_count`, `max_slew_violation_count`, `max_cap_violation_count`, `max_fanout_violation_count` **strictly and exclusively** when provenance is `OrfsProvenanceStatus.VERIFIED_MATCH` (`64939f37...`) AND both originate from verified `report_metrics.tcl` / `Metrics.tcl:report_erc_metrics` roles; otherwise emits `(INFO, SKIPPED)`.
     - **OD-01 Guard**: Cross-role `clock_skew_setup` comparison emits `(INFO, SKIPPED)` explicitly (`UNRESOLVED`).
     - **Area & Buffer Checks (`XM-AREA-01`, `XM-BUF-01`)**: `buffer_cell_count <= stdcell_count`, `buffer_area <= stdcell_area`, `sequential_cell_count + combinational_cell_count == stdcell_count` (compatible `(stage, corner, scope)` required); `instance_area` vs `stdcell_area` check skipped cleanly per **OD-02** unless filler compatibility is explicitly established.
3. **Timing Validation & Reconciliation Precondition Verification**:
   - Verify `fmax_effective_mhz` matches `clock_period` and `wns` consistency rules (no silent pass if timing analysis invalid, period non-positive, or clock/corner/scope mismatch).
   - Verify no `UNAVAILABLE` backstops fail domain bounds (`UNAVAILABLE` never becomes `INVALID` solely for missing stage evidence).
4. **Multi-Corner Safety (`C-02`)**:
   - Under `CornerMode.MULTI` without resolved single `context.corner`: reject ambiguous `corner_dependent=True` metrics as `INVALID` with explicit diagnostic, isolate & preserve `corner_dependent=False` physical/routing/structural metrics (`stdcell_*`, `die_area`, `wire_length`, etc.), and leave `corner_dependent=None` (`drc_violations`) as `UNRESOLVED` / `SKIPPED`.

#### Exact Modules, Sequence & Dependencies
- **Dependencies**: `M1.4d.1` (`definitions.py`, `registry.py` provenance status), `M1.4d.2` (`normalizer.py`), `parsers/_common.py`. Zero dependency on `M1.4d.4`.
- **Files**:
  - New: `src/autosilix/metrics/validator.py`
  - New: `tests/unit/test_metrics_validator.py`
- **Implementation Sequence**:
  1. Define validation result/finding dataclasses (`ValidationSeverity`, `ValidationDisposition`, `ValidationStatus`, `ToleranceTier`, `ValidationFinding`, `ValidationResult`).
  2. Implement Layers 1–2 (domain, bounds, `CornerMode` isolation, `UNRESOLVED` handling).
  3. Implement Layer 3 (`TIM-INTRA-01` + lexical half-ULP guard, conditional 4-component power consistency check).
  4. Implement Layer 4 (`TIM-XREF-01` additive bound, pinned-ORFS OpenSTA count equivalence gate, `OD-01`/`OD-02` skips, area/buffer checks) and aggregation helpers.
  5. Implement unit & adversarial validation tests.
- **Public API Changes**: Internal/module exports in `validator.py`; package `__init__.py` untouched until `M1.4d.4`.

#### Verification, Acceptance Gate & Rollback (`M1.4d.3`)
- **Tests (`test_metrics_validator.py`)**:
  - Unit: Domain limits (`stdcell_area >= 0`, `utilization in [0, 100]`, `tns <= 0`); `TIM-XREF-01` opposite-sign worst-case example (`1.01` vs `1.00` passing under `0.005 + 0.005`, failing beyond bound); pinned ORFS `VERIFIED_MATCH` count equivalence pass/fail; `CornerMode.MULTI` keeping `corner_dependent=False` valid while failing ambiguous `corner_dependent=True` timing/power metrics and skipping `corner_dependent=None` GDS DRC; conditional power pass with all 4 matched `mW` components vs `SKIPPED` when 1 is missing (remaining 3 stay valid).
  - Adversarial: Unpinned ORFS (`UNKNOWN`, `MALFORMED`, `VERIFIED_MISMATCH`) emitting `(INFO, SKIPPED)` on OpenSTA violation counts instead of false `FAILED`; cross-role `clock_skew_setup` conflict (`+0.00963377` vs `-0.01`) emitting `(INFO, SKIPPED)` (**OD-01**); `instance_area` vs `stdcell_area` post-fill vs w/ fill divergence skipped cleanly (**OD-02**); missing lexical precision (`None`) skipping `TIM-XREF-01` rather than falling back to `ENGINEERING`; power corner/scope mismatch emitting `SKIPPED` without invalidation.
- **Measurable Acceptance Criteria**:
  1. All 4 validation layers execute deterministically with zero silent drops of `WARNING` or `SKIPPED` findings.
  2. Zero false failures on known M0.6 `clock_skew_setup` sign divergence (**OD-01**) or `instance_area` duplicate-key filler divergence (**OD-02**).
  3. `pytest tests/unit/test_metrics_validator.py` and all prior suites pass 100%.
- **Atomic Commit Boundary**: `feat(metrics): implement four-layer corner- and precision-aware validator (M1.4d.3)`
- **Independent Review Gate**: Passing validation test suite output + verification that `OD-01`–`OD-03` safeguards emit explicit `SKIPPED`/`UNRESOLVED` diagnostics rather than silent assumptions.
- **Risks & Rollback**: *Risk*: `TIM-XREF-01` or `XM-BUF-01` rejects valid ORFS edge fixtures due to minor rounding/padding differences. *Mitigation*: Strictly separate `ToleranceTier.ROUNDING` vs `ENGINEERING` and skip safely whenever lexical precision is absent (`None`). *Rollback*: Clean single-commit revert.

---

### Phase `M1.4d.4` — Coordinator & Integration

#### Scope & Design Responsibilities (`Rev 2.6` Sections 5.2, 5.4, 9, 11, 13, 14)
1. **End-to-End Orchestration (`MetricsCoordinator` & `MetricsRegistry` in `registry.py`)**:
   - Deterministic file discovery across `logs/`, `reports/`, `results/` (sorted canonical relative POSIX paths -> SHA-256 cached once per file in `manifest.source_file_hashes`).
   - RFC 6901 `LexicalTokenKey` pre-scan (`json.loads(text, parse_float=str, object_pairs_hook=...)`) retaining last-wins sibling semantics (`finish__design__instance__area`) without `str(float)` fallback.
   - **Pass 1 (`clock_period` Reconciliation — Section 9.2 Cases 1–4 & `Rev 2.4 F-02`)**:
     - Collect candidate `clock_period` observations across earlier finish/STA/route reports; filter by stage alignment, resolved corner, compatible scope, clock name, and `TOOL_REPORTED | MEASURED` status (Case 4 ineligible candidates logged into `metadata["ineligible_enrichment_candidates"]["clock_period"]`).
     - Partition by resolved stage authority rules (`Section 5.2` Rules 1–3).
     - Handle Case 1 (duplicate), Case 2a (unequal-authority corroborating -> select top authority + log `corroborating_evidence`), Case 2b (equal-authority corroborating across $\ge 2$ distinct SHAs -> defer enrichment -> `fmax_effective_mhz` `UNAVAILABLE` + `ENRICH-CORROB-MULTI-SRC-01` per **OD-04** unless **OD-04** schema extension is explicitly approved before M1.4d.4), Case 3a (unequal-authority disagreement -> highest-authority winner passes cleanly without invalidating + losing evidence in `metadata["enrichment_disagreements"]["clock_period"]` + `ENRICH-DISAGREE-LOWER-AUTH-01`), Case 3b (equal-authority disagreement -> `ENRICH-CONFLICT-01` + `timing_analysis_valid=False` -> `fmax_effective_mhz` `INVALID` + `enrichment_conflicts`).
   - **Pass 2 (`OrfsSignoffJsonParser` invocation, Normalization, Conflict Selection, Validation, Backfill)**:
     - Invoke `OrfsSignoffJsonParser.parse(..., clock_period_ns=..., timing_analysis_valid=..., corner=..., ...)` cleanly.
     - Normalize all extracted `MetricObservation`s via `MetricsNormalizer`.
     - Resolve per-metric winning observation using stage eligibility + `authoritative_roles_by_stage` (`Section 5.2` Rules 1–3) ensuring unlisted roles never outrank listed roles, tied top conflicts produce `SEL-CONFLICT-01` (`INVALID`), and alternates retain full provenance in `metadata["alternate_observations"]` / `metadata["selection_conflicts"]`.
     - Run `MetricsValidator` across selected + auxiliary observations; promote intra/cross validation failures cleanly according to `ValidationStatus` rules.
     - Backfill unpopulated metrics from the 56-metric static catalog with deduplicated `MeasurementStatus.UNAVAILABLE` records (`A-08`: deduplicated canonical placeholders, never zero-valued).
2. **Type-Preserving Canonical Provenance Hashing (`Rev 2.5 F-01a–c` & `Rev 2.6 F-01b–c`)**:
   - Implement `_canon_json` and `_encode_typed(..., relative_to=..., reject_duplicate_canonical_keys=False)` matching exact `Rev 2.5`/`Rev 2.6` specification:
     - Exact dispatch order: `None -> bool -> Enum (module.qualname + _encode_typed(val.value)) -> int -> float -> str -> PurePath -> list -> tuple -> frozenset -> set -> Mapping`.
     - Volatile exclusion strictly on `type(k) is str and k in _VOLATILE_HASH_KEYS` (`"provenance_hash"`, `"created_at"`, `"extraction_timestamp"`).
     - Scalar-subclass boundary preserved as documented (`IntEnum`/`StrEnum` distinct; non-`Enum` subclasses of `int`/`float`/`str` resolve to built-in tags under `isinstance`).
     - Path normalization equivalence classes via `BaseReportParser.resolve_source_path(Path(val), relative_to)`.
     - Ordered `["map", [[ek, ev], ...]]` sorted by `(_canon_json(ek), _canon_json(ev))` (zero silent overwrites; optional `reject_duplicate_canonical_keys=True` raises `CanonicalHashCollisionError(ValueError)`).
3. **Deterministic `RunMetricsManifest` Serialization & Public Exports**:
   - Compute deterministic SHA-256 `provenance_hash` invariant to `created_at`, `extraction_timestamp`, dict/set insertion order, and `PYTHONHASHSEED`; guarantee `manifest.to_json()` -> `RunMetricsManifest.from_json()` round-trip parity.
   - Update `src/autosilix/metrics/__init__.py` additively with clean M1.4d exports (`MetricDefinition`, `MetricDefinitionRegistry`, `MetricsCoordinator`, `MetricsNormalizer`, `MetricsRegistry`, `MetricsValidator`, `ParserRegistry`, etc.) while keeping every M1.4a–c and `legacy.py` export backward-compatible.
4. **Historical M0.5 / M0.6 Artifact Inventory & Reconstruction Boundaries (`P-02`)**:
   - **Investigation of Earlier Command Exit Code 1**: During Rev 1.0 inspection, `python -c ... && rg -n "MetricsExtractor|autosilix\.metrics" src/ tests/` exited with code `1` strictly because `rg` (ripgrep) is not installed on this Windows host (`rg: The term 'rg' is not recognized...`), **not** because historical M0.5/M0.6 artifacts were unreadable. Replacing `rg` with `git grep` and direct Python directory enumeration verified every file cleanly.
   - **Verified Available vs. Missing Artifact Matrix**:
     - `tests/fixtures/metrics/m1_3c_synth/` (`[Curated Genuine Synth]`): `1_synth.json`, `1_2_yosys.log`, `synth_stat.txt` (complete synthesis coverage; signoff/route absent -> `UNAVAILABLE`).
     - `tests/fixtures/metrics/m0_6_signoff/` (`[Curated Genuine Signoff]`): `baseline_2p80_*` & `control_2p80_*` triples (`5_2_route.log`, `6_finish.rpt`, `6_report.json`); **synthesis logs/JSONs are absent here** (signoff/route tests only; synthesis-exclusive metrics like `yosys_*` stay `UNAVAILABLE`).
     - `reports/m0_5/evidence/` and `reports/m0_6/evidence/` (`[Historical Evidence Subsets]`): contain only `<variant>_1_2_yosys.v`, `<variant>_5_2_route.log`, `<variant>_6_finish.rpt`, `<variant>_6_report.json`, `manifest_hashes.txt`, and sweep JSONs alongside schema `"1.0"` `M0_5_FLOW_MANIFEST.json` / `M0_6_FLOW_MANIFEST.json`. **Missing**: raw `1_synth.json`, `1_2_yosys.log`, `synth_stat.txt`, and native M1.4 runner manifests/config snapshots.
     - `experiments/gcd/m0_5/orfs_work/` & `experiments/gcd/m0_6/orfs_work/` (`[Raw Untracked Historical ORFS Trees]`): contain raw stage logs/reports (`1_synth.json`, `1_2_yosys.log`, `synth_stat.txt`, `5_2_route.log`, `6_report.json`, `6_finish.rpt`, etc.) under ORFS `logs/`/`reports/` layouts, **without** AutoSilix M1.4 runner `manifest.json` or `effective_config.yaml` (so provenance context must be injected externally if exercised offline).
   - **Offline Boundary & Non-Fabrication**: Existing historical trees stay strictly read-only. Any reconstruction or re-extraction over historical M0.5/M0.6 artifacts marks `MetricValue.is_reconstructed = True`, sets unverified commit provenance to `UNKNOWN` unless explicitly pinned, leaves missing synthesis artifacts in `reports/m0_*/evidence/` as `UNAVAILABLE` (never backfilled from schema `v1.0` summary JSONs), and claims offline reconstruction coverage **only** on explicitly verified signoff/route subsets or `orfs_work/` copies staged into `tmp_path` during tests.

#### Exact Modules, Sequence & Dependencies
- **Dependencies**: `M1.4d.1`, `M1.4d.2`, `M1.4d.3`, plus **OD-04 approval gate** prior to starting M1.4d.4 code.
- **Files**:
  - Updated: `src/autosilix/metrics/registry.py` (M1.4d.4 added `CanonicalHashCollisionError`, `_canon_json`, `_encode_typed`, `MetricsCoordinator` as sole orchestration class; CP2 modifies only `registry.py` and `tests/unit/test_metrics_registry.py`)
  - Updated (Historical M1.4d.4 only; **frozen during CP2**): `src/autosilix/metrics/__init__.py` (additive M1.4d exports completed in M1.4d.4; untouched in CP2)
  - New: `tests/fixtures/metrics/synthetic/coordinator/*` *(synthetically generated coordinator scenarios only: equal/unequal `clock_period` conflicts, equal-authority corroboration, multi-corner reports, duplicate pointer/path test artifacts, malformed provenance inputs)*
  - New: `tests/unit/test_metrics_registry.py`
- **Implementation Sequence**:
  1. Confirm **OD-04** disposition with user before writing Coordinator enrichment glue (**P-03**: Option B requires spec revision + `Rev 2.6` impact assessment + independent review + explicit approval).
  2. Implement `_canon_json`, `_encode_typed`, and `CanonicalHashCollisionError` matching `Rev 2.6` Section 9.1 verbatim.
  3. Implement `MetricsCoordinator` discovery, SHA-256 caching, RFC 6901 lexical scan, two-pass `clock_period` reconciliation, selection, validation, `UNAVAILABLE` backfill deduplication, historical `is_reconstructed` marking helper, and manifest assembly.
  4. Implement `MetricsRegistry` stage-aware (`extract_for_stage`) and full (`extract_all`) facade APIs + additive `__init__.py` exports.
  5. Implement unit, adversarial (`Rev 2.6 F-01b` executable vectors, **`P-04` Case 2b hard assertions**), reproducibility (`PYTHONHASHSEED`), and curated/historical offline integration tests.
- **CP2 Corrective Amendment (`OD-05` Option 1 & `OD-06` Option A — Strictly Scoped to `registry.py` & `tests/unit/test_metrics_registry.py`; Not Yet Authorized)**:
  - Add `_ArtifactStageSelectionResult(status: Literal["unique", "ambiguous", "empty"], winning_stage: CanonicalStage | None, ambiguous_stages: tuple[CanonicalStage, ...] = ())`.
  - Update `_select_winning_artifact_stage` to return `status="empty"` on empty pool, `status="unique"` on exact `requested_stage` or unique strict DAG maximal stage (over aligned candidates if non-empty, else all candidates), and `status="ambiguous"` when `len(maximal) > 1` (zero alphabetical/count/order tie-breaking).
  - In `MetricsCoordinator.extract`: handle empty `active_eligible` deterministically before stage selection: for registered metrics (`defn is not None`) and category/unit-consistent unregistered metrics (`defn is None`), emit `SEL-ALL-UNAVAILABLE-01`, preserve all `UNAVAILABLE` observations in `metadata["alternate_observations"]`, and emit provenance-neutral `UNAVAILABLE` (`source_file=None`, `source_file_sha256=None`, `value=None`); for unregistered `UNAVAILABLE` metrics with conflicting `(category, unit)` (**OD-06 Option A**), omit `metric_name` from `selected_metrics` (never reintroduced by backfill), do **not** emit `SEL-ALL-UNAVAILABLE-01`, emit `SEL-UNREGISTERED-DEFINITION-CONFLICT-01` (`ERROR`, `FAILED`) in `metadata["selection_diagnostics"]`, and preserve complete observation evidence in `metadata["selection_conflicts"][metric_name]`. On `status="ambiguous"` (or comparability-gate failure), emit `SEL-AMBIG-STAGE-01`, preserve complete observation evidence (including `raw_value`, `raw_unit`, `calculation_inputs`, `INVALID` active observations) in `metadata["selection_conflicts"][metric_name]`, and emit `INVALID` (`source_file=None`, `source_file_sha256=None`) without pooling or invoking `select_authoritative_observation`.
  - Qualify determinism tests: `provenance_hash` identical across equivalent nonvolatile inputs (`CANONICAL_HASH_VERSION="canon_typed_v1"`, `_VOLATILE_HASH_KEYS`); `manifest.to_dict()` identical when `created_at`/`extraction_timestamp` are controlled/normalized.
  - Proposed CP2 commit (not yet authorized): `fix(metrics): resolve ambiguous stage and unavailable definition selection`.
- **Public API Changes**: Additive exports in `autosilix.metrics.__init__` (`MetricsCoordinator`, `MetricsRegistry`, `ParserRegistry`, `MetricsNormalizer`, `MetricsValidator`, `MetricDefinitionRegistry`, etc.); zero breaking changes to M1.4a–c or legacy exports.

#### Verification, Acceptance Gate & Rollback (`M1.4d.4`)
- **Tests (`test_metrics_registry.py`)**:
  - Unit & Type-Preserving Canonical Hash (`Rev 2.5`/`Rev 2.6`): all vectors specified in Section 11 of `Rev 2.6` (tuple vs frozenset in set, nested containers, separate-dict & direct `_encode_typed` distinction for `1`/`True`/`"finish"`/`IntEnum`/`StrEnum`, separate volatile `"created_at"` exclusion vs `RoleStr.CREATED_AT` retention, valid single-dict coexistence `{1: "integer", "1": "string"}`, `relative_to=tmp_path` 2-key collision retention & `CanonicalHashCollisionError` strict rejection, unreachable `Path("./...")` documented invariant, insertion-order and cross-process `PYTHONHASHSEED` invariance).
  - Reconciliation (`C-05` + `Rev 2.4 F-02` + **`P-04` Case 2b Strict Test**): all 6 `clock_period` outcomes, with **`test_clock_period_case_2b_equal_authority_corroboration_defers_safely`** explicitly asserting and failing on any violation of:
    1. Every corroborating source path and 64-char SHA-256 digest remains preserved verbatim in `manifest.metadata["corroborating_evidence"]["clock_period"]` (alongside `ENRICH-CORROB-MULTI-SRC-01`).
    2. `manifest.metrics["fmax_effective_mhz"].status == MeasurementStatus.UNAVAILABLE` and `.value is None`.
    3. `manifest.metrics["fmax_effective_mhz"].calculation_inputs == ()` — **zero fabricated or truncated single-source `CalculationInput` created**.
  - Verified Offline Integration (`P-02`): `extract_for_stage("synthesis")` on `tests/fixtures/metrics/m1_3c_synth/` (signoff metrics `UNAVAILABLE`); `extract_all` / `extract_for_stage("finish")` and `("sta")` on `tests/fixtures/metrics/m0_6_signoff/` (`baseline_2p80_*` and `control_2p80_*`, verifying `STA` vs `FINISH` authority divergence, `OD-01`/`OD-02` skips, and synthesis-exclusive `yosys_*` `UNAVAILABLE`); and synthetic/copied `reports/m0_5/evidence/` + `reports/m0_6/evidence/` subsets verifying `is_reconstructed=True` without fabricating missing synthesis logs from `M0_5_FLOW_MANIFEST.json`/`M0_6_FLOW_MANIFEST.json`; full repository unit pytest regression.
- **Measurable Acceptance Criteria**:
  1. `manifest.provenance_hash` is byte-identical across repeated runs, randomized dict construction orders, and different `PYTHONHASHSEED` values (`0`, `1`, `42`, `99999`), ignoring `created_at` / `extraction_timestamp`.
  2. All 6 `clock_period` cases produce exact expected `fmax_effective_mhz` statuses (`CALCULATED`, `UNAVAILABLE`, `INVALID`) and metadata audit trails.
  3. Zero M0.5/M0.6 fixture files modified; 100% of unit, integration, and prior M1.4a–c tests pass.
- **Atomic Commit Boundary**: `feat(metrics): add MetricsCoordinator, canonical hashing, and end-to-end registry integration (M1.4d.4)`
- **Independent Review Gate**: Full `pytest` pass report + diff audit confirming `models.py` (unless OD-04 approved), existing parsers, `workflow.py`, `legacy.py`, `eda/`, and untracked files were preserved cleanly.
- **Risks & Rollback**: *Risk*: Ambiguity between `CalculationInput` single-slot limitation and multi-source corroborating reports (**OD-04**). *Mitigation*: Require explicit user sign-off on **OD-04** before coding `M1.4d.4`; if deferred, strictly follow safe `UNAVAILABLE` behavior (`ENRICH-CORROB-MULTI-SRC-01`). *Rollback*: Revert `M1.4d.4` commit cleanly without disturbing M1.4d.1–3.

---

## 4. Decision Register: Explicit Disposition Plan for `OD-01` – `OD-04`

> [!WARNING]
> **NO SILENT CLOSURE — RECOMMENDATIONS ONLY:** Every Option A item below is a **recommended conservative disposition (NOT an approved decision)** and requires explicit user approval before treating the corresponding open question as closed. Unless explicitly approved otherwise, implementations **must** retain the documented conservative behavior.

| ID | Design Question | What `Rev 2.6` Currently Establishes | Options & Trade-Offs | Recommended Conservative Disposition *(Not Approved)* | Conservative Deferred Behavior *(If Kept Open)* | Preventing Tests | Constrained Phase(s) |
|---|---|---|---|---|---|---|---|
| **OD-01** | What is the root cause and sign convention discrepancy of `clock_skew_setup` (`+0.00963377` in `6_report.json` vs `-0.01` in `6_finish.rpt`)? | Observed verbatim in `baseline_2p80_6_report.json` vs `baseline_2p80_6_finish.rpt` (`Metrics.tcl` `report_clock_skew_metric` vs `report_clock_skew`). Marked explicitly `UNRESOLVED`; cross-role skew validation must emit `SKIPPED`. | **Option A (Recommended — Defer & Keep `SKIPPED`)**: Defer cross-role skew comparison past M1.4d.<br>**Option B (Audit & normalize sign convention)**: Inspect OpenSTA Tcl skew definitions across pinned ORFS first. | **Recommend Option A** (defer cross-role `clock_skew_setup` comparison; requires user approval to close). | Retain `UNRESOLVED` precision policy on `clock_skew_setup` and emit `(INFO, SKIPPED)` on every cross-role skew comparison; never raise false `TIM-XREF-01` failures between `+0.00963377` and `-0.01`. | Assert `baseline_2p80` cross-role validation produces `SKIPPED` finding on `clock_skew_setup` and does **not** mark either metric `INVALID`. | Constrains `M1.4d.1` (catalog precision metadata) & `M1.4d.3` (cross-role `TIM-XREF-01` exclusion). Does **not** block M1.4d.1–4 under conservative default. |
| **OD-02** | How should `finish__design__instance__area` filler-cell inclusion (verified duplicate JSON key `5885.64` w/ fill vs `4227.8` post-fill) be interpreted across configs and checks? | Observed duplicate JSON key in `baseline_2p80_6_report.json` (`json.loads` keeps last value `4227.8`; RFC 6901 lexical pre-scan matches last-wins parity). Area cross-checks skip `instance_area` vs `stdcell_area` unless fill compatibility is proven. | **Option A (Recommended — Preserve Parser & Skip Incompatible Check)**: Keep `OrfsSignoffJsonParser` untouched (`stdcell_area` authoritative); skip `instance_area` vs `stdcell_area` unless fill compatibility is proven.<br>**Option B (Expose dual pre/post-fill records)**: Reopens M1.4c parser contract. | **Recommend Option A** (preserve parser behavior and skip incompatible area comparisons; requires user approval to close). | Record `instance_area` precision as `UNRESOLVED (OD-02)` in catalog and emit `(INFO, SKIPPED)` on `instance_area` vs `stdcell_area` comparisons unless explicit compatible fill flag is present. | Assert duplicate-key fixture (`baseline_2p80_6_report.json`) preserves last JSON value (`4227.8`) for `instance_area`, matches RFC 6901 lexical scan, and does not spuriously fail `XM-AREA-01`. | Constrains `M1.4d.1` (catalog policy) & `M1.4d.3` (`XM-AREA-01` guard). Does **not** block M1.4d.1–4 under conservative default. |
| **OD-03** | What are the corner-dependence and schema/parser semantics of external GDS signoff DRC (`drc_violations`, KLayout/Magic)? | No external GDS DRC parser exists in M1.4b–c; `Rev 2.6` mandates `authoritative_roles_by_stage={}` and `corner_dependent=None` (`UNRESOLVED`), emitting `UNAVAILABLE` / `SKIPPED`. | **Option A (Recommended — Defer External GDS DRC Semantics)**: Keep `UNRESOLVED`/`UNAVAILABLE` until a dedicated M1.5+ KLayout/Magic DRC parser milestone.<br>**Option B (Assume `corner_dependent=False`)**: Explicitly rejected by `Rev 2.6` `C-02`. | **Recommend Option A** (defer external GDS DRC semantics to M1.5+; requires user approval to close). | Maintain `corner_dependent=None`, empty stage authority `{}` (`UNRESOLVED`), backfill `UNAVAILABLE` with `value=None`, and emit `SKIPPED` diagnostics under validation/multi-corner checks. | Assert `drc_violations` catalog entry has `corner_dependent is None`, never becomes `0` or `INVALID` solely under `CornerMode.MULTI`, and stays `UNAVAILABLE` on M1.3c/M0.6 runs. | Constrains `M1.4d.1` (`drc_violations` catalog entry) & `M1.4d.3` (multi-corner layer). Does **not** block M1.4d under conservative default. |
| **OD-05** | How should Coordinator resolve multiple backend-equivalent, DAG-incomparable maximal artifact stages (`FINISH` vs `GDS_EXPORT` under `requested_stage=STA`)? | `are_observations_stage_comparable` returns `True` (`Rev 2.7` §4.2), while §4.1 forbids sibling edges. | **Option 1 (Approved — Conservative Invalidation, `SEL-AMBIG-STAGE-01`)**.<br>**Option 2 (Rejected — Cross-stage pooling)**. | **Approved: Option 1** (`OD-05`). | N/A (approved). | Emit `SEL-AMBIG-STAGE-01`, `INVALID`, `source_file=None`, preserve full competing evidence in `metadata["selection_conflicts"]`. | CP2 18-row decision table + all `OD-05` tests in `test_metrics_registry.py`. | Constrains `M1.4d.4` CP2 (`registry.py`, `test_metrics_registry.py` only). |
| **OD-06** | How should Coordinator handle unregistered all-`UNAVAILABLE` metrics when eligible observations disagree on `category`, `unit`, or both? | `models.py` / `registry.py` define no reconciliation rule for unregistered `UNAVAILABLE` definition conflicts (`OD5-R01a`). | **Option A (Approved — Conservative omission + `SEL-UNREGISTERED-DEFINITION-CONFLICT-01` + full evidence in `selection_conflicts`)**.<br>**Option B (Rejected — Arbitrary representative)**.<br>**Option C (Rejected — Schema extension)**. | **Approved: Option A** (`OD-06`). | N/A (approved). | Omit from `selected_metrics` (no backfill), omit `SEL-ALL-UNAVAILABLE-01`, emit `SEL-UNREGISTERED-DEFINITION-CONFLICT-01` (`ERROR`, `FAILED`), preserve full competing evidence in `selection_conflicts`. | All 16 `OD-06` regression cases in `test_metrics_registry.py`. | Constrains `M1.4d.4` CP2 (`registry.py`, `test_metrics_registry.py` only). |
| **OD-04** | How should Coordinator handle equal-authority corroborating `clock_period` evidence from multiple distinct SHA-256 files given frozen `CalculationInput` (`models.py` `v2.0.0`) holds only one `(source_file, source_file_sha256)`? | `CalculationInput` has 1 `source_file` and 1 `source_file_sha256` field; `Rev 2.6` Section 9.2 Case 2b defers enrichment (`clock_period_ns=None` -> `fmax_effective_mhz` `UNAVAILABLE`), stores sources in `metadata["corroborating_evidence"]`, and emits `ENRICH-CORROB-MULTI-SRC-01` while flagging **OD-04** prior to `M1.4d.4`. | **Option A (Recommended — Preserve Schema `v2.0.0` + Case 2b Deferral)**: Zero M1.4a schema edits; prevents silent truncation of second SHA.<br>**Option B (`models.py` Schema `v2.1` Extension)**: Allows multi-source `fmax_effective_mhz` calculation, but changes frozen M1.4a contracts and **requires full `P-03` governance gate**. | **Recommend Option A** (preserve `models.py` `v2.0.0` and defer multi-source `fmax_effective_mhz` calculation via Case 2b; **Decision Gate required prior to `M1.4d.4`**). | Strictly execute Case 2b (`Rev 2.6`): do **not** attach a fabricated or single-source `CalculationInput`; emit `fmax_effective_mhz` `UNAVAILABLE` (`value=None`) + `ENRICH-CORROB-MULTI-SRC-01` + retain all SHAs in `metadata["corroborating_evidence"]["clock_period"]`. | **`P-04` Strict Case 2b Test**: Fails immediately unless (1) all source paths & SHA-256s stay in metadata, (2) `fmax_effective_mhz` is `UNAVAILABLE` (`value=None`), AND (3) `calculation_inputs == ()` (zero fabricated single-source `CalculationInput`). | **Hard gate prior to starting `M1.4d.4`**. Does **not** block `M1.4d.1`, `M1.4d.2`, or `M1.4d.3`. |

> [!CAUTION]
> **P-03 — Governance Gate if `OD-04` Option B (`Schema v2.1`) Is Selected:** Choosing **Option B** instead of Option A must never silently mutate the accepted `Rev 2.6` design baseline. Any selection of Option B requires:
> 1. A revised design specification (`M1_4D_DESIGN_SPECIFICATION.md` `Rev 2.7+`).
> 2. A formal impact assessment against accepted `Rev 2.6` (covering `CalculationInput` / `RunMetricsManifest` compatibility, `provenance_hash` impact, `MetricsValidator`, and `test_metric_models.py`).
> 3. Independent review and explicit user approval of both the revised specification and impact assessment **before `M1.4d.4` implementation may begin**.

---

## 5. Dependency Graph, Authorization Gates & M1.4e Boundary

```mermaid
flowchart LR
    M14AC["Accepted M1.4a-c Baseline (models.py v2.0.0, synth & signoff parsers)"] --> P1["M1.4d.1: Core Models & 5-Step ParserRegistry"]
    OD01["OD-01 / OD-03 Recommended Safe Default (Unresolved/Skipped)"] -.-> P1
    P1 --> P2["M1.4d.2: MetricsNormalizer"]
    P1 --> P3["M1.4d.3: MetricsValidator"]
    P2 --> P3
    OD02["OD-02 Recommended Safe Default (Skip instance_area cross-check)"] -.-> P3
    P1 --> P4["M1.4d.4: MetricsCoordinator, Hashing & MetricsRegistry"]
    P2 --> P4
    P3 --> P4
    OD04["GATE prior to M1.4d.4: User Choice on OD-04 (Opt A v2.0.0 Case 2b vs Opt B + P-03 Spec/Review Gate)"] ==> P4
    P4 --> M14E["[OUT OF SCOPE] M1.4e: WorkflowEngine, Manifest v1, Compare, Report, Legacy Shim"]
```

### Phase Execution & Gate Summary
1. **`M1.4d.1` -> `M1.4d.2` -> `M1.4d.3` -> `M1.4d.4`** must proceed strictly sequentially in implementation commits so each layer passes unit + adversarial checks and independent review before upstream orchestration builds on it.
   - *(Note: Once `M1.4d.1` abstractions settle, `M1.4d.2` and `M1.4d.3` share clean read-only interfaces via `MetricObservation`/`MetricDefinitionRegistry`, though serial commit execution keeps reviews isolated and rollback-safe.)*
2. **Pre-`M1.4d.1` Authorization**: User approval of this implementation plan (`M1_4D_IMPLEMENTATION_PLAN.md` `Rev 1.1`) and confirmation to proceed under the recommended conservative behaviors for **OD-01**, **OD-02**, and **OD-03**.
3. **Pre-`M1.4d.4` Gate (`OD-04` & `P-03`)**: User must explicitly choose between **Option A** (preserve `models.py` `v2.0.0` with Case 2b deferral) and **Option B** (triggers mandatory **P-03** gate: revised design specification, impact assessment against `Rev 2.6`, independent review, and explicit user approval prior to `M1.4d.4`).
4. **M1.4e Boundary Preservation**: `M1.4d.4` completes M1.4d at the `MetricsCoordinator`/`MetricsRegistry` + `autosilix.metrics` export layer. Wiring `WorkflowEngine` ([workflow.py:L12,L117](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/workflow.py#L12)) away from `MetricsExtractor` belongs exclusively to **M1.4e** and will be scoped only after M1.4d passes final independent audit.

---

## 6. Test, Audit & Commit Strategy

### 6.1 Offline Testing & Regression Guarantees
- **Zero External Tool / Docker Requirement**: Every test in `M1.4d.1–4` runs offline in pure Python against curated `m1_3c_synth`, curated `m0_6_signoff`, read-only verified historical evidence subsets, and deterministic synthetic JSON/log artifacts (`tests/fixtures/metrics/synthetic/coordinator/*`).
- **Per-Phase Adversarial Coverage**: Every phase pairs positive functional tests with explicit adversarial boundary specs (`MappingProxyType` mutations, non-finite floats, `bool`/`IntEnum`/`StrEnum` Python key-coexistence physics, `relative_to` duplicate path encodings, unpinned ORFS commits, `CornerMode.MULTI`, tied conflicts, **`P-04` Case 2b strict assertions**, and cross-process `PYTHONHASHSEED` subprocess runs in `M1.4d.4`).
- **Existing Suite Integrity**: After each authorized subphase commit candidate, execute the existing pytest unit suite alongside the new subphase test module to confirm zero regressions in `test_metric_models.py`, `test_synth_parsers.py`, `test_signoff_parsers.py`, `test_metrics.py`, `test_stages.py`, and `test_orfs_adapter.py`.

### 6.2 Atomic Commit Sequence (On Authorization)
1. `M1.4d.1`: `feat(metrics): add definitions catalog, DAG authority models, and parser registry (M1.4d.1)`
2. `M1.4d.2`: `feat(metrics): implement observation-preserving metrics normalizer (M1.4d.2)`
3. `M1.4d.3`: `feat(metrics): implement four-layer corner- and precision-aware validator (M1.4d.3)`
4. `M1.4d.4`: `feat(metrics): add MetricsCoordinator, canonical hashing, and end-to-end registry integration (M1.4d.4)`

Each commit requires an explicit independent verification pass over test output, scope cleanliness (`git status` / `git diff --stat`), and preservation of `eda/` plus existing untracked review artifacts before the next subphase starts.

---

## 7. Cross-Cutting Risks & Rollback Strategy

| Risk | Affected Phases | Impact | Mitigation & Rollback |
|---|---|---|---|
| Unintended regression in M1.4a–c parser behavior or `models.py` contracts | `M1.4d.1–4` | Existing `test_metric_models` / `test_signoff_parsers` / `test_synth_parsers` fail | Parsers and `models.py` remain read-only; Coordinator passes documented keyword args (`clock_period_ns`, `timing_analysis_valid`, `corner`); revert affected subphase commit cleanly. |
| Missing synthesis logs in `reports/m0_5/evidence` and `reports/m0_6/evidence` misattributed or fabricated (`P-02`) | `M1.4d.4` | False native coverage claims or fabricated metrics from v1.0 summaries | Keep missing synthesis metrics `UNAVAILABLE`, mark historical reconstructions `is_reconstructed=True`, and clearly separate `experiments/gcd/m0_*/orfs_work` raw artifacts from curated `tests/fixtures/metrics/`. |
| Premature silent closure of `OD-01..OD-04` or bypassing `OD-04` Option B governance (`P-03`) | `M1.4d.1`, `.3`, `.4` | Invalid scientific claims or unreviewed breaking `models.py` schema drift | Explicitly test safe `SKIPPED`/`UNRESOLVED`/`UNAVAILABLE` behaviors (`P-04` strict Case 2b assertions) and enforce written user approval + `P-03` spec revision gate before Option B. |
| Accidental modification of `eda/` or untracked review artifacts | All | Loss of review provenance or dirty ORFS checkout | Explicitly add files by path (`git add <file>`) when commits are authorized; never use `git add -A`, `git clean`, or `git stash`. |

---

**End of M1.4d Phased Implementation Plan (`Rev 1.3`).**
**CLOSED / ACCEPTED — M1.4d COMPLETE (M1.4e NOT AUTHORIZED).** *M1.4d.1–M1.4d.4 (`3970bd71..4a0fd97f`), CP1 (`47de16ed`), and CP2 (`4a0fd97f`) passed independent acceptance audit (`ACCEPT`); 310/310 unit tests, 34/34 registry tests, 20/20 CP2 tests, Ruff, and `git diff --check` passed.*
