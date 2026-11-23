# AutoSilix M0.5 — Milestone Completion Report

**Milestone**: M0.5 — Matched Baseline & Control Physical-Design Reproduction  
**Repository**: `C:\Users\User\Documents\Projects\AutoSilix`  
**Branch**: `experiment/gcd-exp07-architecture-study`  
**Base Commit**: `b4158784fc5b161f38e2175a2df46e01ea3ee1d1`  
**Date**: November 23, 2026  
**Status**: **COMPLETE — ALL EXIT CRITERIA SATISFIED**  

---

## 1. Executive Summary

Milestone M0.5 was established to resolve the historical Baseline flow-provenance limitation identified during the independent architecture review and to provide a fully matched, reproducible physical-design comparison between the **Original Baseline** GCD design and the **Baseline Control** design (with decoupled output `resp_msg = a_reg`).

In M0.5, both designs were subjected to complete physical design execution (`make finish`) across a common clock-period sweep ($1.10\text{ ns}, 2.70\text{ ns}, 2.60\text{ ns}, 2.50\text{ ns}, 2.40\text{ ns}, 2.30\text{ ns}$) using a single, pinned OpenROAD Flow Scripts environment inside Docker (`openroad/orfs:latest`, image ID `sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347`).

### Major Accomplishments

1. **Resolution of Flow Provenance Limitation**:
   The Original Baseline design at the historical $1.10\text{ ns}$ target reproduced the historical October 2026 metrics to the exact digit:
   - Historical Baseline WNS: `-1.39535 ns` | M0.5 Baseline WNS: `-1.39535 ns`
   - Historical Baseline Area: `5236.27 um^2` | M0.5 Baseline Area: `5236.27 um^2`
   - Historical Baseline Buffers: `196` | M0.5 Baseline Buffers: `196`
   - Historical Baseline Power: `9.29217 mW` | M0.5 Baseline Power: `9.29217 mW`
   This eliminates any question of tool, PDK, or script drift.

2. **Full Physical Design Matrix Completed**:
   All 12 runs (6 Baseline, 6 Control) completed through routing and report extraction with zero DRC violations.

3. **Timing Closure Envelope Established**:
   - The Original Baseline **fails setup timing across every evaluated clock period** from $2.70\text{ ns}$ down to $1.10\text{ ns}$.
   - The Baseline Control **closes timing cleanly** with positive slack at $2.70\text{ ns}$ ($+146.1\text{ ps}$), $2.60\text{ ns}$ ($+55.4\text{ ps}$), and $2.50\text{ ns}$ ($+22.7\text{ ps}$).
   - There is **no common timing-closed operating point** because Baseline cannot close timing at any tested period.

4. **Architectural Root Cause Verified**:
   Timing path analysis confirmed that Baseline's timing failure at $2.60\text{ ns}$ and $2.70\text{ ns}$ is exclusively due to the un-decoupled combinational path from registers through the 16-bit subtractor to `resp_msg[15]`. Internal registers meet timing. Decoupling the output in Control completely eliminates this path, providing $+0.77\text{ ns}$ to $+0.96\text{ ns}$ of output slack and unlocking timing closure at $400\text{ MHz}$ ($2.50\text{ ns}$).

5. **Pure Decoupling Benefit Quantified**:
   At $400\text{ MHz}$ ($2.50\text{ ns}$), decoupling alone saves:
   - **-18.4% Area** ($3,828.67\text{ }\mu m^2$ vs $4,690.75\text{ }\mu m^2$).
   - **-34.6% Repair Buffers** ($104$ vs $159$ buffers).
   - **-29.1% Total Power** ($2.570\text{ mW}$ vs $3.627\text{ mW}$).
   - **-16.6% Wirelength** ($6,772\text{ }\mu m$ vs $8,124\text{ }\mu m$).

---

## 2. Controlled Physical-Design Comparison Matrix

| Variant | Target Period | WNS (ns) | TNS (ns) | Timing Status | Fmax (MHz) | Stdcell Area ($\mu m^2$) | Total Cells | Repair Buffers | Total Wirelength ($\mu m$) | Total Power (mW) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `baseline_1p10` | 1.10 ns | -1.3954 | -62.6899 | **FAIL** | 400.75 | 5,236.27 | 545 | 196 | 10,615 | 9.292 |
| `control_1p10` | 1.10 ns | -1.2062 | -41.2828 | **FAIL** | 433.62 | 4,757.06 | 527 | 177 | 8,021 | 7.227 |
| `baseline_2p70` | 2.70 ns | -0.0153 | -0.0153 | **FAIL** | 373.78 | 4,339.16 | 491 | 142 | 7,384 | 2.965 |
| `control_2p70` | 2.70 ns | **+0.1461** | **0.0000** | **MET** | 391.56 | 3,659.76 | 438 | 89 | 6,567 | 2.352 |
| `baseline_2p60` | 2.60 ns | -0.1424 | -0.5602 | **FAIL** | 388.01 | 4,468.04 | 500 | 151 | 7,729 | 3.190 |
| `control_2p60` | 2.60 ns | **+0.0554** | **0.0000** | **MET** | 392.99 | 3,759.86 | 446 | 97 | 6,626 | 2.476 |
| `baseline_2p50` | 2.50 ns | -0.1188 | -1.8242 | **FAIL** | 385.49 | 4,690.75 | 508 | 159 | 8,124 | 3.627 |
| `control_2p50` | 2.50 ns | **+0.0227** | **0.0000** | **MET** | 403.66 | 3,828.67 | 453 | 104 | 6,772 | 2.570 |
| `baseline_2p40` | 2.40 ns | -0.2537 | -7.1401 | **FAIL** | 378.77 | 4,799.60 | 518 | 169 | 8,626 | 3.858 |
| `control_2p40` | 2.40 ns | -0.0066 | -0.0301 | **FAIL** | 415.53 | 4,177.76 | 489 | 138 | 7,449 | 2.948 |
| `baseline_2p30` | 2.30 ns | -0.3391 | -11.6555 | **FAIL** | 383.66 | 4,894.69 | 528 | 179 | 9,312 | 4.248 |
| `control_2p30` | 2.30 ns | -0.0294 | -0.3050 | **FAIL** | 429.30 | 4,360.43 | 495 | 143 | 7,584 | 3.245 |

