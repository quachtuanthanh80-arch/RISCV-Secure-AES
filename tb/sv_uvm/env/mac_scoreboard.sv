`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class mac_scoreboard extends uvm_scoreboard;
    `uvm_component_utils(mac_scoreboard)

    uvm_analysis_imp #(axil_seq_item, mac_scoreboard) item_export;

    // Architectural shadow registers
    bit signed [7:0]   reg_a;
    bit signed [7:0]   reg_b;
    bit signed [15:0]  reg_c;
    bit signed [15:0]  expected_out;
    bit signed [15:0]  shadow_acc;
    bit                has_pending_result;

    int unsigned checked_count;
    int unsigned error_count;

    function new(string name = "mac_scoreboard", uvm_component parent = null);
        super.new(name, parent);
        item_export = new("item_export", this);
        reg_a              = '0;
        reg_b              = '0;
        reg_c              = '0;
        expected_out       = '0;
        shadow_acc         = '0;
        has_pending_result = 1'b0;
        checked_count      = 0;
        error_count        = 0;
    endfunction

    virtual function void write(axil_seq_item item);
        if (item.is_write) begin
            handle_write(item);
        end else begin
            handle_read(item);
        end
    endfunction

    virtual function void handle_write(axil_seq_item item);
        // Check write access permission (RO registers reject with SLVERR 2'b10)
        bit is_ro = (item.addr == 32'h10 || item.addr == 32'h20 || 
                     item.addr == 32'h24 || item.addr == 32'h28 || item.addr > 32'h28);
        if (is_ro) begin
            if (item.resp != 2'b10) begin
                `uvm_error("SCB_RO_ERR", $sformatf("Write to read-only/unmapped addr 0x%08x expected SLVERR (2'b10), got 2'b%02b", item.addr, item.resp))
                error_count++;
            end else begin
                `uvm_info("SCB_RO_PASS", $sformatf("Write to RO/unmapped addr 0x%08x correctly rejected with SLVERR", item.addr), UVM_HIGH)
                checked_count++;
            end
            return;
        end

        case (item.addr)
            32'h00: reg_a = item.data[7:0];
            32'h04: reg_b = item.data[7:0];
            32'h08: reg_c = item.data[15:0];
            32'h0C: begin
                if (item.data[0]) begin // START pulse
                    bit signed [15:0] prod;
                    bit signed [15:0] sum;
                    prod = reg_a * reg_b;
                    sum  = prod + reg_c;
                    expected_out = sum;
                    shadow_acc   = sum;
                    has_pending_result = 1'b1;
                    checked_count++;
                end
            end
            default: ;
        endcase
    endfunction

    virtual function void handle_read(axil_seq_item item);
        bit is_unmapped = (item.addr > 32'h28);
        if (is_unmapped) begin
            if (item.resp != 2'b10) begin
                `uvm_error("SCB_UNMAP_ERR", $sformatf("Read to unmapped addr 0x%08x expected SLVERR, got 2'b%02b", item.addr, item.resp))
                error_count++;
            end else begin
                `uvm_info("SCB_UNMAP_PASS", $sformatf("Read to unmapped addr 0x%08x correctly rejected with SLVERR", item.addr), UVM_HIGH)
                checked_count++;
            end
            return;
        end

        if (item.addr == 32'h10 && has_pending_result) begin // ADDR_MAC_OUT
            bit signed [15:0] actual_out;
            actual_out = item.rdata[15:0];
            if (actual_out != expected_out) begin
                `uvm_error("SCB_DATA_MISMATCH", $sformatf("MAC OUT mismatch! Expected: %0d (0x%04x), Actual: %0d (0x%04x)",
                           expected_out, expected_out, actual_out, actual_out))
                error_count++;
            end else begin
                `uvm_info("SCB_DATA_MATCH", $sformatf("MAC OUT matched golden: %0d", actual_out), UVM_HIGH)
            end
            checked_count++;
        end
    endfunction

    virtual function void report_phase(uvm_phase phase);
        super.report_phase(phase);
        `uvm_info("SCB_SUMMARY", $sformatf("MacScoreboard checked %0d transactions with %0d errors.", checked_count, error_count), UVM_LOW)
        if (error_count > 0) begin
            `uvm_error("SCB_FAIL", $sformatf("MacScoreboard finished with %0d errors!", error_count))
        end
    endfunction

endclass
