export DESIGN_NAME = gcd
export PLATFORM    = sky130hd

export VERILOG_FILES = /workspace/experiments/gcd/baseline/gcd_original.v
export SDC_FILE      = /workspace/experiments/gcd/m0_5/constraints/constraint_$(CLK_TAG).sdc

# Adders degrade GCD
export ADDER_MAP_FILE :=

export CORE_UTILIZATION = 38
export TNS_END_PERCENT = 100
export SWAP_ARITH_OPERATORS = 1
export OPENROAD_HIERARCHICAL = 1