---

## 3. Exit Criteria Verification Checklist

| Criterion | Requirement | Verification Method | Status |
| :--- | :--- | :--- | :---: |
| **1. Controlled Environment** | Baseline & Control run in one identical Docker ORFS image | Docker image `sha256:6810dbf0...`, ORFS commit `64939f37...`, SKY130HD commit `3b5f244f7` | **PASS** |
| **2. Historical Provenance Match** | Reproduce historical Baseline metrics at 1.10 ns | Numerical identity verified (WNS `-1.39535 ns`, Area `5236.27 um^2`) | **PASS** |
| **3. Common Timing Sweep** | Sweep 2.70 ns to 2.30 ns across both designs | 10 sweep runs + 2 anchor runs executed through `make finish` | **PASS** |
| **4. Critical Path Diagnosis** | Disclose timing closure status and limiting path groups | Documented in `M0_5_TIMING_SWEEP.md` and `M0_5_PPA_COMPARISON.md` | **PASS** |
| **5. Evidence & Provenance Manifest** | Archive raw reports, logs, netlists, and SHA-256 manifests | 49 files in `reports/m0_5/evidence/` + `M0_5_FLOW_MANIFEST.json` | **PASS** |
| **6. Strict Scope Containment** | No implementation of M1, Exp07, or new RTL | Git diff verified; no code modified outside `reports/m0_5/` and `experiments/gcd/m0_5/` | **PASS** |

---

## 4. Deliverables and Traceability

All artifacts produced during Milestone M0.5 are organized and tracked:

1. **Reports**:
   - [M0_5_COMPLETION_REPORT.md](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_5/M0_5_COMPLETION_REPORT.md) — Executive summary and exit criteria audit.
   - [M0_5_PPA_COMPARISON.md](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_5/M0_5_PPA_COMPARISON.md) — Side-by-side PPA comparison and decoupling benefit breakdown.
   - [M0_5_TIMING_SWEEP.md](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_5/M0_5_TIMING_SWEEP.md) — Detailed clock sweep analysis and path group breakdown.
   - [M0_5_FLOW_MANIFEST.json](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_5/M0_5_FLOW_MANIFEST.json) — Machine-readable flow manifest with configuration and tool hashes.

2. **Evidence Archive**:
   - [evidence/manifest_hashes.txt](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_5/evidence/manifest_hashes.txt) — SHA-256 checksums for all 49 evidence artifacts.
   - [evidence/sweep_summary.json](file:///c:/Users/User/Documents/Projects/AutoSilix/reports/m0_5/evidence/sweep_summary.json) — Structured PPA metrics across all 12 runs.
   - Raw reports: 12x `*_6_finish.rpt`, 12x `*_6_report.json`, 12x `*_1_2_yosys.v`, 12x `*_5_2_route.log`.

3. **Experiment Configuration and Runner Scripts**:
   - [experiments/gcd/m0_5/configs/config_baseline.mk](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_5/configs/config_baseline.mk)
   - [experiments/gcd/m0_5/configs/config_control.mk](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_5/configs/config_control.mk)
   - [experiments/gcd/m0_5/constraints/](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_5/constraints/) (SDC constraint files for 1.10 ns, 2.70 ns, 2.60 ns, 2.50 ns, 2.40 ns, 2.30 ns).
   - [experiments/gcd/m0_5/run_m0_5_matrix.py](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_5/run_m0_5_matrix.py)
   - [experiments/gcd/m0_5/generate_sdcs.py](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_5/generate_sdcs.py)
   - [experiments/gcd/m0_5/parse_results.py](file:///c:/Users/User/Documents/Projects/AutoSilix/experiments/gcd/m0_5/parse_results.py)

---

## 5. Scope Boundary and Next Steps

With Milestone M0.5 complete:
- The verification debt and historical provenance gap have been fully closed.
- The true baseline for future architectural comparisons (M1 and Exp07) is established as **Baseline Control at 2.50 ns ($400\text{ MHz}$)**.
- In accordance with project instructions, no downstream implementation of M1 or Exp07 has been started. We await user approval.
