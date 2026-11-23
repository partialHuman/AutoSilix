export DESIGN_NAME = gcd
export PLATFORM    = sky130hd

export VERILOG_FILES = /workspace/experiments/gcd/baseline_control/gcd.v
export SDC_FILE      = $(DESIGN_HOME)/$(PLATFORM)/gcd/constraint.sdc

# Adders degrade GCD
export ADDER_MAP_FILE :=

export CORE_UTILIZATION = 38
export TNS_END_PERCENT = 100
export SWAP_ARITH_OPERATORS = 1
export OPENROAD_HIERARCHICAL = 1

export LOG_DIR     = /workspace/experiments/gcd/baseline_control/orfs_work/logs/sky130hd/gcd/control
export REPORT_DIR  = /workspace/experiments/gcd/baseline_control/orfs_work/reports/sky130hd/gcd/control
export RESULTS_DIR = /workspace/experiments/gcd/baseline_control/orfs_work/results/sky130hd/gcd/control
export OBJECTS_DIR = /workspace/experiments/gcd/baseline_control/orfs_work/objects/sky130hd/gcd/control
