# AutoSilix M0 — Flow Provenance and Reproducibility Record
## Exact Toolchain Versions, Container Digests, Configuration Hashes, and Provenance Disclosures

**Repository:** `AutoSilix` (`partialHuman/AutoSilix`)
**Development Branch:** `experiment/gcd-exp07-architecture-study`
**Milestone:** M0 (Verification Debt Closure & Baseline Control Experiment)
**Audit Date:** 2026-11-23

---

## 1. Overview and Provenance Classification

To ensure complete scientific integrity, this document classifies all configuration inputs and execution environments according to their provenance:
- **VERIFIED & PINNED:** Pinned from live execution in the current environment with exact tool output or container inspection.
- **RECONSTRUCTED:** Reconstructed from repository template files, generated stage artifacts, or git commit history.
- **UNAVAILABLE:** Missing historical records that cannot be recovered with cryptographic certainty.

---

## 2. Toolchain and Execution Environment Matrix

| Component | Baseline Control (2026-11-23) | Original Baseline (2026-10-26) | Provenance Status |
|:---|:---|:---|:---:|
| **Host OS** | Windows 11 Pro (x86_64), PowerShell 7 | Windows 11 Pro | Reconstructed |
| **Icarus Verilog** | `14.0 (devel) (s20260301-664-g9cfecc9c9-dirty)` | Not executed in original baseline | **VERIFIED & PINNED** |
| **Python** | `Python 3.14.0` | Python 3.x | **VERIFIED & PINNED** |
| **WSL GCC** | `GCC 15.2.0` (Ubuntu 26.04.1 LTS) | Not used in original baseline | **VERIFIED & PINNED** |
| **Docker Engine** | Docker version `29.9.1` (build `06e5792`) | Unknown | Reconstructed |
| **Docker Image** | `openroad/orfs:latest` | Unknown / Unrecorded | **UNAVAILABLE** |
| **Docker Image ID** | `6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347` | Unrecorded | **UNAVAILABLE** |
| **Docker RepoDigest**| `sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347` | Unrecorded | **UNAVAILABLE** |
| **Yosys Version** | `Yosys 0.68+post (git sha1 UNKNOWN, Release, GNU g++ 15.2.0)` | `Yosys 0.68+post` (from netlist header) | **VERIFIED & PINNED** |
| **OpenROAD Version**| `OpenROAD unknown` (BSD-3 license, `-GPU +GUI -Python`) | Unknown | Reconstructed |
| **ORFS Git Commit** | `64939f3717ad7c694199ba04cb98924b98022868` | Unrecorded | **UNAVAILABLE** |
| **Platform / PDK** | `sky130hd` | `sky130hd` | **VERIFIED & PINNED** |
| **PDK Library Revision**| `3b5f244f7` (in `flow/platforms/sky130hd`) | `3b5f244f7` | **VERIFIED & PINNED** |
| **Target Clock Period**| $1.10\text{ ns}$ ($909\text{ MHz}$) | $1.10\text{ ns}$ ($909\text{ MHz}$) | **VERIFIED & PINNED** |
| **Core Utilization**| $38\%$ | $38\%$ | **VERIFIED & PINNED** |
| **Intermediate Logs**| Complete (`1_synth.log` to `6_finish.log`) | Missing / Not retained | **UNAVAILABLE** |

---

## 3. Configuration Equivalence & Reconstruction Analysis

### 3.1 SDC File Analysis
Both runs targeted the identical timing constraints:
- **File:** `eda/OpenROAD-flow-scripts/flow/designs/sky130hd/gcd/constraint.sdc`
- **SHA-256:** `877005fbe4c05f5b67400da5ad62cbcb855e89bec91d90a0fc03800257cc221c`
- **Key Parameters:**
  - Clock name: `core_clock`, port: `clk`, period: `1.1` ns
  - Virtual clock: `vclk_core_clock`, period: `1.1` ns
  - Clock latency: `0.290` ns (`set_clock_latency 0.290 [get_clocks ...]`)
  - I/O delay: `0.22` ns ($20\%$ of clock period: `expr $clk_period * 0.2`)

### 3.2 `config.mk` Comparison
- **Original Baseline `config.mk`:** Reconstructed from `eda/OpenROAD-flow-scripts/flow/designs/sky130hd/gcd/config.mk`
  - SHA-256: `a15945f1c88428f97d0150638f9181cb3b453a08567a8817925d59fa34a32076`
  - Settings: `DESIGN_NAME = gcd`, `PLATFORM = sky130hd`, `CORE_UTILIZATION = 38`, `TNS_END_PERCENT = 100`, `SWAP_ARITH_OPERATORS = 1`, `OPENROAD_HIERARCHICAL = 1`.
