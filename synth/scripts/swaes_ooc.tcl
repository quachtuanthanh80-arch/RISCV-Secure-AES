# swaes_ooc.tcl
# Out-of-context synthesis of one secworks/aes variant; the two DMR cores are kept separate.
# Usage: vivado -mode batch -source synth/scripts/swaes_ooc.tcl -tclargs PROT COMMIT IFP OUT_FILE

lassign $argv prot commit ifp out
set R [file normalize [file dirname [info script]]/../..]
read_verilog -sv "$R/third_party/secworks_aes_ft/swaes_ft.sv"
read_verilog [concat [glob "$R/third_party/secworks_aes_ft/*_par.v"] [glob "$R/third_party/secworks_aes/rtl/aes_*.v"]]
# Without DONT_TOUCH, Vivado merges the two identical cores and the comparison between them disappears.
if {$prot == 2} {
    set fp [open "keep_cores.xdc" w]
    puts $fp {set_property DONT_TOUCH true [get_cells {g_core.u_a g_core.u_b}]}
    close $fp
    read_xdc -mode out_of_context keep_cores.xdc
}
synth_design -top swaes_ft -part xc7z020clg400-1 -mode out_of_context -flatten_hierarchy none -keep_equivalent_registers -resource_sharing off \
    -generic "PROT=$prot" -generic "COMMIT=$commit" -generic "IFP=$ifp"
create_clock -name clk -period 10.0 [get_ports clk]
set lut [llength [get_cells -hier -filter {REF_NAME =~ LUT*}]]
set ff [llength [get_cells -hier -filter {REF_NAME =~ FD*}]]
set wns [get_property SLACK [get_timing_paths -setup -max_paths 1]]
set fp [open $out w]
puts $fp "COST prot=$prot commit=$commit ifp=$ifp lut_cells=$lut ff=$ff wns_synth_ns=$wns"
close $fp
