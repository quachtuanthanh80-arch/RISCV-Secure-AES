`timescale 1ns/1ps
// =============================================================================
// AES-256 AMBA AXI4-Lite Slave Wrapper (Slave 1 @ 0x8000_0000)
// - Registered AXI4-Lite FSM (independent AW / W capture, next-cycle B/RVALID)
// - Write-Only KEY0..7 & DIN0..3 (reads always return 32'h0)
// - Busy write-ignore & DOUT zero-gating
// - Immediate byte-parity latching on AXI write & continuous DOUT buffer check
// - 1-Cycle Synchronous Zeroization across all key/din/dout/parity/core regs
// =============================================================================
module aes256_axi #(
    parameter int CFG_MODE = 1,
    parameter int C_S_AXI_ADDR_WIDTH = 32,
    parameter int C_S_AXI_DATA_WIDTH = 32
)(
    input  logic                                 aclk,
    input  logic                                 aresetn,

    input  logic [C_S_AXI_ADDR_WIDTH-1:0]        s_axi_awaddr,
    input  logic [2:0]                           s_axi_awprot,
    input  logic                                 s_axi_awvalid,
    output logic                                 s_axi_awready,

    input  logic [C_S_AXI_DATA_WIDTH-1:0]        s_axi_wdata,
    input  logic [(C_S_AXI_DATA_WIDTH/8)-1:0]    s_axi_wstrb,
    input  logic                                 s_axi_wvalid,
    output logic                                 s_axi_wready,

    output logic [1:0]                           s_axi_bresp,
    output logic                                 s_axi_bvalid,
    input  logic                                 s_axi_bready,

    input  logic [C_S_AXI_ADDR_WIDTH-1:0]        s_axi_araddr,
    input  logic [2:0]                           s_axi_arprot,
    input  logic                                 s_axi_arvalid,
    output logic                                 s_axi_arready,

    output logic [C_S_AXI_DATA_WIDTH-1:0]        s_axi_rdata,
    output logic [1:0]                           s_axi_rresp,
    output logic                                 s_axi_rvalid,
    input  logic                                 s_axi_rready,

    output logic                                 irq
);

    localparam logic [1:0]  AXI_RESP_OKAY   = 2'b00;
    localparam logic [1:0]  AXI_RESP_SLVERR = 2'b10;
    localparam logic [31:0] IP_VERSION      = 32'hAE52_0100;

    function automatic logic [3:0] calc_word_p4(input logic [31:0] w);
        calc_word_p4 = {^(w[31:24]), ^(w[23:16]), ^(w[15:8]), ^(w[7:0])};
    endfunction

    // Registered AXI4-Lite Slave Channel State
    logic                                 aw_latched_q;
    logic                                 w_latched_q;
    logic [C_S_AXI_ADDR_WIDTH-1:0]        awaddr_q;
    logic [C_S_AXI_DATA_WIDTH-1:0]        wdata_q;
    logic [(C_S_AXI_DATA_WIDTH/8)-1:0]    wstrb_q;
    logic                                 bvalid_q;
    logic [1:0]                           bresp_q;

    logic                                 rvalid_q;
    logic [1:0]                           rresp_q;
    logic [C_S_AXI_DATA_WIDTH-1:0]        rdata_q;

    assign s_axi_awready = !aw_latched_q && !bvalid_q;
    assign s_axi_wready  = !w_latched_q  && !bvalid_q;
    assign s_axi_bvalid  = bvalid_q;
    assign s_axi_bresp   = bresp_q;

    assign s_axi_arready = !rvalid_q;
    assign s_axi_rvalid  = rvalid_q;
    assign s_axi_rresp   = rresp_q;
    assign s_axi_rdata   = rdata_q;

    wire aw_fire = s_axi_awvalid && s_axi_awready;
    wire w_fire  = s_axi_wvalid  && s_axi_wready;
    wire ar_fire = s_axi_arvalid && s_axi_arready;

    wire wr_commit = (aw_latched_q || aw_fire) && (w_latched_q || w_fire) && !bvalid_q;

    wire [C_S_AXI_ADDR_WIDTH-1:0]     eff_awaddr = aw_latched_q ? awaddr_q : s_axi_awaddr;
    wire [C_S_AXI_DATA_WIDTH-1:0]     eff_wdata  = w_latched_q  ? wdata_q  : s_axi_wdata;
    wire [(C_S_AXI_DATA_WIDTH/8)-1:0] eff_wstrb  = w_latched_q  ? wstrb_q  : s_axi_wstrb;

    // Address decoding (16-bit local offset within 0x8000_xxxx)
    wire       wr_aligned = (eff_awaddr[1:0] == 2'b00) && (eff_awaddr[15:8] == 8'h00);
    wire [7:0] wr_off     = eff_awaddr[7:0];
    wire       rd_aligned = (s_axi_araddr[1:0] == 2'b00) && (s_axi_araddr[15:8] == 8'h00);
    wire [7:0] rd_off     = s_axi_araddr[7:0];

    function automatic logic is_valid_reg_off(input logic [7:0] off);
        case (off)
            8'h00, 8'h04, 8'h08, 8'h0C, 8'h10, 8'h14, 8'h18, 8'h1C,
            8'h20, 8'h24, 8'h28, 8'h2C,
            8'h30, 8'h34, 8'h38, 8'h3C,
            8'h40, 8'h44, 8'h48: is_valid_reg_off = 1'b1;
`ifdef ENABLE_FI_DEMO
            8'h4C:               is_valid_reg_off = 1'b1;
