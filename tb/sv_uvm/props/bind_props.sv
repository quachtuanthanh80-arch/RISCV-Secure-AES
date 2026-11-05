`timescale 1ns/1ps

// Bind Axi properties to secure_mac_axi
bind secure_mac_axi axi_props #(
    .ADDR_WIDTH(C_S_AXI_ADDR_WIDTH),
    .DATA_WIDTH(C_S_AXI_DATA_WIDTH)
) u_bind_axi_props (
    .aclk(aclk),
    .aresetn(aresetn),
    .s_axi_awaddr(s_axi_awaddr),
    .s_axi_awvalid(s_axi_awvalid),
    .s_axi_awready(s_axi_awready),
    .s_axi_wdata(s_axi_wdata),
    .s_axi_wstrb(s_axi_wstrb),
    .s_axi_wvalid(s_axi_wvalid),
    .s_axi_wready(s_axi_wready),
    .s_axi_bresp(s_axi_bresp),
    .s_axi_bvalid(s_axi_bvalid),
    .s_axi_bready(s_axi_bready),
    .s_axi_araddr(s_axi_araddr),
    .s_axi_arvalid(s_axi_arvalid),
    .s_axi_arready(s_axi_arready),
    .s_axi_rdata(s_axi_rdata),
    .s_axi_rresp(s_axi_rresp),
    .s_axi_rvalid(s_axi_rvalid),
    .s_axi_rready(s_axi_rready)
);

// Bind Mac properties to secure_mac
bind secure_mac mac_props #(
    .OUT_WIDTH(OUT_WIDTH)
) u_bind_mac_props (
    .clk(clk),
    .rst_n(rst_n),
    .start(start),
    .valid_d1(valid_d1),
    .valid_d1_n(valid_d1_n),
    .valid_d2(valid_d2),
    .valid_d2_n(valid_d2_n),
    .valid_d3(valid_d3),
    .valid_d3_n(valid_d3_n),
    .valid(valid),
    .fault_detected(fault_detected),
    .rollback(rollback),
    .shadow_acc_corrupted(shadow_acc_corrupted),
    .out(out),
    .shadow_accumulator(shadow_accumulator)
);

// Bind Hazard properties to hazard_unit
bind hazard_unit hazard_props u_bind_hazard_props (
    .clk(clk),
    .rst_n(rst_n),
    .rs1_addr_EX(rs1_addr_EX),
    .rs2_addr_EX(rs2_addr_EX),
    .rd_addr_MEM(rd_addr_MEM),
    .RegWrite_MEM(RegWrite_MEM),
    .rd_addr_WB(rd_addr_WB),
    .RegWrite_WB(RegWrite_WB),
    .MemRead_EX(MemRead_EX),
    .rd_addr_EX(rd_addr_EX),
    .RegWrite_EX(RegWrite_EX),
    .rs1_addr_ID(rs1_addr_ID),
    .rs2_addr_ID(rs2_addr_ID),
    .Branch_ID(Branch_ID),
    .branch_taken_ID(branch_taken_ID),
    .jump_ID(jump_ID),
    .is_jalr_ID(is_jalr_ID),
    .forwardA_EX(forwardA_EX),
    .forwardB_EX(forwardB_EX),
    .stall_IF(stall_IF),
    .stall_ID(stall_ID),
    .stall_EX(stall_EX),
    .stall_MEM(stall_MEM),
    .flush_ID(flush_ID),
    .flush_EX(flush_EX),
    .branch_raw_hazard(branch_raw_hazard)
);
