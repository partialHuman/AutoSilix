# AutoSilix Phase M1.4d — Metrics Normalizer, Validator & Registry Design Specification

- **Document Identifier**: `M1_4D_DESIGN_SPECIFICATION.md`
- **Document Version**: `Rev 2.8` *(Final M1.4d Closure — OD-05 Option 1 & OD-06 Option A)*
- **Status**: **CLOSED / ACCEPTED — M1.4d COMPLETE (M1.4e NOT AUTHORIZED)** *(M1.4d.1–M1.4d.4 (`3970bd71..4a0fd97f`), CP1 (`47de16ed`), and CP2 (`4a0fd97f`) are technically accepted (independent final audit verdict: **ACCEPT**; 310/310 unit tests, 34/34 registry tests, 20/20 CP2 tests, Ruff, and `git diff --check` passed; cumulative `3970bd71..4a0fd97f` diff: 4 files changed, 2570 insertions(+), 6 deletions(-); frozen schema `v2.0.0`, `canon_typed_v1`, and frozen modules preserved). Authorization history: CP2 implementation and commit `4a0fd97f` were reported before a separate explicit execution approval appeared in the review conversation, and the resulting implementation subsequently passed independent technical acceptance. M1.4e remains outside authorized scope; push/PR/merge/release have not occurred and are not authorized.)*
- **Repository**: `partialHuman/AutoSilix` (`C:\Users\User\Documents\Projects\AutoSilix`)
- **Branch**: `experiment/gcd-exp07-architecture-study`
- **Verified Baseline HEAD**: `6e6e4228ae30a792d457eaf90fcc752fc38c6265`
- **Previous Accepted Milestones**: M1.4a (Schema `v2.0.0`), M1.4b (Synthesis Parsers), M1.4c (Signoff Parsers)
- **Pinned ORFS Reference Commit**: `64939f3717ad7c694199ba04cb98924b98022868`

> [!IMPORTANT]
> **M1.4d FINAL CLOSURE (`Rev 2.8`):** M1.4d.1–M1.4d.4 (`3970bd71..4a0fd97f`), CP1 (`47de16ed`), and CP2 (`4a0fd97f`) are technically accepted (independent final audit verdict: **ACCEPT**; 310/310 unit tests, 34/34 registry tests, 20/20 CP2 tests, Ruff, and `git diff --check` passed; cumulative `3970bd71..4a0fd97f` diff: 4 files changed, 2570 insertions(+), 6 deletions(-); frozen schema `v2.0.0`, `canon_typed_v1`, and frozen modules preserved). Authorization history: CP2 implementation and commit `4a0fd97f` were reported before a separate explicit execution approval appeared in the review conversation, and the resulting implementation subsequently passed independent technical acceptance. M1.4e remains outside authorized scope; push/PR/merge/release have not occurred and are not authorized.

---

## Document Revision History

| Revision | Date | Summary of Design Changes |
|---|---|---|
| **Rev 1.0** | 2026-11-25 | Initial M1.4d design specification covering registries, normalizer, validator, coordinator, and subphase plan. |
| **Rev 2.0** | 2026-11-26 | Incorporated **R1–R8** and **A-01–A-08**: orthogonal `CanonicalStage`/`ReportRole`/`AnalysisScope`; internal `MetricObservation`; conservative `clock_skew_setup` handling; `ValidationSeverity`/`ValidationDisposition` split; gated cross-metric checks; unified `MetricsNormalizer` (`strict_definitions`) and batch warnings; 5-step dispatch; `None` (`UNKNOWN`) ORFS commit default; canonical hash, narrow exceptions, `clock_period` SHA retention, multi-corner guard, `UNAVAILABLE` deduplication. |
| **Rev 2.1** | 2026-11-26 | Incorporated **F-01–F-14**: execution-aware selection; deterministic `INVALID` & tied conflict handling; explicit `CornerMode.SINGLE`/`MULTI`; separated `TIM-INTRA-01` vs `TIM-XREF-01`; 3-tier precision model; complete 46-metric catalog *(statement superseded by Rev 2.7 F-02 count reconciliation -> 56 static metrics)*; verified ORFS `instance_area` duplicate-key semantics; recursive hash rules; typed `ScopeType` & `CornerIdentity`; `normalize_mapping` key-mismatch rules; unified `ValidationStatus`; strict `can_parse()` fallback collision errors. |
| **Rev 2.2** | 2026-11-26 | Resolved **B-01–B-05** & **C-01–C-05**: complete DAG & `executed_stages` validation; `authoritative_roles_by_stage`; additive cross-report rounding bound; lexical `str` token precision rule; smallest-int `priority` convention; simplified `MetricObservation`; corner-independent separation; OpenSTA Tcl count verification; heterogeneous set hash ordering; multi-candidate `clock_period` conflict detection. |
| **Rev 2.3** | 2026-11-26 | Addressed Rev 2.2 audit findings: (**B-01**) explicitly separated logical `requested_stage` from `artifact_execution_stage` via declared backend execution targets without manufacturing sibling stage ordering; (**B-02**) enforced `MappingProxyType` immutability on `MetricDefinition.authoritative_roles_by_stage` and defined unlisted-role ranking, fallback eligibility, and diagnostics; (**B-03**) corrected rounding example and framed additive half-ULP as conservative worst-case bound; (**B-04**) keyed `verified_lexical_tokens` by `(source_file_sha256, canonical_source_path, json_pointer)` to avoid nested-key collisions; (**C-02**) moved corner-dependence strictly to individual metric/report semantics (leaving future external GDS DRC `UNRESOLVED`); (**C-03**) scoped OpenSTA count equivalence strictly to pinned ORFS `64939f37` `report_metrics` paths; (**C-04**) introduced type-tagged canonical encoding preserving container distinctions (`tuple` vs `frozenset` vs `list`) + test cases; (**C-05**) separated 4 `clock_period` candidate cases (duplicate, corroborating, numeric conflict, ineligible) and defined `UNAVAILABLE` handling + schema boundary for equal-authority corroboration. |
| **Rev 2.4** | 2026-11-26 | Targeted independent-review corrections: (**F-01**) replaced `str(k)` mapping-key canonicalization with type-preserving `_encode_typed(k)` sorting, safe plain-`str` volatile exclusion, deterministic duplicate canonical key handling, and expanded mixed/nested key-type vectors; (**F-02**) specified deterministic unequal-authority `clock_period` disagreement precedence preserving lower-authority alternate evidence without invalidating the higher-authority selection; (**F-03**) fixed deterministic requested-stage vs artifact-stage authority lookup priority with concrete disagreeing-tuple examples (`STA` vs `FINISH`) while preserving `MetricObservation.canonical_stage`. |
| **Rev 2.5** | 2026-11-26 | Final canonical hash corrections: (**F-01a**) reordered `_encode_typed` so `bool` precedes `int` and `Enum` precedes both `int` and `str`, preserving distinct tags and module/qualname identity for `int`, `bool`, `str`, `IntEnum`, and `StrEnum` with explicit examples; (**F-01b**) removed impossible `{True: 1, 1: 2}` and `Path("./...")` dict collision literals from Section 11, separating equal-hash scalar/Enum checks and replacing the `Path` duplicate-encoding fixture with executable `relative_to` distinct-key construction (`reports/a.json` vs `reports/../reports/a.json`); (**F-01c**) explicitly bounded injectivity vs canonical path-normalization equivalence classes, deterministic serialization, and duplicate canonical-key handling. |
| **Rev 2.6** | 2026-11-26 | Final review corrections: (**F-01b**) removed impossible `{RoleStr.CREATED_AT: "enum_kept", "created_at": "volatile_dropped"}` single-dict coexistence vector (`StrEnum == str`) and replaced it with separate executable `_encode_typed` exclusion vs retention examples; (**F-01c**) clarified that the type-preservation guarantee covers the explicitly handled built-in scalars (`int`, `float`, `str`), `bool` separately from `int`, `Enum` (including `IntEnum`/`StrEnum`) with module/qualname identity, supported containers, and path normalization — without claiming distinct identity for non-`Enum` scalar subclasses under `isinstance`. |
| **Rev 2.7** | 2026-11-27 | Documentation-only **F-02** catalog count reconciliation: updated stated static metric catalog count from `46` to `56` (`15` timing, `4` power, `25` area, `9` physical, `3` DRC) across Sections 1 and 6 where condensed comma/slash table rows previously caused a prose undercount; preserved all 56 catalog definitions, semantics, historical revision entries (marking `Rev 2.1` count superseded), and `OD-01–OD-04` dispositions unchanged. |
| **Rev 2.8** | 2026-12-07 | **OD-05 (Option 1) & OD-06 (Option A) Governance Amendment**: Explicitly separated stage eligibility, stage comparability, artifact-stage selection, and single-stage observation authority selection (§4.2, §5.2); defined explicit `empty` / `unique` / `ambiguous` artifact-stage selection contract (`OD5-R04`); removed discretionary all-`UNAVAILABLE` stage selection and codified **OD-06 Option A** (`SEL-UNREGISTERED-DEFINITION-CONFLICT-01` conservative omission for conflicting unregistered `UNAVAILABLE` category/unit declarations vs provenance-neutral `UNAVAILABLE` for consistent/registered metrics); extended `SEL-AMBIG-STAGE-01` to multiple incomparable maximal backend-aligned artifact stages without fabricating provenance or cross-stage pooling; specified complete extracted evidence preservation including `raw_value`, `raw_unit`, `calculation_inputs`, and `INVALID` active evidence (`OD5-R05`/`OD5-R05a`); documented normalizer/validator/backfill separation (`OD5-R02`); qualified full-manifest determinism for controlled volatile fields while retaining `CANONICAL_HASH_VERSION="canon_typed_v1"` and `_VOLATILE_HASH_KEYS` (`OD5-R03`/`OD5-R07`); added 18-row stage-selection & unavailable-definition decision table (§4.3), `OD-05`/`OD-06` approvals (§13), and CP2 acceptance tests (§11). |

---

## 1. Executive Summary

Milestones M1.4a–c delivered `RunMetricsManifest v2.0.0`, `MetricValue`, frozen `CalculationInput`, synthesis parsers (`OrfsSynthJsonParser`, `YosysLogParser`), and route/signoff parsers (`OrfsSignoffJsonParser`, `OpenSTAFinishParser`, `TritonRouteLogParser`). Today these parsers run only on isolated files, while `WorkflowEngine` invokes legacy `MetricsExtractor` (`MetricRecord`, `Manifest v1.0.0` — deferred to **M1.4e**).