- **Baseline Control `config.mk`:** `experiments/gcd/baseline_control/config.mk`
  - SHA-256: `5028d5fdbc4dd3d638ccea9e71dd71653cc440655b775272b5f5b32cc1b74101`
  - Settings: Identical to Baseline, with `VERILOG_FILES` redirected to `/workspace/experiments/gcd/baseline_control/gcd.v` and explicit `LOG_DIR`/`REPORT_DIR` destinations.
- **Correction Note:** Earlier notes mistakenly reported `CORE_UTILIZATION = 35` (which was an Exp06 parameter). The verified target utilization for both Baseline and Control is **38%**.

---

## 4. Cryptographic SHA-256 File Manifest

All design files, configurations, netlists, and library files are cataloged below with verified SHA-256 checksums:

### 4.1 Design Sources & Configurations
| File Path | Description | Provenance | SHA-256 Checksum |
|:---|:---|:---:|:---|
| `experiments/gcd/baseline/gcd_original.v` | Baseline RTL (`resp_msg = sub$out`) | VERIFIED | `7330ee37a6d4f8ab6ad4b5829a35a347c996ac32e1cfcd052352ecff2705eb91` |
| `experiments/gcd/baseline_control/gcd.v` | Control RTL (`resp_msg = a_reg$out`) | VERIFIED | `a691cbaf70e61f84a80fe0f1453606e960bf4d1ed411d2d06f928e767690e0f5` |
| `experiments/gcd/exp06/gcd.v` | Exp06 Split-Subtractor RTL | VERIFIED | `660844db60b5722005fce0e9947a8d90369dc018bc4ee21834f08fb88373551e` |
| `eda/OpenROAD-flow-scripts/flow/designs/sky130hd/gcd/constraint.sdc` | Timing constraints (SDC) | VERIFIED | `877005fbe4c05f5b67400da5ad62cbcb855e89bec91d90a0fc03800257cc221c` |
| `eda/OpenROAD-flow-scripts/flow/designs/sky130hd/gcd/config.mk` | Baseline flow configuration | RECONSTRUCTED | `a15945f1c88428f97d0150638f9181cb3b453a08567a8817925d59fa34a32076` |
| `experiments/gcd/baseline_control/config.mk` | Control flow configuration | VERIFIED | `5028d5fdbc4dd3d638ccea9e71dd71653cc440655b775272b5f5b32cc1b74101` |

### 4.2 Synthesized Gate-Level Netlists (`1_2_yosys.v`)
| Netlist Path | Size | Description | SHA-256 Checksum |
|:---|:---:|:---|:---|
| `experiments/gcd/baseline/orfs_work/results/sky130hd/gcd/base/1_2_yosys.v` | 65,749 B | Baseline Yosys Netlist | `b78ca1765d491b55246cade03476920c5d6ebd03bd0a145d1e504ea28a9c5280` |
| `experiments/gcd/baseline_control/orfs_work/results/sky130hd/gcd/base/1_2_yosys.v` | 68,701 B | Control Yosys Netlist | `983dee88419ff600de8f4cf6e20d7397a1a396212a8160356f97fa401c0c2e58` |
| `experiments/gcd/exp06/orfs_work/results/sky130hd/gcd_exp06/base/1_2_yosys.v` | 66,552 B | Exp06 Yosys Netlist | `8d3ed9444646202135c1229e5df3093a18992edbaae911bcb0c49a732a473ec5` |

### 4.3 PDK Platform Files (`sky130hd`)
| File Path | Description | SHA-256 Checksum |
|:---|:---|:---|
| `eda/OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib` | Liberty timing library (typical) | `042cb74ca4f05fecfe18f3b9acf07b00d457b0809e70ff82ea72f4557ef94ecf` |
| `eda/OpenROAD-flow-scripts/flow/platforms/sky130hd/lef/sky130_fd_sc_hd.tlef` | Technology LEF | `0cdae79b72254554888e5af386c5b41ef83135fe3b4fd6197c4e3518ed328334` |

---

## 5. Provenance Limitations & Disclaimers

1. **Uncertainty in Historical Container State:** The original Baseline run outputs (`6_finish_original.rpt`, `6_report_original.json`) were generated on October 26, 2026. The exact commit of ORFS and the Docker image digest used on that date were not preserved.
2. **Missing Intermediate Stage Logs for Baseline:** Intermediate logs (`1_synth.log`, `2_floorplan.log`, `3_place.log`, `4_cts.log`, `5_route.log`) for the original baseline run are **UNAVAILABLE** in the repository.
3. **Scientific Impact:** While the SDC constraints, PDK library, and `config.mk` parameters are demonstrably equivalent between Baseline and Control, the absence of historical container digest verification prevents claiming a strict, cryptographic same-run guarantee. Consequently, Milestone M0 remains classified as **PARTIALLY COMPLETE** with respect to historical baseline provenance.
