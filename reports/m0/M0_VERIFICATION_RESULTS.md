# AutoSilix M0 — Verification Results Report
## Multi-Layer Verification Audit and Testbench Remediation

**Repository:** `AutoSilix` (`partialHuman/AutoSilix`)
**Development Branch:** `experiment/gcd-exp07-architecture-study`
**Milestone:** M0 (Verification Debt Closure & Baseline Control Experiment)
**Date:** 2026-11-23

---

## 1. Overview and Objectives

Prior to Milestone M0, AutoSilix had several outstanding verification debts:
1. `tb_gcd.v`, `tb_gcd_extended.v`, and `tb_gcd_exp06.v` had not been executed in the active development workspace using a native Verilog simulator.
2. An unresolved timeout was predicted for Case #14 (`coprime_large`) in `tb_gcd_extended.v`, leaving ambiguity as to whether Baseline RTL had a corner-case defect or whether the testbench timeout cap was flawed.
3. Exp06 relied on multiple non-Verilog verification models (Python cycle model, C exhaustive model, C gate-level netlist model), but the revised Verilog testbench had not been executed alongside them.
4. The Baseline Control variant (`resp_msg = a_reg$out`) required verification across all test suites to confirm protocol and arithmetic equivalence.

In M0, every verification layer was executed, logged, and verified.

---

## 2. Testbench Execution Summary

All testbenches were simulated using Icarus Verilog v14.0 (devel) on the host native environment.

| Testbench | Target RTL Module | Total Cases / Stimuli | Passed | Failed | Status | Evidence Log |
|:---|:---|:---:|:---:|:---:|:---:|:---|
| `tests/rtl/tb_gcd.v` | Baseline (`gcd_original.v`) | 5 directed cases | 5 | 0 | **PASS** | `reports/m0/evidence/tb_gcd_baseline.log` |
| `tests/rtl/tb_gcd.v` | Control (`baseline_control/gcd.v`) | 5 directed cases | 5 | 0 | **PASS** | `reports/m0/evidence/tb_gcd_control.log` |
| `tests/rtl/tb_gcd_extended.v` | Baseline (`gcd_original.v`) | 26 corner/stress cases | 26 | 0 | **PASS** | `reports/m0/evidence/tb_gcd_extended_baseline.log` |
| `tests/rtl/tb_gcd_extended.v` | Control (`baseline_control/gcd.v`) | 26 corner/stress cases | 26 | 0 | **PASS** | `reports/m0/evidence/tb_gcd_extended_control.log` |
| `experiments/gcd/exp06/tb_gcd_exp06.v` | Exp06 (`exp06/gcd.v`) | 26 directed, 6 backpressure, 6 chained, 164 reset, 144 boundary, 1000 random | ALL | 0 | **PASS** | `reports/m0/evidence/tb_gcd_exp06.log` |

---

## 3. Investigation of Case #14 (`coprime_large`) Timeout

### 3.1 Issue Description
In `tests/rtl/tb_gcd_extended.v`, line 50 previously specified:
```verilog
cycles = 0;
while (resp_val !== 1'b1 && cycles < 5000) begin
  @(negedge clk);
  cycles = cycles + 1;
end
```
When running Case #14 (`coprime_large`: `a = 65521`, `b = 65519`), the simulation failed with:
`TIMEOUT: gcd(65521,65519) [coprime_large], expected 1`

### 3.2 Mathematical Proof of Latency in Subtractive GCD
In Euclid's subtractive algorithm:
$$\text{gcd}(a, b) = \text{gcd}(a - b, b) \quad \text{for } a > b$$
$$\text{gcd}(a, b) = \text{gcd}(a, b - a) \quad \text{for } b > a$$

