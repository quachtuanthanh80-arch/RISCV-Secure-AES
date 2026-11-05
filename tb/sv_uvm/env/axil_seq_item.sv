`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class axil_seq_item extends uvm_sequence_item;
    rand bit                is_write;
    rand bit [31:0]         addr;
    rand bit [31:0]         data;
    rand bit [3:0]          wstrb;
    rand int unsigned       delay;

    bit [1:0]               resp;
    bit [31:0]              rdata;

    constraint c_align {
        addr[1:0] == 2'b00;
    }

    constraint c_addr_range {
        addr inside {
            32'h00, // ADDR_MAC_A
            32'h04, // ADDR_MAC_B
            32'h08, // ADDR_MAC_C
            32'h0C, // ADDR_MAC_CTRL
            32'h10, // ADDR_MAC_OUT (RO)
            32'h14, // ADDR_MAC_STATUS
            32'h18, // ADDR_MAC_CONFIG
            32'h1C, // ADDR_MAC_INTR_EN
            32'h20, // ADDR_MAC_FAULT_CNT (RO)
            32'h24, // ADDR_MAC_EWMA_STAT (RO)
            32'h28, // ADDR_MAC_OP_CNT (RO)
            32'h30  // Invalid / Unmapped address (SLVERR test)
        };
    }

    constraint c_wstrb {
        wstrb inside {4'h1, 4'h3, 4'hF};
    }

    constraint c_delay {
        delay inside {[0:3]};
    }

    `uvm_object_utils_begin(axil_seq_item)
        `uvm_field_int(is_write, UVM_ALL_ON)
        `uvm_field_int(addr,     UVM_ALL_ON)
        `uvm_field_int(data,     UVM_ALL_ON)
        `uvm_field_int(wstrb,    UVM_ALL_ON)
        `uvm_field_int(delay,    UVM_ALL_ON)
        `uvm_field_int(resp,     UVM_ALL_ON)
        `uvm_field_int(rdata,    UVM_ALL_ON)
    `uvm_object_utils_end

    function new(string name = "axil_seq_item");
        super.new(name);
    endfunction

endclass
