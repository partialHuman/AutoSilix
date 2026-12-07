# AutoSilix M0.6 — Timing & PPA Comparison: Baseline vs. Baseline Control

**Milestone**: M0.6 (Common Timing-Closed PPA Comparison)  
**Date**: November 23, 2026  
**Repository**: `C:\Users\User\Documents\Projects\AutoSilix`  
**Master Sweep Dataset**: [M0_6_MASTER_SWEEP.json](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/M0_6_MASTER_SWEEP.json)  
**Fmax Methodology Reference**: [M0_6_FMAX_METHODOLOGY.md](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/M0_6_FMAX_METHODOLOGY.md)  
**Evidence Directory**: [evidence/](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_6/evidence/)  

---

## 1. Overview & Master Sweep Dataset

To resolve the limitation identified in M0.5 (where no common timing-closed operating point was observed in the $1.10\text{ ns} - 2.70\text{ ns}$ range), the timing sweep was systematically extended to slower clock periods ($2.80\text{ ns}, 2.90\text{ ns}, 3.00\text{ ns}$) using the exact same pinned toolchain, SKY130HD platform, and flow scripts.

This brings the total experimental evidence to **18 complete physical design runs** through routing and signoff extraction:
- **Original Baseline** (`experiments/gcd/baseline/gcd_original.v`): 9 runs ($1.10\text{ ns} - 3.00\text{ ns}$)
- **Baseline Control** (`experiments/gcd/baseline_control/gcd.v`): 9 runs ($1.10\text{ ns} - 3.00\text{ ns}$)

### 1.1 Master Physical-Design Timing Matrix

All runs executed through `make finish` with zero DRC errors:

| Variant | Target Period | Target Freq | Worst Slack (WNS) | Timing Status | Overall Constrained Fmax | Internal Reg-to-Reg Fmax | Stdcell Area ($\mu m^2$) | Repair Buffers | Total Wirelength ($\mu m$) | Total Power (mW) | Source Milestone |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `baseline_3p00` | 3.00 ns | 333.33 MHz | **+0.0125 ns** | **MET** | **334.73 MHz** | 373.95 MHz | 3,958.80 | 112 | 7,056 | 2.497 | M0.6 |
| `control_3p00` | 3.00 ns | 333.33 MHz | **+0.1113 ns** | **MET** | **346.18 MHz** | 346.18 MHz | 3,412.02 | 61 | 6,315 | 1.917 | M0.6 |
| `baseline_2p90` | 2.90 ns | 344.83 MHz | -0.0618 ns | **FAIL** | 337.63 MHz | 380.49 MHz | 4,050.13 | 127 | 7,132 | 2.631 | M0.6 |
| `control_2p90` | 2.90 ns | 344.83 MHz | **+0.0943 ns** | **MET** | **356.42 MHz** | 356.41 MHz | 3,510.87 | 76 | 6,415 | 2.043 | M0.6 |
| `baseline_2p80` | 2.80 ns | 357.14 MHz | -0.0877 ns | **FAIL** | 346.30 MHz | 363.42 MHz | 4,227.80 | 132 | 7,105 | 2.851 | M0.6 |
| `control_2p80` | 2.80 ns | 357.14 MHz | **+0.0588 ns** | **MET** | **364.80 MHz** | 364.80 MHz | 3,553.41 | 79 | 6,540 | 2.194 | M0.6 |
| `baseline_2p70` | 2.70 ns | 370.37 MHz | -0.0153 ns | **FAIL** | 368.28 MHz | 373.78 MHz | 4,339.16 | 142 | 7,384 | 2.965 | M0.5 |
| `control_2p70` | 2.70 ns | 370.37 MHz | **+0.1461 ns** | **MET** | **391.56 MHz** | 391.56 MHz | 3,659.76 | 89 | 6,567 | 2.352 | M0.5 |
| `baseline_2p60` | 2.60 ns | 384.62 MHz | -0.1424 ns | **FAIL** | 364.64 MHz | 388.01 MHz | 4,468.04 | 151 | 7,729 | 3.190 | M0.5 |
| `control_2p60` | 2.60 ns | 384.62 MHz | **+0.0554 ns** | **MET** | **392.99 MHz** | 392.99 MHz | 3,759.86 | 97 | 6,626 | 2.476 | M0.5 |
| `baseline_2p50` | 2.50 ns | 400.00 MHz | -0.1188 ns | **FAIL** | 381.86 MHz | 385.49 MHz | 4,690.75 | 159 | 8,124 | 3.627 | M0.5 |
| `control_2p50` | 2.50 ns | 400.00 MHz | **+0.0227 ns** | **MET** | **403.66 MHz** | 403.66 MHz | 3,828.67 | 104 | 6,772 | 2.570 | M0.5 |
| `baseline_2p40` | 2.40 ns | 416.67 MHz | -0.2537 ns | **FAIL** | 376.83 MHz | 378.77 MHz | 4,799.60 | 169 | 8,626 | 3.858 | M0.5 |
| `control_2p40` | 2.40 ns | 416.67 MHz | -0.0066 ns | **FAIL** | 415.53 MHz | 415.53 MHz | 4,177.76 | 138 | 7,449 | 2.948 | M0.5 |
| `baseline_2p30` | 2.30 ns | 434.78 MHz | -0.3391 ns | **FAIL** | 378.92 MHz | 383.66 MHz | 4,894.69 | 179 | 9,312 | 4.248 | M0.5 |
| `control_2p30` | 2.30 ns | 434.78 MHz | -0.0294 ns | **FAIL** | 429.30 MHz | 429.30 MHz | 4,360.43 | 143 | 7,584 | 3.245 | M0.5 |
| `baseline_1p10` | 1.10 ns | 909.09 MHz | -1.3954 ns | **FAIL** | 400.75 MHz | 400.75 MHz | 5,236.27 | 196 | 10,615 | 9.292 | M0.5 |
| `control_1p10` | 1.10 ns | 909.09 MHz | -1.2062 ns | **FAIL** | 433.62 MHz | 433.62 MHz | 4,757.06 | 177 | 8,021 | 7.227 | M0.5 |

