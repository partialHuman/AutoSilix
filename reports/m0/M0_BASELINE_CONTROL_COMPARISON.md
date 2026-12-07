# AutoSilix M0 — Baseline Control Experiment and PPA Comparison
## Isolating Output Decoupling: Critical Path Analysis, Physical Metrics, and Methodology Disclaimers

**Repository:** `AutoSilix` (`partialHuman/AutoSilix`)
**Development Branch:** `experiment/gcd-exp07-architecture-study`
**Milestone:** M0 (Verification Debt Closure & Baseline Control Experiment)
**Audit Date:** 2026-11-23

---

## 1. Context and Confounder Hypothesis

In the independent architecture review of AutoSilix, a key methodological confounder was identified between Baseline and Exp06:
- In original Baseline (`experiments/gcd/baseline/gcd_original.v`), the output response data was tapped directly from the output of the 16-bit subtractor:
  ```verilog
  assign resp_msg = sub$out;
  ```
- In Exp06 (`experiments/gcd/exp06/gcd.v`), two distinct architectural changes were introduced simultaneously:
  1. **Output Path Decoupling:** Tapping `resp_msg` directly from architectural register `a_reg` (`assign resp_msg = a_reg;`).
  2. **Split-Pipelined Subtraction:** Partitioning the 16-bit subtraction across two 8-bit stages with registered intermediate borrow and operand copies, taking 2 clock cycles per subtract/swap iteration.

Because both changes were introduced together, it was ambiguous whether observed timing differences originated from pipelining the 16-bit subtractor or merely from eliminating the combinational loading on the `resp_msg` output pins.

To isolate this effect, Milestone M0 implemented an isolated control experiment: **Baseline Control**.

---

## 2. Baseline Control Implementation & Equivalence

`experiments/gcd/baseline_control/gcd.v` was derived directly from `experiments/gcd/baseline/gcd_original.v`. The two files differ by exactly one line:

```diff
--- experiments/gcd/baseline/gcd_original.v
+++ experiments/gcd/baseline_control/gcd.v
@@ -532,7 +532,7 @@ module GcdUnitDpathRTL_0x4d0fc71ead8d3d9e
   assign b_zero$reset  = reset;
   assign is_a_lt_b     = a_lt_b$out;
   assign is_b_zero     = b_zero$out;
-  assign resp_msg      = sub$out;
+  assign resp_msg      = a_reg$out;
   assign sub$clk       = clk;
   assign sub$in0       = a_reg$out;
   assign sub$in1       = b_reg$out;
```

### Functional & Protocol Invariance
When Euclid's subtractive algorithm converges ($B == 0$), the greatest common divisor is held in register $A$.
- In the `DONE` state, `a_reg$out` holds the final result.
- Because `a_reg` is clock-gated (`a_reg_en = 0`) upon entering `DONE`, `a_reg$out` remains perfectly stable throughout the response handshake.
- Both `sub$out` and `a_reg$out` evaluate to the exact same value in `DONE`, ensuring bit-for-bit functional equivalence and identical latency.

---

## 3. Physical Design Metrics & Corrected Terminology

Both Baseline and Baseline Control reached the final physical design stage (`make finish`) using the `sky130hd` PDK and an identical clock period target of $1.10\text{ ns}$ ($909\text{ MHz}$).

> [!WARNING]
> **Timing Closure Clarification:** Neither Baseline nor Control achieved timing closure at the $1.10\text{ ns}$ target. Both designs **FAILED setup timing**. The derived Fmax values below represent the mathematical maximum operating frequency ($1 / \text{minimum clock period}$) reported by OpenROAD STA after clock tree synthesis and parasitic extraction.