`endif
            default:             is_valid_reg_off = 1'b0;
        endcase
    endfunction

    wire wr_addr_ok = wr_aligned && is_valid_reg_off(wr_off);
    wire rd_addr_ok = rd_aligned && is_valid_reg_off(rd_off);

    // Secret Input/Output Registers + Latched Byte-Parity
    logic [31:0] key_regs        [0:7];
    logic [3:0]  key_parity_regs [0:7];
    logic [3:0]  key_parity_odd_regs [0:7];
    logic [31:0] din_regs        [0:3];
    logic [3:0]  din_parity_regs [0:3];
    logic [3:0]  din_parity_odd_regs [0:3];
    logic [31:0] dout_regs       [0:3];
    logic [3:0]  dout_parity_regs[0:3];

    // Input parity per byte: CFG 1 keeps one full-byte bit (the datapath predictor consumes it);
    // CFG 2 splits it into even/odd bit positions so any two adjacent flips land in different groups.
    localparam logic [7:0] IN_PAR_MASK     = (CFG_MODE == 2) ? 8'h55 : ((CFG_MODE == 1) ? 8'hFF : 8'h00);
    localparam logic [7:0] IN_PAR_ODD_MASK = (CFG_MODE == 2) ? 8'hAA : 8'h00;
    wire [3:0] wr_in_p     = calc_word_p4(eff_wdata & {4{IN_PAR_MASK}});
    wire [3:0] wr_in_p_odd = calc_word_p4(eff_wdata & {4{IN_PAR_ODD_MASK}});

    // Control & Key-Reload Tracking Registers
    logic        start_pulse_q;
    logic        self_test_pulse_q;
    logic        sw_zeroize_pulse_q;
    logic        irq_en_q;
    logic        retry_en_q;
    logic [7:0]  key_written_mask_q;
    logic        key_reloaded_q;
    logic        dout_valid_buf_q;

`ifdef ENABLE_FI_DEMO
    logic [3:0]  fi_ctrl_q;
