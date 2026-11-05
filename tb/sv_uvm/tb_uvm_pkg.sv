`timescale 1ns/1ps
`include "uvm_macros.svh"

package tb_uvm_pkg;
    import uvm_pkg::*;

    `include "axil_seq_item.sv"
    `include "axil_driver.sv"
    `include "axil_monitor.sv"
    `include "axil_sequencer.sv"
    `include "axil_agent.sv"
    `include "mac_scoreboard.sv"
    `include "mac_coverage.sv"
    `include "mac_env.sv"
    `include "mac_base_seq.sv"
    `include "mac_random_seq.sv"
    `include "mac_axi_test.sv"
endpackage
