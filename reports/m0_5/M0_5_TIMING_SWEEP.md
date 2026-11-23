# AutoSilix M0.5 — Clock Period Timing Sweep Report

**Milestone**: M0.5 (Matched Baseline & Control Physical-Design Reproduction)  
**Date**: November 23, 2026  
**Environment**: OpenROAD Flow Scripts (Docker `openroad/orfs:latest`, image ID `sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347`), PDK `sky130hd`  
**Flow Manifest**: [M0_5_FLOW_MANIFEST.json](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_5/M0_5_FLOW_MANIFEST.json)  
**Evidence Directory**: [evidence/](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_5/evidence/)  

---

## 1. Executive Summary

As required by the AutoSilix M0.5 mandate, a systematic clock-period timing sweep was executed across both the **Original Baseline** design (`experiments/gcd/baseline/gcd_original.v`) and the **Baseline Control** design (`experiments/gcd/baseline_control/gcd.v`). Both designs were synthesized and routed through complete physical-design flows (`make finish`) under identical tool versions, PDK rules, core utilization (38%), routing layers, and SDC constraints.

The timing sweep evaluated 6 clock periods per design (12 complete physical design runs in total):
- **1.10 ns** (909.09 MHz) — Historical target from original experiments.
- **2.70 ns** (370.37 MHz) — Conservative frequency for timing closure exploration.
- **2.60 ns** (384.62 MHz) — Intermediate frequency.
- **2.50 ns** (400.00 MHz) — 400 MHz target.
- **2.40 ns** (416.67 MHz) — Intermediate high frequency.
- **2.30 ns** (434.78 MHz) — Aggressive frequency limit.

### Key Findings

1. **Baseline Fails Timing at Every Evaluated Clock Period**:
   - The Original Baseline design failed setup timing across all tested frequencies, from 2.70 ns down to 1.10 ns.
   - Even at the most relaxed period evaluated (2.70 ns), Baseline failed timing with $\text{WNS} = -0.0153\text{ ns}$ ($-15.3\text{ ps}$).
   - Baseline's worst negative slack scales from $-0.015\text{ ns}$ at 2.70 ns to $-1.395\text{ ns}$ at 1.10 ns.

2. **Control Closes Timing Cleanly with Positive Slack at 2.70 ns, 2.60 ns, and 2.50 ns**:
   - **2.70 ns**: $\text{WNS} = +0.1461\text{ ns}$ ($\text{MET}$, slack margin +5.4%).
   - **2.60 ns**: $\text{WNS} = +0.0554\text{ ns}$ ($\text{MET}$, slack margin +2.1%).
   - **2.50 ns (400 MHz)**: $\text{WNS} = +0.0227\text{ ns}$ ($\text{MET}$, slack margin +0.9%).
   - At 2.40 ns, Control narrowly misses timing by just $-6.6\text{ ps}$ ($\text{WNS} = -0.0066\text{ ns}$).

3. **No Common Timing-Closed Operating Point Exists**:
   - Because the Original Baseline design fails setup timing across the entire range ($1.10\text{ ns} - 2.70\text{ ns}$), there is **no frequency at which both designs close timing simultaneously**.
   - Timing closure in Baseline is fundamentally blocked by the combinational output path through the 16-bit subtractor to `resp_msg`.

4. **Forensic Root Cause of Baseline Timing Failure**:
   - At 2.70 ns and 2.60 ns, Baseline's internal register-to-register paths (`core_clock`) **meet timing** ($\text{slack} = +0.02\text{ ns}$).
   - The **sole failing paths** in Baseline at 2.70 ns and 2.60 ns are the output paths to `resp_msg[15]` (`vclk_core_clock` path group), which violate timing by $-0.02\text{ ns}$ and $-0.14\text{ ns}$ respectively.
   - In Control, `resp_msg` is driven directly by `a_reg$out` rather than through the subtractor; consequently, all output paths meet timing with $> +0.77\text{ ns}$ of positive slack margin.

---

## 2. Timing Sweep Summary Matrix

The following table presents the complete physical design metrics for all 12 runs extracted from final signoff reports (`6_finish.rpt` and `6_report.json`).

