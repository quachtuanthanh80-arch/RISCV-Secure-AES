`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class axil_driver extends uvm_driver #(axil_seq_item);
    `uvm_component_utils(axil_driver)

    virtual axil_if vif;

    function new(string name = "axil_driver", uvm_component parent = null);
        super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
        super.build_phase(phase);
        if (!uvm_config_db#(virtual axil_if)::get(this, "", "vif", vif)) begin
            `uvm_fatal("NO_VIF", "axil_driver could not get virtual interface vif from config_db")
        end
    endfunction

    virtual task run_phase(uvm_phase phase);
        // Default signal levels
        vif.awaddr  <= '0;
        vif.awprot  <= 3'b000;
        vif.awvalid <= 1'b0;
        vif.wdata   <= '0;
        vif.wstrb   <= '0;
        vif.wvalid  <= 1'b0;
        vif.bready  <= 1'b0;
        vif.araddr  <= '0;
        vif.arprot  <= 3'b000;
        vif.arvalid <= 1'b0;
        vif.rready  <= 1'b0;

        wait(vif.aresetn === 1'b1);
        @(posedge vif.aclk);

        forever begin
            seq_item_port.get_next_item(req);

            if (req.delay > 0) begin
                repeat(req.delay) @(posedge vif.aclk);
            end

            if (req.is_write) begin
                drive_write(req);
            end else begin
                drive_read(req);
            end

            seq_item_port.item_done();
        end
    endtask

    virtual task drive_write(axil_seq_item item);
        @(posedge vif.aclk);
        vif.awaddr  <= item.addr;
        vif.awvalid <= 1'b1;
        vif.wdata   <= item.data;
        vif.wstrb   <= item.wstrb;
        vif.wvalid  <= 1'b1;
        vif.bready  <= 1'b1;

        // Handshake on AW and W
        do @(posedge vif.aclk);
        while (!(vif.awready && vif.wready));

        // Sample B response if ready or wait
        if (vif.bvalid) begin
            item.resp = vif.bresp;
        end else begin
            do @(posedge vif.aclk);
            while (!vif.bvalid);
            item.resp = vif.bresp;
        end

        vif.awvalid <= 1'b0;
        vif.wvalid  <= 1'b0;
        vif.bready  <= 1'b0;
    endtask

    virtual task drive_read(axil_seq_item item);
        @(posedge vif.aclk);
        vif.araddr  <= item.addr;
        vif.arvalid <= 1'b1;
        vif.rready  <= 1'b1;

        // Handshake on AR
        do @(posedge vif.aclk);
        while (!vif.arready);

        // Sample R response if ready or wait
        if (vif.rvalid) begin
            item.rdata = vif.rdata;
            item.resp  = vif.rresp;
        end else begin
            do @(posedge vif.aclk);
            while (!vif.rvalid);
            item.rdata = vif.rdata;
            item.resp  = vif.rresp;
        end

        vif.arvalid <= 1'b0;
        vif.rready  <= 1'b0;
    endtask

endclass