---

## 2. Comparison A: Same Target-Period Comparison

In this comparison, both architectures are contrasted across the common target period sweep.

### 2.1 Summary by Period

| Target Period | Baseline Timing Status | Control Timing Status | Area Delta (Control vs Baseline) | Repair Buffer Savings | Power Delta |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **3.00 ns** | **MET (+12.5 ps)** | **MET (+111.3 ps)** | **-13.8%** | **-51 buffers (-45.5%)** | **-23.2%** |
| **2.90 ns** | FAIL (-61.8 ps) | **MET (+94.3 ps)** | -13.3% | -51 buffers (-40.2%) | -22.3% |
| **2.80 ns** | FAIL (-87.7 ps) | **MET (+58.8 ps)** | -16.0% | -53 buffers (-40.2%) | -23.0% |
| **2.70 ns** | FAIL (-15.3 ps) | **MET (+146.1 ps)** | -15.6% | -53 buffers (-37.3%) | -20.7% |
| **2.60 ns** | FAIL (-142.4 ps) | **MET (+55.4 ps)** | -15.9% | -54 buffers (-35.8%) | -22.4% |
| **2.50 ns** | FAIL (-118.8 ps) | **MET (+22.7 ps)** | -18.4% | -55 buffers (-34.6%) | -29.1% |
| **2.40 ns** | FAIL (-253.7 ps) | FAIL (-6.6 ps) | -13.0% | -31 buffers (-18.3%) | -23.6% |
| **2.30 ns** | FAIL (-339.1 ps) | FAIL (-29.4 ps) | -10.9% | -36 buffers (-20.1%) | -23.6% |
| **1.10 ns** | FAIL (-1395.4 ps)| FAIL (-1206.2 ps)| -9.1% | -19 buffers (-9.7%) | -22.2% |

### 2.2 Key Takeaways from Same-Target Sweep

1. **Baseline Timing Closure Threshold**: Baseline achieves setup timing closure **only at 3.00 ns ($333.33\text{ MHz}$)**, with $\text{WNS} = +0.0125\text{ ns}$ ($+12.5\text{ ps}$). At all periods faster than $3.00\text{ ns}$ ($2.90\text{ ns} - 1.10\text{ ns}$), Baseline fails setup timing.
2. **Control Timing Closure Envelope**: Control closes timing across all periods from **$2.50\text{ ns}$ to $3.00\text{ ns}$** ($400\text{ MHz}$ down to $333\text{ MHz}$) with substantial slack margin ($+22.7\text{ ps}$ to $+146.1\text{ ps}$).
3. **Decoupling Advantage Across All Speeds**: At every single clock period evaluated, Control consumes less power ($-20.7\%$ to $-29.1\%$), uses less area ($-9.1\%$ to $-18.4\%$), and requires significantly fewer timing-repair buffers ($-9.7\%$ to $-45.5\%$).

---

## 3. Comparison B: Common Timing-Closed Comparison

A mathematically rigorous, equal-performance PPA comparison requires both designs to satisfy all signoff timing constraints:
- $\text{WNS} \ge 0\text{ ns}$
- $\text{TNS} = 0\text{ ns}$
- $\text{Setup Violations} = 0$
- $\text{Hold Violations} = 0$
- $\text{DRC Violations} = 0$

Across all 18 runs, there is **exactly one common timing-closed target period**: **3.00 ns (333.33 MHz)**.