**M1.4d** defines the integration layer cleanly atop M1.4a–c contracts:
1. **`MetricDefinitionRegistry` (`definitions.py`)**: Models the canonical stage DAG, backend requested-vs-artifact stage mapping without sibling ordering, immutable `MappingProxyType` `authoritative_roles_by_stage`, per-metric `corner_dependent` semantics (`bool | None`), 3-tier lexical precision model (`PrecisionPolicy`), and the 56-metric static catalog.
2. **`ParserRegistry` (`registry.py`)**: Provides deterministic 5-step file resolution (explicit specificity -> lowest integer `priority` -> strict generic `can_parse()` fallback collision rejection), alias tracking, and ORFS provenance verification (`UNKNOWN` default).
3. **`MetricsNormalizer` (`normalizer.py`)**: Enforces `(value, unit)`-keyed idempotent scaling, `strict_definitions` consistency, non-discarding batch warnings, unknown-metric preservation, and mapping-key mismatch rules.
4. **`MetricsValidator` (`validator.py`)**: Executes Schema, Domain, Stage-Aware, Intra-Report, Cross-Report, and Geometry/Resource layers via unified `ValidationStatus`, orthogonal `ValidationSeverity`/`ValidationDisposition`, additive opposite-sign rounding bounds, and pinned-ORFS count equivalence.
5. **`MetricsCoordinator` (`registry.py`)**: Coordinates deterministic discovery, path/SHA-indexed lexical token capture, 4-case `clock_period` reconciliation, `MetricObservation` selection without unlisted role usurpation, multi-corner isolation preserving structural metrics, and type-preserving canonical `provenance_hash` assembly.

---

## 2. Current Architecture Assessment

### 2.1 Inspected Existing Modules & ORFS Ground Truth (`HEAD 6e6e422`)

