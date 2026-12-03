# AutoSilix M1.4d.2 Numerical Precision Policy Addendum

- **Document Identifier**: `M1_4D_2_NUMERICAL_PRECISION_POLICY_ADDENDUM.md`
- **Document Version**: `Rev 1.3`
- **Date**: `2026-12-03`
- **Status**: **DESIGN-OWNER POLICY APPROVED (`NDR-01-A–D`: OPTION A, `2026-12-02`) — PENDING INDEPENDENT M1.4d.2 CLOSURE VERIFICATION**
- **Applies To**: Milestone `M1.4d.2` (`MetricsNormalizer` and lexical precision resolver)
- **Implementation HEAD Referenced**: `f5c1ba24857617fb45df5d637058a1273fd11232`
- **Policy Decision Record**: [NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md) (`Rev 1.5`, approved `2026-12-02`)
- **Governing Baselines**:
  - [M1_4D_DESIGN_SPECIFICATION.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/M1_4D_DESIGN_SPECIFICATION.md) (`Rev 2.7`)
  - [M1_4D_IMPLEMENTATION_PLAN.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/M1_4D_IMPLEMENTATION_PLAN.md) (`Rev 1.2`)
- **Primary Implementation & Test Files**:
  - [normalizer.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py)
  - [test_metrics_normalizer.py](file:///c:/Users/User/Documents/Projects/AutoSilix/tests/unit/test_metrics_normalizer.py)
  - [definitions.py](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/definitions.py) *(read-only reference for `LexicalTokenKey`, `PrecisionPolicy`, and `PrecisionSource`)*

## Document Revision History

| Revision | Date | Summary of Changes |
|---|---|---|
| **Rev 1.0** | 2026-11-28 | Initial M1.4d.2 numerical precision policy addendum documenting `derive_source_half_ulp()` at HEAD `f5c1ba24857617fb45df5d637058a1273fd11232` (initial documentation commit `a63a894ab54dd6a9679b65bc627126e48d451db9`). *(Section C & F classifications refined in `Rev 1.1` for DC1-F01.)* |
| **Rev 1.1** | 2026-11-28 | **DC1-F01 correction**: Separated Sections C and F cleanly into explicit classification buckets (`Normal finite result`, `Accepted subnormal`, `Subnormal precision rejection`, `Zero underflow`, `Exponent-bound rejection`, `Overflow / non-finite fallback`, and `Invalid or unresolved lexical precision`), accurately distinguishing pre-conversion exponent-bound rejections (`1e-500`, `1e500`, `1e308 s`, `0.<400 zeros>1`), zero underflow after passing exponent bounds (`1e-325 ns`, `1e-335 s`), and representable-yet-rejected subnormal conversions exceeding `rel_error > 1e-9` (`1e-322 ns`, `1e-320 ps`). Preserved authority boundaries, implementation-pending approvals, and historical CP3 test status without modifying code or re-running the suite. |
| **Rev 1.2** | 2026-12-02 | **NDR-01 sign-off status update**: Updated policy approval status to reflect explicit design-owner approval of `Option A` for `NDR-01-A` through `NDR-01-D` on `2026-12-02` ([NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md), `Rev 1.4`). Preserved all technical policy, CP3 implementation details, and historical verification records unchanged, while keeping independent M1.4d.2 closure verification distinct from design-owner policy approval. |
| **Rev 1.3** | 2026-12-03 | **F-03 cross-reference synchronization**: Synchronized current references to `NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md` from `Rev 1.4` to `Rev 1.5` (Header, Documentation Scope & Closure Distinction, Section D.2, and Section H.2 criterion 2), while preserving historical `Rev 1.0–Rev 1.2` records and all approved Option A policies unchanged. |

> [!IMPORTANT]
> **Documentation Scope & Closure Distinction**: This addendum records the numerical precision rules implemented in [`derive_source_half_ulp()`](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py#L169-L276) at HEAD `f5c1ba24857617fb45df5d637058a1273fd11232`. It **supplements**, and does **not** silently modify or replace, `Rev 2.7` or `Rev 1.2`. On `2026-12-02`, the design owner explicitly approved **Option A** for all four implementation-level policies (`NDR-01-A` through `NDR-01-D`) in `NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md` (`Rev 1.5`). Design-owner policy approval does **not** by itself constitute independent M1.4d.2 closure verification, which still requires independent verification of the complete acceptance evidence and repository state.

---

## A. Purpose and Authority

### A.1 Why This Addendum Exists
Governing specification `M1_4D_DESIGN_SPECIFICATION.md` (`Rev 2.7`, Sections 5.4 and 7) and plan `M1_4D_IMPLEMENTATION_PLAN.md` (`Rev 1.2`, M1.4d.2) establish the architectural lexical-precision contract (`B-04`): derive canonical half-ULP precision from verified lexical source strings indexed by `(source_file_sha256, canonical_source_path, json_pointer)` and never fall back to `str(float)` on pre-rounded IEEE 754 binary64 floats. However, neither `Rev 2.7` nor `Rev 1.2` specified edge-case binary64 numerical boundaries for:

1. Syntactically valid extreme scientific exponents that trigger Python integer-conversion limits or float `OverflowError` (`CP1`).
2. Raw lexical ULP scales that would underflow to subnormal or zero before unit conversion restores normal binary64 magnitude (`CP2`).
3. Classification of representable positive subnormal binary64 results versus degraded floor subnormals near `2**-1074` (`CP3`).

Across three corrective passes (**CP1–CP3**) culminating at commit `f5c1ba24857617fb45df5d637058a1273fd11232`, `derive_source_half_ulp()` was hardened to resolve those boundary cases cleanly. This addendum makes the exact implemented rules, rationale, limitations, and verification boundaries explicit for independent review prior to **M1.4d.3**.

### A.2 Authority Split: Spec-Mandated vs. Implementation-Defined Policies

| Topic | Source Authority | Current Status |
|---|---|---|
| Composite `LexicalTokenKey` `(source_file_sha256, canonical_source_path, json_pointer)` indexing | `Rev 2.7` §5.4 (`B-04`), `Rev 1.2` M1.4d.2 | Approved baseline |
| Prohibition on `str(float)` precision inference and leaf-key suffix fallback | `Rev 2.7` §5.4 (`B-04`), `Rev 1.2` M1.4d.2 | Approved baseline |
| `PrecisionSource.EXACT_INTEGER -> 0.0` and `PrecisionSource.UNRESOLVED -> None` | `Rev 2.7` §6, `definitions.py` | Approved baseline |
| Strict rejection of unknown metrics when `strict_definitions=True` (`CP1` F-02) | `Rev 1.2` M1.4d.2 strict policy | Implemented in CP1; verify in review |
| Decimal-space intermediate evaluation for `(0.5 * factor) * 10**net_exp` (`CP2`) | Implementation remediation (`CP2` CP1-F01) | Technical mitigation; pending closure review |
| Subnormal binary64 acceptance gated by relative error `<= Decimal("1e-9")` (`CP3`) | Implementation-level policy (`NDR-01-A`, `NDR-01-B`; NOT in `Rev 2.7` / `Rev 1.2`) | **Approved — Option A (`2026-12-02` via `NDR-01`)** |
| Exponent digit guard `len(exp_digits) > 6` and combined exponent bounds `[min_10_exp - 20, max_10_exp + 2]` | Implementation-level policy (`NDR-01-C`, `NDR-01-D`; NOT in `Rev 2.7` / `Rev 1.2`) | **Approved — Option A (`2026-12-02` via `NDR-01`)** |

---

## B. Lexical Precision Model

The lexical half-ULP resolver is implemented by [`derive_source_half_ulp()`](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py#L169-L276) and invoked per observation during [`MetricsNormalizer.normalize_observations()`](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py#L319-L360).

### B.1 Policy Short-Circuits Before Token Lookup
- **Implemented Fact**: If `definition` is provided and `definition.precision_policy.source == PrecisionSource.UNRESOLVED`, `derive_source_half_ulp()` immediately returns `None`. If `PrecisionSource.EXACT_INTEGER`, it returns `0.0`.

### B.2 Token Acquisition and Composite Identity
- **Implemented Fact**: Lexical token resolution uses two strictly ordered paths without `str(float)` guessing:
  1. When `lexical_tokens` is provided (`Mapping[LexicalTokenKey, str]`), `derive_source_half_ulp()` constructs `pointer` from `source_json_pointer` (or `make_json_pointer(metric.source_key)` if `source_json_pointer` is `None` and `metric.source_key` is truthy) and `src_path = canonical_source_path or metric.source_file`. Only when `metric.source_file_sha256`, `src_path`, and `pointer` are all present does it look up `LexicalTokenKey(metric.source_file_sha256, src_path, pointer)` and accept a `str` value.
  2. When no pre-scanned map entry matched, it accepts `metric.raw_value` **only** when `isinstance(metric.raw_value, str)` and either `lexical_tokens is None` or `source_json_pointer is None` (preventing fallback to raw strings when a caller passed an explicit `lexical_tokens` map alongside an unmatched `source_json_pointer`).
  3. Otherwise, `token` stays `None` and `derive_source_half_ulp()` returns `None`.
- **Why `str(float)` Must Not Be Used**: Converting a binary64 Python `float` back to a string loses original formatting cues (such as trailing decimal zeros `"1.00"` vs `"1.0"`, or exact source notation `"-0.0870"`) and introduces binary representation artifacts rather than reflecting tool output precision. Enforcing string-only tokens ensures missing lexical evidence causes conservative skipping (`None`) rather than fabricated bounds in downstream `TIM-XREF-01` / `TIM-INTRA-01` validation (`Rev 2.7` §7).

### B.3 Parsing Decimal Places, Scientific Exponents, and Unit Scaling
- **Implemented Fact**: Matched string tokens are stripped and tested against `_LEXICAL_NUM_RE = re.compile(r"^[+-]?(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$")`. Non-matching strings return `None`.
- **ULP Order of Magnitude**: Given fractional digits `frac = m.group(2) or ""` and parsed signed exponent `exp`, one unit in the last place in raw units is `10**net_exp` where:
  $$\text{net\_exp} = -\text{len}(\text{frac}) + \text{exp}$$
  Notice trailing fractional zeros increase `len(frac)` directly (e.g., `"-0.0870"` has `len(frac) = 4, exp = 0 -> net_exp = -4`, half-ULP `5e-5`; `"-1.23e-2"` has `len(frac) = 2, exp = -2 -> net_exp = -4`, half-ULP `5e-5`).
- **Unit Conversion Impact**: Raw unit (`metric.raw_unit` if present, else `metric.unit`) is mapped to canonical unit (`definition.canonical_unit` if `definition is not None`, else `metric.unit`) via `resolve_unit_factor(raw_unit, canonical_unit)`. If `resolve_unit_factor()` raises `ValueError` or returns non-finite / `<= 0.0`, `derive_source_half_ulp()` returns `None`. Otherwise canonical half-ULP equals `0.5 * (10**net_exp) * factor` — scaling by `1e-3` for `ps -> ns` (decreasing half-ULP by $10^3$), `1e9` for `s -> ns` (increasing half-ULP by $10^9$), etc. Because `net_exp` and `factor` are combined before materializing a Python `float`, an underflow-prone intermediate in raw units (such as `1e-308 s`) still scales cleanly to canonical `5e-300 ns`.

---

## C. Binary64 Result Classification

Based on direct inspection of [`derive_source_half_ulp()`](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py#L220-L276) and `tests/unit/test_metrics_normalizer.py`, final canonical `half_ulp` evaluation separates outcomes cleanly across seven distinct mechanisms (notably distinguishing pre-conversion exponent safeguards from actual IEEE 754 binary64 underflow-to-zero, and distinguishing accepted subnormals from representable floor subnormals rejected by the `1e-9` precision gate):

| Classification | Exact Code Gate in `derive_source_half_ulp()` | Returned Result | Behavior & Verified Mechanism |
|---|---|---|---|
| **1. Normal finite result** | Passes exponent guards; `math.isfinite(half_ulp)` and `half_ulp >= sys.float_info.min` (`~2.225e-308`) | Normalized `float` (`> 0.0`) | Accepted directly without subnormal relative-error gating. Covers normal metrics (`-1.23e-2 ns`, `-0.0870 ns`, `-500.00 ps -> ns`) and recoverable subnormal intermediates scaled into normal range (`1e-308 s -> 5e-300 ns`). |
| **2. Accepted subnormal** | Passes exponent guards; `0.0 < half_ulp < sys.float_info.min` and `rel_error <= Decimal("1e-9")` | Subnormal `float` (`> 0.0`) | Subnormal binary64 value is not rejected solely because `half_ulp < sys.float_info.min`. Accepted when rounding error relative to `scaled_dec` stays within `1e-9` (`1e-318 s -> 5e-310 ns`, `rel_err ~ 3.06e-15`; `1e-308 ns -> 5e-309 ns`, `rel_err ~ 9.07e-17`; `1e-307 ps -> 5e-311 ns`, `rel_err ~ 4.64e-14`). |
| **3. Subnormal precision rejection** | Passes exponent guards; `0.0 < half_ulp < sys.float_info.min` and `rel_error > Decimal("1e-9")` | `None` | Conversion produces a representable positive binary64 subnormal, **but not all representable subnormals are accepted**: floor values near `2**-1074` whose rounding distortion exceeds `1e-9` are rejected (`1e-322 ns -> fv = 5e-323`, `rel_err ~ 1.19e-2`; `1e-320 ps -> fv = 5e-324`, `rel_err ~ 1.19e-2`). |
| **4. Zero underflow** | Passes `combined_exp10 >= sys.float_info.min_10_exp - 20` (`-327`), yet `float(scaled_dec)` rounds to binary64 `0.0` (`half_ulp <= 0.0`) | `None` | Rejected by `half_ulp <= 0.0`, preventing silent `0.0` half-ULP fabrication (`1e-325 ns -> comb = -325, float = 0.0`; `1e-335 s -> comb = -326, float = 0.0`). Note that `1e-325 ns` and `1e-335 s` genuinely reach `float(scaled_dec) == 0.0` (rather than hitting the pre-conversion `-327` bound). |
| **5. Exponent-bound rejection** | `len(exp_digits) > 6`, or `combined_exp10 < sys.float_info.min_10_exp - 20` (`-327`), or `combined_exp10 > sys.float_info.max_10_exp + 2` (`310`) | `None` | Rejected **prior to `Decimal.scaleb` / binary64 conversion** by pre-conversion exponent safeguards (`1e-500 s` `comb = -491`; `1e-500 ns` `comb = -500`; `"0." + "0"*400 + "1" ns` `comb = -401`; `1e500 ns` `comb = 500`; `1e308 s` `comb = 317`; `1e99999999` and `"1e" + "9"*5000` via `len(exp_digits) > 6`). |
| **6. Overflow / non-finite fallback** | `OverflowError`, `ValueError`, `InvalidOperation`, or `not math.isfinite(half_ulp)` on `float(scaled_dec)` (or non-finite / `<= 0.0` `factor`) | `None` | Secondary defensive boundary caught locally without escaping into `normalize_observations()` if any borderline scale passes `combined_exp10 <= 310` yet yields non-finite binary64 `inf`/`nan` or invalid factor. |
| **7. Invalid or unresolved lexical precision** | `PrecisionSource.UNRESOLVED`, absent SHA/path/pointer, `raw_value` float without `lexical_tokens`, regex mismatch, or `ValueError` from `resolve_unit_factor()` | `None` | Clean unresolved sentinel (`None`), keeping batch normalization non-discarding and allowing downstream validation skips. *(Distinct from `PrecisionSource.EXACT_INTEGER`, which returns exact `0.0`.)* |

---

## D. Relative-Error Threshold (`1e-9`)

### D.1 Implementation Mechanism
- **What Is Compared**: Inside `localcontext(DefaultContext.copy())`, when `0.0 < half_ulp < sys.float_info.min` (`half_ulp = float(scaled_dec)`), the implementation reconstructs the exact IEEE 754 binary64 value back into Decimal via `Decimal.from_float(half_ulp)` and evaluates:
  $$\text{rel\_error} = \frac{\left|\,\text{Decimal.from\_float}(\text{half\_ulp}) - \text{scaled\_dec}\,\right|}{\text{scaled\_dec}}$$
- **Rejection Rule**: When `rel_error > Decimal("1e-9")`, `derive_source_half_ulp()` discards the degraded binary64 float and returns `None`.
- **Technical Rationale**: Binary64 subnormal floats have fixed spacing $2^{-1074} \approx 4.940656 \times 10^{-324}$ rather than constant relative spacing, so available significand bits shrink linearly from 52 bits just below `sys.float_info.min` ($\approx 2.225 \times 10^{-308}$) down to 1 bit at $2^{-1074}$. Checking `rel_error <= 1e-9` admits subnormals that retain at least roughly 30 bits (~9 decimal digits) of significand accuracy — preserving values such as `5e-309`, `5e-310` (`rel_err ~ 3.06e-15`), and `5e-311` (`rel_err ~ 4.64e-14`) — while rejecting deep floor subnormals near `2**-1074` (`1e-322`, `5e-324`) where rounding error reaches fractions of a percent or tens of percent.
- **Representability vs. Policy Acceptance**: A value such as `5e-322` or `4.94e-324` is technically *representable* as a positive finite IEEE 754 binary64 subnormal, yet it is **rejected under this precision policy** because binary64 quantization distorts its canonical half-ULP value beyond `1e-9` relative tolerance (`~2e-3` at `5e-322`). Conversely, `5e-310` is both subnormal and *accepted* because quantization distortion (`~3.06e-15`) stays well below `1e-9`.

### D.2 Authority Status of `1e-9`
> [!NOTE]
> **Approved via NDR-01 (`2026-12-02`)**: The `Decimal("1e-9")` threshold is **not** specified in `M1_4D_DESIGN_SPECIFICATION.md` (`Rev 2.7`) or `M1_4D_IMPLEMENTATION_PLAN.md` (`Rev 1.2`). It was introduced in CP3 (`f5c1ba24857617fb45df5d637058a1273fd11232`) as an implementation-level numerical safeguard to separate accurate subnormals from few-bit floor subnormals, and was explicitly approved by the design owner on `2026-12-02` under **NDR-01-A — Option A** ([NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md](file:///c:/Users/User/Documents/Projects/AutoSilix/docs/architecture/m1/NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md), `Rev 1.5`).

---

## E. Decimal Arithmetic and Numerical Safeguards

In [`derive_source_half_ulp()`](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py#L219-L276), arithmetic hardening proceeds step-by-step:

1. **Exponent-String Digit Protection (CP1)**: Prior to calling `int()`, the signed exponent token `m.group(3)` is stripped of signs and leading zeros (`exp_digits = exp_token.lstrip("+-0") or "0"`). Tokens with `len(exp_digits) > 6` return `None` immediately, preventing Python `int()` string-conversion `ValueError` (e.g., 4300+ digit limit on `"1e" + "9" * 5000`) and bounding `|exp| <= 999_999`.
2. **Factor Validation & Combined Base-10 Exponent Bound (CP2/CP3)**: After `resolve_unit_factor()` succeeds and `not math.isfinite(factor) or factor <= 0.0` is ruled out, `factor_dec = Decimal(str(factor))` is formed and `combined_exp10 = net_exp + factor_dec.adjusted()` is checked against `[sys.float_info.min_10_exp - 20, sys.float_info.max_10_exp + 2]` (`[-327, 310]` on IEEE 754 binary64). Extreme negative or positive combined scales return `None` before exponent scaling.
3. **Isolated Decimal Context**: Scaling runs inside `with localcontext(DefaultContext.copy()):`, isolating precision (`prec=28`), rounding (`ROUND_HALF_EVEN`), and traps from any ambient caller modifications to `decimal.getcontext()`.
4. **Decimal Scaling & Binary64 Conversion**: `(Decimal("0.5") * factor_dec).scaleb(net_exp)` shifts the decimal exponent without calling `10.0**net_exp`, preventing premature binary64 underflow (e.g., `1e-308 s -> ns`) or intermediate overflow prior to unit conversion. The result is then converted via `half_ulp = float(scaled_dec)`.
5. **Narrow Exception Handling**: `Decimal(str(factor))` guards `InvalidOperation`; `(Decimal("0.5") * factor_dec).scaleb(net_exp)` and `float(scaled_dec)` guard `(OverflowError, ValueError, InvalidOperation)`. No broad `except Exception:` blocks are used anywhere in `derive_source_half_ulp()`.
6. **Final Finite/Positive & Subnormal Gate**: Rejects `not math.isfinite(half_ulp) or half_ulp <= 0.0`, then applies the `rel_error > Decimal("1e-9")` guard whenever `half_ulp < sys.float_info.min`.

### E.1 Documented Numerical Limitations (Supported by Code Inspection)
- **No Arbitrary-Precision Output Claim**: Although intermediate scaling executes in Python `Decimal`, the return type of `derive_source_half_ulp()` is binary64 `float | None`, and `MetricsNormalizer` stores normalized numeric values as binary64 floats (`MetricValue.value`). Guarantees apply strictly to IEEE 754 binary64 values passing the documented finite/normal/subnormal checks.
- **`DefaultContext` 28-Digit Precision & `str(factor)` Construction**: `factor_dec = Decimal(str(factor))` relies on `DefaultContext` (`prec=28`) and `str(float)` representation of unit-table floats (`resolve_unit_factor()`). While exact decimal power-of-10 unit factors (`1e9`, `1e-3`, `100.0`, etc.) convert cleanly and `28` significant digits far exceed binary64's ~15–17 decimal digits, non-decimal irrational or huge multi-factor chains are outside what existing tables emit.
- **`combined_exp10` Margin & Huge `len(frac)` Inputs**: Because `net_exp = -len(frac) + exp`, sufficiently small `net_exp` is rejected deterministically by `combined_exp10 < sys.float_info.min_10_exp - 20`. Note also that parsing extreme decimal fractions relies on regex matching `_LEXICAL_NUM_RE` and `len(frac)` in memory; no separate string-length cap beyond `len(exp_digits) > 6` is applied to integer/fractional digit runs.

---

## F. Boundary Examples (Verified Test Cases Only)

The table below reflects **explicit test cases in [`test_metrics_normalizer.py`](file:///c:/Users/User/Documents/Projects/AutoSilix/tests/unit/test_metrics_normalizer.py)** paired with their exact code path in [`derive_source_half_ulp()`](file:///c:/Users/User/Documents/Projects/AutoSilix/src/autosilix/metrics/normalizer.py#L220-L276), rather than an exhaustive mathematical proof over all real numbers:

| Lexical Token | Raw Unit | Canonical Unit | Expected Return | Exact Mechanism Classification | Governing Test Function |
|---|---|---|---|---|---|
| `"1e-308"` | `s` | `ns` | `5e-300` (`pytest.approx(..., rel=1e-12)`) | **Normal finite result** (`comb = -299`, `fv = 5e-300 >= sys.float_info.min`) | `test_derive_source_half_ulp_preserves_recoverable_subnormal_intermediate_after_unit_scaling`, `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow` |
| `"-1.23e-2"`, `"-0.0870"` | `ns` | `ns` | `5e-5` (`pytest.approx`) | **Normal finite result** (`comb = -4`, ordinary scientific / trailing-zero precision) | `test_derive_source_half_ulp_preserves_normal_scientific_and_trailing_zeros`, `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow` |
| `"-500.00"` | `ps` | `ns` | `5e-6` (`0.000005`, `pytest.approx`) | **Normal finite result** (`comb = -5`, `1e-3` unit scaling) | `test_batch_preserves_normal_subnormal_and_underflow_observations` |
| `"1e-318"` | `s` | `ns` | `5e-310` (`pytest.approx(..., rel=1e-12)`) | **Accepted subnormal** (`comb = -309`, `0 < fv < sys.float_info.min`, `rel_err ~ 3.06e-15 <= 1e-9`) | `test_derive_source_half_ulp_preserves_recoverable_subnormal_intermediate_after_unit_scaling`, `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow`, `test_batch_preserves_normal_subnormal_and_underflow_observations` |
| `"1e-308"` | `ns` | `ns` | `5e-309` (`pytest.approx(..., rel=1e-12)`) | **Accepted subnormal** (`comb = -308`, `fv = 5e-309 < sys.float_info.min`, `rel_err ~ 9.07e-17 <= 1e-9`) | `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow` |
| `"1e-307"` | `ps` | `ns` | `5e-311` (`pytest.approx(..., rel=1e-12)`) | **Accepted subnormal** (`comb = -310`, `fv = 5e-311 < sys.float_info.min`, `rel_err ~ 4.64e-14 <= 1e-9`) | `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow` |
| `"1e-322"` | `ns` | `ns` | `None` (unresolved) | **Subnormal precision rejection** (`comb = -322`, `fv = 5e-323 > 0`, `rel_err ~ 1.19e-2 > 1e-9`) | `test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow` |
| `"1e-320"` | `ps` | `ns` | `None` (unresolved) | **Subnormal precision rejection** (`comb = -323`, `fv = 5e-324 > 0`, `rel_err ~ 1.19e-2 > 1e-9`) | `test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow` |
| `"1e-325"` | `ns` | `ns` | `None` (unresolved) | **Zero underflow** (`comb = -325 >= -327`, passes exponent bound; `float(5e-326) == 0.0 -> None`) | `test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow` |
| `"1e-335"` | `s` | `ns` | `None` (unresolved) | **Zero underflow** (`comb = -326 >= -327`, passes exponent bound; `float(5e-327) == 0.0 -> None`) | `test_derive_source_half_ulp_preserves_recoverable_subnormal_intermediate_after_unit_scaling` |
| `"1e-500"` | `s` | `ns` | `None` (unresolved) | **Exponent-bound rejection** (`comb = -491 < -327`, rejected before conversion) | `test_derive_source_half_ulp_preserves_recoverable_subnormal_intermediate_after_unit_scaling`, `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow`, `test_batch_preserves_normal_subnormal_and_underflow_observations` |
| `"1e-500"`, `"0." + "0"*400 + "1"` | `ns` | `ns` | `None` (unresolved) | **Exponent-bound rejection** (`comb = -500`, `comb = -401 < -327`, rejected before conversion) | `test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow`, `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow` |
| `"1e500"` (`ns`), `"1e308"` (`s`) | `ns` / `s` | `ns` | `None` (unresolved) | **Exponent-bound rejection** (`comb = 500`, `comb = 317 > 310`, rejected before conversion) | `test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow`, `test_derive_source_half_ulp_accepts_representable_subnormals_and_rejects_underflow` |
| `"1e99999999"`, `"1e" + "9"*5000` | `ns` | `ns` | `None` (unresolved) | **Exponent-bound rejection** (exponent-string digit guard `len(exp_digits) > 6`) | `test_derive_source_half_ulp_handles_extreme_exponents_without_overflow_or_underflow`, `test_batch_with_extreme_lexical_token_retains_all_observations` |

---

## G. Corrective History

M1.4d.2 progressed through initial delivery and three focused corrective passes on branch `experiment/gcd-exp07-architecture-study` (note that intermediate commit `6c27ffaf` remains in branch history and is preserved verbatim without rewriting history):

1. **Initial M1.4d.2 (`163a44e0db466a931bf8a2dacb50504a444af653`)**:
   `feat(metrics): implement observation-preserving metrics normalizer (M1.4d.2)` — Implemented unit scaling, `LexicalTokenKey` precision lookup, `normalize_observation`, `normalize_observations`, `normalize_mapping`, and initial unit/adversarial tests.
2. **CP1 (`2de212578332486c4126f09abb8fa34ff8788562`)**:
   `fix(metrics): harden normalizer precision and strict definitions` — Added `len(exp_digits) > 6` and initial exponent bounds in `derive_source_half_ulp()` to eliminate `OverflowError`/`ValueError` escapes; enforced consistent `ValidationError` rejection on unknown metrics under `strict_definitions=True` in both `normalize_observation()` and `normalize_mapping()`.
3. **CP2 (`b44e6bb73d2cb5745bf25f92e6388f7ef0bfe58d`)**:
   `fix(metrics): preserve recoverable lexical precision after unit scaling` — Replaced eager binary64 intermediate `10.0**net_exp` evaluation with `Decimal`-space unit scaling so recoverable subnormal intermediates (e.g., `1e-308 s -> 5e-300 ns`) no longer prematurely underflowed prior to scaling.
4. **CP3 Intermediate (`6c27ffaf8042cc89d2f3b0a04789d881f62ffb8b`)**:
   `fix(metrics): accept representable subnormal lexical precision` — Preserved verbatim in Git history; removed the `half_ulp < sys.float_info.min` hard rejection so finite positive subnormals (`1e-318 s -> 5e-310 ns`) were accepted alongside initial CP3 matrix/batch tests.
5. **CP3 Final (`f5c1ba24857617fb45df5d637058a1273fd11232`)**:
   `fix(metrics): enforce subnormal precision floor and CP3 tests` — Added the explicit `rel_error > Decimal("1e-9")` floor on subnormal conversions (`half_ulp < sys.float_info.min`), widened `combined_exp10` lower bound to `sys.float_info.min_10_exp - 20`, removed test duplication, and expanded CP3 parameterized matrix and mixed-batch regression assertions.

---

## H. Verification Status and Closure Criteria

### H.1 Reported Verification for Final Implementation State (`f5c1ba24857617fb45df5d637058a1273fd11232`)
The following verification metrics were **reported at CP3 final completion** (`f5c1ba24857617fb45df5d637058a1273fd11232`) and are recorded here as reported historical verification evidence (not re-executed by this documentation-only pass):

- **Linter**: `python -m ruff check src/autosilix/metrics/normalizer.py tests/unit/test_metrics_normalizer.py` (`ruff 0.17.2`) — passed (exit code `0`).
- **Focused Normalizer Suite**: `python -m pytest tests/unit/test_metrics_normalizer.py -v` (`pytest 9.1.1`) — `29 passed` (exit code `0`).
- **Full Unit Suite**: `python -m pytest tests/unit -q` (`pytest 9.1.1`) — `258 passed` (exit code `0`).
- **Whitespace / Diff Integrity**: `git diff --check` — passed (exit code `0`).

### H.2 M1.4d.2 Closure Conditions
Full closure of M1.4d.2 requires all of the following gates to be satisfied independently:

1. **Independent Technical Review**: Independent review of final commit `f5c1ba24857617fb45df5d637058a1273fd11232` and the cumulative diff from CP2 baseline `b44e6bb73d2cb5745bf25f92e6388f7ef0bfe58d` (`2 files changed, 195 insertions(+), 10 deletions(-)`).
2. **Numerical Precision Policy Approval & Independent Closure Verification**: Design-owner approval of the implementation-level policies introduced during CP1–CP3 (`1e-9` relative-error threshold, conditional subnormal acceptance, `len(exp_digits) > 6` exponent digit limit, and `[-327, 310]` combined exponent bounds) is recorded in `NDR_01_NUMERICAL_PRECISION_POLICY_DECISION_RECORD.md` (`Rev 1.5`, Option A approved `2026-12-02`); independent verification of the complete M1.4d.2 acceptance evidence and repository state remains required prior to M1.4d.2 closure.
3. **Strict Unknown-Metric Regression Coverage**: Confirmation via test inspection that CP1 `strict_definitions=True` unknown-metric rejection (`test_strict_definitions_rejects_unknown_metrics_in_observation_and_mapping` and `test_mapping_key_mismatch_permissive_vs_strict_definitions`) remains intact and covered across `normalize_observation()`, `normalize_observations()`, and `normalize_mapping()`.
4. **Zero Blocking Findings**: No unresolved correctness, immutability, provenance, or M1.4a–d.1 regression findings remaining from independent review.
5. **Explicit Authorization**: Written user/design-owner authorization after review before commencing subsequent work.

---

## I. Non-Goals

This addendum is **documentation-only** and applies strictly to M1.4d.2:
- It does **not** authorize, specify implementation changes for, or initiate **M1.4d.3** (`validator.py`), **M1.4d.4** (`registry.py` coordinator / hashing), or **M1.4e**.
- It does **not** alter `M1_4D_DESIGN_SPECIFICATION.md` (`Rev 2.7`), `M1_4D_IMPLEMENTATION_PLAN.md` (`Rev 1.2`), `models.py`, parsers, `definitions.py`, `normalizer.py`, or unit test suites.
