# AutoSilix M0.6 — Milestone Completion Report

**Milestone**: M0.6 — Common Timing-Closed PPA Comparison & Fmax Methodology Correction  
**Repository**: `C:\Users\User\Documents\Projects\AutoSilix`  
**Branch**: `experiment/gcd-exp07-architecture-study`  
**Base Commit**: `9f1d31fee66f6bea1ba15da2f9847bd3c29a49c9`  
**Date**: November 23, 2026  
**Status**: **COMPLETE — ALL EXIT CRITERIA SATISFIED**  

---

## 1. Executive Summary

Milestone M0.6 successfully completed the physical-design evaluation between the **Original Baseline** GCD architecture and the **Baseline Control** architecture (with decoupled output `resp_msg = a_reg`), achieving two critical objectives:
1. **Identification of Common Timing-Closed Operating Point**: Extended the clock period sweep to $2.80\text{ ns}$, $2.90\text{ ns}$, and $3.00\text{ ns}$, discovering that Baseline closes timing at **3.00 ns (333.33 MHz)** with positive slack ($\text{WNS} = +0.0125\text{ ns}$, $\text{TNS} = 0.00\text{ ns}$, zero violations).
2. **Audit and Correction of Fmax Methodology**: Formally audited OpenROAD's metric extraction code (`Metrics.tcl`), resolving the mathematical paradox where Baseline reported $373.78\text{ MHz}$ at $2.70\text{ ns}$ despite violating setup timing. Established clear disambiguation between internal register-to-register capability and overall constrained system signoff frequency.

All 6 additional physical design runs completed through `make finish` with zero detailed routing DRC violations inside the exact pinned Docker ORFS container (`openroad/orfs:latest`, image ID `sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347`), preserving all 12 prior M0.5 runs completely intact.

---

## 2. Key Experimental Findings

### 2.1 Common Timing-Closed Operating Point (3.00 ns / 333.33 MHz)

At $3.00\text{ ns}$, both designs satisfy all setup, hold, and DRC constraints:

| Metric | Original Baseline (`baseline_3p00`) | Baseline Control (`control_3p00`) | Delta (Control vs Baseline) | % Change |
| :--- | :---: | :---: | :---: | :---: |
| **Worst Negative Slack (WNS)** | **+0.0125 ns** | **+0.1113 ns** | +0.0988 ns | **+790% margin** |
| **Total Negative Slack (TNS)** | 0.00 ns | 0.00 ns | 0.00 ns | Clean |
| **Setup Violations** | 0 | 0 | 0 | Clean |
| **Stdcell Area** | 3,958.80 $\mu m^2$ | 3,412.02 $\mu m^2$ | -546.78 $\mu m^2$ | **-13.8%** |
| **Total Cell Count** | 461 | 410 | -51 | **-11.1%** |
| **Sequential Cells** | 35 | 35 | 0 | 0.0% |
| **Timing Repair Buffers** | 112 | 61 | -51 | **-45.5%** |
| **Repair Buffer Area** | 985.95 $\mu m^2$ | 603.08 $\mu m^2$ | -382.87 $\mu m^2$ | **-38.8%** |
| **Routed Wirelength** | 7,056 $\mu m$ | 6,315 $\mu m$ | -741 $\mu m$ | **-10.5%** |
| **Total Power** | 2.4966 mW | 1.9172 mW | -0.5794 mW | **-23.2%** |
| **Detailed Routing DRC Errors** | 0 | 0 | 0 | Clean |

At this true equal-performance operating point:
- Control saves **13.8% area** and **23.2% power**.
- Exactly **100% of the cell count reduction** (51 fewer cells) comes from eliminating timing-repair buffers on the output cone (112 down to 61).
- Buffer area savings ($382.87\text{ }\mu m^2$) accounts for **70.0% of total area reduction**.

### 2.2 Same Target-Period Sweep Summary (2.80 ns - 3.00 ns)

- **2.80 ns (357.14 MHz)**:
  - Baseline: $\text{WNS} = -0.0877\text{ ns}$ (FAIL, 3 setup viols on `resp_msg`), Area $4,227.80\text{ }\mu m^2$, 132 buffers, Power $2.851\text{ mW}$.
  - Control: $\text{WNS} = \mathbf{+0.0588\text{ ns}}$ (**MET**), Area $3,553.41\text{ }\mu m^2$, 79 buffers, Power $2.194\text{ mW}$ ($-16.0\%$ area, $-40.2\%$ buffers, $-23.0\%$ power).
- **2.90 ns (344.83 MHz)**:
  - Baseline: $\text{WNS} = -0.0618\text{ ns}$ (FAIL, 3 setup viols on `resp_msg`), Area $4,050.13\text{ }\mu m^2$, 127 buffers, Power $2.631\text{ mW}$.
  - Control: $\text{WNS} = \mathbf{+0.0943\text{ ns}}$ (**MET**), Area $3,510.87\text{ }\mu m^2$, 76 buffers, Power $2.043\text{ mW}$ ($-13.3\%$ area, $-40.2\%$ buffers, $-22.3\%$ power).
- **3.00 ns (333.33 MHz)**:
  - Both designs **MET** (Timing Closed).

---

## 3. Fmax Audit Summary

