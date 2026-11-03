# ==============================================================================
# Vivado Batch Synthesis Script for Baseline Unprotected SoC: top_module
# Parameter: ENABLE_SECURITY_DEFENSES = 0
# Run using: vivado -mode batch -source run_synth_soc_baseline.tcl
# ==============================================================================

if {![info exists target_part]} {
    set target_part "xc7a35tcsg324-1"
}
set part $target_part
set top_module "top_module"
set proj_dir [file normalize [file dirname [info script]]/../..]
set report_dir "$proj_dir/synth/fpga_reports"
file mkdir $report_dir
file mkdir "$proj_dir/synth/checkpoints"

puts "========================================================"
puts "  STARTING SYNTHESIS FOR BASELINE UNPROTECTED SOC"
puts "  TARGET FPGA PART: $part"
puts "  PROJECT ROOT    : $proj_dir"
puts "========================================================"

# 2. Read RTL Sources
puts ">>> Reading RTL Sources..."
read_verilog -sv [glob "$proj_dir/rtl/cpu/*.sv"]
read_verilog -sv "$proj_dir/rtl/mac/baseline_mac.v"
read_verilog -sv "$proj_dir/rtl/mac/ewma_tracker.sv"
read_verilog -sv "$proj_dir/rtl/mac/secure_mac.v"
read_verilog -sv "$proj_dir/rtl/top/top_module.v"

# 3. Synthesis (Out of context with ENABLE_SECURITY_DEFENSES = 0)
puts ">>> Running Synthesis..."
synth_design -top $top_module -part $part -generic ENABLE_SECURITY_DEFENSES=0 -mode out_of_context
write_checkpoint -force "$proj_dir/synth/checkpoints/post_synth_baseline.dcp"

# 4. Timing Constraints (Clock 100 MHz / 10.0 ns period)
create_clock -period 10.000 -name sys_clk [get_ports clk]

# 5. Implementation (Place & Route)
puts ">>> Running Implementation..."
opt_design
place_design
route_design
write_checkpoint -force "$proj_dir/synth/checkpoints/post_route_baseline.dcp"

# 6. Generate PPA Reports
puts ">>> Generating PPA Reports..."
report_utilization     -file "$report_dir/top_module_baseline_utilization.txt"
report_timing_summary -file "$report_dir/top_module_baseline_timing.txt"
report_power          -file "$report_dir/top_module_baseline_power.txt"
report_utilization -hierarchical -file "$report_dir/top_module_baseline_hierarchical_utilization.txt"

puts "========================================================"
puts "  BUILD COMPLETE FOR BASELINE UNPROTECTED SOC!"
puts "  Reports saved in: $report_dir"
puts "========================================================"

