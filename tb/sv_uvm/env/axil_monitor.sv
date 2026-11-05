`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class axil_monitor extends uvm_monitor;
    `uvm_component_utils(axil_monitor)

    virtual axil_if vif;
    uvm_analysis_port #(axil_seq_item) ap;

    function new(string name = "axil_monitor", uvm_component parent = null);
        super.new(name, parent);
        ap = new("ap", this);
    endfunction

    virtual function void build_phase(uvm_phase phase);
        super.build_phase(phase);
        if (!uvm_config_db#(virtual axil_if)::get(this, "", "vif", vif)) begin
            `uvm_fatal("NO_VIF", "axil_monitor could not get virtual interface vif from config_db")
        end
    endfunction

    virtual task run_phase(uvm_phase phase);
        fork
            monitor_writes();
            monitor_reads();
        join
    endtask

    virtual task monitor_writes();
        bit [31:0] captured_addr;
        bit [31:0] captured_data;
        bit [3:0]  captured_wstrb;

        forever begin
            @(posedge vif.aclk);
            #1ps;
            if (vif.aresetn && vif.awvalid && vif.awready && vif.wvalid && vif.wready) begin
                captured_addr  = vif.awaddr;
                captured_data  = vif.wdata;
                captured_wstrb = vif.wstrb;

                if (vif.bvalid && vif.bready) begin
                    axil_seq_item item = axil_seq_item::type_id::create("mon_wr_item");
                    item.is_write = 1'b1;
                    item.addr     = captured_addr;
                    item.data     = captured_data;
                    item.wstrb    = captured_wstrb;
                    item.resp     = vif.bresp;
                    ap.write(item);
                end else begin
                    do @(posedge vif.aclk);
                    while (!(vif.bvalid && vif.bready));
                    #1ps;
                    begin
                        axil_seq_item item = axil_seq_item::type_id::create("mon_wr_item");
                        item.is_write = 1'b1;
                        item.addr     = captured_addr;
                        item.data     = captured_data;
                        item.wstrb    = captured_wstrb;
                        item.resp     = vif.bresp;
                        ap.write(item);
                    end
                end
            end
        end
    endtask

    virtual task monitor_reads();
        bit [31:0] captured_addr;

        forever begin
            @(posedge vif.aclk);
            #1ps;
            if (vif.aresetn && vif.arvalid && vif.arready) begin
                captured_addr = vif.araddr;

                if (vif.rvalid && vif.rready) begin
                    axil_seq_item item = axil_seq_item::type_id::create("mon_rd_item");
                    item.is_write = 1'b0;
                    item.addr     = captured_addr;
                    item.rdata    = vif.rdata;
                    item.resp     = vif.rresp;
                    ap.write(item);
                end else begin
                    do @(posedge vif.aclk);
                    while (!(vif.rvalid && vif.rready));
                    #1ps;
                    begin
                        axil_seq_item item = axil_seq_item::type_id::create("mon_rd_item");
                        item.is_write = 1'b0;
                        item.addr     = captured_addr;
                        item.rdata    = vif.rdata;
                        item.resp     = vif.rresp;
                        ap.write(item);
                    end
                end
            end
        end
    endtask

endclass