Below $3.00\text{ ns}$, no common timing-closed operating point exists because the Original Baseline fails timing at every higher frequency.

### 3.1 Side-by-Side PPA at Common Closed Point (3.00 ns / 333.33 MHz)

| Metric | Original Baseline (`baseline_3p00`) | Baseline Control (`control_3p00`) | Absolute Delta | Percentage Delta |
| :--- | :---: | :---: | :---: | :---: |
| **Target Period** | 3.00 ns | 3.00 ns | 0.00 ns | 0.0% |
| **Target Frequency** | 333.33 MHz | 333.33 MHz | 0.00 MHz | 0.0% |
| **Worst Negative Slack (WNS)** | **+0.0125 ns** | **+0.1113 ns** | +0.0988 ns | **+790% slack margin** |
| **Total Negative Slack (TNS)** | 0.00 ns | 0.00 ns | 0.00 ns | Clean |
| **Setup Violations** | 0 | 0 | 0 | Clean |
| **Overall Constrained $F_{max}$** | **334.73 MHz** | **346.18 MHz** | +11.45 MHz | **+3.4%** |
| **Total Stdcell Area** | 3,958.80 $\mu m^2$ | 3,412.02 $\mu m^2$ | -546.78 $\mu m^2$ | **-13.8%** |
| **Total Standard Cells** | 461 | 410 | -51 | **-11.1%** |
| **Sequential Cells** | 35 | 35 | 0 | 0.0% |
| **Timing Repair Buffers** | 112 | 61 | -51 | **-45.5%** |
| **Repair Buffer Area** | 985.95 $\mu m^2$ | 603.08 $\mu m^2$ | -382.87 $\mu m^2$ | **-38.8%** |
| **Repair Buffer % of Area** | 24.9% | 17.7% | -7.2% pts | — |
| **Routed Wirelength** | 7,056 $\mu m$ | 6,315 $\mu m$ | -741 $\mu m$ | **-10.5%** |
| **Total Power** | 2.4966 mW | 1.9172 mW | -0.5794 mW | **-23.2%** |
| **Internal Power** | 1.6344 mW | 1.2162 mW | -0.4182 mW | **-25.6%** |
| **Switching Power** | 0.8622 mW | 0.7011 mW | -0.1611 mW | **-18.7%** |
| **Leakage Power** | 1.59 nW | 1.00 nW | -0.59 nW | **-37.1%** |
| **DRC Violations** | 0 | 0 | 0 | Clean |

### 3.2 In-Depth Analysis of the Common 3.00 ns Point

1. **Buffer Elimination Drives Area Reduction**:
   - Total cell count drops from 461 to 410 (exactly $-51$ cells).
   - Timing repair buffers drop from 112 to 61 (exactly $-51$ buffers!).
   - In other words, **$100\%$ of the reduced cell count is due to eliminating repair buffers** that Baseline required on its combinational subtractor output cone.
   - Buffer area savings ($382.87\text{ }\mu m^2$) accounts for **$70.0\%$** of the total area reduction ($546.78\text{ }\mu m^2$).
2. **Substantial Power Reduction**:
   - Total power drops by **-23.2%** ($1.917\text{ mW}$ vs $2.497\text{ mW}$).
   - Internal cell power drops by $-25.6\%$ because fewer buffer instances switch each clock cycle, and wirelength is reduced by $741\text{ }\mu m$ ($-10.5\%$).
3. **Slack Headroom Advantage**:
   - While Baseline barely closes timing with $+12.5\text{ ps}$ of slack ($0.4\%$ margin), Control enjoys $+111.3\text{ ps}$ of positive slack ($3.7\%$ margin), providing robust operational margin against process and temperature variations.

---

## 4. Methodological Distinction: 3.00 ns vs. 2.50 ns Comparisons

To prevent confusion in subsequent architectural studies (Exp07 / M1):
- **The Equal-Frequency Common Closed Point is 3.00 ns ($333\text{ MHz}$)**: This is the ONLY frequency at which Baseline and Control can be compared at identical clock frequency with both designs meeting timing signoff.
- **The Peak Timing-Closed Frequency for Control is 2.50 ns ($400\text{ MHz}$)**: At this frequency, Control closes timing ($3,828.67\text{ }\mu m^2$, $2.570\text{ mW}$), but Baseline fails by $-118.8\text{ ps}$.
- **Implication**: Any claim that Exp06 or Exp07 outperforms Baseline must distinguish between:
  1. Operating at a higher frequency than Baseline can ever reach ($400\text{ MHz}$ vs $333\text{ MHz}$, a capability enabled by output decoupling).
  2. Operating with superior PPA at an equal timing-closed frequency ($333\text{ MHz}$).
