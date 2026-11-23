# AutoSilix M0 — Flow Provenance and Reproducibility Record
## Exact Toolchain Pinning, Container Digest, and Flow Configuration Recovery

**Repository:** `AutoSilix` (`partialHuman/AutoSilix`)  
**Development Branch:** `experiment/gcd-exp07-architecture-study`  
**Milestone:** M0 (Verification Debt Closure & Baseline Control Experiment)  
**Date:** 2026-11-23  

---

## 1. Overview

To guarantee scientific rigor and deterministic reproduction across all future experiments, Milestone M0 pinned and recorded the exact tool versions, container image hashes, repository commit states, and flow configuration parameters used across verification and physical design.

---

## 2. Pinned Toolchain and Execution Environment

### 2.1 Host Simulation and Scripting Environment
- **Operating System:** Windows 11 Pro (x86_64)
- **Shell:** PowerShell 7 / Windows PowerShell
- **Verilog Simulator:** Icarus Verilog (`iverilog`) version `14.0 (devel) (s20260301-664-g9cfecc9c9-dirty)`
  - Binary path: `C:\Users\User\scoop\apps\oss-cad-suite-nightly\current\bin\iverilog.exe`
  - VVP runtime: `Icarus Verilog VVP runtime version 14.0 (devel)` (`vvp.exe`)
- **Python Environment:** Python 3.14.0 (`python.exe` on Windows PATH)

### 2.2 Linux Auxiliary Environment (WSL2)
- **Distribution:** Ubuntu 26.04.1 LTS on WSL2 (Kernel 6.6.x)
- **C Compiler:** GCC `15.2.0` (`/usr/bin/gcc`)
- **Flags Used:** `-O3 -Wall`

### 2.3 Physical Design Container Flow (Docker)
- **Docker Engine:** Docker version `29.9.1` (build `06e5792`)
- **Image Repository:** `openroad/orfs`
- **Image Tag:** `latest`
- **Image ID:** `sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347`
- **RepoDigests:** `openroad/orfs@sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347`
- **Yosys Synthesis:** `Yosys 0.68+post (git sha1 UNKNOWN, Release, GNU g++ 15.2.0)`
- **OpenROAD:** `OpenROAD unknown` (BSD-3 license, `-GPU +GUI -Python`)
- **ORFS Reference Repository:** `eda/OpenROAD-flow-scripts` (Git commit `64939f3717ad7c694199ba04cb98924b98022868`)

---

## 3. Exp06 Configuration Provenance Recovery

### 3.1 Clarification on Exp06 `config.mk`
During the independent architecture review, it was noted that `experiments/gcd/exp06/config.mk` was absent from git tracking. Investigation reveals:
1. In the initial project structure, experiments executed the ORFS flow by either:
   - Setting environment variables dynamically during `make` execution (`make DESIGN_CONFIG=...`), or
   - Inheriting the platform default template at `eda/OpenROAD-flow-scripts/flow/designs/sky130hd/gcd/config.mk`.
2. As a result, the physical run was completed inside `experiments/gcd/exp06/orfs_work/`, leaving all generated configuration and log files intact while `config.mk` remained untracked.

### 3.2 Reconstruction of Exact Flow Parameters
The exact flow parameters were reconstructed and verified directly from the generated stage artifacts in `experiments/gcd/exp06/orfs_work/`:
- **`DESIGN_NAME`:** `gcd_exp06` (top module `gcd`)
- **`PLATFORM`:** `sky130hd`
- **`VERILOG_FILES`:** `$(DESIGN_HOME)/gcd.v`
- **`SDC_FILE`:** `$(DESIGN_HOME)/constraint.sdc` (defining `create_clock -name core_clock -period 1.10 [get_ports clk]`)
- **`CORE_UTILIZATION`:** `35` (verified in `2_1_floorplan.json`: `core_utilization = 35.0`)
- **`CORE_ASPECT_RATIO`:** `1.0` (verified in `2_1_floorplan.json`: core dimensions $72.0 \mu m \times 72.0 \mu m$)
- **`CORE_MARGIN`:** `2` (die width $80.02 \mu m$, die height $80.05 \mu m$)

### 3.3 Explicit Configuration File for Baseline Control
To avoid any ambiguity moving forward, an explicit, self-contained `config.mk` was created and committed directly inside `experiments/gcd/baseline_control/config.mk`:
```makefile
export DESIGN_NAME = gcd
export PLATFORM    = sky130hd

export VERILOG_FILES = $(DESIGN_HOME)/gcd.v
export SDC_FILE      = $(DESIGN_HOME)/constraint.sdc

export CLOCK_PERIOD ?= 1.10
export CORE_UTILIZATION ?= 35
export CORE_ASPECT_RATIO ?= 1.0
export CORE_MARGIN ?= 2

include $(FLOW_HOME)/designs/$(PLATFORM)/$(DESIGN_NAME)/config.mk
```

---

## 4. Evidence and File SHA-256 Registry

All files generated and verified during M0 are cataloged below with exact SHA-256 hashes (matching `reports/m0/evidence/netlist_hashes.txt`):

