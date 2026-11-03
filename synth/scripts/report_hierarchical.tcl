# Dynamic Relative Paths for Hierarchical Utilization Report
set proj_dir [file normalize [file dirname [info script]]/../..]
open_checkpoint "$proj_dir/synth/checkpoints/post_route.dcp"
file mkdir "$proj_dir/synth/fpga_reports"
report_utilization -hierarchical -file "$proj_dir/synth/fpga_reports/top_module_hierarchical_utilization.txt"
exit