`endif

    // Core Connections
    logic [255:0] key_bus;
    logic [31:0]  key_p_bus;
    logic [31:0]  key_p_odd_bus;
    logic [127:0] din_bus;
    logic [15:0]  din_p_bus;
    logic [15:0]  din_p_odd_bus;

    assign key_bus = {key_regs[0], key_regs[1], key_regs[2], key_regs[3],
                      key_regs[4], key_regs[5], key_regs[6], key_regs[7]};
    assign key_p_bus = {key_parity_regs[0], key_parity_regs[1], key_parity_regs[2], key_parity_regs[3],
                        key_parity_regs[4], key_parity_regs[5], key_parity_regs[6], key_parity_regs[7]};
    assign key_p_odd_bus = {key_parity_odd_regs[0], key_parity_odd_regs[1], key_parity_odd_regs[2], key_parity_odd_regs[3],
                            key_parity_odd_regs[4], key_parity_odd_regs[5], key_parity_odd_regs[6], key_parity_odd_regs[7]};

    assign din_bus = {din_regs[0], din_regs[1], din_regs[2], din_regs[3]};
    assign din_p_bus = {din_parity_regs[0], din_parity_regs[1], din_parity_regs[2], din_parity_regs[3]};
    assign din_p_odd_bus = {din_parity_odd_regs[0], din_parity_odd_regs[1], din_parity_odd_regs[2], din_parity_odd_regs[3]};

    logic [127:0] core_dout;
    logic [15:0]  core_dout_p;
    logic [127:0] core_dout_capture;
    logic [15:0]  core_dout_p_capture;
    logic         core_enc_done_pulse;
    logic         core_st_inj_axi_dout;
    logic         core_busy;
    logic         core_done;
    logic         core_retry_active;
    logic         core_retry_occurred;
    logic         core_fault_alert;
    logic         core_st_pass;
    logic         core_st_fail;
    logic         core_zeroized;
    logic         core_par_flag;
    logic         core_fsm_flag;
    logic         core_dmr_flag;
    logic [3:0]   core_fault_count;
    logic         core_zeroize_en;

    // Continuous DOUT buffer parity check in hardened_aes and dmr_aes
    logic axi_dout_par_err;
    generate
        if (CFG_MODE != 0) begin : gen_axi_dout_chk
            logic [31:0] dout0_chk;
            assign dout0_chk = dout_regs[0] ^ (core_st_inj_axi_dout ? 32'h1 : 32'h0);
            assign axi_dout_par_err = (dout_valid_buf_q || core_st_inj_axi_dout) && (
                (calc_word_p4(dout0_chk)    != dout_parity_regs[0]) ||
                (calc_word_p4(dout_regs[1]) != dout_parity_regs[1]) ||
                (calc_word_p4(dout_regs[2]) != dout_parity_regs[2]) ||
                (calc_word_p4(dout_regs[3]) != dout_parity_regs[3])
            );
        end else begin : gen_no_axi_dout_chk
            assign axi_dout_par_err = 1'b0;
            wire _unused_dout_p = &{1'b0, core_st_inj_axi_dout,
                                    dout_parity_regs[0], dout_parity_regs[1],
                                    dout_parity_regs[2], dout_parity_regs[3]};
        end
    endgenerate

`ifdef VERILATOR_FI
    logic fi_axi_dout_par_sa0 = 1'b0;
    logic fi_axi_dout_par_sa1 = 1'b0;
    logic axi_dout_par_err_eff;
    assign axi_dout_par_err_eff = (axi_dout_par_err & ~fi_axi_dout_par_sa0) | fi_axi_dout_par_sa1;