| Metric | Baseline (Original) | Baseline Control (M0) | Delta (Control vs Baseline) | Exp06 (Placement Stage) |
|:---|:---:|:---:|:---:|:---:|
| **Physical Design Stage** | **Finish (Routed)** | **Finish (Routed)** | Same Flow Stage | Placement Only (Ideal Clock) |
| **Clock Period Target** | 1.10 ns | 1.10 ns | 0.00 ns | 1.10 ns |
| **Setup Timing Status** | **FAILED** | **FAILED** | Both Violate Target | FAILED (at placement) |
| **Setup Worst Slack (WNS)** | **-1.3954 ns** | **-1.2062 ns** | **+0.1892 ns (+13.6%)** | -1.2638 ns |
| **Setup Total Slack (TNS)** | -62.6899 ns | -41.2828 ns | +21.4071 ns (+34.1%) | -67.6511 ns |
| **Setup Violating Endpoints** | 63 | 67 | +4 endpoints | 84 endpoints |
| **Hold Slack (WNS)** | +0.6141 ns (MET) | +0.6198 ns (MET) | +0.0057 ns | +0.4448 ns (MET) |
| **Derived Minimum Period** | **2.50 ns** | **2.31 ns** | **-0.19 ns (-7.6%)** | 2.36 ns (ideal clock) |
| **Derived Fmax** | **400.75 MHz** | **433.62 MHz** | **+32.87 MHz (+8.2%)** | 423.05 MHz (ideal clock) |
| **Cycles per Subtract Step** | **1 cycle** | **1 cycle** | **Identical** | **2 cycles** |
| **Sequential Flops** | **35** | **35** | **0 (0.0%)** | 77 (+42 flops) |
| **Sequential Cell Area** | 1024.73 $\mu m^2$ | 1024.73 $\mu m^2$ | 0.00 $\mu m^2$ | 1541.48 $\mu m^2$ |
| **Timing Repair Buffers** | 196 | **177** | **-19 buffers (-9.7%)** | N/A (placement stage) |
| **Repair Buffer Area** | 1741.67 $\mu m^2$ | **1602.79 $\mu m^2$** | **-138.88 $\mu m^2$ (-8.0%)** | N/A |
| **Total Standard Cells** | 545 | 527 | -18 cells (-3.3%) | 865 |
| **Total Std-Cell Area** | 5236.27 $\mu m^2$ | **4757.06 $\mu m^2$** | **-479.21 $\mu m^2$ (-9.2%)** | 6073.32 $\mu m^2$ |
| **Target Core Utilization** | 38% | 38% | Identical | 35% |
| **Final Std-Cell Utilization**| 88.97% | **80.82%** | **-8.15% points** | 58.31% |
| **Internal Power** | 5.928 mW | **4.724 mW** | **-1.204 mW (-20.3%)** | 4.459 mW (placement) |
| **Switching Power** | 3.364 mW | **2.503 mW** | **-0.861 mW (-25.6%)** | 1.507 mW (placement) |
| **Leakage Power** | 2.276 nW | **2.089 nW** | **-0.187 nW (-8.2%)** | 2.385 nW (placement) |
| **Total Power** | 9.292 mW | **7.227 mW** | **-2.066 mW (-22.2%)** | 5.966 mW (placement) |
| **Routed Wirelength** | 10,615 $\mu m$ | **8,021 $\mu m$** | **-2,594 $\mu m$ (-24.4%)** | N/A (unrouted) |
| **Routing DRC Violations** | 0 | 0 | Clean | N/A |
| **LVS Status** | **NOT EXECUTED** | **NOT EXECUTED** | Netgen LVS not in finish | N/A |

---

## 4. Critical Path Forensic Analysis

A detailed inspection of the signoff static timing reports (`reports/m0/evidence/baseline_6_finish.rpt` and `reports/m0/evidence/control_6_finish.rpt`) reveals the exact timing dynamics:

### 4.1 Baseline Critical Path
- **Path Group:** `core_clock` (internal register-to-register)
- **Startpoint:** `dpath.b_reg.out[2]$_DFFE_PP_` (clocked by `core_clock`)
- **Endpoint:** `dpath.a_reg.out[3]$_DFFE_PP_` (clocked by `core_clock`)
- **Data Arrival Time:** $2.54\text{ ns}$
- **Data Required Time:** $1.15\text{ ns}$
- **Slack:** **-1.3953 ns (VIOLATED)**
- **Path Structure:** Register $Q \to$ subtractor/comparator carry-chain logic $\to$ multiplexer $\to$ register $D$.
- **Output Path Status in Baseline:** The worst output path was `resp_msg[11]` (Path Group `vclk_core_clock`), with an arrival time of $2.43\text{ ns}$ and slack of **-1.26 ns (VIOLATED)**.

