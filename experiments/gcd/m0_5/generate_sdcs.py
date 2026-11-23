from pathlib import Path

constraints_dir = Path("experiments/gcd/m0_5/constraints")
constraints_dir.mkdir(parents=True, exist_ok=True)

periods = {
    "1p10": "1.10",
    "2p70": "2.70",
    "2p60": "2.60",
    "2p50": "2.50",
    "2p40": "2.40",
    "2p30": "2.30"
}

sdc_template = """current_design gcd

set clk_name core_clock
set clk_port_name clk
set clk_period {period}
set clk_io_pct 0.2

set clk_port [get_ports $clk_port_name]

create_clock -name $clk_name -period $clk_period $clk_port
set clk_io_name vclk_$clk_name
create_clock -name $clk_io_name -period $clk_period
set_clock_latency 0.290 [get_clocks $clk_name]
set_clock_latency 0.290 [get_clocks $clk_io_name]

set non_clock_inputs [all_inputs -no_clocks]

set_input_delay [expr $clk_period * $clk_io_pct] -clock $clk_io_name $non_clock_inputs
set_output_delay [expr $clk_period * $clk_io_pct] -clock $clk_io_name [all_outputs]
"""

for tag, period in periods.items():
    sdc_path = constraints_dir / f"constraint_{tag}.sdc"
    sdc_path.write_text(sdc_template.format(period=period), encoding="utf-8")
    print(f"Generated {sdc_path} with clk_period {period}")