`else
    logic axi_dout_par_err_eff;
    assign axi_dout_par_err_eff = axi_dout_par_err;
`endif

    aes256_core #(
        .CFG_MODE (CFG_MODE)
    ) u_aes_core (
        .clk                 (aclk),
        .rst_n               (aresetn),
        .start_i             (start_pulse_q),
        .self_test_start_i   (self_test_pulse_q),
        .sw_zeroize_i        (sw_zeroize_pulse_q),
        .ext_fault_i         (axi_dout_par_err_eff),
        .retry_en_i          (retry_en_q),
        .key_reloaded_i      (key_reloaded_q),
        .key_in              (key_bus),
        .key_p_in            (key_p_bus),
        .key_p_odd_in        (key_p_odd_bus),
        .din_in              (din_bus),
        .din_p_in            (din_p_bus),
        .din_p_odd_in        (din_p_odd_bus),
`ifdef ENABLE_FI_DEMO
        .fi_ctrl_i           (fi_ctrl_q),
`endif
        .dout_o              (core_dout),
        .dout_p_o            (core_dout_p),
        .dout_capture_o      (core_dout_capture),
        .dout_p_capture_o    (core_dout_p_capture),
        .enc_done_pulse_o    (core_enc_done_pulse),
        .st_inj_axi_dout_o   (core_st_inj_axi_dout),
        .busy_o              (core_busy),
        .done_o              (core_done),
        .retry_active_o      (core_retry_active),
        .retry_occurred_o    (core_retry_occurred),
        .fault_alert_o       (core_fault_alert),
        .self_test_pass_o    (core_st_pass),
        .self_test_fail_o    (core_st_fail),
        .zeroized_o          (core_zeroized),
        .parity_fault_flag_o (core_par_flag),
        .fsm_fault_flag_o    (core_fsm_flag),
        .dmr_fault_flag_o    (core_dmr_flag),
        .fault_count_o       (core_fault_count),
        .zeroize_en_o        (core_zeroize_en)
    );

    wire any_busy_or_alert = core_busy || start_pulse_q || self_test_pulse_q || core_fault_alert;
    wire dout_readable     = dout_valid_buf_q && core_done && !core_busy &&
                             !core_retry_active && !core_fault_alert && !core_zeroized && !axi_dout_par_err_eff;

    logic [1:0] cfg_id_val;
    assign cfg_id_val = CFG_MODE[1:0];

    logic [31:0] status_word;
    assign status_word = {
        14'h0,
        cfg_id_val,
        core_fault_count,
        2'b00,
        core_dmr_flag,
        core_fsm_flag,
        core_par_flag,
        core_zeroized,
        core_st_fail,
        core_st_pass,
        core_fault_alert,
        core_retry_occurred,
        core_done,
        core_busy
    };

    logic [31:0] ctrl_word;
    assign ctrl_word = {27'h0, retry_en_q, irq_en_q, 3'b000};

    // Read Data Mux (Key/DIN ALWAYS 0; DOUT gated to 0 whenever busy/retry/alert/fault)
    logic [31:0] rd_mux_data;
    always_comb begin
        rd_mux_data = 32'h0;
        case (rd_off)
            8'h00, 8'h04, 8'h08, 8'h0C, 8'h10, 8'h14, 8'h18, 8'h1C,
            8'h20, 8'h24, 8'h28, 8'h2C: rd_mux_data = 32'h0;
            8'h30: rd_mux_data = dout_readable ? dout_regs[0] : 32'h0;
            8'h34: rd_mux_data = dout_readable ? dout_regs[1] : 32'h0;
            8'h38: rd_mux_data = dout_readable ? dout_regs[2] : 32'h0;
            8'h3C: rd_mux_data = dout_readable ? dout_regs[3] : 32'h0;
            8'h40: rd_mux_data = ctrl_word;
            8'h44: rd_mux_data = status_word;
            8'h48: rd_mux_data = IP_VERSION;