### 4.2 Control Critical Path
- **Path Group:** `core_clock` (internal register-to-register)
- **Startpoint:** `dpath.b_reg.out[0]$_DFFE_PP_` (clocked by `core_clock`)
- **Endpoint:** `dpath.a_reg.out[2]$_DFFE_PP_` (clocked by `core_clock`)
- **Data Arrival Time:** $2.36\text{ ns}$
- **Data Required Time:** $1.15\text{ ns}$
- **Slack:** **-1.2062 ns (VIOLATED)**
- **Output Path Status in Control:** With `resp_msg` tapped directly from `a_reg$out`, `resp_msg` paths easily met the output delay budget. The worst output path became `resp_val` (slack **-0.02 ns**).

### 4.3 Validation of Causal Mechanism
1. **Did output decoupling remove the critical path from the output pins?**
   **No.** In Baseline, the overall critical path was ALREADY an internal register-to-register path (`b_reg` to `a_reg`, slack -1.40 ns). The output path to `resp_msg[11]` was the worst *output* path (-1.26 ns), but not the worst path in the design.
2. **How did output decoupling improve the internal critical path?**
   In Baseline, the 16-bit subtractor outputs had to simultaneously drive the internal write-back muxes AND 16 external output pins through heavy output buffers (`rebuffer220`, `rebuffer265`, `output41`). This heavy fanout and capacitive loading degraded transition times and forced OpenROAD to insert 19 additional timing repair buffers (196 vs 177).
   In Control, decoupling `resp_msg` unburdened the internal subtractor nets. This allowed the placement and sizing engine to optimize the internal subtractor logic more effectively, reducing internal arrival time from $2.54\text{ ns}$ to $2.36\text{ ns}$ (-0.18 ns) and shrinking routed wirelength by $24.4\%$.
3. **Causal Caveat:** Output decoupling alone does not explain all PPA differences as an isolated circuit component; rather, eliminating output pin fanout enabled the physical synthesis engine to achieve a cleaner placement and routing solution with fewer buffers and lower interconnect parasitics.

---

## 5. Exp06 Comparison Disclaimers & Methodology Limitations

1. **Different Flow Stages:** Baseline and Control were evaluated at **routed finish** (`6_finish`) with clock tree synthesis, detailed routing, and post-route parasitic extraction. Exp06 was evaluated at **detailed placement** (`3_5_place_dp`) with zero-skew ideal clocking and no routing. Comparing routed numbers against placement-stage numbers is not a like-for-like comparison.
2. **Floorplan Discrepancy:** Exp06 was placed with a die area of $11,299.7\text{ }\mu m^2$ ($58.3\%$ utilization) and target utilization of 35%. Baseline and Control were placed with a die area of $6,404.0\text{ }\mu m^2$ ($80.8\text{--}88.9\%$ utilization) and target utilization of 38%.
3. **Throughput Comparison Qualified:**
   - Algorithmic analysis confirms that Exp06 requires **2 clock cycles** per subtract/swap step, whereas Baseline and Control require **1 clock cycle** per step.
   - At placement stage, Exp06 achieved a derived minimum period of $2.36\text{ ns}$ ($4.72\text{ ns}$ per step).
   - Baseline Control at routed finish achieved a derived minimum period of $2.31\text{ ns}$ ($2.31\text{ ns}$ per step).
   - While this supports the architectural hypothesis that 2-stage subtractor pipelining failed to deliver a frequency benefit that would overcome its $2\times$ cycle penalty, the precise wall-clock ratio remains an **extrapolated architectural estimate**, not a verified silicon signoff measurement.
