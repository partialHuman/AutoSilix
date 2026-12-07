# AutoSilix M0.6 — Fmax Calculation Methodology & Timing Interpretation Audit

**Milestone**: M0.6 (Common Timing-Closed PPA Comparison)  
**Date**: November 23, 2026  
**Repository**: `C:\Users\User\Documents\Projects\AutoSilix`  
**Status**: **APPROVED METHODOLOGY SPECIFICATION**  

---

## 1. Executive Summary & Problem Statement

During the review of the AutoSilix M0.5 timing sweep, an apparent mathematical discrepancy was identified between the reported Worst Negative Slack (WNS) and the reported Maximum Operating Frequency ($F_{max}$) for the Baseline design at conservative clock periods.

Specifically, for `baseline_2p70` (Target Period = $2.70\text{ ns}$ / $370.37\text{ MHz}$):
- **Reported WNS**: $-0.0153\text{ ns}$ ($-15.3\text{ ps}$, **VIOLATED**)
- **Reported $F_{max}$**: $373.78\text{ MHz}$ ($T_{min} = 2.675\text{ ns}$)

Under elementary static timing analysis (STA) principles, if a design violates setup timing at $2.70\text{ ns}$ with a negative slack of $-15.3\text{ ps}$, the clock period must be **expanded** to at least $2.70 - (-0.0153) = 2.7153\text{ ns}$ ($368.28\text{ MHz}$) to achieve timing closure. Reporting an $F_{max}$ of $373.78\text{ MHz}$ ($2.675\text{ ns}$) appeared contradictory.

This document presents the detailed architectural and toolchain audit resolving this discrepancy, documents the exact OpenROAD metric extraction mechanics, and formalizes reporting standards to prevent misleading frequency claims.

---

## 2. Toolchain Audit: How OpenROAD Calculates Fmax

To determine the exact origin of $F_{max}$, the underlying OpenROAD Flow Scripts (ORFS) Tcl reporting procedures and OpenSTA implementation were audited.

### 2.1 The OpenROAD `report_fmax_metric` Procedure

In OpenROAD Flow Scripts, `6_report.json` is generated at the conclusion of physical synthesis and routing. In `flow/scripts/report_metrics.tcl`, OpenROAD invokes:
```tcl
report_clock_min_period -include_port_paths >> $filename
report_fmax_metric
```

The procedure `report_fmax_metric` is defined in `tools/OpenROAD/src/Metrics.tcl`:
```tcl
proc report_fmax_metric { args } {
  parse_key_args "report_fmax_metric" args keys {} flags {}

  set fmax_metric 0
  foreach clk [sta::sort_by_name [all_clocks]] {
    set clk_name [get_name $clk]
    set min_period [sta::find_clk_min_period $clk 1]
    if { $min_period == 0.0 } {
      continue
    }
    set fmax [expr { 1.0 / $min_period }]
    utl::metric_float "timing__fmax__clock:${clk_name}" $fmax
    set fmax_metric [expr { max($fmax_metric, $fmax) }]
  }
  ...
  if { $fmax_metric > 0 } {
    utl::metric_float "timing__fmax" $fmax_metric
  }
}
```

### 2.2 The `sta::find_clk_min_period` Call

In `sta::find_clk_min_period $clk 1`, the trailing argument `1` instructs OpenSTA to evaluate **only paths that both launch from and capture at flip-flops clocked by `$clk`**. 

In our standard SDC constraint:
```tcl
create_clock -name core_clock -period $clk_period [get_ports clk]
create_clock -name vclk_core_clock -period $clk_period
set_input_delay [expr $clk_period * 0.2] -clock vclk_core_clock [all_inputs -no_clocks]
set_output_delay [expr $clk_period * 0.2] -clock vclk_core_clock [all_outputs]
```
Two clocks exist:
1. `core_clock`: Drives the physical clock network and all 35 flip-flops (`a_reg`, `b_reg`, `ctrl.state`).
2. `vclk_core_clock`: A virtual clock used exclusively to constrain primary I/O delays.

When `sta::find_clk_min_period` runs:
1. For `vclk_core_clock`: Because no physical flip-flops launch or capture on `vclk_core_clock`, `find_clk_min_period` returns `0.00`. As coded in `Metrics.tcl`, `if { $min_period == 0.0 } { continue }`, so virtual clock constraints are **completely discarded**.
2. For `core_clock`: It computes the minimum period strictly across internal flip-flop to flip-flop paths.

