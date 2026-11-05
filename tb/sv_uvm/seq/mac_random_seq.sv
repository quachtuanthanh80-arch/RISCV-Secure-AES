`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class mac_random_seq extends mac_base_seq;
    `uvm_object_utils(mac_random_seq)

    function new(string name = "mac_random_seq");
        super.new(name);
    endfunction

    virtual task body();
        bit [31:0] rdata;
        bit [1:0]  resp;
        int num_mac_ops = 20;

        `uvm_info("SEQ_START", "Starting SV-UVM Mac Random Sequence", UVM_MEDIUM)

        // 1. Initial configuration
        write_reg(32'h18, 32'd30000); // ADDR_MAC_CONFIG threshold
        write_reg(32'h1C, 32'd1);     // ADDR_MAC_INTR_EN (Fault IRQ)

        // 2. Corner-Case Arithmetic Operations
        execute_mac_op(8'sd0, 8'sd0, 16'sd0);
        execute_mac_op(8'sd10, 8'sd5, 16'sd100);
        execute_mac_op(-8'sd128, -8'sd128, 16'sd0);
        execute_mac_op(-8'sd128, 8'sd127, 16'sd0);
        execute_mac_op(8'sd127, 8'sd127, 16'sd0);
        execute_mac_op(-8'sd1, -8'sd1, 16'sd0);
        execute_mac_op(8'sd1, -8'sd1, 16'sd0);

        // 3. Constrained-Random Operations
        for (int i = 0; i < num_mac_ops; i++) begin
            bit signed [7:0]  rand_a;
            bit signed [7:0]  rand_b;
            bit signed [15:0] rand_c;

            void'(std::randomize(rand_a));
            void'(std::randomize(rand_b));
            void'(std::randomize(rand_c) with { rand_c inside {[-5000:5000]}; });

            execute_mac_op(rand_a, rand_b, rand_c);
        end

        // 4. Permission Violation Checks (Write to RO registers & Unmapped space)
        write_reg(32'h10, 32'hDEADBEEF); // ADDR_MAC_OUT (RO)
        write_reg(32'h20, 32'hDEADBEEF); // ADDR_MAC_FAULT_CNT (RO)
        write_reg(32'h30, 32'hDEADBEEF); // Unmapped address
        read_reg(32'h30, rdata, resp);   // Unmapped read

        // 5. Pure Random AXI Transactions
        for (int k = 0; k < 15; k++) begin
            axil_seq_item rand_item = axil_seq_item::type_id::create("pure_rand_item");
            start_item(rand_item);
            if (!rand_item.randomize()) begin
                `uvm_error("RAND_ERR", "Failed to randomize axil_seq_item")
            end
            finish_item(rand_item);
        end

        `uvm_info("SEQ_DONE", "Finished SV-UVM Mac Random Sequence", UVM_MEDIUM)
    endtask

    task execute_mac_op(bit signed [7:0] a_val, bit signed [7:0] b_val, bit signed [15:0] c_val);
        bit [31:0] status_val;
        bit [31:0] out_val;
        bit [1:0]  resp;

        // Write A, B, C
        write_reg(32'h00, {24'd0, a_val});
        write_reg(32'h04, {24'd0, b_val});
        write_reg(32'h08, {16'd0, c_val});

        // Write CTRL with START=1
        write_reg(32'h0C, 32'h01);

        // Poll STATUS until valid (bit 1 is done/valid)
        for (int t = 0; t < 20; t++) begin
            read_reg(32'h14, status_val, resp);
            if (status_val[1]) break;
        end

        // Read OUT
        read_reg(32'h10, out_val, resp);
    endtask

endclass
