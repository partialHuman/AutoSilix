# AutoSilix Numerical Policy Decision Record (NDR-01): M1.4d.2 Lexical Precision Safeguards

- **Document Identifier**: `NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md`
- **Document Version**: `Rev 1.5`
- **Date**: `2026-12-02`
- **Status**: **DESIGN-OWNER APPROVED (OPTION A, 2026-12-02) — PENDING INDEPENDENT M1.4d.2 CLOSURE VERIFICATION**
- **Milestone Scope**: `M1.4d.2` (`MetricsNormalizer` / `derive_source_half_ulp()`) closure gate prior to `M1.4d.3`
- **Inspected Repository State**:
  - Branch: `experiment/gcd-exp07-architecture-study`
  - Documentation HEAD: `ea96d94ed10e9e3da6d628fb7665d5003dfe8b96` (`docs(metrics): clarify subnormal precision classifications`)
  - Implementation HEAD: `f5c1ba24857617fb45df5d637058a1273fd11232` (`fix(metrics): enforce subnormal precision floor and CP3 tests`)
- **Inspected Reference Documents & Code**:
  - [M1_4D_DESIGN_SPECIFICATION.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/M1_4D_DESIGN_SPECIFICATION.md) (`Rev 2.7`)
  - [M1_4D_IMPLEMENTATION_PLAN.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/M1_4D_IMPLEMENTATION_PLAN.md) (`Rev 1.2`)
  - [M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md) (`Rev 1.2`, design-owner policy approved `2026-12-02` following `Rev 1.1` DC1-R1 review)
  - [normalizer.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py)
  - [test_metrics_normalizer.py](file:///c:/Users/User/Documents/Projects/AutoSilix/tests/unit/test_metrics_normalizer.py)
  - [_common.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/parsers/_common.py) *(read-only comparison for existing power unit factors)*

## Document Revision History

| Revision | Date | Summary of Changes |
|---|---|---|
| **Rev 1.0** | 2026-11-28 | Initial draft Numerical Policy Decision Record (`NDR-01-A` through `NDR-01-D`) prepared for design-owner review. *(Corrected in `Rev 1.1` for independent review findings `NDR-F01` through `NDR-F05`.)* |
| **Rev 1.1** | 2026-11-28 | **NDR-F01–NDR-F05 corrective revision**: (**NDR-F01**) fixed Option C threshold contradiction so `1e-3` correctly classifies `5e-321` (`rel_err = 1.113e-5`) as accepted and `5e-322` (`rel_err = 1.987e-3`) as rejected; (**NDR-F02**) corrected inverted MXCSR FTZ/DAZ enabled vs. disabled wording without unsupported portability claims; (**NDR-F03**) reframed `1e-9` strictly as a relative representation-error threshold with ~30 bits stated only as an approximation; (**NDR-F04**) explicitly distinguished fixed magnitude cutoffs from Decimal-to-binary64 relative-error checking; (**NDR-F05**) corrected binary64 zero-underflow round-to-even midpoint analysis around `0.5 × 10^-323` and `0.5 × 10^-324`. Preserved all four decisions unapproved and sign-off table unfilled. |
| **Rev 1.2** | 2026-12-02 | **NDR-R1-F01–NDR-R1-F03 final wording corrections**: (**NDR-R1-F01**) refined `NDR-01-B` Option A FTZ/DAZ explanation (distinguishing FTZ result flushing vs. DAZ operand zeroing, removing unsupported `half_ulp <= 0.0` detection guarantees, and scoping determinism strictly to gradual-underflow IEEE 754 execution); (**NDR-R1-F02**) clarified in `NDR-01-D` Option A that potentially representable values reach binary64 conversion and subnormals remain gated by `NDR-01-A`; (**NDR-R1-F03**) replaced "constant-time Decimal arithmetic" with bounded-cost Decimal arithmetic under configured precision and exponent limits. Preserved `Rev 1.0–Rev 1.1` history, all four decisions unapproved, and sign-off table empty. |
| **Rev 1.3** | 2026-12-02 | **F01–F02 corrective pass**: (**F01**) updated `NDR-01-B` Option B to describe rejecting all subnormal results as a software-level output policy independent of FTZ/DAZ hardware modes rather than conflating it with FTZ/DAZ zero flushing; (**F02**) replaced the overbroad O(N) DoS-barrier claim in `NDR-01-C` Option A with the bounded six-significant-digit exponent-conversion safeguard (`int()` protection without imposing total token or fractional-digit length limits). Preserved `Rev 1.0–Rev 1.2` history, all decisions pending, and sign-off block unfilled. |
| **Rev 1.4** | 2026-12-02 | **Design-owner sign-off**: Recorded explicit design-owner approval of **Option A** for all four decisions (`NDR-01-A`: `1e-9` relative-error threshold; `NDR-01-B`: conditional subnormal acceptance; `NDR-01-C`: six-significant-digit exponent guard; `NDR-01-D`: `[-327, 310]` combined exponent bounds) on `2026-12-02`. Preserved `Rev 1.0–Rev 1.3` history, recommendation rationale, and the distinction between design-owner policy approval and independent M1.4d.2 closure verification. |
| **Rev 1.5** | 2026-12-02 | **F-01 / F-02 corrective pass**: (**F-01**) updated current addendum references in Section 1 and Section 4 from `Rev 1.1` to `Rev 1.2` while preserving historical `Rev 1.1` references; (**F-02**) aligned Section 4 governance-impact wording with Addendum Section H.2 so NDR-01 approval is explicitly stated not to constitute implementation acceptance or M1.4d.3 authorization (M1.4d.3 may only be considered after independent M1.4d.2 closure verification, formal M1.4d.2 closure acceptance, and separate explicit authorization). Preserved `Rev 1.0–Rev 1.4` history and all four approved Option A decisions. |

> [!IMPORTANT]
> **Governance Boundary**: This document records the four implementation-level numerical policy choices (`NDR-01-A` through `NDR-01-D`) introduced during M1.4d.2 corrective passes CP1–CP3, together with the design owner's explicit approval of **Option A** on `2026-12-02`. Design-owner policy approval is distinct from independent closure verification: M1.4d.2 code, tests, `Rev 2.7`, and `Rev 1.2` remain unchanged, and M1.4d.2 closure still requires independent verification of the complete acceptance evidence and repository state.

---

## 1. Context and Authority Baseline

### 1.1 What Governing Baselines Currently Establish
Direct inspection of `M1_4D_DESIGN_SPECIFICATION.md` (`Rev 2.7`) and `M1_4D_IMPLEMENTATION_PLAN.md` (`Rev 1.2`) confirms the existing governing baseline strictly specifies:
- Composite `LexicalTokenKey(source_file_sha256, canonical_source_path, json_pointer)` token lookup and prohibition of `str(float)` precision inference (`Rev 2.7` §5.4, `B-04`).
- Returning `None` when verified lexical tokens are absent/unmatched (`B-04`), triggering `(INFO, SKIPPED)` rather than guessed tolerances in `TIM-XREF-01` (`Rev 2.7` §7).
- Returning `0.0` for `PrecisionSource.EXACT_INTEGER` and `None` for `PrecisionSource.UNRESOLVED` (`Rev 2.7` §6, `definitions.py`).
- Narrow exception handling boundaries (`A-05`) and non-discarding batch execution (`Rev 1.2` M1.4d.2).

### 1.2 What Governing Baselines Do NOT Specify
Neither `Rev 2.7` nor `Rev 1.2` specifies quantitative IEEE 754 binary64 subnormal thresholds, exponent-string digit limits, or combined base-10 exponent bounds in `derive_source_half_ulp()`. During CP1–CP3 (`2de2125` -> `b44e6bb` -> `6c27ffaf` -> `f5c1ba2`), four implementation-level numerical safeguards were introduced in [`normalizer.py`](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py#L220-L276) and documented descriptively in [`M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md`](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md) (`Rev 1.1`). Design-owner disposition is required on each of these four decisions before M1.4d.2 can close cleanly into **M1.4d.3**.

---

## 2. Decision Analyses

---

### NDR-01-A — Relative-Error Threshold for Subnormal Binary64 Half-ULP

- **Current Implementation Behavior** (`normalizer.py` lines 271–274):
  When `0.0 < half_ulp < sys.float_info.min` (`~2.225e-308`), `derive_source_half_ulp()` computes `rel_error = abs(Decimal.from_float(half_ulp) - scaled_dec) / scaled_dec` inside `localcontext(DefaultContext.copy())` and returns `None` if `rel_error > Decimal("1e-9")`.
- **Empirical Reference Points** (measured on CPython binary64 IEEE 754):
  - `5e-309` (`1e-308 ns`): `rel_err = 9.067e-17` (~50 bits)
  - `5e-310` (`1e-318 s -> ns`): `rel_err = 3.055e-15` (~46 bits)
  - `5e-311` (`1e-307 ps -> ns`): `rel_err = 4.635e-14` (~43 bits)
  - `5e-312`: `rel_err = 4.416e-13` (~40 bits)
  - `5e-315`: `rel_err = 4.579e-10` (~30 bits; just inside `1e-9`)
  - `5e-318`: `rel_err = 2.634e-07` (~20 bits; rejected by `1e-9`)
  - `5e-322` (`1e-322` rounding): `rel_err = 1.987e-03` (~7 bits; rejected by `1e-9`)
  - `5e-324` (`1e-320 ps -> ns`, `1e-323 ns`): `rel_err = 1.187e-02` (1 bit; rejected by `1e-9`)

#### Option A — Accept current threshold (`rel_error <= Decimal("1e-9")`) *(Proposed Policy)*
- **Expected Behavior**: Enforces a relative representation-error threshold (`<= 1e-9`) when converting scaled Decimal half-ULP values to IEEE 754 binary64 subnormals. Near the decimal-power boundary around `5e-315` (`rel_err = 4.579e-10 <= 1e-9`, very roughly approximating ~30 bits / ~9 decimal digits of effective binary64 precision), this admits finite positive subnormals (`5e-309`, `5e-310`, `5e-311`, ..., `5e-315`) while rejecting severely quantized floor subnormals such as `5e-318` (`2.634e-7`), `5e-322` (`1.987e-3`), and `5e-324` (`1.187e-2`). Notice `1e-9` constrains per-value Decimal-to-binary64 relative conversion error directly rather than guaranteeing a uniform minimum bit count across all subnormal magnitudes.
- **Compatibility Risks**: Existing CP3 tests pass unchanged (`1e-318 s -> 5e-310 ns`, `1e-308 ns -> 5e-309 ns`, `1e-307 ps -> 5e-311 ns`, `1e-322 ns -> None`, `1e-320 ps -> None`). If M1.4d.3 later compares two metrics using decimal differences around `1e-316`..`1e-323`, those safely fall back to `(INFO, SKIPPED)` rather than misleading bounds.
- **Security / Resource Implications**: Bounded-cost Decimal arithmetic under the configured precision (`prec=28`) and exponent limits on the `< sys.float_info.min` branch; no unbounded memory or CPU amplification.
- **Testing Requirements**: Satisfied by existing `test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow` and `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow`; optional parametrized boundary test around `1e-314 ns` (`~5e-315`) vs `1e-317 ns` (`~5e-318`) can tighten coverage if desired without altering policy.
- **Implementation Changes Necessary**: **None** (matches HEAD `f5c1ba2` verbatim).

#### Option B — Adopt a stricter threshold (e.g., `1e-12` or `1e-15`)
- **Expected Behavior**: Rejects more subnormal exponents cleanly (`1e-12` accepts `5e-312` (`4.416e-13`) and rejects `5e-315` (`4.579e-10`); `1e-15` rejects `5e-311` (`4.635e-14`) and `5e-310` (`3.055e-15`), accepting `5e-309` (`9.067e-17`)). Note carefully: **`1e-15` would FAIL existing CP3 test assertions for `1e-318 s -> 5e-310 ns` (`rel_err = 3.055e-15 > 1e-15`) and `1e-307 ps -> 5e-311 ns` (`4.635e-14 > 1e-15`)**, whereas `1e-12` preserves `5e-309`, `5e-310`, and `5e-311` while rejecting `5e-315` (`> 1e-12`).
- **Compatibility Risks**: High incompatibility if `<= 1e-14` is picked (breaks CP3 acceptance of `1e-318 s` and `1e-307 ps`); moderate behavioral narrowing if `1e-12` or `1e-13` is picked (`5e-313`..`5e-315` move to `None`).
- **Security / Resource Implications**: Identical to Option A.
- **Testing Requirements**: Requires revising threshold assertions in `test_metrics_normalizer.py` and re-verifying CP3 matrix boundaries (`1e-318 s`, `1e-307 ps`).
- **Implementation Changes Necessary**: **Yes** — update `Decimal("1e-9")` constant and comment in `normalizer.py`, update `test_metrics_normalizer.py`, and amend Addendum `Rev 1.1` + commit cleanly.

#### Option C — Adopt a more permissive threshold (e.g., `1e-6` or `1e-3`)
- **Expected Behavior**: Admits smaller subnormals before rejection:
  - At `1e-6`: accepts `5e-318` (`rel_err = 2.634e-7 <= 1e-6`) and rejects `5e-319` (`rel_err = 1.252e-6 > 1e-6`).
  - At `1e-3`: accepts `5e-321` (`rel_err = 1.113e-5 <= 1e-3`) and **rejects `5e-322` (`rel_err = 1.987e-3 > 1e-3`), `5e-323`, and `5e-324` (`1.187e-2 > 1e-3`)** (accepting `5e-322` would require an even looser threshold such as `1e-2`).
  Even at `1e-6`, `half_ulp` can deviate by up to one part in $10^6$ (roughly ~20 bits approximation at `5e-318`), weakening `ToleranceTier.ROUNDING` exactness guarantees compared to normal binary64 values.
- **Compatibility Risks**: Existing CP3 acceptance assertions for `1e-318 s`, `1e-308 ns`, and `1e-307 ps` pass under `1e-6` and `1e-3`, and `1e-322 ns` (`1.987e-3`) remains rejected at both `1e-6` and `1e-3` (whereas `1e-2` would flip `1e-322 ns` from `None` to accepted!), though accepting `5e-321`..`5e-318` weakens rounding strictness downstream.
- **Security / Resource Implications**: Identical to Option A.
- **Testing Requirements**: Add tests covering `1e-317 ns`..`1e-321 ns` boundary cases.
- **Implementation Changes Necessary**: **Yes** — update threshold constant/comment in `normalizer.py`, add tests in `test_metrics_normalizer.py`, and revise Addendum `Rev 1.1`.

#### Option D — Defer subnormal acceptance until a broader numerical precision study
- **Expected Behavior**: Reverts `derive_source_half_ulp()` to rejecting all subnormals (`half_ulp < sys.float_info.min -> None`) until a dedicated study defines domain-wide tolerances (matching CP2 behavior prior to CP3 review finding `CP2-F01`).
- **Compatibility Risks**: **Reopens resolved CP2-F01 finding**: directly contradicts CP3's accepted `1e-318 s -> 5e-310 ns` requirement, breaks existing CP3 tests (`test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow` and `test_batch_preserves_normal_subnormal_and_underflow_observations`), and leaves M1.4d.2 unclosed across **M1.4d.3**.
- **Security / Resource Implications**: Slightly faster on `< sys.float_info.min` (skips `Decimal.from_float` error check); minor.
- **Testing Requirements**: Must rewrite/replace CP3 subnormal tests and revise `Addendum Rev 1.1`.
- **Implementation Changes Necessary**: **Yes** — revert CP3 subnormal logic in `normalizer.py` and tests, and supersede Addendum `Rev 1.1`.

---

### NDR-01-B — Conditional Subnormal Acceptance vs. Unconditional Rejection

- **Current Implementation Behavior** (`normalizer.py` lines 265–274):
  Accepts finite positive normal results (`>= sys.float_info.min`) directly, rejects underflow-to-zero (`<= 0.0`) and non-finite results, and accepts finite positive subnormals (`0.0 < half_ulp < sys.float_info.min`) conditionally when `rel_error <= Decimal("1e-9")`.
- **Note on Metric Normalization Scope**: `derive_source_half_ulp()` returns `lexical_half_ulps` metadata used for rounding validation (`TIM-XREF-01` / `TIM-INTRA-01`), whereas `_normalize_metric_value()` formats scalar metric values via `float(f"{scaled:.12g}")` (lines 507–511; IEEE 754 binary64 arithmetic). Subnormals near `1e-310` cannot realistically occur in macro EDA physical units (`ns`, `MHz`, `um^2`, `mW`), so this gate primarily protects boundary/synthetic/cross-unit extreme scaling consistency.

#### Option A — Retain conditional acceptance (`0 < x < min` gated by relative error) *(Proposed Policy)*
- **Expected Behavior**: Preserves reliable subnormal lexical precision (`5e-309`, `5e-310`, `5e-311`) cleanly without treating all subnormals as zero or invalid, while returning `None` when Decimal-to-binary64 quantization distortion exceeds `1e-9`.
- **Portability & Determinism**: Deterministic behavior is scoped strictly to gradual-underflow IEEE 754 binary64 execution (**FTZ/DAZ disabled**, standard in CPython environments). If an external native library mutates hardware floating-point control flags (e.g., enabling **FTZ** [Flush-To-Zero, flushing subnormal arithmetic results to zero] or **DAZ** [Denormals-Are-Zero, treating subnormal floating-point operands as zero] in x86 MXCSR), floating-point arithmetic and comparisons involving subnormal operands or results can be affected (for example, subnormal comparisons or downstream validation arithmetic could treat subnormal values as zero, while stored subnormal `float` objects already constructed in memory are not necessarily zeroed). `half_ulp <= 0.0` is **not** guaranteed to detect every FTZ/DAZ configuration; cross-environment determinism is therefore claimed only under gradual-underflow IEEE 754 execution.
- **Compatibility Risks**: None against CP3 / Addendum `Rev 1.1` / downstream M1.4d.3.
- **Security / Resource Implications**: Bounded O(1) cost; safe.
- **Testing Requirements**: Covered by current CP3 unit and batch tests.
- **Implementation Changes Necessary**: **None**.

#### Option B — Reject all subnormal results (`half_ulp < sys.float_info.min -> None`)
- **Expected Behavior**: Returns `None` for any canonical half-ULP below `~2.225e-308`, eliminating the extra `Decimal.from_float` error check. Produces an output policy that rejects all subnormal results, independently of whether the execution environment uses FTZ or DAZ. This is a software-level rejection policy, not an emulation of either hardware mode.
- **Portability & Determinism**: Avoids subnormal output differences across platforms or FPU MXCSR configurations, as only IEEE 754 normal floats are emitted.
- **Compatibility Risks**: **Conflicts directly with CP2-F01 / CP3 resolution** (`1e-318 s -> 5e-310 ns`, `1e-308 ns -> 5e-309 ns`, `1e-307 ps -> 5e-311 ns` all revert to `None`).
- **Security / Resource Implications**: Safe; trivial performance gain only on extreme subnormals.
- **Testing Requirements**: Rewrites CP3 tests to assert `None` on subnormals.
- **Implementation Changes Necessary**: **Yes** — restore `half_ulp < sys.float_info.min` rejection in `normalizer.py`, update `test_metrics_normalizer.py`, and supersede Addendum `Rev 1.1`.

#### Option C — Use another explicitly defined precision criterion (e.g., a fixed magnitude floor such as `half_ulp >= 1e-314`, or a binary-exponent floor via `math.frexp(half_ulp)`)
- **Expected Behavior**: Replaces the Decimal-to-binary64 relative-error check with a **pure magnitude or binary-exponent cutoff** (e.g., rejecting whenever `half_ulp < c` or binary exponent `< k`). **Critically, a fixed magnitude cutoff and the current relative-error criterion are not equivalent**:
  - A **fixed magnitude cutoff** depends solely on scale/binary exponent and treats all decimal tokens at or below that scale uniformly regardless of how closely they land on a binary64 representable value.
  - The current **relative-error criterion** (`abs(Decimal.from_float(half_ulp) - scaled_dec) / scaled_dec <= 1e-9`) evaluates per-value quantization distance between the Decimal result and its nearest binary64 value; for example, an exact binary power such as $2^{-1060} \approx 8.095 \times 10^{-320}$ converts with near-zero relative error (`~4.36e-29`) and passes `<= 1e-9` even though nearby decimal powers (`5e-320`, `rel_err = 1.113e-5`) fail and lie orders of magnitude below a `1e-314` magnitude floor.
- **Portability & Determinism**: Deterministic on IEEE 754 binary64 with gradual underflow enabled; enforces a monotonic scale boundary without calling `Decimal.from_float`, at the cost of no longer measuring per-token decimal-to-binary rounding error.
- **Compatibility Risks**: Existing CP3 tests (`1e-318 s -> 5e-310 ns`, `1e-308 ns -> 5e-309 ns`, `1e-307 ps -> 5e-311 ns`, `1e-322 ns -> None`, `1e-320 ps -> None`) pass under a magnitude floor between `~5e-312` and `5e-319`, though behavioral divergence from `1e-9` occurs on any binary-aligned subnormals or non-decimal factors. Replacing an already-verified criterion requires a corrective code pass and re-review of `normalizer.py`.
- **Security / Resource Implications**: Slightly fewer Decimal allocations; negligible in practice.
- **Testing Requirements**: Requires unit tests proving exact cutoff behavior around the newly chosen floor/bit count.
- **Implementation Changes Necessary**: **Yes** — refactor lines 271–274 of `normalizer.py`, add tests, and update Addendum `Rev 1.1`.

---

### NDR-01-C — Exponent Digit-Length Guard (`len(exp_digits) > 6`)

- **Current Implementation Behavior** (`normalizer.py` lines 220–228):
  Extracts regex exponent group `m.group(3)`, strips sign and leading zeros (`exp_digits = exp_token.lstrip("+-0") or "0"`), returns `None` if `len(exp_digits) > 6`, and only then converts `exp = exp_sign * int(exp_digits)`.
- **Security & Parsing Context**: Python 3.11+ enforces `sys.set_int_max_str_digits(4300)` (`ValueError: Exceeds the limit (4300 digits) for integer string conversion`). Unbounded `int(m.group(3))` on adversarial inputs such as `"1e" + "9" * 5000` raises `ValueError` outside `derive_source_half_ulp()`'s local handlers and aborts the entire `normalize_observations()` batch. Stripping leading zeros and capping `len(exp_digits) <= 6` allows `|exp| <= 999_999` while rejecting any larger magnitude in O(len(exp_token)) before `int()` is called.
- **Edge Observation from Code Inspection**: Note that `_LEXICAL_NUM_RE` does **not** apply a matching digit cap to `frac` (`m.group(2)`), so an input like `"1." + "0"*1000000 + "e1000000"` fails `len(exp_digits) > 6` even though `-len(frac) + exp == 0`, while `"0." + "0"*500000 + "1"` has `exp_token=None` and runs `net_exp = -500001` cleanly in O(1) before triggering `combined_exp10 < -327`. Real EDA metrics never approach 10^6 fractional digits or 6-digit exponents.

#### Option A — Retain the six-digit limit (`len(exp_digits) > 6`) *(Proposed Policy)*
- **Expected Behavior**: Rejects `|exp| >= 1_000_000` safely before `int()`, comfortably handles any normal or scientific EDA exponent (and wide margins up to ±999,999 before `combined_exp10` bounds apply), and keeps CP1 adversarial batch tests (`1e99999999`, `"1e" + "9" * 5000`) passing.
- **Compatibility Risks**: None for real EDA logs/JSONs; rejects only contrived >999,999 decimal-fraction cancellation strings (`"1." + "0"*1_000_000 + "e1000000"`).
- **Security / Resource Implications**: Provides a bounded exponent-conversion safeguard by rejecting exponent magnitudes with more than six significant digits before `int()` conversion. It does not impose a total lexical-token or fractional-digit length limit; it prevents `int()` 4300-digit `ValueError` crashes and arbitrary big-int allocations inside exponent parsing.
- **Testing Requirements**: Already covered by CP1 tests (`test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow` and `test_batch_with_extreme_lexical_token_retains_all_observations`). Note `"0"*5000 + "1"` (huge zero-padded exponent equating to `1`) also already works safely via `.lstrip("+-0")`.
- **Implementation Changes Necessary**: **None**.

#### Option B — Change the digit limit (e.g., `len(exp_digits) > 4` or `> 9`)
- **Expected Behavior**: Tightening to `> 4` (`|exp| <= 9_999`) or loosening to `> 9` (`|exp| <= 999_999_999`, still well below 4300-digit limit) changes only which ultra-extreme zero-canceling decimal literals reach `combined_exp10`. Note `> 3` (`|exp| <= 999`) is slightly too tight if a test ever constructs `"0." + "0"*1000 + "1e1001"`.
- **Compatibility Risks**: Minimal for normal metrics if `>= 4`; if `< 4`, risks breaking scientific literals with ~3–4 digit exponents paired with long fractional strings.
- **Security / Resource Implications**: Both `4` and `9` prevent 4300-digit `ValueError` cleanly; slightly larger cap (`9`) adds trivial big-int margin while remaining tiny (<32-bit int).
- **Testing Requirements**: Add boundary test around `10^k` for whichever `k` is selected.
- **Implementation Changes Necessary**: **Yes** — update constant in `normalizer.py` and document in Addendum `Rev 1.1+`.

#### Option C — Replace the guard with another bounded parsing strategy (e.g., max total lexical token length + caught `ValueError`, or computing bounded `net_exp` directly without `int(exp_digits)` overflow)
- **Expected Behavior**: E.g., bound `token` length upfront (`len(token) > 1024 -> return None`) OR catch `ValueError` locally around `int()` plus cap `frac`/`token` length so malformed multi-megabyte token strings are also rejected in O(1) before regex backtracking/splitting!
- **Compatibility Risks**: Tightening total token length (e.g., `> 1024`) **would affect** `"0." + "0"*400 + "1"` if chosen `< 405`, or reject arbitrarily long synthetic fractional test strings > cap; catching `ValueError` on `int(exp_digits)` alone still permits >4300-digit `exp_digits` -> `int` allocation if `sys.set_int_max_str_digits` is raised externally, whereas combining explicit digit bounds (`len(exp_digits) <= 6`) + optional token-length bound avoids both.
- **Security / Resource Implications**: Bounded total token length offers broader ReDoS / memory protection on untrusted multi-MB inputs than exponent-digits cap alone (note `_LEXICAL_NUM_RE` already passes `("1e" + "9"*5000)` cleanly without catastrophic backtracking because groups are disjoint linear digits).
- **Testing Requirements**: Add tests covering max token length and boundary `frac`+`exp` strings.
- **Implementation Changes Necessary**: **Yes** — refactor token/exponent parsing in `normalizer.py` and re-run test suite.

---

### NDR-01-D — Combined Base-10 Exponent Bounds (`[sys.float_info.min_10_exp - 20, sys.float_info.max_10_exp + 2]`)

- **Current Implementation Behavior** (`normalizer.py` lines 252–257):
  Inside `localcontext(DefaultContext.copy())`, calculates `combined_exp10 = net_exp + factor_dec.adjusted()` and returns `None` when:
  `combined_exp10 < sys.float_info.min_10_exp - 20` (`-307 - 20 = -327`) **or** `combined_exp10 > sys.float_info.max_10_exp + 2` (`308 + 2 = 310`).
- **Numerical Origin**:
  - `factor_dec.adjusted()` equals $\lfloor \log_{10}(\text{factor}) \rfloor$. Across all supported unit tables (`normalizer.py` and `_common.py`), `factor` ranges from `1e-9` (`pW -> mW`, `adjusted = -9`) to `1e12` (`m^2 -> um^2`, `adjusted = 12`).
  - Multiplying `factor * 10**net_exp` by `0.5` shifts base-10 order by roughly `-0.301` (`-1` in decimal `adjusted()`, e.g., `0.5 * 1e-307` has order `-308`).
  - IEEE 754 binary64 normal range spans `[2**-1022, (2 - 2**-52) * 2**1023]` (`~2.225e-308` to `~1.798e+308`; `[sys.float_info.min_10_exp, sys.float_info.max_10_exp] = [-307, 308]`).
  - Binary64 subnormals extend down to $2^{-1074} \approx 4.9406564584124654 \times 10^{-324}$. Under IEEE 754 round-to-nearest-even, the tie/midpoint between `0.0` and $2^{-1074}$ is $2^{-1075} \approx 2.4703282292062327 \times 10^{-324}$ (`float(Decimal(2) ** -1075) == 0.0`, because `0` has an even LSB `0` whereas `2**-1074` has an odd LSB `1`). Consequently:
    - $0.5 \times 10^{-323} = 5 \times 10^{-324} > 2^{-1075}$ rounds **up** to $2^{-1074}$ (`float(Decimal("5e-324")) == 5e-324 > 0.0`, verified `rel_err = 1.187e-2 > 1e-9`), so token `"1e-323" ns` (or `"1e-320" ps`) is rejected by **subnormal precision rejection**, not zero underflow.
    - $0.5 \times 10^{-324} = 5 \times 10^{-325} < 2^{-1075}$ (as well as $5 \times 10^{-326}$ for `"1e-325" ns` and $5 \times 10^{-327}$ for `"1e-335" s`) rounds **down to zero** (`float(scaled_dec) == 0.0`), triggering **zero underflow** (`half_ulp <= 0.0`).
  - Bounds `[-327, 310]` provide a conservative pre-conversion margin outside `[-324, 308]`: values below `-327` (e.g., `"1e-500" s` with `comb = -491`) or above `310` (e.g., `"1e308" s` with `comb = 317`, `"1e500" ns` with `comb = 500`) hit **exponent-bound rejection** before `Decimal.scaleb` / `float()` conversion, whereas inputs within `[-327, -325]` (such as `"1e-325" ns`, `comb = -325`, and `"1e-335" s`, `comb = -326`) clear the exponent bound and are caught distinctly by **zero underflow** (`half_ulp <= 0.0`).
  - Because `[-327, 310]` checks `net_exp + factor_dec.adjusted()` where `|factor_dec.adjusted()| <= 325` for any finite positive float, `|net_exp|` passing this gate is always `<= 635`, well inside `Decimal`'s `DefaultContext` limit (`Emin = -999999`, `Emax = 999999`).

#### Option A — Retain current bounds (`[min_10_exp - 20, max_10_exp + 2]`, i.e., `[-327, 310]`) *(Proposed Policy)*
- **Expected Behavior**: Filters extreme underflow/overflow early (`comb < -327` or `comb > 310`), lets borderline values near `-324`..`-326` reach `float(scaled_dec)` for exact IEEE 754 `0.0` underflow evaluation, and allows potentially representable values (`1e-308 s -> ns`, `1e-318 s -> ns`, `1e310 ps -> ns`) to reach binary64 conversion regardless of unit conversion direction, after which positive subnormal values remain subject to the `NDR-01-A` relative-error acceptance criterion (`rel_error <= Decimal("1e-9")`, rejecting degraded floor subnormals such as `1e-322 ns` and `1e-320 ps`).
- **Compatibility Risks**: Zero against CP2/CP3 behavior and existing tests (`1e-325 ns`, `1e-335 s`, `1e-500 s`, `1e308 s`, `1e500 ns`, `1e-322 ns`, `1e-320 ps`). *(Note semantic classification detail established in DC1-R1: `1e-325 ns` and `1e-335 s` pass the `-327` bound and are rejected by `float(scaled_dec) <= 0.0` zero-underflow rather than exponent-bound pre-rejection.)*
- **Security / Resource Implications**: Strictly bounds `scaleb(net_exp)` exponent magnitude (`<= ~635`), preventing large Decimal exponent exceptions or latency spikes.
- **Testing Requirements**: Verified across CP2, CP3, and DC1-R1 test matrices.
- **Implementation Changes Necessary**: **None**.

#### Option B — Adopt narrower bounds (e.g., `[min_10_exp - 10, max_10_exp + 1]` = `[-317, 309]`, or `[-309, 309]`)
- **Expected Behavior**:
  - Narrowing lower bound to `-317`: pre-rejects deep floor subnormals (`1e-320 ps`, `1e-322 ns`) AND true zero underflows (`1e-325 ns`, `1e-335 s`) as exponent-bound rejections before `float(scaled_dec)`, still accepting all `rel_error <= 1e-9` subnormals (`>= 5e-315`)!
  - Narrowing lower bound to `-309`: **breaks `1e-307 ps -> 5e-311 ns` (`comb = -310 < -309`)** and borderline `1e-318 s -> 5e-310 ns` (`comb = -309`, borderline!).
  - Tightening upper bound to `309` (`max_10_exp + 1`): because `0.5 * 10**net_exp * factor` lies roughly half a decade below `10**combined_exp10`, `max_10_exp + 1` still lets `1e308` (`0.5 * 1e308 = 5e307`) pass to `float(scaled_dec)` while rejecting `>= 1e310` cleanly; narrowing below `308` would prematurely clip `1e308` -> `5e307`.
- **Compatibility Risks**: Narrowing below `-310` breaks CP3 test expectations (`1e-307 ps`, `1e-318 s`); narrowing to `-317` preserves test return values (`None` vs float) while shifting why floor cases (`1e-322 ns`, `1e-325 ns`) fail (exponent bound instead of `rel_error` / `0.0`).
- **Security / Resource Implications**: Same O(1) Decimal performance.
- **Testing Requirements**: Must verify boundary cases around `5e307` (`max`), `5e-315` (if `-317`), and update Addendum `Rev 1.1` classification explanations if `-325`/`-326` change from Zero-underflow to Exponent-bound rejection!
- **Implementation Changes Necessary**: **Yes** (code constant change + Addendum Sections C/F classification update if tightened to `-317`).

#### Option C — Adopt wider bounds (e.g., `[-1000, 1000]` or `[-400, 400]`)
- **Expected Behavior**: Lets even smaller negative (`1e-500 s -> comb = -491`) and larger positive exponents run through `Decimal.scaleb(net_exp)` -> `float(scaled_dec)` before getting caught by `half_ulp <= 0.0` or `OverflowError` / `not math.isfinite(half_ulp)`. Return values remain identical for all representable inputs.
- **Compatibility Risks**: Output values unchanged, EXCEPT `1e-500` and `1e500` shift from pre-conversion `Exponent-bound rejection` to post-conversion `Zero underflow` / `OverflowError` catching — changing the mechanism documented in Addendum `Rev 1.1` Section C/F (for `-400, 400`, `1e-500` stays `Exponent-bound rejection` while `comb = -350` moves to `Zero underflow`). Also relies slightly more on `Decimal` exponent headroom (`DefaultContext` easily handles `±999_999`).
- **Security / Resource Implications**: Wider bounds up to `±1000` stay tiny for `Decimal.scaleb`; avoiding huge bounds (`> 999_999`) remains critical so `Decimal.scaleb` never raises context exponent overflow on invalid `Emax`.
- **Testing Requirements**: Re-verify narrow exception catching for `OverflowError` if `float(Decimal('5e400'))` triggers `OverflowError` vs returning `inf`. *(Note: in Python `float(Decimal('1e500'))` returns `float('inf')` rather than raising `OverflowError`, caught by `math.isfinite`.)*
- **Implementation Changes Necessary**: **Yes** — adjust constants in `normalizer.py` and re-align Addendum Sections C & F if `-500`/`+500` mechanisms change.

#### Option D — Replace integer exponent bounds with a separately specified Decimal/binary64 conversion policy (e.g., evaluate exact binary64 boundaries `Decimal.from_float(sys.float_info.max)` and smallest accepted subnormal `Decimal(...)`, or compare against exact `scaled_dec` thresholds directly)
- **Expected Behavior**: Replaces the heuristic `sys.float_info.min_10_exp - 20` / `max_10_exp + 2` check with direct Decimal range comparison (`scaled_dec < Decimal("5e-316")` or `scaled_dec > Decimal.from_float(sys.float_info.max)` after `factor_dec * 0.5`), eliminating reliance on `factor_dec.adjusted()` approximations cleanly while guarding `abs(net_exp)` against absurd shifts before calling `scaleb`.
- **Compatibility Risks**: Produces identical accept/reject return values if thresholds match `[-327, 310]` + `1e-9` rel_error, OR cleanly unifies **NDR-01-A/B/D** into one exact Decimal specification. However, requires refactoring existing working code in `normalizer.py` and creating an additional corrective pass (CP4) + re-review cycle before M1.4d.3.
- **Security / Resource Implications**: Still needs an upfront `abs(net_exp)` / `abs(combined_exp10)` cap (`<= ~1000`) prior to `scaleb` to guarantee `Decimal.scaleb` remains bounded within `DefaultContext` `Emax`/`Emin`.
- **Testing Requirements**: Full re-verification of normalizer unit tests, Addendum rewrite, and independent review.
- **Implementation Changes Necessary**: **Yes** — refactor `derive_source_half_ulp()` in `normalizer.py`, update Addendum, and re-run verification.

---

## 3. Summary Decision Table & Engineering Recommendations

> [!WARNING]
> **Recommendations Only**: Entries in the **Recommended Option** column below represent engineering recommendations for design-owner consideration. They have **zero approval authority** unless and until explicitly confirmed by the design owner.

| Decision ID | Current Implementation (`f5c1ba2`) | Available Options | Recommended Option *(Engineering Recommendation Only)* | Approval Status | Required Follow-Up if Recommended Option Selected |
|---|---|---|---|---|---|
| **NDR-01-A** | `rel_error <= Decimal("1e-9")` for finite positive subnormals | **A**: Retain `1e-9`<br>**B**: Stricter (e.g., `1e-12`/`1e-15`)<br>**C**: More permissive (e.g., `1e-6`/`1e-3`)<br>**D**: Defer subnormal acceptance | **Recommend Option A** (`1e-9`) | **APPROVED — Option A (2026-12-02)** | No code/test edits; addendum updated (`Rev 1.2`). |
| **NDR-01-B** | Conditional subnormal acceptance when `0 < half_ulp < sys.float_info.min` and `rel_error <= Decimal("1e-9")` | **A**: Retain conditional acceptance<br>**B**: Reject all subnormals<br>**C**: Alternative explicit criterion | **Recommend Option A** (Conditional acceptance) | **APPROVED — Option A (2026-12-02)** | No code/test edits; addendum updated (`Rev 1.2`). |
| **NDR-01-C** | Strip sign/`0`s, reject `len(exp_digits) > 6` before `int()` | **A**: Retain 6-digit limit<br>**B**: Change limit<br>**C**: Replace with bounded parsing strategy | **Recommend Option A** (`len(exp_digits) > 6`) | **APPROVED — Option A (2026-12-02)** | No code/test edits; addendum updated (`Rev 1.2`). |
| **NDR-01-D** | `combined_exp10` checked against `[sys.float_info.min_10_exp - 20, sys.float_info.max_10_exp + 2]` (`[-327, 310]`) | **A**: Retain `[-327, 310]`<br>**B**: Narrower bounds<br>**C**: Wider bounds<br>**D**: Separately specified Decimal/binary64 policy | **Recommend Option A** (`[-327, 310]`) | **APPROVED — Option A (2026-12-02)** | No code/test edits; addendum updated (`Rev 1.2`). |

### Condensed Technical Rationale for Recommending Option A Across NDR-01-A–D
1. **Stability & Verified State Preservation**: The CP1–CP3 implementation (`f5c1ba2`) and Addendum `Rev 1.1` (`ea96d94`, accepted in DC1-R1) already form an internally consistent, test-verified (`29` normalizer tests, `258` total unit tests reported passing) baseline with zero observed defects under DC1-R1 review.
2. **Numerical Rigor (`NDR-01-A` & `NDR-01-B`)**: Requiring relative representation error `<= 1e-9` keeps Decimal-to-binary64 distortion bounded within one part in $10^9$ (roughly ~30 bits / ~9 decimal digits of approximate precision near `5e-315`) — preserving recoverable subnormals like `1e-318 s -> 5e-310 ns` (`3.055e-15`), `1e-308 ns -> 5e-309 ns` (`9.067e-17`), and `1e-307 ps -> 5e-311 ns` (`4.635e-14`) while rejecting severely quantized floor subnormals (`1e-322 ns`, `1e-320 ps`).
3. **Exponent-Conversion Safety & Generality (`NDR-01-C` & `NDR-01-D`)**: `len(exp_digits) > 6` prevents Python's 4300-digit `int` conversion `ValueError` prior to `int()` conversion, while `combined_exp10` bounds `[-327, 310]` accommodate any finite positive unit conversion factor (`factor_dec.adjusted()`), preserve `0.5 * 10^-323` vs `0.5 * 10^-324` rounding distinction inside `float(scaled_dec)`, and prevent oversized `Decimal.scaleb` shifts.

---

## 4. Governance and Compatibility Impact

How formal design-owner decisions impact each artifact:

| Artifact | If All Recommended **Option A** Selections Are Approved | If Any Non-Option-A Alternative (B / C / D) Is Selected |
|---|---|---|
| **`M1_4D_DESIGN_SPECIFICATION.md` (`Rev 2.7`)** | Optional minor documentation amendment (`Rev 2.8` or reference note citing `M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md` `Rev 1.2` for B-04 subnormal/exponent safeguards); **no architectural or behavioral conflict with Rev 2.7**. | Requires explicit specification amendment (`Rev 2.8`) defining the chosen numerical threshold/policy before code edits, preserving existing `B-04` (`LexicalTokenKey`, no `str(float)`) guarantees. |
| **`M1_4D_IMPLEMENTATION_PLAN.md` (`Rev 1.2`)** | Unchanged architectural scope; satisfies only the design-owner policy-approval prerequisite for M1.4d.2. Design-owner approval of NDR-01 is **not** implementation acceptance and does **not** authorize M1.4d.3; **M1.4d.3 may only be considered after**: (1) independent M1.4d.2 closure verification is complete, (2) M1.4d.2 is formally accepted as closed, and (3) separate explicit user/design-owner authorization is obtained. | Requires plan addendum / corrective pass M1.4d.2 CP4 scope entry and updated M1.4d.2 acceptance gate before M1.4d.3 starts. |
| **`M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md` (`Rev 1.2`)** | Status updated to *Design-Owner Policy Approved (`NDR-01-A–D`: Option A, `2026-12-02`)* with zero technical rewrites to Sections B–F; independent M1.4d.2 closure verification remains separate per Addendum Section H.2. | Must be revised to `Rev 1.3+` to match any modified threshold (`1e-12`/`1e-6`), changed subnormal rule (Option B/C/D), revised digit limit, or altered exponent-bound/zero-underflow split (`[-317, 309]` / `[-400, 400]`). |
| **M1.4d.2 Code (`src/autosilix/metrics/normalizer.py`)** | **Zero code modifications required.** Implementation HEAD `f5c1ba2` remains the final M1.4d.2 implementation baseline. | Requires a narrowly scoped **CP4 corrective commit** modifying [`derive_source_half_ulp()`](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py#L169-L276) followed by full Ruff/pytest verification and independent review. |
| **Existing Tests & Fixtures (`test_metrics_normalizer.py`, M1.4a–d.1)** | **Zero test/fixture modifications required.** All 29 normalizer tests and 258 unit tests remain aligned with approved policy. | Non-Option-A choices affecting `5e-309`..`5e-311` (`NDR-01-A <= 1e-14`, `NDR-01-A Opt D`, `NDR-01-B Opt B`, `NDR-01-D <= -309`) invalidate existing CP3 assertions and require test rewrites; all other options require updating/adding targeted boundary tests. Existing M1.4a–c fixtures (`m1_3c_synth`, `m0_6_signoff`) remain unaffected across all options. |

### Proposed Minimal Specification Amendment (Only Needed Once Approved)
If the design owner approves all **Option A** choices, **no invasive rewrite of `Rev 2.7` is necessary**: a single cross-reference note in Section 5.4 (`B-04`) or Section 10 referencing [`M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md`](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md) (`Rev 1.2`) + recording the approved `NDR-01-A..D` dispositions records the policy-approval governance link cleanly without perturbing existing design sections; formal M1.4d.2 closure remains gated on independent closure verification (Addendum Section H.2).

---

## 5. Decision Sign-Off Block

| Decision ID | Selected Option | Approved By | Date | Notes |
|---|---|---|---|---|
| **NDR-01-A** *(Relative-error threshold)* | **APPROVED — Option A** | Design Owner *(explicit authorization)* | `2026-12-02` | Relative-error threshold: `1e-9` (`rel_error <= Decimal("1e-9")`) |
| **NDR-01-B** *(Subnormal acceptance)* | **APPROVED — Option A** | Design Owner *(explicit authorization)* | `2026-12-02` | Conditional subnormal acceptance |
| **NDR-01-C** *(Exponent digit-length guard)* | **APPROVED — Option A** | Design Owner *(explicit authorization)* | `2026-12-02` | Six-significant-digit exponent guard (`len(exp_digits) > 6`) |
| **NDR-01-D** *(Combined exponent bounds)* | **APPROVED — Option A** | Design Owner *(explicit authorization)* | `2026-12-02` | Combined exponent bounds: `[-327, 310]` |

---

**End of NDR-01 (`Rev 1.5`). Design-owner policy decisions recorded (`2026-12-02`); independent M1.4d.2 closure verification remains separate.**