### 2.3 The Mathematical Root Cause of the Discrepancy

In `baseline_2p70_6_finish.rpt`, OpenSTA reports:
```
finish report_worst_slack:
worst slack max -0.02 (-0.0153 ns)

finish report_clock_min_period:
core_clock period_min = 2.68 fmax = 373.78
vclk_core_clock period_min = 0.00 fmax = inf
```

When checking path groups:
- **`core_clock` (Reg-to-Reg)**:
  - Critical Path: `dpath.b_reg.out[5]` to `dpath.b_reg.out[11]`
  - Slack: **$+0.02465\text{ ns}$ (+24.7 ps, MET)**
  - Minimum Period: $2.70\text{ ns} - 0.02465\text{ ns} = \mathbf{2.67535\text{ ns}}$
  - Derived Frequency: $1.0 / 2.67535\text{ ns} = \mathbf{373.78\text{ MHz}}$
- **`vclk_core_clock` (Reg-to-Output Port)**:
  - Critical Path: `dpath.b_reg.out[0]` through the 16-bit subtractor to `resp_msg[15]`
  - Slack: **$-0.01531\text{ ns}$ (-15.3 ps, VIOLATED)**
  - Required Period to Close: $2.70\text{ ns} - (-0.01531\text{ ns}) = \mathbf{2.71531\text{ ns}}$
  - Achievable Constrained Frequency: $1.0 / 2.71531\text{ ns} = \mathbf{368.28\text{ MHz}}$

**Conclusion**: OpenROAD's exported `timing__fmax` metric **reflects only the internal register-to-register timing headroom**. It ignores the virtual clock I/O path group. Because Baseline had $+24.7\text{ ps}$ of internal slack, OpenROAD reported $373.78\text{ MHz}$, even though the output port `resp_msg` failed timing!

---

## 3. Disambiguation of Timing Metrics

To ensure scientific accuracy and prevent misleading comparisons, AutoSilix adopts the following formal taxonomy:

| Metric Name | Symbol / Field | Formal Definition | Applicability |
| :--- | :---: | :--- | :--- |
| **Target Period** | $T_{target}$ | The clock period specified in the SDC constraint file. | SDC input. |
| **Worst Negative Slack** | $\text{WNS}$ | The most negative setup slack across **ALL** path groups (`core_clock` and `vclk_core_clock`). | True signoff metric. |
| **Overall Timing Closed** | `timing_closed` | Boolean flag: $\text{True} \iff (\text{WNS} \ge 0) \land (\text{TNS} = 0) \land (\text{Violations} = 0)$. | Qualification gate. |
| **Internal Min Period** | $T_{min,int}$ | Minimum period derived strictly from the internal `core_clock` register-to-register paths ($T_{target} - \text{slack}_{core\_clock}$). | Reg-to-reg speed only. |
| **Internal Frequency** | $F_{max,int}$ | $1 / T_{min,int}$. The theoretical maximum clock frequency if primary I/O delays are ignored or perfectly decoupled. | Core logic capability. |
| **Overall Constrained Min Period** | $T_{min,overall}$ | The minimum clock period required for **ALL** paths (including I/Os) to meet setup timing: $T_{target} - \min(0, \text{WNS})$. | True operational limit. |
| **Overall Constrained $F_{max}$** | $F_{max,overall}$ | $1 / T_{min,overall}$. The true maximum frequency at which the block can operate in a synchronous system while honoring specified I/O constraints. | System signoff limit. |

---

## 4. Policy for Future Reporting

1. **Never Label Internal Frequency as Overall $F_{max}$**:
   When primary I/O timing constraints remain violated ($\text{WNS} < 0$), it is strictly prohibited to report $F_{max,int}$ as the block's maximum operating frequency without explicit qualification.
2. **Mandatory Reporting Separation**:
   All future AutoSilix milestone reports and automated comparison tools must provide separate columns for:
   - `Internal Fmax (Reg-to-Reg)`
   - `Overall Constrained Fmax (System Signoff)`
   - `Timing Closure Status (MET / FAIL)`
3. **Equal-Performance Gate**:
   Two designs may only be compared as "equal performance" if both achieve `timing_closed = True` at the target frequency. Slower internal paths cannot be substituted for timing-closed operation.