`ifdef ENABLE_FI_DEMO
            8'h4C: rd_mux_data = {28'h0, fi_ctrl_q};
`endif
            default: rd_mux_data = 32'h0;
        endcase
    end

    // Sequential AXI4-Lite FSM, Register File & 1-Cycle Zeroization
    always_ff @(posedge aclk or negedge aresetn) begin
        if (!aresetn) begin
            aw_latched_q       <= 1'b0;
            w_latched_q        <= 1'b0;
            awaddr_q           <= {C_S_AXI_ADDR_WIDTH{1'b0}};
            wdata_q            <= {C_S_AXI_DATA_WIDTH{1'b0}};
            wstrb_q            <= {(C_S_AXI_DATA_WIDTH/8){1'b0}};
            bvalid_q           <= 1'b0;
            bresp_q            <= AXI_RESP_OKAY;
            rvalid_q           <= 1'b0;
            rresp_q            <= AXI_RESP_OKAY;
            rdata_q            <= {C_S_AXI_DATA_WIDTH{1'b0}};
            start_pulse_q      <= 1'b0;
            self_test_pulse_q  <= 1'b0;
            sw_zeroize_pulse_q <= 1'b0;
            irq_en_q           <= 1'b1;
            retry_en_q         <= 1'b1;
            key_written_mask_q <= 8'h00;
            key_reloaded_q     <= 1'b0;
            dout_valid_buf_q   <= 1'b0;
`ifdef ENABLE_FI_DEMO
            fi_ctrl_q          <= 4'd0;
`endif
            for (int i = 0; i < 8; i++) begin
                key_regs[i]        <= 32'h0;
                key_parity_regs[i] <= 4'h0;
                key_parity_odd_regs[i] <= 4'h0;
            end
            for (int i = 0; i < 4; i++) begin
                din_regs[i]         <= 32'h0;
                din_parity_regs[i]  <= 4'h0;
                din_parity_odd_regs[i] <= 4'h0;
                dout_regs[i]        <= 32'h0;
                dout_parity_regs[i] <= 4'h0;
            end
        end else begin
            // One-cycle control pulses auto-clear
            start_pulse_q      <= 1'b0;
            self_test_pulse_q  <= 1'b0;
            sw_zeroize_pulse_q <= 1'b0;
            key_reloaded_q     <= 1'b0;

            // AXI Write Response Handshake
            if (bvalid_q && s_axi_bready) begin
                bvalid_q <= 1'b0;
            end

            // Independent AW / W Capture & Registered Next-Cycle BVALID
            if (wr_commit) begin
                aw_latched_q <= 1'b0;
                w_latched_q  <= 1'b0;
                bvalid_q     <= 1'b1;
                bresp_q      <= wr_addr_ok ? AXI_RESP_OKAY : AXI_RESP_SLVERR;
            end else begin
                if (aw_fire) begin
                    aw_latched_q <= 1'b1;
                    awaddr_q     <= s_axi_awaddr;
                end
                if (w_fire) begin
                    w_latched_q <= 1'b1;
                    wdata_q     <= s_axi_wdata;
                    wstrb_q     <= s_axi_wstrb;
                end
            end

            // AXI Read Handshake & Registered Next-Cycle RVALID
            if (rvalid_q && s_axi_rready) begin
                rvalid_q <= 1'b0;
            end else if (ar_fire) begin
                rvalid_q <= 1'b1;
                rresp_q  <= rd_addr_ok ? AXI_RESP_OKAY : AXI_RESP_SLVERR;
                rdata_q  <= rd_addr_ok ? rd_mux_data   : 32'h0;
            end

            // M1 & B5: Capture DOUT at exact T=16 edge (never on self-test pass)
            if (core_enc_done_pulse && !core_zeroize_en) begin
                dout_regs[0]     <= core_dout_capture[127:96];
                dout_regs[1]     <= core_dout_capture[95:64];
                dout_regs[2]     <= core_dout_capture[63:32];
                dout_regs[3]     <= core_dout_capture[31:0];
                dout_valid_buf_q <= 1'b1;
                if (CFG_MODE == 1) begin
                    dout_parity_regs[0] <= core_dout_p_capture[15:12];
                    dout_parity_regs[1] <= core_dout_p_capture[11:8];
                    dout_parity_regs[2] <= core_dout_p_capture[7:4];
                    dout_parity_regs[3] <= core_dout_p_capture[3:0];
                end else if (CFG_MODE == 2) begin
                    dout_parity_regs[0] <= calc_word_p4(core_dout_capture[127:96]);
                    dout_parity_regs[1] <= calc_word_p4(core_dout_capture[95:64]);
                    dout_parity_regs[2] <= calc_word_p4(core_dout_capture[63:32]);
                    dout_parity_regs[3] <= calc_word_p4(core_dout_capture[31:0]);
                end
            end

            // 1-Cycle Synchronous Zeroization takes highest priority over AXI writes
            if (core_zeroize_en) begin
                for (int i = 0; i < 8; i++) begin
                    key_regs[i]        <= 32'h0;
                    key_parity_regs[i] <= 4'h0;
                    key_parity_odd_regs[i] <= 4'h0;
                end
                for (int i = 0; i < 4; i++) begin
                    din_regs[i]         <= 32'h0;
                    din_parity_regs[i]  <= 4'h0;
                    din_parity_odd_regs[i] <= 4'h0;
                    dout_regs[i]        <= 32'h0;
                    dout_parity_regs[i] <= 4'h0;
                end
                dout_valid_buf_q   <= 1'b0;
                key_written_mask_q <= 8'h00;
            end else if (wr_commit && wr_addr_ok) begin
                // KEY0..KEY7 (0x00..0x1C): Ignored when BUSY or FAULT_ALERT
                if (!any_busy_or_alert && (wr_off[7:5] == 3'b000)) begin
                    logic [2:0] kidx;
                    kidx = wr_off[4:2];
                    if (eff_wstrb[0]) begin
                        key_regs[kidx][7:0]      <= eff_wdata[7:0];
                        key_parity_regs[kidx][0] <= wr_in_p[0];
                        key_parity_odd_regs[kidx][0] <= wr_in_p_odd[0];
                    end
                    if (eff_wstrb[1]) begin
                        key_regs[kidx][15:8]     <= eff_wdata[15:8];
                        key_parity_regs[kidx][1] <= wr_in_p[1];
                        key_parity_odd_regs[kidx][1] <= wr_in_p_odd[1];
                    end
                    if (eff_wstrb[2]) begin
                        key_regs[kidx][23:16]    <= eff_wdata[23:16];
                        key_parity_regs[kidx][2] <= wr_in_p[2];
                        key_parity_odd_regs[kidx][2] <= wr_in_p_odd[2];
                    end
                    if (eff_wstrb[3]) begin
                        key_regs[kidx][31:24]    <= eff_wdata[31:24];
                        key_parity_regs[kidx][3] <= wr_in_p[3];
                        key_parity_odd_regs[kidx][3] <= wr_in_p_odd[3];
                    end
                    if (|eff_wstrb) begin
                        key_written_mask_q[kidx] <= 1'b1;
                    end
                end

                // DIN0..DIN3 (0x20..0x2C): Ignored when BUSY or FAULT_ALERT
                if (!any_busy_or_alert && (wr_off[7:4] == 4'h2)) begin
                    logic [1:0] didx;
                    didx = wr_off[3:2];
                    if (eff_wstrb[0]) begin
                        din_regs[didx][7:0]      <= eff_wdata[7:0];
                        din_parity_regs[didx][0] <= wr_in_p[0];
                        din_parity_odd_regs[didx][0] <= wr_in_p_odd[0];
                    end
                    if (eff_wstrb[1]) begin
                        din_regs[didx][15:8]     <= eff_wdata[15:8];
                        din_parity_regs[didx][1] <= wr_in_p[1];
                        din_parity_odd_regs[didx][1] <= wr_in_p_odd[1];
                    end
                    if (eff_wstrb[2]) begin
                        din_regs[didx][23:16]    <= eff_wdata[23:16];
                        din_parity_regs[didx][2] <= wr_in_p[2];
                        din_parity_odd_regs[didx][2] <= wr_in_p_odd[2];
                    end
                    if (eff_wstrb[3]) begin
                        din_regs[didx][31:24]    <= eff_wdata[31:24];
                        din_parity_regs[didx][3] <= wr_in_p[3];
                        din_parity_odd_regs[didx][3] <= wr_in_p_odd[3];
                    end
                end

                // CTRL (0x40)
                if (wr_off == 8'h40 && eff_wstrb[0]) begin
                    if (eff_wdata[2]) begin
                        sw_zeroize_pulse_q <= 1'b1;
                        dout_valid_buf_q   <= 1'b0;
                        key_written_mask_q <= 8'h00;
                    end else if (!any_busy_or_alert) begin
                        if (eff_wdata[0]) begin
                            start_pulse_q      <= 1'b1;
                            key_reloaded_q     <= (key_written_mask_q == 8'hFF);
                            key_written_mask_q <= 8'h00;
                            dout_valid_buf_q   <= 1'b0;
                        end else if (eff_wdata[1] && (CFG_MODE != 0)) begin
                            self_test_pulse_q <= 1'b1;
                            dout_valid_buf_q  <= 1'b0;
                        end
                        retry_en_q <= eff_wdata[4];
                    end
                    irq_en_q <= eff_wdata[3];
                end

`ifdef ENABLE_FI_DEMO
                if (wr_off == 8'h4C && eff_wstrb[0]) begin
                    fi_ctrl_q <= eff_wdata[3:0];
                end
`endif
            end
        end
    end

    assign irq = core_fault_alert && irq_en_q;

    wire _unused_axi = &{1'b0, s_axi_awprot, s_axi_arprot, eff_awaddr[31:16], s_axi_araddr[31:16],
                         core_dout, core_dout_p, core_dout_p_capture};

`ifdef FORMAL
    reg f_past_valid_axi = 1'b0;
    reg f_saw_key_wr = 1'b0;
    reg f_aw_only = 1'b0;
    reg f_w_only  = 1'b0;
    reg f_aw_w_same = 1'b0;
    reg [1:0] f_exp_bresp = 2'b00;
    reg [1:0] f_b_stall = 2'd0;
    reg [1:0] f_r_stall = 2'd0;

    always @(*) begin
        if (!f_past_valid_axi) assume(!aresetn);
    end

    always @(posedge aclk) begin
        f_past_valid_axi <= 1'b1;

        if (!aresetn) begin
            assert(!s_axi_bvalid);
            assert(!s_axi_rvalid);
            f_saw_key_wr <= 1'b0;
            f_aw_only    <= 1'b0;
            f_w_only     <= 1'b0;
            f_aw_w_same  <= 1'b0;
            f_exp_bresp  <= 2'b00;
            f_b_stall    <= 2'd0;
            f_r_stall    <= 2'd0;
        end else begin
            if (wr_commit) begin
                f_exp_bresp <= wr_addr_ok ? AXI_RESP_OKAY : AXI_RESP_SLVERR;
                if (wr_addr_ok && (wr_off <= 8'h1C) && (eff_wdata != 32'h0) && (|eff_wstrb))
                    f_saw_key_wr <= 1'b1;
            end
            if (aw_fire && !w_fire && !w_latched_q) f_aw_only <= 1'b1;
            if (w_fire && !aw_fire && !aw_latched_q) f_w_only  <= 1'b1;
            if (aw_fire && w_fire) f_aw_w_same <= 1'b1;
            if (bvalid_q && s_axi_bready) begin
                f_aw_only   <= 1'b0;
                f_w_only    <= 1'b0;
                f_aw_w_same <= 1'b0;
            end
            if (s_axi_bvalid && !s_axi_bready) begin
                if (f_b_stall != 2'd3) f_b_stall <= f_b_stall + 2'd1;
            end else f_b_stall <= 2'd0;
            if (s_axi_rvalid && !s_axi_rready) begin
                if (f_r_stall != 2'd3) f_r_stall <= f_r_stall + 2'd1;
            end else f_r_stall <= 2'd0;

            if (f_past_valid_axi && $past(aresetn)) begin
                // Standard AXI4-Lite master input assumptions
                if ($past(s_axi_awvalid) && !$past(s_axi_awready)) begin
                    assume(s_axi_awvalid);
                    assume(s_axi_awaddr == $past(s_axi_awaddr));
                    assume(s_axi_awprot == $past(s_axi_awprot));
                end
                if ($past(s_axi_wvalid) && !$past(s_axi_wready)) begin
                    assume(s_axi_wvalid);
                    assume(s_axi_wdata == $past(s_axi_wdata));
                    assume(s_axi_wstrb == $past(s_axi_wstrb));
                end
                if ($past(s_axi_arvalid) && !$past(s_axi_arready)) begin
                    assume(s_axi_arvalid);
                    assume(s_axi_araddr == $past(s_axi_araddr));
                    assume(s_axi_arprot == $past(s_axi_arprot));
                end

                // Slave B/R stability assertions
                if ($past(s_axi_bvalid) && !$past(s_axi_bready)) begin
                    assert(s_axi_bvalid);
                    assert(s_axi_bresp == $past(s_axi_bresp));
                end
                if ($past(s_axi_rvalid) && !$past(s_axi_rready)) begin
                    assert(s_axi_rvalid);
                    assert(s_axi_rdata == $past(s_axi_rdata));
                    assert(s_axi_rresp == $past(s_axi_rresp));
                end

                // Write response decode check
                if ($past(wr_commit)) begin
                    assert(s_axi_bvalid);
                    assert(s_axi_bresp == ($past(wr_addr_ok) ? AXI_RESP_OKAY : AXI_RESP_SLVERR));
                end

                // Read response decode, WO KEY/DIN (rdata==0 unconditionally), and DOUT gating
                if ($past(ar_fire)) begin
                    assert(s_axi_rvalid);
                    assert(s_axi_rresp == ($past(rd_addr_ok) ? AXI_RESP_OKAY : AXI_RESP_SLVERR));
                    if (!$past(rd_addr_ok)) begin
                        assert(s_axi_rdata == 32'h0);
                    end else if ($past(rd_off) <= 8'h2C) begin
                        assert(s_axi_rdata == 32'h0);
                    end else if ($past(rd_off) >= 8'h30 && $past(rd_off) <= 8'h3C && !$past(dout_readable)) begin
                        assert(s_axi_rdata == 32'h0);
                    end
                end

                // 1-Cycle Synchronous Zeroization of 100% of AXI secret & parity registers
                if ($past(core_zeroize_en)) begin
                    assert(key_regs[0] == 32'h0 && key_regs[1] == 32'h0 && key_regs[2] == 32'h0 && key_regs[3] == 32'h0);
                    assert(key_regs[4] == 32'h0 && key_regs[5] == 32'h0 && key_regs[6] == 32'h0 && key_regs[7] == 32'h0);
                    assert(key_parity_regs[0] == 4'h0 && key_parity_regs[1] == 4'h0 && key_parity_regs[2] == 4'h0 && key_parity_regs[3] == 4'h0);
                    assert(key_parity_regs[4] == 4'h0 && key_parity_regs[5] == 4'h0 && key_parity_regs[6] == 4'h0 && key_parity_regs[7] == 4'h0);
                    for (int i = 0; i < 8; i++) assert(key_parity_odd_regs[i] == 4'h0);
                    for (int i = 0; i < 4; i++) assert(din_parity_odd_regs[i] == 4'h0);
                    assert(din_regs[0] == 32'h0 && din_regs[1] == 32'h0 && din_regs[2] == 32'h0 && din_regs[3] == 32'h0);
                    assert(din_parity_regs[0] == 4'h0 && din_parity_regs[1] == 4'h0 && din_parity_regs[2] == 4'h0 && din_parity_regs[3] == 4'h0);
                    assert(dout_regs[0] == 32'h0 && dout_regs[1] == 32'h0 && dout_regs[2] == 32'h0 && dout_regs[3] == 32'h0);
                    assert(dout_parity_regs[0] == 4'h0 && dout_parity_regs[1] == 4'h0 && dout_parity_regs[2] == 4'h0 && dout_parity_regs[3] == 4'h0);
                    assert(dout_valid_buf_q == 1'b0);
                end

                // Non-vacuous reachability covers
                cover(f_aw_only && bvalid_q && s_axi_bresp == AXI_RESP_OKAY);
                cover(f_w_only  && bvalid_q && s_axi_bresp == AXI_RESP_OKAY);
                cover(f_aw_w_same && bvalid_q && s_axi_bresp == AXI_RESP_OKAY);
                cover($past(ar_fire && dout_readable && (rd_off >= 8'h30) && (rd_off <= 8'h3C)) &&
                      s_axi_rvalid && (s_axi_rresp == AXI_RESP_OKAY) && (s_axi_rdata != 32'h0));
                cover(f_saw_key_wr && $past(ar_fire) && ($past(rd_off) <= 8'h1C) && s_axi_rvalid && s_axi_rdata == 32'h0);
                cover($past(core_zeroize_en && (key_regs[0] != 32'h0 || din_regs[0] != 32'h0)) && core_zeroized && !core_fault_alert);
                cover($past(ar_fire) && !$past(rd_addr_ok) && s_axi_rresp == AXI_RESP_SLVERR);
                cover(f_b_stall >= 2'd2);
                cover(f_r_stall >= 2'd2);
            end
        end
    end
`endif

endmodule
