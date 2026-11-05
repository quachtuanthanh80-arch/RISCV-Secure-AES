`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class mac_base_seq extends uvm_sequence #(axil_seq_item);
    `uvm_object_utils(mac_base_seq)

    function new(string name = "mac_base_seq");
        super.new(name);
    endfunction

    task write_reg(bit [31:0] addr, bit [31:0] data, bit [3:0] wstrb = 4'hF);
        axil_seq_item item = axil_seq_item::type_id::create("wr_item");
        start_item(item);
        item.is_write = 1'b1;
        item.addr     = addr;
        item.data     = data;
        item.wstrb    = wstrb;
        item.delay    = 0;
        finish_item(item);
    endtask

    task read_reg(bit [31:0] addr, output bit [31:0] rdata, output bit [1:0] resp);
        axil_seq_item item = axil_seq_item::type_id::create("rd_item");
        start_item(item);
        item.is_write = 1'b0;
        item.addr     = addr;
        item.delay    = 0;
        finish_item(item);
        rdata = item.rdata;
        resp  = item.resp;
    endtask

endclass
