# ==============================================================================
# Vivado Batch Timing Gate Script (Brief T09 / Goal G1)
# Arguments:
#   argv 0: top module (top_module_axi | top_module)
#   argv 1: target FPGA part (default: xc7z020clg400-1)
#   argv 2: run tag prefix for reports (e.g. axi_gate, soc_gate)
#   argv 3: repository root path
#   argv 4: clock period in ns (default: 10.000)
#   argv 5: path to imem initialization hex file (random 2048 words)
# ==============================================================================

lassign $argv top part tag R period imem_hex

if {$top eq ""} { set top "top_module_axi" }
if {$part eq ""} { set part "xc7z020clg400-1" }
if {$tag eq ""} { set tag $top }
if {$R eq ""} { set R [file normalize [file dirname [info script]]/../..] }
if {$period eq ""} { set period "10.000" }
if {$imem_hex eq ""} { set imem_hex "rnd.hex" }

set norm_hex [file normalize $imem_hex]
# Use forward slashes for Verilog macro
set norm_hex [string map {\\ /} $norm_hex]

puts "========================================================"
puts "  TIMING GATE SYNTHESIS & IMPLEMENTATION"
puts "  Top Module  : $top"
puts "  Target Part : $part"
puts "  Tag Prefix  : $tag"
puts "  Repo Root   : $R"
puts "  Clock Period: ${period} ns (100 MHz target: 10.0 ns)"
puts "  IMEM Hex    : $norm_hex"
puts "========================================================"

# Write macro header to include random hex in imem
set vh_fp [open "imem_init_path.vh" w]
puts $vh_fp "`define IMEM_INIT_HEX \"$norm_hex\""
close $vh_fp

read_verilog -sv "imem_init_path.vh"

# Build source list
set src {}
# Core CPU modules
foreach f {
    cpu/alu.sv
    cpu/branch_cmp.sv
    cpu/control_unit.sv
    cpu/hazard_unit.sv
    cpu/imem.sv
    cpu/dmem.sv
    cpu/instruction_decoder.sv
    cpu/pipe_if_id.sv
    cpu/pipe_id_ex.sv
    cpu/pipe_ex_mem.sv
    cpu/pipe_mem_wb.sv
    cpu/regfile.sv
    cpu/riscv_cpu.sv
    mac/baseline_mac.v
    mac/ewma_tracker.sv
    mac/secure_mac.v
    security/rst_glitch_filter.sv
} {
    lappend src "$R/rtl/$f"
}

if {$top eq "top_module_axi"} {
    foreach f {
        bus/cpu_to_axi_master.v
        bus/axi_interconnect_1m2s.v
        cpu/dmem_axi.v
        mac/secure_mac_axi.v
        top/top_module_axi.v
    } {
        lappend src "$R/rtl/$f"
    }
} else {
    lappend src "$R/rtl/top/top_module.v"
}

read_verilog -sv $src

# Read clock constraint BEFORE synth_design (crucial for timing-driven synthesis)
set xdc_file "${tag}.xdc"
set fp [open $xdc_file w]
puts $fp "create_clock -period $period -name sys_clk \[get_ports clk\]"
close $fp
read_xdc -mode out_of_context $xdc_file

# Configuration E: PerformanceOptimized synthesis + aggressive physical optimization
puts ">>> Running synth_design (Directive: PerformanceOptimized)..."
synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy rebuilt -directive PerformanceOptimized

puts ">>> Running opt_design (Directive: ExploreWithRemap)..."
opt_design -directive ExploreWithRemap

puts ">>> Running place_design (Directive: ExtraTimingOpt)..."
place_design -directive ExtraTimingOpt

puts ">>> Running phys_opt_design post-place (Directive: AggressiveExplore)..."
phys_opt_design -directive AggressiveExplore

puts ">>> Running route_design (Directive: AggressiveExplore)..."
route_design -directive AggressiveExplore

puts ">>> Running phys_opt_design post-route (Directive: AggressiveExplore)..."
phys_opt_design -directive AggressiveExplore

puts ">>> Generating Reports for $tag..."
report_utilization -file "${tag}.util.txt"
report_utilization -hierarchical -file "${tag}.hier_util.txt"
report_timing_summary -file "${tag}.summary.txt"
report_timing -max_paths 3 -file "${tag}.top3.txt"

puts "========================================================"
puts "  TIMING GATE RUN COMPLETE FOR $top ($tag)"
puts "========================================================"
