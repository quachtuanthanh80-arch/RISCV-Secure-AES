# ==============================================================================
# File: synth/scripts/timing_gate.tcl
# Vivado Batch Timing Gate for riscv-secure-aes (xc7z020clg400-1 @ 10.0 ns)
# Arguments:
#   argv 0: top module (top_module_axi | aes256_axi | aes256_core)
#   argv 1: target FPGA part (default: xc7z020clg400-1)
#   argv 2: run tag prefix for reports
#   argv 3: repository root path
#   argv 4: clock period in ns (default: 10.000)
#   argv 5: path to imem initialization hex file (4096 words for imem.sv)
#   argv 6: CFG_MODE parameter (0=baseline_aes, 1=hardened_aes, 2=dmr_aes)
# ==============================================================================

lassign $argv top part tag R period imem_hex cfg_mode

if {$top eq ""}      { set top "top_module_axi" }
if {$part eq ""}     { set part "xc7z020clg400-1" }
if {$tag eq ""}      { set tag $top }
if {$R eq ""}        { set R [file normalize [file dirname [info script]]/../..] }
if {$period eq ""}   { set period "10.000" }
if {$imem_hex eq ""} { set imem_hex "rnd.hex" }
if {$cfg_mode eq ""} { set cfg_mode "1" }

if {$top ni {"top_module_axi" "aes256_axi" "aes256_core"}} {
    error "Unsupported top module '$top'. Expected top_module_axi, aes256_axi, or aes256_core."
}
if {$cfg_mode ni {"0" "1" "2"}} {
    error "Unsupported CFG_MODE '$cfg_mode'. Expected 0, 1, or 2."
}

set norm_hex [string map {\\ /} [file normalize $imem_hex]]
if {![file isfile $norm_hex]} {
    error "IMEM image not found: $norm_hex"
}
# Read before synthesis: HEAD may move while the run is in progress
set commit [string trim [exec git -C $R rev-parse HEAD]]
set filelist_path "$R/rtl/filelists/synth.f"
if {![file exists $filelist_path]} {
    error "Synthesis filelist not found: $filelist_path"
}

puts "========================================================"
puts "  TIMING GATE SYNTHESIS & IMPLEMENTATION (riscv-secure-aes)"
puts "  Top Module  : $top"
puts "  CFG_MODE    : $cfg_mode"
puts "  Target Part : $part"
puts "  Tag Prefix  : $tag"
puts "  Repo Root   : $R"
puts "  Clock Period: ${period} ns (100 MHz target: 10.0 ns)"
puts "  Filelist    : $filelist_path"
puts "  IMEM Hex    : $norm_hex"
puts "========================================================"

# Write macro header to initialize 16 KB BRAM IMEM so synthesis cannot prune the CPU
set vh_fp [open "imem_init_path.vh" w]
puts $vh_fp "`define IMEM_INIT_HEX \"$norm_hex\""
close $vh_fp

read_verilog -sv "imem_init_path.vh"
# Each SystemVerilog file is its own compilation unit: without this the macro never reaches imem.sv and the IMEM is all NOP
set_property is_global_include true [get_files imem_init_path.vh]

# Read RTL sources dynamically from rtl/filelists/synth.f (excludes *_sva.sv)
set src {}
set fl_fp [open $filelist_path r]
while {[gets $fl_fp line] >= 0} {
    set trimmed [string trim $line]
    if {$trimmed eq "" || [string match "#*" $trimmed] || [string match "//*" $trimmed]} {
        continue
    }
    set full_path "$R/$trimmed"
    if {![file exists $full_path]} {
        close $fl_fp
        error "RTL source listed in synth.f not found: $full_path"
    }
    lappend src $full_path
}
close $fl_fp

read_verilog -sv $src

# Select clock port per top module and apply OOC clock constraint before synth_design
set clk_port [expr {$top eq "aes256_axi" ? "aclk" : "clk"}]
set half_period [expr {$period / 2.0}]
set xdc_file "${tag}.xdc"
set fp [open $xdc_file w]
puts $fp "create_clock -period $period -name sys_clk -waveform {0.0 $half_period} \[get_ports $clk_port\]"
close $fp
read_xdc -mode out_of_context $xdc_file

puts ">>> Running synth_design (Directive: PerformanceOptimized, CFG_MODE=$cfg_mode)..."
synth_design -top $top -part $part -mode out_of_context -flatten_hierarchy rebuilt \
    -directive PerformanceOptimized -verilog_define SYNTHESIS -generic CFG_MODE=$cfg_mode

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
report_route_status -file "${tag}.route.txt"
report_timing -max_paths 3 -file "${tag}.top3.txt"
# Vectorless estimate unless a SAIF from simulation was read before this point; label it as such in reports.
report_power -file "${tag}.power.txt"

# Post-route gate: setup (WNS) and hold (WHS) must both be non-negative at the requested period.
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
set whs [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold]]
if {$wns eq ""} { set wns "NaN" }
if {$whs eq ""} { set whs "NaN" }
set fmax "NaN"
if {[string is double -strict $wns]} { set fmax [format "%.2f" [expr {1000.0 / ($period - $wns)}]] }

set res_fp [open "${tag}.gate.txt" w]
puts $res_fp "commit=$commit top=$top cfg_mode=$cfg_mode part=$part period_ns=$period flow=OOC_post_route"
puts $res_fp "WNS_ns=$wns WHS_ns=$whs FMAX_MHz=$fmax"
close $res_fp

puts "========================================================"
puts "  TIMING GATE RUN COMPLETE FOR $top (CFG_MODE=$cfg_mode, tag=$tag)"
puts "  commit=$commit WNS=$wns ns WHS=$whs ns Fmax=$fmax MHz"
puts "========================================================"

if {![string is double -strict $wns] || ![string is double -strict $whs] || $wns < 0 || $whs < 0} {
    puts "TIMING_GATE_FAIL"
    exit 1
}
puts "TIMING_GATE_PASS"