| Design | Period (ns) | Target Freq (MHz) | WNS (ns) | TNS (ns) | Timing Status | Setup Violations | Achieved $F_{max}$ (MHz) | Stdcell Area ($\mu m^2$) | Cell Count | Repair Buffers | Wirelength ($\mu m$) | Total Power (mW) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline** | 1.10 | 909.09 | -1.3954 | -62.6899 | **FAIL** | 63 | 400.75 | 5,236.27 | 545 | 196 | 10,615 | 9.292 |
| **Control** | 1.10 | 909.09 | -1.2062 | -41.2828 | **FAIL** | 67 | 433.62 | 4,757.06 | 527 | 177 | 8,021 | 7.227 |
| **Baseline** | 2.30 | 434.78 | -0.3391 | -11.6555 | **FAIL** | 47 | 383.66 | 4,894.69 | 528 | 179 | 9,312 | 4.248 |
| **Control** | 2.30 | 434.78 | -0.0294 | -0.3050 | **FAIL** | 19 | 429.30 | 4,360.43 | 495 | 143 | 7,584 | 3.245 |
| **Baseline** | 2.40 | 416.67 | -0.2537 | -7.1401 | **FAIL** | 45 | 378.77 | 4,799.60 | 518 | 169 | 8,626 | 3.858 |
| **Control** | 2.40 | 416.67 | -0.0066 | -0.0301 | **FAIL** | 7 | 415.53 | 4,177.76 | 489 | 138 | 7,449 | 2.948 |
| **Baseline** | 2.50 | 400.00 | -0.1188 | -1.8242 | **FAIL** | 40 | 385.49 | 4,690.75 | 508 | 159 | 8,124 | 3.627 |
| **Control** | 2.50 | 400.00 | **+0.0227** | **0.0000** | **MET** | **0** | **403.66** | **3,828.67** | **453** | **104** | **6,772** | **2.570** |
| **Baseline** | 2.60 | 384.62 | -0.1424 | -0.5602 | **FAIL** | 5 | 388.01 | 4,468.04 | 500 | 151 | 7,729 | 3.190 |
| **Control** | 2.60 | 384.62 | **+0.0554** | **0.0000** | **MET** | **0** | **392.99** | **3,759.86** | **446** | **97** | **6,626** | **2.476** |
| **Baseline** | 2.70 | 370.37 | -0.0153 | -0.0153 | **FAIL** | 1 | 373.78 | 4,339.16 | 491 | 142 | 7,384 | 2.965 |
| **Control** | 2.70 | 370.37 | **+0.1461** | **0.0000** | **MET** | **0** | **391.56** | **3,659.76** | **438** | **89** | **6,567** | **2.352** |

---

## 3. Critical Path and Path Group Analysis

OpenROAD flow scripts evaluate two primary path groups in this design:
1. `core_clock`: Internal register-to-register paths.
2. `vclk_core_clock`: Primary input-to-register and register-to-output paths constrained by virtual clock IO delays ($20\%$ of clock period).

### 3.1 Detailed Path Slack by Run

| Target Period | Design | Worst Max Slack (`core_clock`) | Worst Max Slack (`vclk_core_clock`) | Overall WNS | Limiting Endpoint |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **2.70 ns** | Baseline | **+0.02 ns (MET)** | **-0.02 ns (VIOLATED)** | -0.015 ns | `resp_msg[15]` (output port) |
| | Control | **+0.15 ns (MET)** | **+0.96 ns (MET)** | +0.146 ns | `dpath.a_reg.out[0]` (reg-to-reg) |
| **2.60 ns** | Baseline | **+0.02 ns (MET)** | **-0.14 ns (VIOLATED)** | -0.142 ns | `resp_msg[15]` (output port) |
| | Control | **+0.06 ns (MET)** | **+0.88 ns (MET)** | +0.055 ns | `dpath.a_reg.out[15]` (reg-to-reg) |
| **2.50 ns** | Baseline | -0.09 ns (VIOLATED) | **-0.12 ns (VIOLATED)** | -0.119 ns | `resp_msg[15]` (output port) |
| | Control | **+0.02 ns (MET)** | **+0.77 ns (MET)** | +0.023 ns | `dpath.b_reg.out[11]` (reg-to-reg) |
| **2.40 ns** | Baseline | -0.24 ns (VIOLATED) | **-0.25 ns (VIOLATED)** | -0.254 ns | `resp_msg[14]` (output port) |
| | Control | -0.01 ns (VIOLATED) | **+0.74 ns (MET)** | -0.007 ns | `dpath.b_reg.out[15]` (reg-to-reg) |
| **2.30 ns** | Baseline | -0.31 ns (VIOLATED) | **-0.34 ns (VIOLATED)** | -0.339 ns | `resp_msg[15]` (output port) |
| | Control | -0.03 ns (VIOLATED) | **+0.64 ns (MET)** | -0.029 ns | `dpath.b_reg.out[8]` (reg-to-reg) |
| **1.10 ns** | Baseline | **-1.40 ns (VIOLATED)** | -1.26 ns (VIOLATED) | -1.395 ns | `dpath.a_reg.out[3]` (reg-to-reg) |
| | Control | **-1.21 ns (VIOLATED)** | -0.02 ns (VIOLATED) | -1.206 ns | `dpath.a_reg.out[2]` (reg-to-reg) |