The investigation documented in [M0_6_FMAX_METHODOLOGY.md](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/M0_6_FMAX_METHODOLOGY.md) confirmed:
1. OpenROAD's `report_fmax_metric` computes $F_{max}$ via `sta::find_clk_min_period $clk 1`, which evaluates **only internal register-to-register paths clocked by `core_clock`**.
2. Virtual clocks (`vclk_core_clock`) returning `0.00` are explicitly skipped by the OpenROAD script (`if { $min_period == 0.0 } { continue }`).
3. Consequently, OpenROAD exported an $F_{max}$ of $373.78\text{ MHz}$ at $2.70\text{ ns}$ because internal flip-flops had $+24.7\text{ ps}$ of positive slack, completely ignoring the fact that `resp_msg[15]` violated setup timing by $-15.3\text{ ps}$.
4. **Correction Implemented**: AutoSilix now strictly reports separate fields:
   - `internal_fmax_mhz` (theoretical core logic ceiling)
   - `overall_fmax_mhz` (true constrained system signoff limit, calculated as $1.0 / (T_{target} - \min(0, \text{WNS}))$)
   - `timing_closed` (Boolean signoff qualification gate)

---

## 4. Exit Criteria Verification Checklist

| Criterion | Requirement | Verification Method | Status |
| :--- | :--- | :--- | :---: |
| **1. State Preservation** | Starting commit `9f1d31f`; preserve M0.5 artifacts and review files | `git status`, directory diffs verified; all M0.5 files unchanged | **PASS** |
| **2. Sweep Extension** | Run Baseline & Control at 2.80 ns, 2.90 ns, 3.00 ns in pinned environment | 6 physical runs executed through `make finish` with 0 DRC errors | **PASS** |
| **3. Common Closed Point** | Record all metrics and identify common timing-closed points | Common closure point identified at 3.00 ns (333.33 MHz) | **PASS** |
| **4. Fmax Audit** | Inspect scripts/reports, explain mathematical discrepancy, provide separate fields | Documented in `M0_6_FMAX_METHODOLOGY.md`; code traced to `Metrics.tcl` | **PASS** |
| **5. Fair Comparisons** | Provide Comparison A (same-target) and Comparison B (common closed) | Documented in `M0_6_TIMING_COMPARISON.md` | **PASS** |
| **6. Evidence & Manifests** | Archive raw reports/logs and SHA-256 manifests | 25 files in `reports/m0_6/evidence/` + `manifest_hashes.txt` | **PASS** |
| **7. Scope Containment** | No RTL modified; no M1 or Exp07 started | Verified clean repository diffs outside reports and M0.6 configs | **PASS** |

---

## 5. Artifacts and Deliverables

All M0.6 documentation, scripts, and evidence are organized:

1. **Documentation & Reports**:
   - [M0_6_COMPLETION_REPORT.md](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/M0_6_COMPLETION_REPORT.md) — Milestone completion report and exit criteria audit.
   - [M0_6_TIMING_COMPARISON.md](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/M0_6_TIMING_COMPARISON.md) — Comprehensive comparison across 18 physical runs (Comparisons A & B).
   - [M0_6_FMAX_METHODOLOGY.md](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/M0_6_FMAX_METHODOLOGY.md) — In-depth Fmax calculation audit and reporting policy.
   - [M0_6_MASTER_SWEEP.json](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/M0_6_MASTER_SWEEP.json) — Master machine-readable dataset of all 18 runs with disambiguated Fmax fields.
2. **Evidence Archive**:
   - [reports/m0_6/evidence/manifest_hashes.txt](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/evidence/manifest_hashes.txt) — SHA-256 checksums of all 25 evidence artifacts.
   - [reports/m0_6/evidence/m0_6_sweep_summary.json](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/evidence/m0_6_sweep_summary.json) — Structured PPA metrics for the 6 extended runs.
   - 24 raw signoff reports: 6x `*_6_finish.rpt`, 6x `*_6_report.json`, 6x `*_1_2_yosys.v`, 6x `*_5_2_route.log`.
3. **Configuration & Runner Scripts**:
   - [experiments/gcd/m0_6/configs/](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_6/configs/)
   - [experiments/gcd/m0_6/constraints/](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_6/constraints/)
   - [experiments/gcd/m0_6/run_m0_6_matrix.py](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_6/run_m0_6_matrix.py)
   - [experiments/gcd/m0_6/parse_m0_6_results.py](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_6/parse_m0_6_results.py)

---

## 6. Conclusion & Recommendation for M1 / Exp07

With Milestone M0.6 complete, the comparative foundation is fully established:
1. **At Equal Frequency (3.00 ns / 333.33 MHz)**: Decoupling alone provides **-13.8% area** and **-23.2% power** while cutting repair buffers by **-45.5%**.
2. **At Peak Timing-Closed Frequency (2.50 ns / 400 MHz)**: Decoupling enables Control to achieve $400\text{ MHz}$ timing closure ($3,828.67\text{ }\mu m^2$, $2.570\text{ mW}$), a frequency threshold the Baseline cannot reach.
3. **No Unaccounted PPA Advantages**: The physical advantages of output decoupling are completely isolated and understood. Any subsequent evaluation of Exp06 pipelining or Exp07 architectures must be measured against **Baseline Control**, ensuring all reported architectural benefits reflect genuine algorithmic or pipelining innovations rather than output interface buffering artifacts.