### 4.1 Design RTL & Synthesized Netlists
| File Path | Description | File Size | SHA-256 Checksum |
|:---|:---|:---:|:---|
| `experiments/gcd/baseline/gcd_original.v` | Original Baseline RTL (`resp_msg = sub$out`) | 19,545 B | `7330ee37a6d4f8ab6ad4b5829a35a347c996ac32e1cfcd052352ecff2705eb91` |
| `experiments/gcd/baseline_control/gcd.v` | Baseline Control RTL (`resp_msg = a_reg$out`) | 18,790 B | `a691cbaf70e61f84a80fe0f1453606e960bf4d1ed411d2d06f928e767690e0f5` |
| `experiments/gcd/exp06/gcd.v` | Exp06 2-Stage Split RTL | 6,806 B | `660844db60b5722005fce0e9947a8d90369dc018bc4ee21834f08fb88373551e` |
| `experiments/gcd/baseline/orfs_work/results/sky130hd/gcd/base/1_2_yosys.v` | Baseline Synthesized Netlist | 65,749 B | `b78ca1765d491b55246cade03476920c5d6ebd03bd0a145d1e504ea28a9c5280` |
| `experiments/gcd/baseline_control/orfs_work/results/sky130hd/gcd/base/1_2_yosys.v` | Baseline Control Synthesized Netlist | 68,701 B | `983dee88419ff600de8f4cf6e20d7397a1a396212a8160356f97fa401c0c2e58` |
| `experiments/gcd/exp06/orfs_work/results/sky130hd/gcd_exp06/base/1_2_yosys.v` | Exp06 Synthesized Netlist | 66,552 B | `8d3ed9444646202135c1229e5df3093a18992edbaae911bcb0c49a732a473ec5` |

### 4.2 M0 Verification Evidence Directory (`reports/m0/evidence/`)
| Evidence File | Size | Role / Contents |
|:---|:---:|:---|
| `tb_gcd_baseline.log` | 247 B | Icarus Verilog execution of `tb_gcd.v` on Baseline RTL (5/5 PASS) |
| `tb_gcd_control.log` | 247 B | Icarus Verilog execution of `tb_gcd.v` on Control RTL (5/5 PASS) |
| `tb_gcd_extended_baseline.log` | 1,529 B | Icarus Verilog execution of `tb_gcd_extended.v` on Baseline (26/26 PASS) |
| `tb_gcd_extended_control.log` | 1,529 B | Icarus Verilog execution of `tb_gcd_extended.v` on Control (26/26 PASS) |
| `tb_gcd_exp06.log` | 709 B | Icarus Verilog execution of `tb_gcd_exp06.v` on Exp06 RTL (ALL PASS) |
| `exp06_python_verify.log` | 565 B | Python cycle model simulation of Exp06 (13.08M cycles, ALL PASS) |
| `exp06_exhaustive_c.log` | 171 B | Exhaustive 32-bit C arithmetic verification ($2^{32}$ pairs, 0 errors) |
| `exp06_gate_level_c.log` | 739 B | C gate-level netlist simulation (51.96M cycles, ALL PASS) |
| `baseline_vs_control_rtl.diff` | 576 B | Isolated 1-line RTL difference between Baseline and Control |
| `netlist_hashes.txt` | 886 B | SHA-256 hash registry for all RTL and gate-level netlists |
| `tool_versions.txt` | 5,505 B | Pinned versions of host tools, WSL GCC, Docker, Yosys, and OpenROAD |
| `baseline_6_finish.rpt` | 36,801 B | Signoff STA and physical design report for Baseline |
| `baseline_6_report.json` | 3,763 B | Machine-readable metrics dictionary for Baseline |
| `control_6_finish.rpt` | 32,402 B | Signoff STA and physical design report for Baseline Control |
| `control_6_report.json` | 3,556 B | Machine-readable metrics dictionary for Baseline Control |

---

## 5. Reproduction Procedures

### 5.1 Reproducing Verilog Testbenches
From the repository root (in PowerShell with Icarus Verilog in PATH):
```powershell
# 1. Baseline
iverilog -o sim_b.vvp tests/rtl/tb_gcd.v experiments/gcd/baseline/gcd_original.v
vvp sim_b.vvp

# 2. Baseline Extended Corner Cases
iverilog -o sim_eb.vvp tests/rtl/tb_gcd_extended.v experiments/gcd/baseline/gcd_original.v
vvp sim_eb.vvp

# 3. Control Extended Corner Cases
iverilog -o sim_ec.vvp tests/rtl/tb_gcd_extended.v experiments/gcd/baseline_control/gcd.v
vvp sim_ec.vvp

# 4. Exp06 Comprehensive Verification
iverilog -o sim_exp06.vvp experiments/gcd/exp06/tb_gcd_exp06.v experiments/gcd/exp06/gcd.v
vvp sim_exp06.vvp
```

### 5.2 Reproducing Software & Gate-Level Models
```bash
# Python Cycle Model
python experiments/gcd/exp06/verify_exp06.py

# C Exhaustive Arithmetic Verifier (in WSL/Linux)
cd experiments/gcd/exp06/verification
gcc -O3 exhaustive_split_sub.c -o exhaustive_split_sub
./exhaustive_split_sub

# C Gate-Level Netlist Model (in WSL/Linux)
python3 gen_netlist_model.py ../orfs_work/results/sky130hd/gcd_exp06/base/1_2_yosys.v netlist_model.h
gcc -O3 -I. gate_level_tb.c -o gate_level_tb
./gate_level_tb
```

### 5.3 Reproducing Physical Design Flow in Docker
```powershell
docker run --rm `
  -v "C:\Users\User\Documents\Projects\AutoSilix\eda\OpenROAD-flow-scripts:/OpenROAD-flow-scripts" `
  -v "C:\Users\User\Documents\Projects\AutoSilix\experiments\gcd\baseline_control\orfs_work:/work" `
  -w /OpenROAD-flow-scripts/flow `
  openroad/orfs:latest `
  make DESIGN_CONFIG=/work/config.mk WORK_HOME=/work finish
```