Consider the sequence of state transitions and operations for `a = 65521`, `b = 65519`:
1. **Cycle 1 (IDLE $\to$ CALC):** Input request handshake accepted; $A \leftarrow 65521, B \leftarrow 65519$.
2. **Cycle 2 (CALC):** $A > B$, perform $A - B$: $65521 - 65519 = 2$. Next state: $A \leftarrow 2, B \leftarrow 65519$.
3. **Cycle 3 (CALC):** $A < B$ ($2 < 65519$). RTL swaps $A$ and $B$: $A \leftarrow 65519, B \leftarrow 2$.
4. **Cycles 4 to 32,762 (CALC):** $A > B$, repeated subtractions of $B = 2$ from $A$:
   $$\lfloor 65519 / 2 \rfloor = 32,759 \text{ subtractions}$$
   Each subtraction takes exactly 1 clock cycle.
   $65519 - (32,759 \times 2) = 1$. Next state: $A \leftarrow 1, B \leftarrow 2$.
5. **Cycle 32,763 (CALC):** $A < B$ ($1 < 2$). Swap $A$ and $B$: $A \leftarrow 2, B \leftarrow 1$.
6. **Cycle 32,764 (CALC):** $A > B$ ($2 - 1 = 1$). $A \leftarrow 1, B \leftarrow 1$.
7. **Cycle 32,765 (CALC):** $A == B$ ($1 - 1 = 0$). $B \leftarrow 0$. State advances to DONE.
8. **Cycle 32,766 (DONE):** `resp_val = 1`, `resp_msg = 1`.

Total measured cycles: **32,766 clock cycles**.

Furthermore, for Case #19 (`one_max`: `a = 1`, `b = 65535`):
- $65535 - 1 = 65534$ subtractions of 1.
- Total required cycles: **65,538 clock cycles**.

### 3.3 Testbench Remediation and Rigorous Audit
The original cap of 5,000 cycles was an arbitrary threshold chosen without considering subtractive convergence bounds on 16-bit integers ($2^{16} - 1 = 65535$).

In `tests/rtl/tb_gcd_extended.v`, the timeout cap was updated to:
```verilog
  // Subtractive GCD latency on 16-bit inputs is proportional to max(a,b)/min(a,b).
  // For corner cases like gcd(1, 65535) or gcd(65521, 65519), required cycles reach
  // ~65,538 and ~32,766 cycles respectively. A cap of 100,000 cycles safely allows
  // all mathematical worst cases to converge while catching hangs or deadlocks.
  localparam integer CYCLE_CAP = 100000;
```
And the waiting loop updated to:
```verilog
  while (resp_val !== 1'b1 && cycles < CYCLE_CAP) begin
```

#### Audit of Verification Rigor:
1. **Assertion Strictness Preserved:** Both timeout and value checks remain fatal:
   ```verilog
   if (resp_val !== 1'b1) begin
     $display("TIMEOUT: gcd(%0d,%0d) [%s], expected %0d", a, b, label, expected);
     $fatal(1);
   end
   if (resp_msg !== expected) begin
     $display("FAIL: gcd(%0d,%0d) [%s], expected %0d, got %0d", a, b, label, expected, resp_msg);
     $fatal(1);
   end
   ```
2. **No Cases Skipped:** All 26 cases are called explicitly in linear sequence inside the `initial` block. The testbench increments a `passed` counter on each success and reports `EXTENDED TESTS PASSED: 26 cases` before calling `$finish`.
3. **Bound Suitability:** For 16-bit subtraction, the theoretical worst-case latency is 65,538 cycles ($a=1, b=65535$). A bound of 100,000 cycles provides a sufficient margin ($1.53\times$) for 16-bit subtractive algorithms while remaining well below the 500,000-cycle global watchdog (`#5000000;`).
4. **Permanent Logging:** Both `reports/m0/evidence/tb_gcd_extended_baseline.log` and `reports/m0/evidence/tb_gcd_extended_control.log` record every individual test case, measured cycle count, and the final 26-case completion banner.

### 3.4 Outcome
- **No RTL defect exists** in Baseline or Control.
- All 26 test cases now pass completely in 1,895,590,000 ps (< 2 seconds of wall-clock simulation time).

---

## 4. Exp06 Multi-Layer Verification Results

Exp06 implements a 2-stage split pipelined arithmetic datapath (low-byte subtract in Stage 1, high-byte subtract with borrow in Stage 2). To guarantee functional correctness, four complementary verification layers were executed:

### 4.1 Layer 1: Verilog RTL Simulation (`experiments/gcd/exp06/tb_gcd_exp06.v`)
- Simulator: Icarus Verilog v14.0 (devel)
- Scenarios Tested:
  - 26 directed & corner cases: **PASS**
  - 6 backpressure cases (40 cycles, `req_val` held high): **PASS**
  - 6 chained request pairs: **PASS**
  - 164 reset scenarios (reset applied during every cycle offset and state): **PASS**
  - 144 boundary cross-product vectors: **PASS**
  - 1,000 randomized vectors with random handshake timing: **PASS**
- Protocol Monitor Statistics:
  - Requests accepted: 1,514
  - Responses verified: 1,351
  - Latency checks: 1,351
  - Stability checks (`resp_msg` / `resp_val` stability under backpressure): 2,412
  - Reset cycles verified: 248
- Result: **ALL TESTS PASSED** (34,421,720,000 ps simulated).

### 4.2 Layer 2: Python Golden Cycle Model (`experiments/gcd/exp06/verify_exp06.py`)
- Nature: Cycle-accurate behavioral software transliteration of `gcd.v`.
- Reference: Python `math.gcd` and Euclidean modulo.
- Coverage:
  - 26 directed cases
  - 6 backpressure cases
  - 6 chained pairs
  - 162 reset scenarios
  - 144 boundary cases
  - 10,000 randomized vectors
  - 65,536 exhaustive 8-bit operand pairs
- Execution Stats:
  - Total clock cycles simulated: **13,087,071**
  - Requests accepted: 76,050
  - Responses verified: 75,887
  - Latency checks: 75,887
  - Stability checks: 24,167
  - Pipe-copy consistency checks: 6,408,825
- Result: **ALL EXP06 MODEL CHECKS PASSED** (0 errors).

### 4.3 Layer 3: Exhaustive 32-bit Split-Subtractor Arithmetic Verifier (`exhaustive_split_sub.c`)
- Tool: Compiled C binary (`gcc -O3`) in WSL Ubuntu.
- Scope: Mathematical proof of the 8-bit split subtractor and borrow-propagation logic across the full 32-bit input domain ($a \in [0, 65535]$, $b \in [0, 65535]$).
- Pairs checked: **4,294,967,296 ($2^{32}$)**
- Mismatches: **0**
- Internal condition coverage:
  - $a < b$ cases exercised: 2,147,450,880
  - $a < b$ with no low-byte borrow: 1,073,725,440
  - $a \ge b$ with low-byte borrow (borrow-in exercised): 1,065,369,600
- Result: **PASS** (Zero arithmetic bugs in split subtractor).

### 4.4 Layer 4: Post-Synthesis Gate-Level Netlist Model (`gate_level_tb.c`)
- Netlist: Generated C model from Yosys synthesized netlist `1_2_yosys.v` (461 combinational gates, 77 flip-flops).
- Scenarios:
  - 64 random power-up + reset recovery trials
  - 26 directed cases
  - 6 backpressure cases
  - 6 chained request pairs
  - 162 reset scenarios
  - 10,000 randomized transactions
  - 589,824 dense sweep transactions
  - 144 boundary cross-product transactions
- Execution Stats:
  - Total clock cycles simulated: **51,963,047**
  - Requests accepted: 600,500
  - Responses checked: 600,337
  - Mismatches: **0**
- Result: **ALL GATE-LEVEL CHECKS PASSED**.

---

## 5. Verification Equivalence: Baseline vs Control

The Baseline Control variant (`experiments/gcd/baseline_control/gcd.v`) was subjected to identical test stimulus:
1. `tb_gcd.v`: 5/5 cases passed in exactly 510,000 ps.
2. `tb_gcd_extended.v`: 26/26 cases passed in exactly 1,895,590,000 ps.
3. Every test case in Control finished in the **exact same cycle count** as Baseline:
   - `sanity_48_18`: 9 cycles
   - `sanity_7_13`: 13 cycles
   - `equal`: 3 cycles
   - `zero_both`: 1 cycle
   - `coprime_large`: 32,766 cycles
   - `one_max`: 65,538 cycles
   - `max_one`: 65,537 cycles

This confirms that changing `resp_msg = a_reg$out` does not alter FSM behavior, cycle latency, or output values in any operating mode.
