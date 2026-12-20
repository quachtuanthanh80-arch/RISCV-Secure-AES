# ==============================================================================
# Vivado Batch Post-Route Synthesis Script for top_module_axi (Plan PA 1)
# Synthesizes top_module_axi on Xilinx Zynq-7020 (xc7z020clg400-1) at 100 MHz
# for both USE_ADAPTIVE_THRESHOLD=0 (Mod-3) and USE_ADAPTIVE_THRESHOLD=1 (EWMA).
# ==============================================================================

if {![info exists target_part]} {
    set target_part "xc7z020clg400-1"
}
set part $target_part
set top_module "top_module_axi"
set proj_dir [file normalize [file dirname [info script]]/../..]
set report_dir "$proj_dir/synth/fpga_reports"
set ckpt_dir "$proj_dir/synth/checkpoints"
file mkdir $report_dir
file mkdir $ckpt_dir

puts "========================================================"
puts "  STARTING POST-ROUTE SYNTHESIS FOR AXI SOC: $top_module"
puts "  TARGET FPGA PART: $part (100 MHz)"
puts "  PROJECT ROOT    : $proj_dir"
puts "========================================================"

set soc_configs {
    {"top_module_axi_mod3" 0}
    {"top_module_axi_ewma" 1}
}

foreach cfg $soc_configs {
    set cfg_name  [lindex $cfg 0]
    set use_adapt [lindex $cfg 1]

    puts "\n>>> Building SoC Configuration: $cfg_name (USE_ADAPTIVE_THRESHOLD=$use_adapt)..."
    catch {close_design -quiet}

    read_verilog -sv "$proj_dir/rtl/security/rst_glitch_filter.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/alu.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/branch_cmp.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/control_unit.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/hazard_unit.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/imem.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/dmem.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/dmem_axi.v"
    read_verilog -sv "$proj_dir/rtl/cpu/instruction_decoder.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/pipe_if_id.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/pipe_id_ex.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/pipe_ex_mem.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/pipe_mem_wb.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/regfile.sv"
    read_verilog -sv "$proj_dir/rtl/cpu/riscv_cpu.sv"
    read_verilog -sv "$proj_dir/rtl/bus/cpu_to_axi_master.v"
    read_verilog -sv "$proj_dir/rtl/bus/axi_interconnect_1m2s.v"
    read_verilog -sv "$proj_dir/rtl/mac/ewma_tracker.sv"
    read_verilog -sv "$proj_dir/rtl/mac/secure_mac.v"
    read_verilog -sv "$proj_dir/rtl/mac/secure_mac_axi.v"
    read_verilog -sv "$proj_dir/rtl/top/top_module_axi.v"

    read_xdc "$proj_dir/synth/constraints/top_module_axi.xdc"

    puts ">>> [1/3] Running synth_design..."
    synth_design -top $top_module -part $part -generic USE_ADAPTIVE_THRESHOLD=$use_adapt -verilog_define SYNTHESIS
    write_checkpoint -force "$ckpt_dir/${cfg_name}_post_synth.dcp"

    puts ">>> [2/3] Running Implementation (opt_design -> place_design -> route_design)..."
    opt_design
    place_design
    route_design
    write_checkpoint -force "$ckpt_dir/${cfg_name}_post_route.dcp"

    puts ">>> [3/3] Generating Post-Route PPA Reports..."
    report_utilization               -file "$report_dir/${cfg_name}_utilization.txt"
    report_utilization -hierarchical -file "$report_dir/${cfg_name}_hierarchical_utilization.txt"
    report_timing_summary            -file "$report_dir/${cfg_name}_timing.txt"
    report_power                     -file "$report_dir/${cfg_name}_power.txt"
}

puts "========================================================"
puts "  BUILD COMPLETE FOR top_module_axi (Mod-3 & Mod-3+EWMA)!"
puts "  Reports saved in: $report_dir"
puts "========================================================"
