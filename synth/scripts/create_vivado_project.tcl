# File: synth/scripts/create_vivado_project.tcl
# Chức năng: Tạo dự án Vivado GUI (.xpr) cho top_module_axi từ rtl/filelists/synth.f, chọn CFG_MODE qua tham số.
#
# Dùng: vivado -mode batch -source synth/scripts/create_vivado_project.tcl -tclargs [CFG_MODE] [imem_hex]
#   CFG_MODE mặc định 1 (hardened_aes); imem_hex mặc định sim_build/phase3/bench_imem.hex (sinh bởi sw/build_bench.py).

lassign $argv cfg_mode imem_hex
if {$cfg_mode eq ""} { set cfg_mode "1" }
if {$cfg_mode ni {"0" "1" "2"}} { error "Unsupported CFG_MODE '$cfg_mode'. Expected 0, 1, or 2." }

set R [file normalize [file dirname [info script]]/../..]
if {$imem_hex eq ""} { set imem_hex "$R/sim_build/phase3/bench_imem.hex" }
set imem_hex [string map {\\ /} [file normalize $imem_hex]]

set cfg_names {0 baseline_aes 1 hardened_aes 2 dmr_aes}
set proj_name "riscv_secure_aes_[dict get $cfg_names $cfg_mode]"
set proj_dir "$R/synth/vivado_project/$proj_name"

create_project -force $proj_name $proj_dir -part xc7z020clg400-1

# RTL from the synthesis filelist only (SVA checkers stay out of the synthesis fileset)
set src {}
set fl_fp [open "$R/rtl/filelists/synth.f" r]
while {[gets $fl_fp line] >= 0} {
    set trimmed [string trim $line]
    if {$trimmed eq "" || [string match "#*" $trimmed] || [string match "//*" $trimmed]} { continue }
    if {![file exists "$R/$trimmed"]} { close $fl_fp; error "RTL source listed in synth.f not found: $R/$trimmed" }
    lappend src "$R/$trimmed"
}
close $fl_fp
add_files -fileset sources_1 $src
set_property file_type {SystemVerilog} [get_files $src]

set_property top top_module_axi [current_fileset]
set_property generic "CFG_MODE=$cfg_mode" [current_fileset]
set_property verilog_define [list SYNTHESIS IMEM_INIT_HEX=\"$imem_hex\"] [current_fileset]

add_files -fileset constrs_1 "$R/synth/constraints/top_module_axi.xdc"

update_compile_order -fileset sources_1

puts "================================================================="
puts " Created Vivado project: $proj_dir/$proj_name.xpr (CFG_MODE=$cfg_mode)"
puts " IMEM init hex        : $imem_hex"
puts "================================================================="