| Component | Status | Inspected Implementation & Repository Evidence |
|---|---|---|
| [models.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/models.py) | `[Existing — M1.4a]` | `MeasurementStatus`, `MetricCategory`, frozen `CalculationInput` (single `source_file` / `source_file_sha256` per input snapshot), `MetricValue` (`__post_init__` Rules 1–9), `RunMetricsManifest (schema_version="2.0.0")`. `compute_effective_fmax` lines 706–715 populate `CalculationInput("clock_period_ns", ...)` without `source_file`/`sha256`; `RunMetricsManifest.orfs_commit` defaults to `PINNED_ORFS_COMMIT`. |
| [base.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/base.py) | `[Existing — M1.4b]` | `PINNED_ORFS_COMMIT = "64939f3717ad7c694199ba04cb98924b98022868"`, `BaseReportParser` ABC. |
| [synth_json.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/synth_json.py) | `[Existing — M1.4b]` | `OrfsSynthJsonParser` (`stage="synthesis"`): emits 14 metrics on `1_synth.json` (`die_area`, `core_area` `UNAVAILABLE`). |
| [yosys_log.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/yosys_log.py) | `[Existing — M1.4b]` | `YosysLogParser` + alias `YosysStatParser` (`stage="synthesis"`): `can_parse()` matches any `*.rpt`; `1_2_yosys.log` emits 4 `UNAVAILABLE` placeholders while `synth_stat.txt` emits 6 metrics. |
| [signoff_json.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/signoff_json.py) | `[Existing — M1.4c]` | `OrfsSignoffJsonParser` (`stage="finish"`): `json.loads()` produces Python `float`/`int` `raw_value` (`-0.0876859`, `0.00285046`), not lexical strings; emits 41 metrics + `fmax_reg2reg_mhz:<clk>`; `_detect_corner` returns `corners[0]` on multi-corner input. |
| [finish_rpt.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/finish_rpt.py) | `[Existing — M1.4c]` | `OpenSTAFinishParser` (`stage="finish"`): emits `str` `raw_value` for timing tokens (`'-0.0877'`, `'-0.10'`, `'363.42'`), `float` `raw_value` (`0.00285`) for `report_power` totals. |
| [route_log.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/route_log.py) | `[Existing — M1.4c]` | `TritonRouteLogParser` (`stage="route"`): emits 6 route metrics gated strictly on `[INFO DRT-0198] Complete detail routing.`. |
| [_common.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/_common.py) | `[Existing — M1.4c]` | `PowerConsistencyResult`, `parse_finite_numeric`, `normalize_power_to_mw`, `compute_half_ulp_mw`, strict `evaluate_power_consistency`. |
| [stages.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/stages.py) | `[Existing — M1.0]` | `STAGE_ORDER` and `STAGE_DEPENDENCIES`: linear trunk `rtl_simulation -> synthesis -> floorplan -> power_planning -> placement -> cts -> routing`, then sibling leaves `[sta, drc, lvs, gds_export]`. |
| [orfs.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/adapters/orfs.py) | `[Existing — M1.1]` | `STAGE_TO_ORFS_TARGET`: `power_planning -> "floorplan"`, `routing -> "route"`, and maps all three requested stages `sta`, `gds_export`, `finish` -> ORFS target `"finish"` (`6_report.json`, `6_finish.rpt`). |
| [Metrics.tcl](file:///c:/Users/User/Documents/Projects/AutoSilix/eda/OpenROAD-flow-scripts/tools/OpenROAD/src/Metrics.tcl) & [report_metrics.tcl](file:///c:/Users/User/Documents/Projects/AutoSilix/eda/OpenROAD-flow-scripts/flow/scripts/report_metrics.tcl) | `[Existing — ORFS Pin]` | Specifically under pinned ORFS `64939f37`, `report_erc_metrics` (`6_report.json`) and `report_metrics` (`6_finish.rpt`) invoke identical OpenSTA procs (`sta::endpoint_violation_count max/min`, `sta::max_slew/cap/fanout_violation_count`). Also documents `report_clock_skew` (`-0.01`) vs `report_clock_skew_metric` (`+0.00963377`). |

---

## 3. Design Goals and Non-Goals

### Goals
- Strictly preserve orthogonal boundaries: `requested_stage` vs `artifact_execution_stage` (`B-01`), `ReportRole` vs `ScopeType` (`R1`), `CornerIdentity` vs per-metric `corner_dependent` (`C-02`), `ValidationSeverity` vs `ValidationDisposition` (`R4`), and `ToleranceTier` (`F-05`).
- Prevent silent guessing on unlisted report roles (`B-02`), missing lexical precision (`B-04`), unpinned count equivalences (`C-03`), container-collapsing hashes (`C-04`), or corroborating/conflicting clock periods (`C-05`).
- Preserve all **R1–R8**, **A-01–A-08**, **F-01–F-14**, **B-01–B-05**, and **C-01–C-05** guarantees.

### Non-Goals
- Do **not** modify `models.py`, existing parsers, `WorkflowEngine`, `Manifest v1.0.0`, `legacy.py`, `RunComparator`, or `ReportGenerator` (**M1.4e** scope).
- Do **not** invent DAG edges or assume M1.4d is authorized for implementation.

---

## 4. Architecture & Stage Execution Semantics (`B-01`)

### 4.1 Requested Workflow Stage vs. Artifact Execution Stage (`B-01`)

AutoSilix's workflow DAG (`stages.py`) and ORFS's physical target layout (`adapters/orfs.py` + ORFS `Makefile`) have an important structural asymmetry:
- **`requested_stage: CanonicalStage`** is the logical lifecycle stage the caller or `WorkflowEngine` requested for metric assembly (`ExtractionContext.stage`, stored as `RunMetricsManifest.stage`), e.g. `STA`, `GDS_EXPORT`, `FINISH`, `POWER_PLANNING`, `ROUTING`, `SYNTHESIS`.
- **`artifact_execution_stage: CanonicalStage`** is the actual tool/target stage at which an artifact was generated (`SYNTHESIS` for `1_synth.json`/`synth_stat.txt`; `ROUTING` for `5_2_route.log`; `FINISH` for ORFS target `"finish"` outputs `6_report.json` and `6_finish.rpt`).

```mermaid
flowchart TD
    RTL["RTL_SIMULATION"] --> SYNTH["SYNTHESIS (ORFS: synth)"]
    SYNTH --> FP["FLOORPLAN (ORFS: floorplan)"]
    FP --> PDN["POWER_PLANNING (ORFS: floorplan)"]
    PDN --> PLACE["PLACEMENT (ORFS: place)"]
    PLACE --> CTS["CTS (ORFS: cts)"]
    CTS --> ROUTE["ROUTING (ORFS: route)"]
    ROUTE --> STA["STA (AutoSilix leaf -> ORFS target: finish)"]
    ROUTE --> FINISH["FINISH (ORFS leaf -> ORFS target: finish)"]
    ROUTE --> DRC["DRC (ORFS leaf -> ORFS target: drc)"]
    ROUTE --> LVS["LVS (ORFS leaf -> ORFS target: lvs)"]
    ROUTE --> GDS["GDS_EXPORT (AutoSilix leaf -> ORFS target: finish)"]
```

**Strict Non-Inference Rules (`B-01`)**:
1. **No invented sibling edges**: `STA`, `FINISH`, `DRC`, `LVS`, and `GDS_EXPORT` remain incomparable sibling leaves directly downstream of `ROUTING`. Neither `STA -> FINISH`, `FINISH -> DRC`, nor `DRC -> LVS` exists in the DAG.
2. **Backend Execution Equivalence Map (`BACKEND_TARGET_EQUIVALENCE`)**: When `tool_backend == "orfs"`, [orfs.py:L38-L50](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/adapters/orfs.py#L38-L50) maps `STAGE_TO_ORFS_TARGET` such that requesting `STA`, `GDS_EXPORT`, or `FINISH` invokes ORFS Makefile target `"finish"` (`6_report.json`, `6_finish.rpt`), and requesting `POWER_PLANNING` invokes `"floorplan"`.
   - Therefore, an observation recorded with `artifact_execution_stage == FINISH` (e.g., extracted from `6_report.json` or `6_finish.rpt`) IS **attribution-preserved** (`MetricObservation.canonical_stage == FINISH`, `MetricValue.stage == "finish"` or actual generation stage), while **backend execution mapping** permits it to satisfy an eligible `requested_stage in {STA, GDS_EXPORT, FINISH}` under `tool_backend == "orfs"`.
   - Conversely, `executed_stages` NEVER manufactures precedence or ordering between sibling stages (`STA` vs `FINISH` vs `DRC` vs `LVS`), and an artifact from `DRC` (`6_drc.rpt`) or `LVS` (`6_lvs.rpt`) is **never** eligible when requesting `STA` or `FINISH`!

### 4.2 Populating, Validating & Interpreting `ExtractionContext.executed_stages`

- **Population & Validation**:
  1. Unknown stage values -> `ValidationError`.
  2. Duplicate stage in `executed_stages` -> **raise `ValidationError("Duplicate stage in executed_stages: ...")`**.
  3. Missing `requested_stage` when `executed_stages is not None` (`requested_stage not in executed_stages`) -> **raise `ValidationError`**.
  4. Skipped/out-of-order prerequisite in `executed_stages` relative to `CANONICAL_STAGE_DEPENDENCIES`: raises `ValidationError` if `strict_dag=True`, else records `ValidationFinding("STAGE-DAG-01", "stage", ERROR, FAILED)` (never silently treating skipped stages as executed).
- **Deterministic Observation Attribution & Eligibility Rule**:
  An observation $O$ with `O.canonical_stage` ($= \text{artifact\_execution\_stage}$) is **eligible** for `requested_stage` iff:
  1. **When `executed_stages is not None`**: Either `O.canonical_stage == requested_stage` OR `O.canonical_stage` is a strict DAG ancestor of `requested_stage` AND `O.canonical_stage in executed_stages`, **OR** (`tool_backend == "orfs"` and `requested_stage in executed_stages` shares the declared `STAGE_TO_ORFS_TARGET` execution target with `O.canonical_stage`, e.g., `requested_stage == STA` accepting ORFS `FINISH` report artifacts while `O.canonical_stage` remains accurately attributed as `FINISH`).
  2. **When `executed_stages is None` (standalone report/directory extraction)**: `O.canonical_stage` equals `requested_stage`, is a DAG ancestor of `requested_stage`, or shares `STAGE_TO_ORFS_TARGET[requested_stage]` under `tool_backend == "orfs"`. Observations from unrelated sibling leaves (`DRC`, `LVS`) are strictly excluded into `metadata["ineligible_observations"]`.
  3. **Incomparable Stage Conflict (Comparability Gate)**: If eligible non-`UNAVAILABLE` observations for the same metric originate from two distinct `canonical_stage` values with neither DAG ancestry nor shared ORFS target alignment (or two unaligned targets), raise/record explicit `ValidationFinding("SEL-AMBIG-STAGE-01", "selection", ERROR, FAILED)`, preserve full active competing evidence in `metadata["selection_conflicts"][metric_name]`, and mark the metric `INVALID` (`source_file=None`, `source_file_sha256=None`, `validation_status="FAILED: SEL-AMBIG-STAGE-01"`). Neither exact `requested_stage` match nor backend alignment may bypass this gate.

### 4.3 Artifact-Stage Selection & OD-05 Conservative Invalidation (`OD-05`, `OD5-R01a`–`R07`)

The coordinator strictly separates **stage eligibility** (`is_observation_stage_eligible`), **stage comparability** (`are_observations_stage_comparable`), **artifact-stage selection** (`_select_winning_artifact_stage`), and **single-stage observation authority selection** (`select_authoritative_observation`). Backend target equivalence (`STAGE_TO_ORFS_TARGET`) establishes comparability and eligibility only; it never establishes DAG ancestry or sibling precedence.

1. **Active vs `UNAVAILABLE` Partition (`OD5-R05`)**:
   - `active_eligible = [o for o in eligible if o.metric.status != MeasurementStatus.UNAVAILABLE]`
   - `MeasurementStatus.INVALID` observations are explicitly retained in `active_eligible` as active evidence.
2. **All-`UNAVAILABLE` Deterministic Handling (`OD5-R01`, `OD5-R01a`, `OD-06 Option A`)**:
   - When `active_eligible` is empty, `_select_winning_artifact_stage` is **not** invoked and `SEL-AMBIG-STAGE-01` is **not** emitted.
   - **Case A — Registered metric (`defn is not None`)**:
     - Use `defn.category` and `defn.canonical_unit` (existing Step 11 backfill produces provenance-neutral `UNAVAILABLE` `MetricValue`: `stage=context.requested_stage.value`, `source_file=None`, `source_file_sha256=None`, `value=None`).
     - Emit `SEL-ALL-UNAVAILABLE-01` (`INFO`, `SKIPPED`) in `metadata["selection_diagnostics"]` and preserve every original `UNAVAILABLE` observation sorted by `(o.canonical_stage.value, o.observation_id)` in `metadata["alternate_observations"][metric_name]` with `reason="unavailable_candidate_excluded"`.
   - **Case B — Unregistered metric (`defn is None`) with consistent `(category, unit)`** (established using existing normalized representations without introducing new unit-equivalence rules):
     - Construct a provenance-neutral `UNAVAILABLE` `MetricValue` (`name=metric_name`, `category=common_category`, `unit=common_unit`, `status=MeasurementStatus.UNAVAILABLE`, `value=None`, `stage=context.requested_stage.value`, `source_file=None`, `source_file_sha256=None`).
     - Emit `SEL-ALL-UNAVAILABLE-01` (`INFO`, `SKIPPED`) in `metadata["selection_diagnostics"]` and preserve every original `UNAVAILABLE` observation sorted by `(o.canonical_stage.value, o.observation_id)` in `metadata["alternate_observations"][metric_name]` with `reason="unavailable_candidate_excluded"`.
   - **Case C — Unregistered metric (`defn is None`) with conflicting `category`, `unit`, or both (`OD-06 Option A`)**:
     - **Omit** `metric_name` from `selected_metrics` (do **not** fabricate a `MetricValue`, do **not** pick category/unit by alphabetical/source/stage/role order, and ensure Step 11 backfill never introduces the omitted unregistered metric).
     - Do **not** emit `SEL-ALL-UNAVAILABLE-01` (do not imply a selected `UNAVAILABLE` metric exists).
     - Emit `SEL-UNREGISTERED-DEFINITION-CONFLICT-01` in `metadata["selection_diagnostics"]`:
       - `code`: `"SEL-UNREGISTERED-DEFINITION-CONFLICT-01"`
       - `severity`: `"ERROR"`
       - `disposition`: `"FAILED"`
       - `metric_name`: `metric_name`
       - `conflicting_definitions`: deterministically sorted list of `{"category": cat.value, "unit": unit}` pairs sorted by `(cat.value, "" if unit is None else unit)`
       - `message`: deterministic description naming `metric_name` and the conflicting `(category, unit)` combinations.
     - Preserve all competing `UNAVAILABLE` observations sorted deterministically by `(o.canonical_stage.value, o.observation_id)` in `metadata["selection_conflicts"][metric_name]` retaining all applicable fields (`observation_id`, `canonical_stage`, `report_role`, `analysis_scope`, `corner`, `parser_name`, `source_file`, `source_file_sha256`, `source_key`, `source_json_pointer`, `category`, `value`, `unit`, `raw_value`, `raw_unit`, `status`, `calculation_inputs`, `notes`, `validation_status`).
     - Continue extraction for all unaffected metrics; aggregate `metadata["validation_status"]` from `MetricsValidator` remains distinct from coordinator selection diagnostics.
3. **Artifact-Stage Selection (`_ArtifactStageSelectionResult`, `OD5-R04`)**:
   - `_select_winning_artifact_stage(stage_pool, context)` returns `_ArtifactStageSelectionResult(status, winning_stage, ambiguous_stages)` where `status` is `"empty"`, `"unique"`, or `"ambiguous"`:
     - Empty `stage_pool` -> `status="empty"`, `winning_stage=None`, `ambiguous_stages=()`.
     - If `context.requested_stage` is in `distinct_stages` -> `status="unique"`, `winning_stage=context.requested_stage`.
     - Else restrict to `aligned_stages` (via `is_stage_aligned_via_backend`) if non-empty, else `distinct_stages`.
     - Compute strict DAG maximal stages: `maximal = tuple(sorted((st for st in candidates if not any(st in get_dag_ancestors(other) for other in candidates if other != st)), key=lambda s: s.value))`.
     - `len(maximal) == 1` -> `status="unique"`, `winning_stage=maximal[0]`.
     - `len(maximal) > 1` -> `status="ambiguous"`, `winning_stage=None`, `ambiguous_stages=maximal`.
   - Prohibited tie-breakers: ancestor counts, alphabetical stage names (`st.value`), enum order, filenames, observation order, and hash order.
4. **OD-05 Conservative Invalidation (`status == "ambiguous"`, `OD5-R02`, `OD5-R05a`)**:
   - Emit `SEL-AMBIG-STAGE-01` (`ERROR`, `FAILED`, sorted `candidate_stages`) in `metadata["selection_diagnostics"]`.
   - Retain all active observations in `metadata["selection_conflicts"][metric_name]` sorted by `(o.canonical_stage.value, o.observation_id)` with full non-redundant observation details (`observation_id`, `canonical_stage`, `report_role`, `analysis_scope`, `corner`, `parser_name`, `source_json_pointer`, `source_key`, `source_file`, `source_file_sha256`, `value`, `unit`, `raw_value`, `raw_unit`, `status`, `calculation_inputs`, `notes`, `validation_status`).
   - Emit `MetricValue(..., status=MeasurementStatus.INVALID, value=None, stage=context.requested_stage.value, source_file=None, source_file_sha256=None, validation_status="FAILED: SEL-AMBIG-STAGE-01")`. Do not pool across stages or invoke `select_authoritative_observation`.
   - **Validator & Backfill Separation (`OD5-R02`)**: `MetricsValidator.validate_batch` evaluates observations independently of stage selection; `metadata["validation_status"]` reports aggregate validator status (e.g., `"PASSED"`), which is distinct from per-metric selection failure (`INVALID`, `FAILED: SEL-AMBIG-STAGE-01`). Step 11 backfill skips keys already in `selected_metrics`.

#### Complete 18-Row Stage-Selection & Unavailable-Definition Decision Table

| # | Requested Stage | Candidate Evidence (Eligible Pool) | Expected Outcome | Reachability |
|---|---|---|---|---|
| 1 | `STA` | `SYNTHESIS` + `FINISH` (active) | Select `FINISH` (`S* = FINISH`) | Production parsers |
| 2 | `STA` | `STA` + `FINISH` + `GDS_EXPORT` (active) | Select `STA` (`S* = STA`, exact match) | Synthetic / future-backend |
| 3 | `STA` | `FINISH` only (active) | Select `FINISH` (`S* = FINISH`) | Production parsers |
| 4 | `STA` | `GDS_EXPORT` only (active) | Select `GDS_EXPORT` (`S* = GDS_EXPORT`) | Synthetic / future-backend |
| 5 | `STA` | `FINISH` + `GDS_EXPORT` (active) | `INVALID`, `SEL-AMBIG-STAGE-01`, `source_file=None` | Synthetic / future-backend |
| 6 | `STA` | `SYNTHESIS` + `FINISH` + `GDS_EXPORT` (active) | `INVALID`, `SEL-AMBIG-STAGE-01`, `source_file=None` | Synthetic / future-backend |
| 7 | `STA` | Available `FINISH` + unavailable `GDS_EXPORT` | Select `FINISH` (`S* = FINISH`) | Synthetic / future-backend |
| 8 | `STA` | Available `GDS_EXPORT` + unavailable `FINISH` | Select `GDS_EXPORT` (`S* = GDS_EXPORT`) | Synthetic / future-backend |
| 9 | `STA` | Available `SYNTHESIS` + unavailable `FINISH` | Select `SYNTHESIS` (`S* = SYNTHESIS`) | Production parsers |
| 10 | `STA` | Registered metric, all eligible `UNAVAILABLE` (consistent or inconsistent obs declarations) | Provenance-neutral `UNAVAILABLE` using `defn` (`SEL-ALL-UNAVAILABLE-01`) | Production parsers |
| 11 | `FLOORPLAN` | Eligible aligned `POWER_PLANNING` (active) | Select `POWER_PLANNING` (`S* = POWER_PLANNING`) | Synthetic / future-backend |
| 12 | Any | Comparable ancestor/descendant candidates without exact/aligned preference | Unique DAG-maximal stage `S*` | Production parsers |
| 13 | Any | Multiple incomparable maximal active candidates | `INVALID`, `SEL-AMBIG-STAGE-01`, full evidence preserved | Synthetic / future / comparability gate |
| 14 | Any | Empty eligible pool (`eligible == []`) | Handled before stage selection (`UNAVAILABLE` backfill) | Production parsers |
| 15 | Any | Empty `stage_pool` passed directly to `_select_winning_artifact_stage` | Explicit `status="empty"`, `winning_stage=None`, `ambiguous_stages=()` | Unit boundary |
| 16 | Any | Unregistered metric, all eligible `UNAVAILABLE` with consistent `(category, unit)` | Provenance-neutral `UNAVAILABLE` (`SEL-ALL-UNAVAILABLE-01`, `source_file=None`) | Synthetic / custom parser |
| 17 | Any | Unregistered metric, all eligible `UNAVAILABLE` with conflicting `category` and/or `unit` | Omitted from `selected_metrics`, `SEL-UNREGISTERED-DEFINITION-CONFLICT-01` (`ERROR`, `FAILED`), full evidence in `selection_conflicts` (no `SEL-ALL-UNAVAILABLE-01`) | Synthetic / custom parser |
| 18 | Any | Unregistered metric, active (`TOOL_REPORTED`/`MEASURED`/`CALCULATED`) observation(s) at unique `S*` | Existing active unknown-metric preservation unchanged | Synthetic / custom parser |

---

## 5. Core Models, Authority, Corner Independence & Lexical Precision

### 5.1 Clean `MetricObservation` (`C-01`) & Immutable `MetricDefinition` (`B-02`)

```python
@dataclass(frozen=True)
class MetricObservation:
    """Single stage-, role-, scope-, and corner-attributed metric record."""
    observation_id: str                 # Deterministic ID (excludes timestamps)
    metric_name: str
    metric: MetricValue
    canonical_stage: CanonicalStage     # Actual artifact execution stage (e.g., FINISH for 6_report.json)
    report_role: ReportRole
    analysis_scope: ScopeType
    corner: CornerIdentity
    parser_name: str
    source_json_pointer: str | None = None  # B-04: RFC 6901 pointer when JSON-sourced (e.g. "/finish__timing__setup__ws")
```

**Immutable `MetricDefinition.authoritative_roles_by_stage` (`B-02`)**:
Because `@dataclass(frozen=True)` alone does not prevent mutation of an internal `dict`, `MetricDefinition.__post_init__` coerces and freezes `authoritative_roles_by_stage` into **`types.MappingProxyType`** over immutable `tuple[ReportRole, ...]` values:

```python
@dataclass(frozen=True)
class MetricDefinition:
    name: str
    category: MetricCategory
    canonical_unit: str | None
    accepted_units: tuple[str, ...]
    value_type: type[int] | type[float]
    corner_dependent: bool | None       # C-02: Per-metric boolean; None = explicitly UNRESOLVED (e.g. external GDS DRC)
    allow_negative: bool = False
    allow_zero: bool = True
    min_value: float | None = None
    max_value: float | None = None
    expected_stages: tuple[CanonicalStage, ...] = ()
    optional_stages: tuple[CanonicalStage, ...] = ()
    authoritative_roles_by_stage: Mapping[CanonicalStage, tuple[ReportRole, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    default_scope: ScopeType = AnalysisScope.UNSPECIFIED
    precision_policy: PrecisionPolicy = field(default_factory=PrecisionPolicy)
    unresolved_semantics: tuple[str, ...] = ()
    description: str = ""

    def __post_init__(self) -> None:
        frozen_map: dict[CanonicalStage, tuple[ReportRole, ...]] = {}
        for st, roles in self.authoritative_roles_by_stage.items():
            seen: set[ReportRole] = set()
            deduped = []
            for r in roles:
                if r in seen:
                    raise ValueError(f"Duplicate ReportRole {r} for stage {st} in '{self.name}'")
                seen.add(r)
                deduped.append(r)
            frozen_map[st] = tuple(deduped)
        object.__setattr__(self, "authoritative_roles_by_stage", MappingProxyType(frozen_map))
```

### 5.2 Deterministic Authority Selection & Unlisted Role Handling (`B-02`, `F-02`, `Rev 2.4 F-03`)

*(Precondition: `select_authoritative_observation` is invoked **only** when §4.3 yields a unique winning stage $S^*$; when `OD-05` conservative invalidation triggers, single-stage authority selection is skipped.)*

At unique winning artifact execution stage $S^*$ (which may match `requested_stage`, be a DAG ancestor, or align via `STAGE_TO_ORFS_TARGET` under `B-01`), **stage authority tuple resolution (`Rev 2.4 F-03`)** follows this strict, non-rewriting rule:
- Let `req_roles = defn.authoritative_roles_by_stage.get(requested_stage, ())` *(considered only when `requested_stage == S*` or backend execution mapping authorizes `S*` for `requested_stage`)*.
- Let `art_roles = defn.authoritative_roles_by_stage.get(S*, ())`.
- **Rule 1 (`requested_stage` nonempty authority governs)**: If `len(req_roles) > 0`, `listed_roles = req_roles` governs selection unconditionally — **even when `art_roles` also exists and specifies a different role order**. Do NOT silently fall back to `art_roles`.
- **Rule 2 (Fallback to `artifact_execution_stage`)**: Use `listed_roles = art_roles` **if and only if** `req_roles` is empty (`requested_stage` has no nonempty authority tuple for that metric).
- **Rule 3 (Neither stage has nonempty authority)**: Apply **Case B (Unlisted Role Handling)** below (`listed_roles = ()`).
- **Attribution Preservation**: In all cases, `MetricObservation.canonical_stage` stays fixed at $S^*$ (the actual artifact execution stage); observation attribution is **never rewritten** to `requested_stage` to make authority lookup work, and this rule introduces zero precedence edges between sibling stages.

*Worked Examples where `requested_stage` and `artifact_execution_stage` Authority Tuples Disagree*:
1. **Conflicting Nonempty Tuples (`wns`: `SIGNOFF_JSON` + `FINISH_STA_RPT` both generated at `S* = FINISH`)**:
   - Catalog (`Section 6`) defines `STA: (FINISH_STA_RPT, SIGNOFF_JSON)` vs `FINISH: (SIGNOFF_JSON, FINISH_STA_RPT)`.
   - When **`requested_stage = STA`**: `req_roles` is nonempty (`(FINISH_STA_RPT, SIGNOFF_JSON)`), so **`FINISH_STA_RPT` (`6_finish.rpt`) wins** over `SIGNOFF_JSON` (`6_report.json`), while `MetricObservation.canonical_stage` remains **`FINISH`** on both observations.
   - When **`requested_stage = FINISH`**: `req_roles` is nonempty (`(SIGNOFF_JSON, FINISH_STA_RPT)`), so **`SIGNOFF_JSON` (`6_report.json`) wins**.
2. **Empty `requested_stage` Authority Falling Back to `artifact_execution_stage` (`die_area`: `requested_stage = GDS_EXPORT`, `S* = FINISH`)**:
   - `GDS_EXPORT` has no nonempty entry in `die_area.authoritative_roles_by_stage`, so lookup uses `art_roles = defn.authoritative_roles_by_stage[FINISH] = (SIGNOFF_JSON,)` while keeping `MetricObservation.canonical_stage == FINISH`.

Using the resolved `listed_roles` tuple, partition non-`UNAVAILABLE` candidates at $S^*$ into:
   - `listed_obs`: observations with `obs.report_role in listed_roles`
   - `unlisted_obs`: observations with `obs.report_role not in listed_roles`
2. **Case A — At least one listed authoritative observation exists (`len(listed_obs) >= 1`)**:
   - **`unlisted_obs` MUST NOT outrank any `listed_obs`** regardless of parser priority or file naming!
   - Select highest-ranked role (`min listed_roles.index(obs.report_role)`) among `listed_obs`.
   - Retain all `unlisted_obs` cleanly inside `manifest.metadata["alternate_observations"][metric_name]` tagged `"reason": "unlisted_role_subordinate_to_authoritative_role"` + `ValidationFinding("SEL-UNLISTED-ROLE-ALT-01", "selection", INFO, PASSED)`.
3. **Case B — Zero listed observations exist (`len(listed_obs) == 0`, `len(unlisted_obs) >= 1`)**:
   - **If `strict_definitions=True`**: Fallback selection of unlisted roles for registered metrics is **disallowed** -> emit `ValidationFinding("SEL-UNLISTED-ROLE-STRICT-01", "selection", ERROR, FAILED)`, store all `unlisted_obs` in `metadata["selection_conflicts"]`, and mark `metric` as **`INVALID`**.
   - **If `strict_definitions=False` and `unlisted_obs` shares a single unique `ReportRole`** (e.g. a newly added stage log at an uncatalogued optional stage): single-role fallback **is allowed**, selecting that observation while emitting `ValidationFinding("SEL-UNLISTED-ROLE-FALLBACK-01", "selection", WARNING, PASSED)` and recording `"selection_mode": "unlisted_single_role_fallback"` in `selection_decisions`.
   - **If $\ge 2$ distinct unlisted `ReportRole`s appear**: fallback selection **is forbidden** -> emit `ValidationFinding("SEL-NO-STAGE-AUTH-01", "selection", ERROR, FAILED)`, preserve all in `metadata["selection_conflicts"]`, and select `INVALID`.
4. **Authoritative `INVALID` & Equal-Authority Conflict Handling**: Authoritative `INVALID` at top rank always beats lower-authority `AVAILABLE`. Conflicting values/statuses at tied top rank emit `SEL-CONFLICT-01 (ERROR, FAILED)`, store all candidates in `metadata["selection_conflicts"][name]`, and emit combined `INVALID` `MetricValue` (never broken by filename!).

### 5.3 Per-Metric Corner Independence Semantics (`C-02`)

**Corner dependence (`corner_dependent: bool | None`) is defined strictly on each individual `MetricDefinition` based on tool/report semantics — NEVER broadly by `MetricCategory`**:
- **`corner_dependent = True`**: Assigned individually to metrics whose OpenSTA/OpenROAD calculation depends on PVT library/parasitic corner (`clock_period`, `wns`, `tns`, `hold_wns`, `hold_tns`, `critical_path_delay`, `clock_skew_setup`, `clock_skew_hold`, `setup_violation_count`, `hold_violation_count`, `max_slew_violation_count`, `max_cap_violation_count`, `max_fanout_violation_count`, `fmax_reg2reg_mhz`, `fmax_effective_mhz`, `total_power`, `internal_power`, `switching_power`, `leakage_power`). Under `CornerMode.SINGLE` with `CornerKind.MULTIPLE` without `context.corner`, these fail ambiguity checks (`INVALID`).
- **`corner_dependent = False`**: Assigned individually ONLY where inspected ORFS scripts establish physical/geometric corner independence: synthesis structural metrics (`stdcell_*`, `instance_*`, `yosys_*`, `sequential_cell_*`, `macro_*`, `padcell_*`, `cover_*`, `net_count`, `io_port_count`), signoff die/core/row/site/utilization geometry (`die_area`, `core_area`, `row_count`, `site_count`, `core_utilization`, `stdcell_utilization`, buffer counts/areas), and TritonRoute detailed routing physical/DRC/antenna counts (`wire_length`, `via_count`, `route_drc_violations`, `antenna_violations`, `post_route_design_area`, `post_route_utilization`).
- **`corner_dependent = None` (`UNRESOLVED`)**: Future physical verification or external signoff metrics (such as `drc_violations` for external KLayout/Magic GDS DRC) **MUST declare `corner_dependent=None` (`UNRESOLVED`)** until their parser/report semantics are verified, ensuring multi-corner handling behaves conservatively rather than assuming independence!

### 5.4 Lexical Token Identity & Precision (`B-04`)

To eliminate nested-key collisions (where e.g. two sub-objects both contain `"ws"`) and multi-file ambiguity in **`verified_lexical_tokens`**:
- **Key Schema**:
  ```python
  @dataclass(frozen=True)
  class LexicalTokenKey:
      source_file_sha256: str     # 64-char SHA-256 of exact artifact bytes
      canonical_source_path: str  # POSIX relative_to path for audit traceability
      json_pointer: str           # RFC 6901 pointer, e.g. "/finish__timing__setup__ws"
  ```
- **JSON Capture & Duplicate-Key Parity**: Coordinator pre-scans JSON artifacts using `json.loads(text, parse_float=str, object_pairs_hook=...)` walking recursive `(pointer + "/" + escape_rfc6901(key))` paths, retaining the **last value for duplicate sibling keys at the same pointer** (matching standard `json.loads()` semantics in `OrfsSignoffJsonParser`, e.g. duplicate `"finish__design__instance__area"`).
- **Metric Association**: Every JSON-extracted `MetricValue` carries `source_file_sha256` and `source_key`; `OrfsSignoffJsonParser` flat keys map deterministically to `json_pointer = "/" + escape_rfc6901(metric.source_key)`. For derived metrics (`fmax_reg2reg_mhz` with explicit `source_key="finish__timing__fmax__clock:core_clock"`), the identical RFC 6901 pointer resolves `"3.63418e+08"`. Whenever `source_json_pointer` is absent or unmatched at `(sha256, path, pointer)`, `derive_source_half_ulp` returns **`None`** (never falling back to `str(float)` or unindexed leaf-key search!), skipping rounding comparison cleanly.

---

## 6. Complete Initial Metric-Definition Catalog (`B-02`, `C-02`, `F-06`)

All **56 canonical static metrics** (`15` timing, `4` power, `25` area, `9` physical, `3` DRC; + dynamic `fmax_reg2reg_mhz:<clk>` pattern) across the 30 grouped catalog rows below, with individual `corner_dep` (`True` / `False` / `None`) and `authoritative_roles_by_stage`:

| Metric Name | Cat | Unit (Accepted) | Type | Domain | Expected Stages | Optional Stages | `authoritative_roles_by_stage` | `corner_dep` | Default Scope | Precision / Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `clock_period` | `timing` | `ns` (`s..fs`) | `float` | `> 0` | `FINISH`, `STA` | `SYNTH..ROUTING` | `FINISH: (FINISH_STA_RPT,)`, `STA: (FINISH_STA_RPT,)` | `True` | `STA_CONSTRAINED` | lexical half-ULP |
| `wns`, `tns` | `timing` | `ns` (`s..fs`) | `float` | `wns`: signed; `tns`: `<=0` | `FINISH`, `STA` | `ROUTING` | `FINISH: (SIGNOFF_JSON, FINISH_STA_RPT)`, `STA: (FINISH_STA_RPT, SIGNOFF_JSON)` | `True` | `SIGNOFF` | lexical half-ULP |
| `hold_wns`, `hold_tns` | `timing` | `ns` (`s..fs`) | `float` | `hold_wns`: signed; `hold_tns`: `<=0` | `FINISH`, `STA` | — | `FINISH: (SIGNOFF_JSON,)`, `STA: (SIGNOFF_JSON,)` | `True` | `STA_MIN` | lexical half-ULP |
| `critical_path_delay` | `timing` | `ns` (`s..fs`) | `float` | `> 0` | `FINISH`, `STA` | — | `FINISH: (FINISH_STA_RPT,)`, `STA: (FINISH_STA_RPT,)` | `True` | `STA_MAX` | lexical half-ULP |
| `clock_skew_setup` | `timing` | `ns` (`s..fs`) | `float` | signed | `FINISH` | `STA`, `CTS` | `FINISH: (SIGNOFF_JSON, FINISH_STA_RPT)` | `True` | `SIGNOFF` | **UNRESOLVED (OD-01)** |
| `clock_skew_hold` | `timing` | `ns` (`s..fs`) | `float` | signed | `FINISH` | `STA`, `CTS` | `FINISH: (SIGNOFF_JSON,)` | `True` | `SIGNOFF` | lexical half-ULP |
| `setup_violation_count`, `hold_violation_count`, `max_slew_violation_count`, `max_cap_violation_count`, `max_fanout_violation_count` | `timing` | `count` | `int` | `>= 0` | `FINISH`, `STA` | `ROUTING` | `FINISH: (SIGNOFF_JSON, FINISH_STA_RPT)`, `STA: (FINISH_STA_RPT, SIGNOFF_JSON)` | `True` | `SIGNOFF` | `exact_integer` *(pinned ORFS only `C-03`)* |
| `fmax_reg2reg_mhz` *(+ `:<clk>`)* | `timing` | `MHz` (`Hz..GHz`) | `float` | `> 0` | `FINISH`, `STA` | — | `FINISH: (SIGNOFF_JSON, FINISH_STA_RPT)`, `STA: (FINISH_STA_RPT, SIGNOFF_JSON)` | `True` | `STA_REG2REG` | lexical half-ULP |
| `fmax_effective_mhz` | `timing` | `MHz` (`Hz..GHz`) | `float` | `> 0` (`CALC`) | `FINISH`, `STA` | — | `FINISH: (SIGNOFF_JSON, FINISH_STA_RPT)`, `STA: (FINISH_STA_RPT, SIGNOFF_JSON)` | `True` | `STA_CONSTRAINED` | `calc` `1e-4 MHz` |
| `total_power`, `internal_power`, `switching_power`, `leakage_power` | `power` | `mW` (`kW..pW`) | `float` | `>= 0` | `FINISH`, `STA` | — | `FINISH: (SIGNOFF_JSON, FINISH_STA_RPT)`, `STA: (FINISH_STA_RPT, SIGNOFF_JSON)` | `True` | `SIGNOFF` | lexical + eng `1e-3 mW` |
| `stdcell_area` | `area` | `um^2` (`m^2..nm^2`) | `float` | `>= 0` | `SYNTHESIS`, `FINISH` | `PLACE..ROUTING` | `SYNTHESIS: (SYNTH_JSON,)`, `FINISH: (SIGNOFF_JSON,)` | `False` | `SYNTH_NETLIST` / `SIGNOFF` | `calc` `1e-6` |
| `stdcell_count` | `area` | `count` | `int` | `>= 0` | `SYNTHESIS`, `FINISH` | `PLACE..ROUTING` | `SYNTHESIS: (SYNTH_JSON, YOSYS_STAT)`, `FINISH: (SIGNOFF_JSON,)` | `False` | `SYNTH_NETLIST` / `SIGNOFF` | `exact_integer` |
| `instance_area` | `area` | `um^2` | `float` | `>= 0` | `SYNTHESIS`, `FINISH` | `PLACE..ROUTING` | `SYNTHESIS: (SYNTH_JSON,)`, `FINISH: (SIGNOFF_JSON,)` | `False` | `UNSPECIFIED` | **UNRESOLVED (OD-02)** |
| `instance_count` | `area` | `count` | `int` | `>= 0` | `SYNTHESIS`, `FINISH` | `PLACE..ROUTING` | `SYNTHESIS: (SYNTH_JSON,)`, `FINISH: (SIGNOFF_JSON,)` | `False` | `UNSPECIFIED` | `exact_integer` |
| `yosys_chip_area`, `yosys_sequential_area`, `yosys_combinational_area` | `area` | `um^2` | `float` | `>= 0` | `SYNTHESIS` | — | `SYNTHESIS: (YOSYS_STAT,)` | `False` | `SYNTHESIS_NETLIST` | `calc` `1e-4` |
| `sequential_cell_count` | `area` | `count` | `int` | `>= 0` | `SYNTHESIS`, `FINISH` | — | `SYNTHESIS: (YOSYS_STAT,)`, `FINISH: (SIGNOFF_JSON,)` | `False` | `SYNTH_NETLIST` / `SIGNOFF` | `exact_integer` |
| `combinational_cell_count` | `area` | `count` | `int` | `>= 0` (`CALC`) | `SYNTHESIS` | — | `SYNTHESIS: (YOSYS_STAT,)` | `False` | `SYNTHESIS_NETLIST` | `exact_integer` |
| `sequential_cell_area`, `timing_repair_buffer_count/area`, `clock_buffer_count/area`, `buffer_cell_count/area` | `area` | `um^2`/`count` | `float`/`int` | `>= 0` | `FINISH` | `CTS`, `ROUTING` | `FINISH: (SIGNOFF_JSON,)` | `False` | `SIGNOFF` | `exact` / `calc` `1e-4` |
| `macro_count/area` | `area` | `count`/`um^2` | `int`/`float` | `>= 0` | `SYNTHESIS`, `FINISH` | `FP..ROUTING` | `SYNTHESIS: (SYNTH_JSON,)`, `FINISH: (SIGNOFF_JSON,)` | `False` | `UNSPECIFIED` | `exact` / `calc` `1e-4` |
| `padcell_count/area`, `cover_count/area` | `area` | `count`/`um^2` | `int`/`float` | `>= 0` | `SYNTHESIS` | `FP..FINISH` | `SYNTHESIS: (SYNTH_JSON,)` | `False` | `SYNTHESIS_NETLIST` | `exact` / `calc` `1e-4` |
| `die_area`, `core_area` | `area` | `um^2` | `float` | `> 0` if init | `FINISH` | `FP..ROUTING` | `FINISH: (SIGNOFF_JSON,)` | `False` | `SIGNOFF` | `calc` `1e-4` |
| `post_route_design_area` | `area` | `um^2` | `float` | `>= 0` | `ROUTING` | `FINISH` | `ROUTING: (DETAIL_ROUTE_LOG,)`, `FINISH: (DETAIL_ROUTE_LOG,)` | `False` | `DETAILED_ROUTE` | **UNRESOLVED (int stdout)** |
| `net_count`, `io_port_count` | `physical` | `count` | `int` | `>= 0` | `SYNTHESIS`, `FINISH` | `ROUTING` | `SYNTHESIS: (SYNTH_JSON,)`, `FINISH: (SIGNOFF_JSON,)` | `False` | `UNSPECIFIED` | `exact_integer` |
| `row_count`, `site_count` | `physical` | `count` | `int` | `>= 0` | `FINISH` | `FP..ROUTING` | `FINISH: (SIGNOFF_JSON,)` | `False` | `SIGNOFF` | `exact_integer` |
| `core_utilization`, `stdcell_utilization` | `physical` | `%` (`%`,`ratio`) | `float` | `[0, 100]` | `FINISH` | `FP..ROUTING` | `FINISH: (SIGNOFF_JSON,)` | `False` | `SIGNOFF` | `eng` `0.1%` |
| `post_route_utilization` | `physical` | `%` | `float` | `[0, 100]` | `ROUTING` | `FINISH` | `ROUTING: (DETAIL_ROUTE_LOG,)`, `FINISH: (DETAIL_ROUTE_LOG,)` | `False` | `DETAILED_ROUTE` | **UNRESOLVED (int stdout)** |
| `wire_length`, `via_count` | `physical` | `um` / `count` | `int`/`float` | `>= 0` | `ROUTING` | `FINISH` | `ROUTING: (DETAIL_ROUTE_LOG,)`, `FINISH: (DETAIL_ROUTE_LOG,)` | `False` | `DETAILED_ROUTE` | `exact` / `calc` |
| `route_drc_violations`, `antenna_violations` | `drc` | `count` | `int` | `>= 0` | `ROUTING` | `FINISH` | `ROUTING: (DETAIL_ROUTE_LOG,)`, `FINISH: (DETAIL_ROUTE_LOG,)` | `False` | `DETAILED_ROUTE` | `exact_integer` |
| `drc_violations` *(future GDS DRC)* | `drc` | `count` | `int` | `>= 0` | `DRC` *(no parser yet)* | `FINISH` | `{}` **UNRESOLVED** | **`None` (`UNRESOLVED`)** | `SIGNOFF` | **SKIPPED (`UNAVAILABLE`)** |

---

## 7. Validator Precision Bounds & Scoped Count Equivalence (`B-03`, `C-03`)

1. **`TIM-XREF-01` Conservative Worst-Case Rounding Bound (`B-03`)**:
   - Formula for two independently formatted continuous observations $A$ (`SIGNOFF_JSON`) and $B$ (`FINISH_STA_RPT`):
     $$\text{allowed\_diff} = \text{half\_ulp}_A + \text{half\_ulp}_B + \text{calc\_abs\_tol}$$
   - **Mathematical Rationale**: $\text{half\_ulp}_A + \text{half\_ulp}_B + \text{calc\_abs\_tol}$ is a **conservative worst-case error bound** whenever two formatted numbers exhibit opposite-sign rounding or upstream numerical perturbation across formatting boundaries. For example, suppose Report A uses 2-decimal round-half-up ($\text{half\_ulp}_A = 0.005$) and Report B uses 2-decimal round-half-down or round-to-even ($\text{half\_ulp}_B = 0.005$) on exact `1.005`, yielding `1.01` ($\Delta_A = +0.005$) and `1.00` ($\Delta_B = -0.005$); similarly, upstream perturbation $x_A = 1.0049, x_B = 1.0051$ under identical round-to-even produces `1.00` vs `1.01`. In both cases $|1.01 - 1.00| = 0.010 > \max(0.005, 0.005) = 0.005$, whereas $0.005 + 0.005 = 0.010$ holds cleanly.
   - If either side lacks verified lexical string precision (`B-04` returns `None`), `TIM-XREF-01` emits `(INFO, SKIPPED)`. Engineering tolerances remain strictly distinct (`ToleranceTier.ENGINEERING`).
2. **Scoped OpenSTA Count Equivalence (`C-03`)**:
   - Exact integer equality on `setup_violation_count`, `hold_violation_count`, `max_slew_violation_count`, `max_cap_violation_count`, `max_fanout_violation_count` across `SIGNOFF_JSON` and `FINISH_STA_RPT` is guaranteed **strictly and exclusively** when:
     1. Run provenance is `OrfsProvenanceStatus.VERIFIED_MATCH` (`64939f3717ad7c694199ba04cb98924b98022868`), **AND**
     2. Both observations originate from the verified `report_metrics.tcl` / `Metrics.tcl:report_erc_metrics` report paths (`ReportRole.SIGNOFF_JSON` and `ReportRole.FINISH_STA_RPT`).
   - Any unpinned/unknown ORFS commit (`UNKNOWN`, `MALFORMED`, `VERIFIED_MISMATCH`) or other report producer emits **`(INFO, SKIPPED)`** on cross-report violation count comparisons rather than assuming undocumented semantic equivalence.
   - Inside `TIM-INTRA-01`, rounded `wns`/`tns` within `[-half_ulp, +half_ulp]` (or unknown lexical half-ULP) skips slack-vs-count contradiction asserts rather than disputing exact integer violation counts.

---

## 8. Parser Priority & Generic Fallback Dispatch (`B-05`, `F-14`, `R7`)

- **Smallest integer `priority` wins** (`10` > `20`).
- **Step 1–3**: Filter by `(report_role, stage)` -> sort deterministically by `parser_name` -> evaluate explicit `filename_patterns` -> select maximum `(specificity, -priority)` suppressing generic `can_parse()` fallback completely (ties on `(specificity, priority)` raise `AmbiguousParserError`).
- **Step 4 (`can_parse()` fallback)**: Invoked ONLY when zero explicit patterns match; if $\ge 2$ candidates match via `can_parse()`, **ALWAYS raise `AmbiguousParserError`** regardless of equal or differing `priority`.

---

## 9. Type-Preserving Canonical Hash (`C-04`, `Rev 2.5 F-01a–c`) & Clock-Period Reconciliation (`C-05`, `A-06`, `Rev 2.4 F-02`)

### 9.1 Type-Preserving Recursive Hash Serialization & Injectivity Boundary (`C-04`, `Rev 2.5 F-01a–c`)

To prevent container collapse (`tuple` vs `frozenset` vs `list`), scalar/Enum type collapse (`1` vs `"1"` vs `True` vs `IntEnum` vs `StrEnum`), and `PYTHONHASHSEED` nondeterminism, `_encode_typed(obj)` emits type-tagged AST nodes prior to canonical JSON serialization and SHA-256 hashing. Its injectivity holds strictly modulo the path-normalization equivalence policy defined below (**`F-01c`**).

```python
_VOLATILE_HASH_KEYS = frozenset({"provenance_hash", "created_at", "extraction_timestamp"})

def _canon_json(encoded: Any) -> str:
    return json.dumps(encoded, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)

def _encode_typed(
    val: Any,
    *,
    relative_to: Path | None,
    reject_duplicate_canonical_keys: bool = False,
) -> Any:
    if val is None:
        return ["none", None]
    if isinstance(val, bool):          # 1. MUST precede int check (bool subclasses int)
        return ["bool", val]
    if isinstance(val, Enum):          # 2. MUST precede BOTH int and str checks (IntEnum, StrEnum, (str, Enum))
        return [
            "enum",
            f"{type(val).__module__}.{type(val).__qualname__}",
            _encode_typed(
                val.value,
                relative_to=relative_to,
                reject_duplicate_canonical_keys=reject_duplicate_canonical_keys,
            ),
        ]
    if isinstance(val, int):           # 3. Ordinary integers (after bool and Enum)
        return ["int", val]
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            raise ValueError(f"Non-finite float disallowed in canonical hash: {val!r}")
        return ["float", 0.0 if val == 0.0 else val]
    if isinstance(val, str):           # 4. Ordinary strings (after Enum)
        return ["str", val]
    if isinstance(val, PurePath):
        return ["path", BaseReportParser.resolve_source_path(Path(val), relative_to)]
    if isinstance(val, list):
        return [
            "list",
            [
                _encode_typed(e, relative_to=relative_to, reject_duplicate_canonical_keys=reject_duplicate_canonical_keys)
                for e in val
            ],
        ]
    if isinstance(val, tuple):
        return [
            "tuple",
            [
                _encode_typed(e, relative_to=relative_to, reject_duplicate_canonical_keys=reject_duplicate_canonical_keys)
                for e in val
            ],
        ]
    if isinstance(val, frozenset):
        encoded = [
            _encode_typed(e, relative_to=relative_to, reject_duplicate_canonical_keys=reject_duplicate_canonical_keys)
            for e in val
        ]
        encoded.sort(key=_canon_json)
        return ["frozenset", encoded]
    if isinstance(val, set):
        encoded = [
            _encode_typed(e, relative_to=relative_to, reject_duplicate_canonical_keys=reject_duplicate_canonical_keys)
            for e in val
        ]
        encoded.sort(key=_canon_json)
        return ["set", encoded]
    if isinstance(val, Mapping):
        entries: list[tuple[str, str, Any, Any]] = []
        for k, v in val.items():
            # Exclude ONLY plain string volatile fields (never Enums or StrEnum whose value matches)
            if type(k) is str and k in _VOLATILE_HASH_KEYS:
                continue
            ek = _encode_typed(k, relative_to=relative_to, reject_duplicate_canonical_keys=reject_duplicate_canonical_keys)
            ev = _encode_typed(v, relative_to=relative_to, reject_duplicate_canonical_keys=reject_duplicate_canonical_keys)
            entries.append((_canon_json(ek), _canon_json(ev), ek, ev))
        entries.sort(key=lambda item: (item[0], item[1]))
        if reject_duplicate_canonical_keys:
            for i in range(1, len(entries)):
                if entries[i][0] == entries[i - 1][0]:
                    raise CanonicalHashCollisionError(
                        f"Duplicate canonical mapping key encoding: {entries[i][0]}"
                    )
        return ["map", [[ek, ev] for _, _, ek, ev in entries]]
    raise TypeError(f"Unsupported type for canonical provenance hash: {type(val).__name__}")
```

**Explicit `IntEnum` & `StrEnum` Dispatch Examples (`Rev 2.5 F-01a`)**:
Because `isinstance(True, int)` is `True` and Python's `IntEnum` subclasses `int` while `StrEnum` (or `(str, Enum)`) subclasses `str`, `_encode_typed` checks **`bool` before `int`** and **`Enum` before BOTH `int` and `str`**. Every scalar and enum class preserves both its tag and enum type identity (`__module__` + `__qualname__`):
- Ordinary integer `1` -> `["int", 1]`
- Boolean `True` -> `["bool", True]` (JSON: `["bool",true]`)
- `StageCode.FINISH` (`class StageCode(IntEnum): FINISH = 1` in `my_mod`) -> `["enum", "my_mod.StageCode", ["int", 1]]`
- `AltStageCode.DONE` (`class AltStageCode(IntEnum): DONE = 1` in `my_mod`) -> `["enum", "my_mod.AltStageCode", ["int", 1]]` *(distinct enum type identity preserved against both `StageCode.FINISH` and ordinary `1`)*
- Ordinary string `"finish"` -> `["str", "finish"]`
- `RoleStr.FINISH` (`class RoleStr(StrEnum): FINISH = "finish"` in `my_mod`) -> `["enum", "my_mod.RoleStr", ["str", "finish"]]`
- `AltRoleStr.FINISH` (`class AltRoleStr(StrEnum): FINISH = "finish"` in `my_mod`) -> `["enum", "my_mod.AltRoleStr", ["str", "finish"]]` *(distinct from both `RoleStr.FINISH` and `"finish"`; likewise `type(k) is str` ensures a `StrEnum` key with `.value == "created_at"` is never dropped as a volatile metadata key)*

**Injectivity Boundary & Canonical Guarantees (`Rev 2.5 F-01c`, `Rev 2.6 F-01c`)**:
1. **Type-Preserving Encoding & Scalar-Subclass Boundary**: `_encode_typed` injects distinct structural type tags covering strictly: (i) the explicitly handled built-in scalar types (`int`, finite `float` with `-0.0 -> 0.0`, and `str`), (ii) `bool` separately from `int`, (iii) `Enum` — including the documented `IntEnum` and `StrEnum` cases — with `module.qualname` identity (`["enum", qualified_type, encoded_value]`), and (iv) the explicitly supported container types (`list`, `tuple`, `frozenset`, `set`, `Mapping` — preserving `{1: "integer"}` vs `{"1": "string"}`) and `PurePath` normalization policy. Because ordinary built-in scalars are matched via `isinstance(..., int | float | str)` after `bool` and `Enum`, **non-`Enum` user subclasses of `int`, `float`, or `str` inherit the corresponding ordinary built-in scalar tag rather than distinct subclass type identity** (this design makes no claim of subclass-level injectivity beyond `bool` and `Enum`).
2. **Deterministic Canonical Serialization (`OD5-R03`, `OD5-R07`)**: `_canon_json` serializes sorted ASCII JSON (`sort_keys=True`, `separators=(",", ":")`, `allow_nan=False`). Sets and frozensets sort elements by `_canon_json(e)`, and mappings sort `[ek, ev]` pairs by `(_canon_json(ek), _canon_json(ev))`. Retaining `CANONICAL_HASH_VERSION = "canon_typed_v1"` and `_VOLATILE_HASH_KEYS = frozenset({"provenance_hash", "created_at", "extraction_timestamp"})`, `provenance_hash` is byte-identical across equivalent nonvolatile inputs regardless of insertion order or `PYTHONHASHSEED`; exact full-manifest (`manifest.to_dict()`) equality applies when volatile fields (`created_at`, `extraction_timestamp`) are controlled or normalized.
3. **Canonical Path Normalization & Intentional Equivalence Classes**: `PurePath` instances deliberately pass through `BaseReportParser.resolve_source_path(Path(val), relative_to)`. Whenever `relative_to` is provided, `resolve_source_path` calls `file_path.resolve().relative_to(relative_to.resolve()).as_posix()`, creating **intentional equivalence classes**: distinct path spellings pointing to the same canonical relative target (for example, `root / "reports/a.json"` vs `root / "reports/../reports/a.json"`) intentionally map to the identical representation `["path", "reports/a.json"]`. Consequently, this specification **does not claim unconditional injectivity across inputs that the path-normalization policy intentionally treats as equivalent**.
4. **Duplicate Canonical-Key Detection & Preservation/Rejection**: Because `"map"` serializes entries as an ordered list of `[ek, ev]` pairs rather than a JSON object, distinct Python mapping keys whose canonical encodings collapse under the path-normalization policy **never silently overwrite or drop each other**: in default mode (`reject_duplicate_canonical_keys=False`), every entry is retained in deterministic `(_canon_json(ek), _canon_json(ev))` order; when strict uniqueness is enabled (`reject_duplicate_canonical_keys=True`), adjacent matching `_canon_json(ek)` keys raise `CanonicalHashCollisionError(ValueError)`.

### 9.2 Clock-Period Candidate Reconciliation (`C-05`, `A-06`, `Rev 2.4 F-02`)

Before parsing `SIGNOFF_JSON`, Coordinator reconciles candidate `clock_period` observations from earlier finish reports cleanly:
1. **Eligibility Filter (`Case 4`)**: Retain only candidates matching `(requested_stage / target_stage alignment per Section 4.2, resolved_corner under CornerMode, compatible analysis_scope, matching clock_name)` with valid reported status (`TOOL_REPORTED | MEASURED`). Incompatible candidates are logged in `manifest.metadata["ineligible_enrichment_candidates"]["clock_period"]` (`(INFO, SKIPPED)` if ignored; `UNAVAILABLE` if 0 eligible remain).
2. **Deterministic Authority Partition (`Rev 2.4 F-02` + `F-03`)**: Partition eligible candidates using `"clock_period"`'s resolved stage authority tuple (Section 5.2 Rules 1–3: `requested_stage` nonempty authority -> else `artifact_execution_stage` authority -> else unlisted-role fallback rules). Separate into `top_candidates` (minimum authority rank) and `lower_candidates` (strictly subordinate ranks or unlisted roles when a listed role exists).
3. **Deterministic Candidate Outcomes**:

| Case | Condition Across Eligible Candidates | Coordinator Action, Diagnostic & `CalculationInput` Target |
|---|---|---|
| **1. Duplicate evidence** | All `top_candidates` share equal `value` (`<= calc_abs_tol`) AND identical `(source_file, source_file_sha256)`, with no disagreeing lower candidates | Deduplicate cleanly; pass `clock_period_ns = top_val` into `OrfsSignoffJsonParser`; enrich `CalculationInput("clock_period_ns")` with `(top.source_file, top.source_file_sha256)` (`(INFO, PASSED)`). |
| **2a. Corroborating evidence (unequal authority)** | Highest-authority `top_candidate` agrees numerically (`<= calc_abs_tol`) with lower-authority candidate(s) having different `source_file_sha256` | Pass `top_candidate`'s `value` and `(top.source_file, top.source_file_sha256)` to `CalculationInput("clock_period_ns")`; preserve secondary SHAs in `manifest.metadata["corroborating_evidence"]["clock_period"]` (`(INFO, PASSED)`). |
| **2b. Corroborating evidence (equal authority, distinct SHAs)** | Equal-authority `top_candidates` share equal `value` (`<= calc_abs_tol`) across $\ge 2$ distinct `source_file_sha256` digests | Because `CalculationInput` (`models.py` `v2.0.0`) holds only one `(source_file, source_file_sha256)` slot, defer enrichment (`clock_period_ns = None` -> `fmax_effective_mhz` `UNAVAILABLE`), retain all sources in `metadata["corroborating_evidence"]["clock_period"]`, emit `ValidationFinding("ENRICH-CORROB-MULTI-SRC-01", "enrichment", WARNING, SKIPPED)`, keeping **OD-04** open. |
| **3a. Disagreement across UNEQUAL authority (`Rev 2.4 F-02`)** | `top_candidates` agree (`<= calc_abs_tol`), while $\ge 1$ `lower_candidates` report a different numerical value (`> calc_abs_tol`) | **Highest-authority eligible candidate wins!** Pass `top_candidate`'s `value` and `(top.source_file, top.source_file_sha256)` cleanly to `OrfsSignoffJsonParser` & `CalculationInput("clock_period_ns")`. **Lower-authority disagreement MUST NOT invalidate `fmax_effective_mhz` or `clock_period`.** Preserve all losing lower-authority candidates (values, roles, `source_file`, `source_file_sha256`) in `manifest.metadata["enrichment_disagreements"]["clock_period"]` and emit `ValidationFinding("ENRICH-DISAGREE-LOWER-AUTH-01", "enrichment", WARNING, PASSED)` naming the selected top authority and disagreeing lower-authority evidence. *(If multiple equal-rank `top_candidates` exist with identical value and distinct SHAs while differing from lower candidates, Case 2b safety applies to `top_candidates` alongside logging lower-authority disagreements!)* |
| **3b. Disagreement across EQUAL authority (`Rev 2.4 F-02`)** | Within `top_candidates` (equal highest authority), $\ge 2$ candidates report different numerical values (`> calc_abs_tol`) | **Actual numerical conflict**: Preserve all competing `top_candidates` and lower candidates (values, roles, `source_file`, `source_file_sha256`) in `manifest.metadata["enrichment_conflicts"]["clock_period"]`; emit `ValidationFinding("ENRICH-CONFLICT-01", "enrichment", ERROR, FAILED)`; pass `timing_analysis_valid=False` so `fmax_effective_mhz` emits **`INVALID`**. |

---

## 10. Normalizer Key-Mismatch (`F-11`) & Preserved Rules

- `MetricsNormalizer(definitions, *, strict_definitions=False)`: idempotent over `(metric.value, metric.unit)`, preserves raw evidence and unknown metrics (`A-02`); mapping-key mismatch (`dict_key != metric.name`) preserves key + attaches warning when `strict_definitions=False` and raises `ValidationError` when `strict_definitions=True`.
- Preserves **R1–R8**, **A-01–A-08**, **F-01–F-14**, canonical `ValidationStatus`, narrow exception handling (`A-05`), `UNAVAILABLE` backfill deduplication (`A-08`), `schema_version = "2.0.0"`, and `legacy.py` (`M1.4e` boundary).

---

## 11. Test Plan & Measurable Acceptance Criteria (Updated for Rev 2.6)

Adds explicit verification coverage for Rev 2.6 (`F-01b–c`), Rev 2.5 (`F-01a–c`), and Rev 2.4 (`F-02`, `F-03`) alongside all prior Rev 2.0–2.3 suites:
- **`test_metrics_definitions_and_parser_registry.py`**: Tests `requested_stage != artifact_execution_stage` (`STA`/`GDS_EXPORT` accepting ORFS `"finish"` report artifacts while rejecting sibling `DRC`/`LVS`, `B-01`), **requested-stage authority vs artifact-stage authority (`Rev 2.4 F-03`)**: verifying `requested_stage=STA` picks `FINISH_STA_RPT` while `requested_stage=FINISH` picks `SIGNOFF_JSON` on identical `FINISH` artifacts without rewriting `MetricObservation.canonical_stage`, plus `GDS_EXPORT` empty authority falling back to `FINISH`, `MappingProxyType` immutability, unlisted-role handling (`B-02`), and smaller-int `priority` vs `specificity` + generic fallback collision rejection (`B-05`, `F-14`).
- **`test_metrics_normalizer.py`**: Lexical token tests keyed by `(source_file_sha256, canonical_source_path, json_pointer)` including nested duplicate JSON leaf names (`B-04`), trailing zeros/scientific/signed/`float` rejection (`B-04`), idempotency, key mismatches (`F-11`).
- **`test_metrics_validator.py`**: Per-metric `corner_dependent` isolating geometry/routing (`False`) vs timing/power (`True`) vs external GDS DRC (`None` `UNRESOLVED`) under `CornerKind.MULTIPLE` (`C-02`), `TIM-XREF-01` opposite-sign worst-case bound (`B-03`), OpenSTA count equivalence gated strictly on `VERIFIED_MATCH` (`64939f37`) + `report_metrics` roles (`C-03`).
- **`test_metrics_registry.py`**: Canonical hash test cases explicitly verifying (`C-04` + **`Rev 2.5/2.6 F-01a–c`**):
  1. Set containing both a tuple and a frozenset with equivalent elements (`{(1, 2), frozenset({1, 2})}`) without collapsing tuple vs frozenset.
  2. Deeply nested combinations of `set`, `frozenset`, `tuple`, `list`, and `Mapping` (timestamps excluded only for exact `type(k) is str`, while keeping `StrEnum` keys intact when passed in their own mapping).
  3. **Scalar & Enum dispatch distinction (direct `_encode_typed` + separate mappings — `Rev 2.5 F-01a, F-01b`)**: In Python, `True == 1` (`hash(True) == hash(1)`), `IntEnum == int` (with matching hash), and `StrEnum == str` (with matching hash), so Python dictionary equality and hashing **prevent `True` and `1` (or `IntEnum(1)` and `1`, or `StrEnum("finish")` and `"finish"`) from coexisting as distinct keys inside a single Python `dict`**. Therefore tests verify:
     - Direct `_encode_typed` distinction across `1` (`"int"`), `True` (`"bool"`), `"finish"` (`"str"`), `StageCode.FINISH` vs `AltStageCode.DONE` (`IntEnum` preserving distinct `"enum"` + `module.qualname`), and `RoleStr.FINISH` vs `AltRoleStr.FINISH` (`StrEnum` preserving distinct `"enum"` + `module.qualname`).
     - Separate-mapping digest inequality between `{True: "x"}` vs `{1: "x"}`, `{StageCode.FINISH: "x"}` vs `{1: "x"}` vs `{AltStageCode.DONE: "x"}`, and `{RoleStr.FINISH: "x"}` vs `{"finish": "x"}` vs `{AltRoleStr.FINISH: "x"}`.
     - **Separate plain-`str` volatile exclusion vs `StrEnum` key retention (`Rev 2.6 F-01b`)**: Because `RoleStr.CREATED_AT == "created_at"` (`hash(RoleStr.CREATED_AT) == hash("created_at")`), both keys cannot coexist in a single Python dictionary; instead verify independently that `_encode_typed({"created_at": "volatile_dropped"}, relative_to=None)` yields `["map", []]` (exact plain string excluded) whereas `_encode_typed({RoleStr.CREATED_AT: "enum_kept"}, relative_to=None)` yields `["map", [[["enum", "<module>.RoleStr", ["str", "created_at"]], ["str", "enum_kept"]]]]` (`StrEnum` retained with its enum type tag).
  4. **Valid single-dictionary mixed-key coexistence**: Executable single dicts whose keys legitimately coexist in Python (`{1: "integer", "1": "string"}`, `{"k": True}`, `{(1, "a"): {MeasurementStatus.TOOL_REPORTED: "x"}}`).
  5. Equivalent mappings constructed in different insertion orders across distinct `PYTHONHASHSEED` values.
  6. **Duplicate canonical path-key encodings & unreachable `Path` boundary (`Rev 2.5 F-01b, F-01c`)**:
     - Under `relative_to=tmp_path`, `{tmp_path / "reports/a.json": "first", tmp_path / "reports/../reports/a.json": "second"}` constructs a genuine 2-key Python dictionary (`k1 != k2`, `len == 2`) whose distinct keys intentionally normalize to identical `["path", "reports/a.json"]` via `BaseReportParser.resolve_source_path`; default mode verifies deterministic ordered retention of both `[ek, ev]` pairs without overwrite/discard, while `reject_duplicate_canonical_keys=True` verifies `CanonicalHashCollisionError(ValueError)`.
     - For `relative_to=None` (ordinary relative `Path` normalization via `.as_posix()`), the specification explicitly notes that same-flavor `Path` literals such as `Path("reports/a.json")` vs `Path("./reports/a.json")` are **unreachable as a multi-key collision in an ordinary Python `dict`** because `Path.__eq__` already equates them on construction (`len({Path("reports/a.json"): "first", Path("./reports/a.json"): "second"}) == 1`).
  7. **`clock_period` reconciliation (`C-05` + `Rev 2.4 F-02`)**: all 6 outcomes (duplicate, unequal-authority corroborating, equal-authority corroborating `UNAVAILABLE`, **unequal-authority disagreement picking highest authority without invalidating while retaining losing SHA/value + diagnostic**, equal-authority disagreement -> `ENRICH-CONFLICT-01`/`INVALID`, and incompatible context).
  8. **OD-05 & OD-06 Stage Selection & CP2 Acceptance (`Rev 2.8`)**:
     - All 18 decision-table rows (§4.3), including original F-01 reproduction (`STA` + `SYNTHESIS` + `FINISH` -> `FINISH`) and `FINISH` + `GDS_EXPORT` under `STA` -> `INVALID` + `SEL-AMBIG-STAGE-01`.
     - Equal-valued, different-valued, and differing-role-rank incomparable maximal stages all remain `INVALID` + `SEL-AMBIG-STAGE-01` (no cross-stage pooling, `source_file=None`, `source_file_sha256=None`).
     - Complete evidence preservation in `metadata["selection_conflicts"]` (including `raw_value`, `raw_unit`, `calculation_inputs`, `source_file`, `source_file_sha256`, `canonical_stage`, `report_role`, and `INVALID` active observations) across comparability-gate, OD-05 ambiguity, and OD-06 definition-conflict failures.
     - **OD-06 Cases A–C**: Registered all-`UNAVAILABLE` metrics (consistent and inconsistent candidate declarations using `defn`), unregistered consistent all-`UNAVAILABLE` metrics, unregistered conflicting category / unit / both / incomparable stages (`metric_name not in selected_metrics`, `SEL-UNREGISTERED-DEFINITION-CONFLICT-01`, no `SEL-ALL-UNAVAILABLE-01`, no backfill reintroduction, unaffected metrics continue, existing active unknown-metric behavior unchanged), and explicit empty `stage_pool` result (`status == "empty"`).
     - Observation permutation invariance, `PYTHONHASHSEED` invariance (`0`, `1`, `42`, `99999`) for `provenance_hash` (equivalent nonvolatile inputs) and timestamp-controlled `manifest.to_dict()`, JSON round-trip, and full 290-test unit regression.

---

## 12. Preserved Prior Decisions & Traceability Summary

All prior accepted constraints (**R1–R8**, **A-01–A-08**, **F-01–F-14**, **B-01–B-05**, **C-01–C-05**, Rev 2.3 corrections, Rev 2.4 **F-01–F-03**, Rev 2.5 **F-01a–F-01c**, Rev 2.6 **F-01b–F-01c**, Rev 2.7 **F-02**, **D4-F01–F08**, **D4-R01–R07**, **C1/C2**, **CP1**, **OD-05 Option 1**, and **OD-06 Option A**) remain fully intact without silent relaxation.

---

## 13. Unresolved Decisions & Open Questions (Preserved)

| ID | Question | Current Evidence & Safe Specification Behavior | Decision Gate |
|---|---|---|---|
| **OD-01** | Root cause & sign convention of `clock_skew_setup` (`+0.00963377` JSON vs `-0.01` `.rpt`) | Directly observed in `baseline_2p80_6_report.json` vs `baseline_2p80_6_finish.rpt`. Remains explicitly `UNRESOLVED`; cross-role skew comparison emits `SKIPPED`. | Before enabling cross-role skew validation. |
| **OD-02** | `finish__design__instance__area` filler behavior across configs | Verified duplicate key in `baseline_2p80_6_report.json` (`5885.64` w/ fill vs `4227.8` post-fill). `instance_area` vs `stdcell_area` check skipped unless fill compatibility is proven. | Before strict multi-PDK `XM-AREA-01`. |
| **OD-03** | External GDS signoff DRC (`drc_violations` semantics & corner dependence) | No KLayout/Magic parser exists yet; remains `UNAVAILABLE` / `UNRESOLVED` with `corner_dependent=None`. | M1.5+ / DRC parser milestone. |
| **OD-04** | Multi-source `CalculationInput` provenance vs Coordinator enrichment (`models.py`) | **Approved: Option A** (`models.py` `v2.0.0` preserved; Case 2b deferral). | Closed for M1.4d. |
| **OD-05** | Backend-equivalent incomparable maximal artifact stages (`FINISH` vs `GDS_EXPORT` under `STA`) | **Approved: Option 1 (Conservative Invalidation, `SEL-AMBIG-STAGE-01`)**; Option 2 (cross-stage pooling) rejected. | Approved for M1.4d.4 CP2. |
| **OD-06** | Unregistered all-`UNAVAILABLE` metric with conflicting `category`/`unit` declarations | **Approved: Option A (Conservative omission + `SEL-UNREGISTERED-DEFINITION-CONFLICT-01` + full evidence in `selection_conflicts`)**; Option B (arbitrary representative) & Option C (schema extension) rejected. | Approved for M1.4d.4 CP2. |

---

## 14. Proposed Atomic Implementation Breakdown

1. **`M1.4d.1` — DAG, Immutable Catalog (`MappingProxyType`), Corner/Scope/Lexical Models & Parser Registry**: `definitions.py`, `ParserRegistry` (`registry.py`), `test_metrics_definitions_and_parser_registry.py`.
2. **`M1.4d.2` — Reconciled Normalizer**: `normalizer.py`, `test_metrics_normalizer.py`.
3. **`M1.4d.3` — Four-Layer Validator**: `validator.py` (`TIM-INTRA-01`, `TIM-XREF-01`, pinned-ORFS count equivalence, `XM-*`, `CornerMode`), `test_metrics_validator.py`.
4. **`M1.4d.4` — Coordinator, Type-Preserving Canonical Hashing & End-to-End Integration**: `registry.py` (`MetricsCoordinator` as sole orchestration class — no separate stateful `MetricsRegistry` class, unequal/equal `clock_period` reconciliation, type-preserving `_encode_typed` hash for keys & containers, and CP2 `OD-05` Option 1 stage-selection amendment), historical M1.4d.4 `__init__.py` exports (frozen during CP2), `test_metrics_registry.py` + synthetic malformed fixtures.

---

**End of M1.4d Design Specification (Rev 2.8).**
**CLOSED / ACCEPTED — M1.4d COMPLETE (M1.4e NOT AUTHORIZED).** *M1.4d.1–M1.4d.4 (`3970bd71..4a0fd97f`), CP1 (`47de16ed`), and CP2 (`4a0fd97f`) passed independent acceptance audit (`ACCEPT`); `OD-01–OD-03` remain deferred (`UNRESOLVED`/`SKIPPED`/`UNAVAILABLE`); `OD-04` (`Option A`), `OD-05` (`Option 1`), and `OD-06` (`Option A`) are approved and implemented.*
