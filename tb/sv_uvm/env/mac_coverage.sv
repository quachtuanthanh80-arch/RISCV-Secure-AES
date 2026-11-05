`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class mac_coverage extends uvm_subscriber #(axil_seq_item);
    `uvm_component_utils(mac_coverage)

    axil_seq_item m_item;

    covergroup cg_mac_axi;
        option.per_instance = 1;

        cp_addr: coverpoint m_item.addr {
            bins mac_a         = {32'h00};
            bins mac_b         = {32'h04};
            bins mac_c         = {32'h08};
            bins mac_ctrl      = {32'h0C};
            bins mac_out       = {32'h10};
            bins mac_status    = {32'h14};
            bins mac_config    = {32'h18};
            bins mac_intr_en   = {32'h1C};
            bins mac_fault_cnt = {32'h20};
            bins mac_ewma_stat = {32'h24};
            bins mac_op_cnt    = {32'h28};
            bins unmapped      = {32'h30};
        }

        cp_op: coverpoint m_item.is_write {
            bins read_op  = {1'b0};
            bins write_op = {1'b1};
        }

        cp_resp: coverpoint m_item.resp {
            bins resp_okay   = {2'b00};
            bins resp_slverr = {2'b10};
        }

        cross_addr_op: cross cp_addr, cp_op;

    endgroup

    function new(string name = "mac_coverage", uvm_component parent = null);
        super.new(name, parent);
        cg_mac_axi = new();
    endfunction

    virtual function void write(axil_seq_item t);
        m_item = t;
        cg_mac_axi.sample();
    endfunction

    virtual function void report_phase(uvm_phase phase);
        super.report_phase(phase);
        `uvm_info("COV_SUMMARY", $sformatf("SV-UVM AXI Coverage: %0.2f%%", cg_mac_axi.get_coverage()), UVM_LOW)
    endfunction

endclass