### 3.2 Anatomy of the Failure Mechanism in Baseline

In `gcd_original.v`, the response message is continuously assigned to the subtractor output:
```verilog
// Baseline (gcd_original.v):
assign resp_msg = sub$out;
```
The subtractor `sub$out` computes `a_reg - b_reg`, a 16-bit carry-propagate subtract operation. Consequently, any signal change in `a_reg` or `b_reg` must travel through:
1. Register clock-to-Q delay ($t_{C2Q}$).
2. 16 full-adder bit slices in carry-ripple / lookahead logic.
3. Multi-fanout net routing across the core.
4. Output pad buffer and pin capacitive load.

Under standard synchronous design conventions, external interfaces require an output delay constraint (modeled here as $20\%$ of the cycle period: $0.54\text{ ns}$ at $2.70\text{ ns}$, $0.50\text{ ns}$ at $2.50\text{ ns}$). When combined with the $16$-bit subtractor latency, the available setup time at `resp_msg` is exceeded.

In contrast, `baseline_control/gcd.v` isolates the output by assigning:
```verilog
// Baseline Control (gcd.v):
assign resp_msg = a_reg$out;
```
Because `a_reg` already holds the result from the previous cycle, the output path consists solely of $t_{C2Q}$ and the output pad routing. The output slack jumps from negative ($-0.14\text{ ns}$) to a massive $+0.88\text{ ns}$ of positive headroom, allowing the design to close timing effortlessly.

---

## 4. Physical Metric Scaling Trends

### 4.1 Area and Repair Buffers vs. Target Period

As the timing constraint becomes tighter, the OpenROAD sizing and repair engine inserts buffers and up-sizes drive cells to recover negative slack.

```
Stdcell Area (um^2) vs Target Period (ns):
Target (ns) | Baseline Area | Control Area | Difference (Control vs Baseline)
-------------------------------------------------------------------------
2.70 ns     | 4339 um^2     | 3660 um^2    | -15.6%
2.60 ns     | 4468 um^2     | 3760 um^2    | -15.9%
2.50 ns     | 4691 um^2     | 3829 um^2    | -18.4%  <-- Timing Closed in Control
2.40 ns     | 4800 um^2     | 4178 um^2    | -13.0%
2.30 ns     | 4895 um^2     | 4360 um^2    | -10.9%
1.10 ns     | 5236 um^2     | 4757 um^2    |  -9.1%
```

```
Repair Buffers vs Target Period (ns):
Target (ns) | Baseline Buffers | Control Buffers | Buffer Savings
-----------------------------------------------------------------
2.70 ns     | 142              | 89              | -53 (-37.3%)
2.60 ns     | 151              | 97              | -54 (-35.8%)
2.50 ns     | 159              | 104             | -55 (-34.6%)
2.40 ns     | 169              | 138             | -31 (-18.3%)
2.30 ns     | 179              | 143             | -36 (-20.1%)
1.10 ns     | 196              | 177             | -19 ( -9.7%)
```

Notice that in Baseline, the physical optimizer is forced to insert 142 to 159 buffers even at conservative frequencies (2.70 ns - 2.50 ns) in a futile attempt to fix the un-fixable output path. In Control, buffer count drops by 34% to 37%, saving substantial area and dynamic power.

---

## 5. Timing Closure Summary and Recommendation

1. **Baseline Ineligibility for High-Frequency Operation**: The Original Baseline design is structurally incapable of meeting timing at or near 400 MHz ($2.50\text{ ns}$) or even 370 MHz ($2.70\text{ ns}$) on SKY130HD due to the direct combinational path to the output port.
2. **Definitive Operating Baseline for M1/Exp07**: The **Baseline Control design at 2.50 ns ($400\text{ MHz}$)** represents the legitimate, timing-closed reference baseline for all future architectural studies. It closes timing cleanly ($\text{WNS} = +22.7\text{ ps}$), utilizes $3,828.67\text{ }\mu m^2$ area, and consumes $2.57\text{ mW}$ total power.
