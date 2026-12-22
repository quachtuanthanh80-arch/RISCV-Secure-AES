`timescale 1ns/1ps
// =============================================================================
// AES-256 Iterative Core (NIST FIPS 197, 14 Rounds, 16 Cycles Constant-Time)
// Supports 3 Parameterized Configurations:
//   CFG_MODE = 0 : baseline_aes (no parity, no dual-rail, no retry, no self-test)
//   CFG_MODE = 1 : hardened_aes (full byte-parity + dual-rail FSM/rcnt + hybrid retry/zeroize + self-test)
//   CFG_MODE = 2 : dmr_aes      (dual lockstep cores + dual-rail FSM/rcnt + hybrid retry/zeroize + self-test)
// =============================================================================
module aes256_core #(
    parameter int CFG_MODE = 1
)(
    input  logic         clk,
    input  logic         rst_n,

    input  logic         start_i,
    input  logic         self_test_start_i,
    input  logic         sw_zeroize_i,
    input  logic         ext_fault_i,
    input  logic         retry_en_i,
    input  logic         key_reloaded_i,

    input  logic [255:0] key_in,
    input  logic [31:0]  key_p_in,
    input  logic [31:0]  key_p_odd_in,
    input  logic [127:0] din_in,
    input  logic [15:0]  din_p_in,
    input  logic [15:0]  din_p_odd_in,

`ifdef ENABLE_FI_DEMO
    input  logic [3:0]   fi_ctrl_i,
`endif

    output logic [127:0] dout_o,
    output logic [15:0]  dout_p_o,
    output logic [127:0] dout_capture_o,
    output logic [15:0]  dout_p_capture_o,
    output logic         enc_done_pulse_o,
    output logic         st_inj_axi_dout_o,
    output logic         busy_o,
    output logic         done_o,
    output logic         retry_active_o,
    output logic         retry_occurred_o,
    output logic         fault_alert_o,
    output logic         self_test_pass_o,
    output logic         self_test_fail_o,
    output logic         zeroized_o,
    output logic         parity_fault_flag_o,
    output logic         fsm_fault_flag_o,
    output logic         dmr_fault_flag_o,
    output logic [3:0]   fault_count_o,
    output logic         zeroize_en_o
);

    localparam logic [3:0] ST_IDLE    = 4'd0;
    localparam logic [3:0] ST_INIT    = 4'd1;
    localparam logic [3:0] ST_ROUND   = 4'd2;
    localparam logic [3:0] ST_FINAL   = 4'd3;
    localparam logic [3:0] ST_DONE    = 4'd4;
    localparam logic [3:0] ST_RETRY   = 4'd5;
    localparam logic [3:0] ST_ST_PAR1 = 4'd6;
    localparam logic [3:0] ST_ST_PAR2 = 4'd7;
    localparam logic [3:0] ST_ST_FSM  = 4'd8;
    localparam logic [3:0] ST_ST_RCNT = 4'd9;
    localparam logic [3:0] ST_ST_EVAL = 4'd10;

    function automatic logic [15:0] calc_p16(input logic [127:0] d);
        int i;
        begin
            calc_p16 = 16'h0;
            for (i = 0; i < 16; i = i + 1) begin
                calc_p16[15 - i] = ^(d[127 - 8*i -: 8]);
            end
        end
    endfunction

    function automatic logic [31:0] calc_p32(input logic [255:0] k);
        int i;
        begin
            calc_p32 = 32'h0;
            for (i = 0; i < 32; i = i + 1) begin
                calc_p32[31 - i] = ^(k[255 - 8*i -: 8]);
            end
        end
    endfunction

    function automatic logic [7:0] get_rcon(input logic [3:0] rcnt);
        case (rcnt)
            4'd1:    get_rcon = 8'h01;
            4'd3:    get_rcon = 8'h02;
            4'd5:    get_rcon = 8'h04;
            4'd7:    get_rcon = 8'h08;
            4'd9:    get_rcon = 8'h10;
            4'd11:   get_rcon = 8'h20;
            4'd13:   get_rcon = 8'h40;
            default: get_rcon = 8'h00;
        endcase
    endfunction

    // Primary Control Registers
    logic [3:0]   fsm_state_q, next_fsm_state;
    (* dont_touch = "true" *) logic [3:0] fsm_state_n_q;
    logic [3:0]   round_cnt_q, next_round_cnt;
    (* dont_touch = "true" *) logic [3:0] round_cnt_n_q;

    // Primary Datapath Secret Registers
    logic [127:0] state_reg;
    logic [15:0]  state_p_reg;
    logic [255:0] ks_reg;
    logic [31:0]  ks_p_reg;
    logic [127:0] dout_reg;
    logic [15:0]  dout_p_reg;

    // Status & Fault-Policy Registers
    logic         busy_q;
    logic         done_q;
    logic         retry_active_q;
    logic         retry_occurred_q;
    logic         session_retry_used_q;
    logic         fault_alert_q;
    logic         self_test_pass_q;
    logic         self_test_fail_q;
    logic         zeroized_q;
    logic         parity_fault_flag_q;
    logic         fsm_fault_flag_q;
    logic         dmr_fault_flag_q;
    logic [3:0]   fault_count_q;

    // Self-Test Latch Flags
    logic         st_active_q;
    logic         st_par1_ok_q;
    logic         st_par2_ok_q;
    logic         st_fsm_ok_q;
    logic         st_rcnt_ok_q;

    // FI Demo Signals (Production-clean when ENABLE_FI_DEMO is undefined)
    logic         fi_par_inj, fi_fsm_inj, fi_data_inj, fi_latent_mask;
`ifdef ENABLE_FI_DEMO
    assign fi_par_inj     = fi_ctrl_i[0];
    assign fi_fsm_inj     = fi_ctrl_i[1];
    assign fi_data_inj    = fi_ctrl_i[2];
    assign fi_latent_mask = fi_ctrl_i[3];
`else
    assign fi_par_inj     = 1'b0;
    assign fi_fsm_inj     = 1'b0;
    assign fi_data_inj    = 1'b0;
    assign fi_latent_mask = 1'b0;
`endif

    // Self-Test Injection Controls (strictly gated by st_active_q)
    logic st_inj_par1, st_inj_par2, st_inj_fsm, st_inj_rcnt;
    assign st_inj_par1       = st_active_q && (fsm_state_q == ST_ST_PAR1);
    assign st_inj_par2       = st_active_q && (fsm_state_q == ST_ST_PAR2);
    assign st_inj_fsm        = st_active_q && (fsm_state_q == ST_ST_FSM);
    assign st_inj_rcnt       = st_active_q && (fsm_state_q == ST_ST_RCNT);
    assign st_inj_axi_dout_o = st_inj_par2 && (CFG_MODE != 0);

    // -------------------------------------------------------------------------
    // Primary AES-256 Round Datapath (Shared across all 3 CFG_MODE variants)
    // -------------------------------------------------------------------------
    logic [127:0] state_sbox_in;
    assign state_sbox_in = state_reg ^ (fi_data_inj ? 128'h1 : 128'h0);

    logic [127:0] sb_out;
    logic [15:0]  sb_p_out;
    genvar gi;
    generate
        for (gi = 0; gi < 16; gi++) begin : gen_subbytes
            if (CFG_MODE == 1) begin : gen_sb_par
                aes256_sbox #(
                    .ENABLE_PARITY (1'b1)
                ) u_sbox (
                    .a   (state_sbox_in[127 - 8*gi -: 8]),
                    .y   (sb_out[127 - 8*gi -: 8]),
                    .p_y (sb_p_out[15 - gi])
                );
            end else begin : gen_sb_nopar
                logic p_unused_sb;
                aes256_sbox #(
                    .ENABLE_PARITY (1'b0)
                ) u_sbox (
                    .a   (state_sbox_in[127 - 8*gi -: 8]),
                    .y   (sb_out[127 - 8*gi -: 8]),
                    .p_y (p_unused_sb)
                );
                assign sb_p_out[15 - gi] = 1'b0;
                wire _unused_p = &{1'b0, p_unused_sb};
            end
        end
    endgenerate

    // Optional Verilator Fault-Injection Masks (absent in synthesis and default sim)
`ifdef VERILATOR_FI
    logic [127:0] fi_sbox_xor = 128'h0;
    logic [127:0] fi_sbox_sa0 = 128'h0;
    logic [127:0] fi_sbox_sa1 = 128'h0;
    logic [127:0] sb_out_eff;
    assign sb_out_eff = ((sb_out ^ fi_sbox_xor) & ~fi_sbox_sa0) | fi_sbox_sa1;
`else
    logic [127:0] sb_out_eff;
    assign sb_out_eff = sb_out;
`endif

    // ShiftRows permutation: S_sr[r, c] = S_sb[r, (c + r) % 4]
    logic [127:0] sr_out;
    logic [15:0]  sr_p_out;
    assign sr_out = {
        sb_out_eff[127:120], sb_out_eff[ 87: 80], sb_out_eff[ 47: 40], sb_out_eff[  7:  0],
        sb_out_eff[ 95: 88], sb_out_eff[ 55: 48], sb_out_eff[ 15:  8], sb_out_eff[103: 96],
        sb_out_eff[ 63: 56], sb_out_eff[ 23: 16], sb_out_eff[111:104], sb_out_eff[ 71: 64],
        sb_out_eff[ 31: 24], sb_out_eff[119:112], sb_out_eff[ 79: 72], sb_out_eff[ 39: 32]
    };
    assign sr_p_out = {
        sb_p_out[15], sb_p_out[10], sb_p_out[ 5], sb_p_out[ 0],
        sb_p_out[11], sb_p_out[ 6], sb_p_out[ 1], sb_p_out[12],
        sb_p_out[ 7], sb_p_out[ 2], sb_p_out[13], sb_p_out[ 8],
        sb_p_out[ 3], sb_p_out[14], sb_p_out[ 9], sb_p_out[ 4]
    };

    // MixColumns + Exact Parity Prediction
    logic [127:0] mc_out;
    logic [15:0]  mc_p_out;
    aes256_mixcolumns #(
        .ENABLE_PARITY (CFG_MODE == 1)
    ) u_mixcol (
        .state_in   (sr_out),
        .parity_in  (sr_p_out),
        .state_out  (mc_out),
        .parity_out (mc_p_out)
    );

`ifdef VERILATOR_FI
    logic [127:0] fi_mc_xor = 128'h0;
    logic [127:0] fi_mc_sa0 = 128'h0;
    logic [127:0] fi_mc_sa1 = 128'h0;
    logic [127:0] mc_out_eff;
    assign mc_out_eff = ((mc_out ^ fi_mc_xor) & ~fi_mc_sa0) | fi_mc_sa1;
`else
    logic [127:0] mc_out_eff;
    assign mc_out_eff = mc_out;
`endif

    // AddRoundKey
    logic [127:0] rk_cur;
    logic [15:0]  rk_p_cur;
    assign rk_cur   = ks_reg[127:0];
    assign rk_p_cur = ks_p_reg[15:0];

    logic [127:0] round_next_state, final_next_state;
    logic [15:0]  round_next_p, final_next_p;
    assign round_next_state = mc_out_eff ^ rk_cur;
    assign round_next_p     = mc_p_out ^ rk_p_cur;
    assign final_next_state = sr_out ^ rk_cur;
    assign final_next_p     = sr_p_out ^ rk_p_cur;

    // On-the-Fly Key Schedule
    logic [255:0] ks_next;
    logic [31:0]  ks_p_next;
    aes256_keysched #(
        .ENABLE_PARITY (CFG_MODE == 1)
    ) u_keysched (
        .ks_in        (ks_reg),
        .ks_p_in      (ks_p_reg),
        .use_rot_rcon (round_cnt_q[0]),
        .rcon_byte    (get_rcon(round_cnt_q)),
        .ks_out       (ks_next),
        .ks_p_out     (ks_p_next)
    );

`ifdef VERILATOR_FI
    logic [255:0] fi_ks_xor = 256'h0;
    logic [255:0] fi_ks_sa0 = 256'h0;
    logic [255:0] fi_ks_sa1 = 256'h0;
    logic [255:0] ks_next_eff;
    assign ks_next_eff = ((ks_next ^ fi_ks_xor) & ~fi_ks_sa0) | fi_ks_sa1;
`else
    logic [255:0] ks_next_eff;
    assign ks_next_eff = ks_next;
`endif

    // Forward declaration of runtime fault signal for DMR clear on retry
    logic any_runtime_fault;

    // -------------------------------------------------------------------------
    // Redundant Lockstep Core B (Only compiled for CFG_MODE == 2 : dmr_aes)
    // -------------------------------------------------------------------------
    logic [127:0] state_b_reg;
    logic [255:0] ks_b_reg;
    logic [127:0] dout_b_reg;
    logic         dmr_err_state, dmr_err_ks, dmr_err_dout, dmr_fault_raw;

    generate
        if (CFG_MODE == 2) begin : gen_dmr_core
            (* dont_touch = "true" *) logic [127:0] sb_b_out;
            (* dont_touch = "true" *) logic [127:0] sr_b_out;
            (* dont_touch = "true" *) logic [127:0] mc_b_out;
            (* dont_touch = "true" *) logic [255:0] ks_b_next;

            genvar gb;
            for (gb = 0; gb < 16; gb++) begin : gen_subbytes_b
                logic pb_unused;
                aes256_sbox #(
                    .ENABLE_PARITY (1'b0)
                ) u_sbox_b (
                    .a   (state_b_reg[127 - 8*gb -: 8]),
                    .y   (sb_b_out[127 - 8*gb -: 8]),
                    .p_y (pb_unused)
                );
                wire _unused_pb = &{1'b0, pb_unused};
            end

            assign sr_b_out = {
                sb_b_out[127:120], sb_b_out[ 87: 80], sb_b_out[ 47: 40], sb_b_out[  7:  0],
                sb_b_out[ 95: 88], sb_b_out[ 55: 48], sb_b_out[ 15:  8], sb_b_out[103: 96],
                sb_b_out[ 63: 56], sb_b_out[ 23: 16], sb_b_out[111:104], sb_b_out[ 71: 64],
                sb_b_out[ 31: 24], sb_b_out[119:112], sb_b_out[ 79: 72], sb_b_out[ 39: 32]
            };

            logic [15:0] mc_b_p_unused;
            aes256_mixcolumns #(
                .ENABLE_PARITY (1'b0)
            ) u_mixcol_b (
                .state_in   (sr_b_out),
                .parity_in  (16'h0),
                .state_out  (mc_b_out),
                .parity_out (mc_b_p_unused)
            );
            wire _unused_mcb = &{1'b0, mc_b_p_unused};

            logic [31:0] ks_b_p_unused;
            aes256_keysched #(
                .ENABLE_PARITY (1'b0)
            ) u_keysched_b (
                .ks_in        (ks_b_reg),
                .ks_p_in      (32'h0),
                .use_rot_rcon (round_cnt_q[0]),
                .rcon_byte    (get_rcon(round_cnt_q)),
                .ks_out       (ks_b_next),
                .ks_p_out     (ks_b_p_unused)
            );
            wire _unused_ksb = &{1'b0, ks_b_p_unused};

            always_ff @(posedge clk or negedge rst_n) begin
                if (!rst_n) begin
                    state_b_reg <= 128'h0;
                    ks_b_reg    <= 256'h0;
                    dout_b_reg  <= 128'h0;
                end else if (zeroize_en_o || any_runtime_fault) begin
                    state_b_reg <= 128'h0;
                    ks_b_reg    <= 256'h0;
                    dout_b_reg  <= 128'h0;
                end else begin
                    case (fsm_state_q)
                        ST_INIT: begin
                            state_b_reg <= din_in ^ key_in[255:128];
                            ks_b_reg    <= key_in;
                        end
                        ST_ROUND: begin
                            state_b_reg <= mc_b_out ^ ks_b_reg[127:0];
                            ks_b_reg    <= ks_b_next;
                        end
                        ST_FINAL: begin
                            dout_b_reg  <= sr_b_out ^ ks_b_reg[127:0];
                        end
                        default: ;
                    endcase
                end
            end

            logic [127:0] state_b_chk;
            logic [255:0] ks_b_chk;
            logic [127:0] dout_b_chk;
            assign state_b_chk   = state_b_reg ^ ((st_inj_par1 || fi_par_inj) ? 128'h1 : 128'h0);
            assign ks_b_chk      = ks_b_reg    ^ (st_inj_par1 ? 256'h1 : 256'h0);
            assign dout_b_chk    = dout_b_reg  ^ ((st_inj_par1 || st_inj_par2) ? 128'h1 : 128'h0);

            // Lockstep comparison in 32-bit slices: one 256-bit compare maps to a 22-CARRY4 chain that misses 10 ns
            (* keep = "true" *) logic [3:0] state_ne, dout_ne;
            (* keep = "true" *) logic [7:0] ks_ne;
            for (gb = 0; gb < 8; gb++) begin : gen_cmp_slice
                assign ks_ne[gb] = (ks_reg[32*gb +: 32] != ks_b_chk[32*gb +: 32]);
                if (gb < 4) begin : gen_cmp_128
                    assign state_ne[gb] = (state_reg[32*gb +: 32] != state_b_chk[32*gb +: 32]);
                    assign dout_ne[gb]  = (dout_reg[32*gb +: 32]  != dout_b_chk[32*gb +: 32]);
                end
            end
`ifdef VERILATOR_FI
            logic fi_dmr_err_state_sa0 = 1'b0, fi_dmr_err_state_sa1 = 1'b0;
            logic fi_dmr_err_ks_sa0    = 1'b0, fi_dmr_err_ks_sa1    = 1'b0;
            logic fi_dmr_err_dout_sa0  = 1'b0, fi_dmr_err_dout_sa1  = 1'b0;
            logic fi_dmr_fault_sa0     = 1'b0, fi_dmr_fault_sa1     = 1'b0;
            logic dmr_err_state_raw, dmr_err_ks_raw, dmr_err_dout_raw, dmr_fault_comb;
            assign dmr_err_state_raw = !fi_latent_mask && (|state_ne);
            assign dmr_err_ks_raw    = !fi_latent_mask && (|ks_ne);
            assign dmr_err_dout_raw  = !fi_latent_mask && (|dout_ne);
            assign dmr_err_state     = (dmr_err_state_raw & ~fi_dmr_err_state_sa0) | fi_dmr_err_state_sa1;
            assign dmr_err_ks        = (dmr_err_ks_raw    & ~fi_dmr_err_ks_sa0)    | fi_dmr_err_ks_sa1;
            assign dmr_err_dout      = (dmr_err_dout_raw  & ~fi_dmr_err_dout_sa0)  | fi_dmr_err_dout_sa1;
            assign dmr_fault_comb    = dmr_err_state || dmr_err_ks || dmr_err_dout;
            assign dmr_fault_raw     = (dmr_fault_comb & ~fi_dmr_fault_sa0) | fi_dmr_fault_sa1;
`else
            assign dmr_err_state = !fi_latent_mask && (|state_ne);
            assign dmr_err_ks    = !fi_latent_mask && (|ks_ne);
            assign dmr_err_dout  = !fi_latent_mask && (|dout_ne);
            assign dmr_fault_raw = dmr_err_state || dmr_err_ks || dmr_err_dout;
`endif
        end else begin : gen_no_dmr
            assign state_b_reg   = 128'h0;
            assign ks_b_reg      = 256'h0;
            assign dout_b_reg    = 128'h0;
            assign dmr_err_state = 1'b0;
            assign dmr_err_ks    = 1'b0;
            assign dmr_err_dout  = 1'b0;
            assign dmr_fault_raw = 1'b0;
            wire _unused_dmr = &{1'b0, state_b_reg, ks_b_reg, dout_b_reg};
        end
    endgenerate

    // -------------------------------------------------------------------------
    // Parity Checker & Dual-Rail Control Comparators
    // -------------------------------------------------------------------------
    logic par_err_state, par_err_ks, par_err_din, par_err_key, par_err_in, par_err_dout;
    logic par_err_din_even, par_err_din_odd, par_err_key_even, par_err_key_odd;
    logic parity_fault_raw;
    logic fsm_state_err_raw, rcnt_err_raw, fsm_fault_raw;
    logic fsm_inj_match, rcnt_inj_match;

    generate
        if (CFG_MODE == 1) begin : gen_parity_chk
            assign par_err_din_even = 1'b0;
            assign par_err_din_odd = 1'b0;
            assign par_err_key_even = 1'b0;
            assign par_err_key_odd = 1'b0;
            wire _unused_podd = &{1'b0, key_p_odd_in, din_p_odd_in,
                                  par_err_din_even, par_err_din_odd, par_err_key_even, par_err_key_odd};
            // B1: Check state_sbox_in directly so pre-S-Box wire faults (incl. FI_CTRL[2]) are caught
            logic [127:0] state_chk;
            logic [255:0] ks_chk;
            logic [127:0] din_chk;
            logic [255:0] key_chk;
            logic [127:0] dout_chk;

            assign state_chk = state_sbox_in ^ ((st_inj_par1 || fi_par_inj) ? 128'h1 : 128'h0);
            assign ks_chk    = ks_reg        ^ (st_inj_par1 ? 256'h1 : 256'h0);
            assign din_chk   = din_in        ^ (st_inj_par1 ? 128'h1 : 128'h0);
            assign key_chk   = key_in        ^ (st_inj_par1 ? 256'h1 : 256'h0);
            assign dout_chk  = dout_reg      ^ (st_inj_par2 ? 128'h1 : 128'h0);

`ifdef VERILATOR_FI
            logic fi_par_err_state_sa0 = 1'b0, fi_par_err_state_sa1 = 1'b0;
            logic fi_par_err_ks_sa0    = 1'b0, fi_par_err_ks_sa1    = 1'b0;
            logic fi_par_err_din_sa0   = 1'b0, fi_par_err_din_sa1   = 1'b0;
            logic fi_par_err_key_sa0   = 1'b0, fi_par_err_key_sa1   = 1'b0;
            logic fi_par_err_dout_sa0  = 1'b0, fi_par_err_dout_sa1  = 1'b0;
            logic fi_parity_fault_sa0  = 1'b0, fi_parity_fault_sa1  = 1'b0;
            logic par_err_state_raw, par_err_ks_raw, par_err_din_raw, par_err_key_raw, par_err_dout_raw, par_fault_comb;
            assign par_err_state_raw = !fi_latent_mask && (calc_p16(state_chk) != state_p_reg);
            assign par_err_ks_raw    = !fi_latent_mask && (calc_p32(ks_chk)    != ks_p_reg);
            assign par_err_din_raw   = !fi_latent_mask && (calc_p16(din_chk)   != din_p_in);
            assign par_err_key_raw   = !fi_latent_mask && (calc_p32(key_chk)   != key_p_in);
            assign par_err_dout_raw  = !fi_latent_mask && (calc_p16(dout_chk)  != dout_p_reg);
            assign par_err_state     = (par_err_state_raw & ~fi_par_err_state_sa0) | fi_par_err_state_sa1;
            assign par_err_ks        = (par_err_ks_raw    & ~fi_par_err_ks_sa0)    | fi_par_err_ks_sa1;
            assign par_err_din       = (par_err_din_raw   & ~fi_par_err_din_sa0)   | fi_par_err_din_sa1;
            assign par_err_key       = (par_err_key_raw   & ~fi_par_err_key_sa0)   | fi_par_err_key_sa1;
            assign par_err_in        = par_err_din || par_err_key;
            assign par_err_dout      = (par_err_dout_raw  & ~fi_par_err_dout_sa0)  | fi_par_err_dout_sa1;
            assign par_fault_comb    = par_err_state || par_err_ks || par_err_in || par_err_dout;
            assign parity_fault_raw  = (par_fault_comb & ~fi_parity_fault_sa0) | fi_parity_fault_sa1;
`else
            assign par_err_state = !fi_latent_mask && (calc_p16(state_chk) != state_p_reg);
            assign par_err_ks    = !fi_latent_mask && (calc_p32(ks_chk)    != ks_p_reg);
            assign par_err_din   = !fi_latent_mask && (calc_p16(din_chk)   != din_p_in);
            assign par_err_key   = !fi_latent_mask && (calc_p32(key_chk)   != key_p_in);
            assign par_err_in    = par_err_din || par_err_key;
            assign par_err_dout  = !fi_latent_mask && (calc_p16(dout_chk)  != dout_p_reg);

            assign parity_fault_raw = par_err_state || par_err_ks || par_err_in || par_err_dout;
`endif
        end else if (CFG_MODE == 2) begin : gen_in_parity_chk
            // key/din registers sit upstream of both lockstep cores, so a fault there is
            // common-mode and invisible to the DMR comparator. Even/odd interleaved parity
            // covers them: two adjacent flips always fall into different parity groups.
            // Self-test flips bits 1:0 so that each of the four checkers must fire.
            logic [127:0] din_chk;
            logic [255:0] key_chk;
            logic par_err_din_even_raw, par_err_din_odd_raw, par_err_key_even_raw, par_err_key_odd_raw;
            assign din_chk = din_in ^ (st_inj_par1 ? 128'h3 : 128'h0);
            assign key_chk = key_in ^ (st_inj_par1 ? 256'h3 : 256'h0);
            assign par_err_din_even_raw = !fi_latent_mask && (calc_p16(din_chk & {16{8'h55}}) != din_p_in);
            assign par_err_din_odd_raw  = !fi_latent_mask && (calc_p16(din_chk & {16{8'hAA}}) != din_p_odd_in);
            assign par_err_key_even_raw = !fi_latent_mask && (calc_p32(key_chk & {32{8'h55}}) != key_p_in);
            assign par_err_key_odd_raw  = !fi_latent_mask && (calc_p32(key_chk & {32{8'hAA}}) != key_p_odd_in);

`ifdef VERILATOR_FI
            logic fi_par_err_din_even_sa0 = 1'b0, fi_par_err_din_even_sa1 = 1'b0;
            logic fi_par_err_din_odd_sa0 = 1'b0, fi_par_err_din_odd_sa1 = 1'b0;
            logic fi_par_err_key_even_sa0 = 1'b0, fi_par_err_key_even_sa1 = 1'b0;
            logic fi_par_err_key_odd_sa0 = 1'b0, fi_par_err_key_odd_sa1 = 1'b0;
            logic fi_par_err_in_sa0 = 1'b0, fi_par_err_in_sa1 = 1'b0;
            assign par_err_din_even = (par_err_din_even_raw & ~fi_par_err_din_even_sa0) | fi_par_err_din_even_sa1;
            assign par_err_din_odd = (par_err_din_odd_raw & ~fi_par_err_din_odd_sa0) | fi_par_err_din_odd_sa1;
            assign par_err_key_even = (par_err_key_even_raw & ~fi_par_err_key_even_sa0) | fi_par_err_key_even_sa1;
            assign par_err_key_odd = (par_err_key_odd_raw & ~fi_par_err_key_odd_sa0) | fi_par_err_key_odd_sa1;
            assign par_err_in = ((par_err_din || par_err_key) & ~fi_par_err_in_sa0) | fi_par_err_in_sa1;
`else
            assign par_err_din_even = par_err_din_even_raw;
            assign par_err_din_odd = par_err_din_odd_raw;
            assign par_err_key_even = par_err_key_even_raw;
            assign par_err_key_odd = par_err_key_odd_raw;
            assign par_err_in = par_err_din || par_err_key;
`endif
            assign par_err_din = par_err_din_even || par_err_din_odd;
            assign par_err_key = par_err_key_even || par_err_key_odd;
            assign par_err_state    = 1'b0;
            assign par_err_ks       = 1'b0;
            assign par_err_dout     = 1'b0;
            assign parity_fault_raw = par_err_in;
            wire _unused_pin2 = &{1'b0, state_p_reg, ks_p_reg, dout_p_reg,
                                  sr_p_out, mc_p_out, round_next_p, final_next_p, ks_p_next};
        end else begin : gen_no_parity_chk
            assign par_err_din_even = 1'b0;
            assign par_err_din_odd = 1'b0;
            assign par_err_key_even = 1'b0;
            assign par_err_key_odd = 1'b0;
            wire _unused_podd = &{1'b0, key_p_odd_in, din_p_odd_in,
                                  par_err_din_even, par_err_din_odd, par_err_key_even, par_err_key_odd};
            assign par_err_state    = 1'b0;
            assign par_err_ks       = 1'b0;
            assign par_err_din      = 1'b0;
            assign par_err_key      = 1'b0;
            assign par_err_in       = 1'b0;
            assign par_err_dout     = 1'b0;
            assign parity_fault_raw = 1'b0;
            wire _unused_pin = &{1'b0, key_p_in, din_p_in, state_p_reg, ks_p_reg, dout_p_reg,
                                 sr_p_out, mc_p_out, round_next_p, final_next_p, ks_p_next};
        end

        if (CFG_MODE != 0) begin : gen_dr_chk
            logic [3:0] fsm_state_n_chk;
            logic [3:0] round_cnt_n_chk;
            assign fsm_state_n_chk = fsm_state_n_q ^ (st_inj_fsm  ? 4'hF : (fi_fsm_inj ? 4'h1 : 4'h0));
            assign round_cnt_n_chk = round_cnt_n_q ^ (st_inj_rcnt ? 4'hF : 4'h0);

`ifdef VERILATOR_FI
            logic [3:0] fi_fsm_xor_sa0 = 4'h0, fi_fsm_xor_sa1 = 4'h0;
            logic [3:0] fi_rcnt_xor_sa0 = 4'h0, fi_rcnt_xor_sa1 = 4'h0;
            logic fi_fsm_state_err_sa0 = 1'b0, fi_fsm_state_err_sa1 = 1'b0;
            logic fi_rcnt_err_sa0      = 1'b0, fi_rcnt_err_sa1      = 1'b0;
            logic fi_fsm_inj_match_sa0 = 1'b0, fi_fsm_inj_match_sa1 = 1'b0;
            logic fi_rcnt_inj_match_sa0= 1'b0, fi_rcnt_inj_match_sa1= 1'b0;
            logic fi_fsm_fault_sa0     = 1'b0, fi_fsm_fault_sa1     = 1'b0;
            logic [3:0] fsm_xor_eff, rcnt_xor_eff;
            logic fsm_err_comb, rcnt_err_comb, fsm_inj_comb, rcnt_inj_comb, fsm_fault_comb;
            assign fsm_xor_eff       = ((fsm_state_q ^ fsm_state_n_chk) & ~fi_fsm_xor_sa0)  | fi_fsm_xor_sa1;
            assign rcnt_xor_eff      = ((round_cnt_q ^ round_cnt_n_chk) & ~fi_rcnt_xor_sa0) | fi_rcnt_xor_sa1;
            assign fsm_err_comb      = !fi_latent_mask && (fsm_xor_eff != 4'hF);
            assign rcnt_err_comb     = !fi_latent_mask && (rcnt_xor_eff != 4'hF);
            assign fsm_state_err_raw = (fsm_err_comb  & ~fi_fsm_state_err_sa0) | fi_fsm_state_err_sa1;
            assign rcnt_err_raw      = (rcnt_err_comb & ~fi_rcnt_err_sa0)      | fi_rcnt_err_sa1;
            assign fsm_fault_comb    = fsm_state_err_raw || rcnt_err_raw;
            assign fsm_fault_raw     = (fsm_fault_comb & ~fi_fsm_fault_sa0) | fi_fsm_fault_sa1;
            assign fsm_inj_comb      = !fi_latent_mask && (fsm_xor_eff == 4'h0) && fsm_state_err_raw;
            assign rcnt_inj_comb     = !fi_latent_mask && (rcnt_xor_eff == 4'h0) && rcnt_err_raw;
            assign fsm_inj_match     = (fsm_inj_comb  & ~fi_fsm_inj_match_sa0)  | fi_fsm_inj_match_sa1;
            assign rcnt_inj_match    = (rcnt_inj_comb & ~fi_rcnt_inj_match_sa0) | fi_rcnt_inj_match_sa1;
`else
            assign fsm_state_err_raw = !fi_latent_mask && ((fsm_state_q ^ fsm_state_n_chk) != 4'hF);
            assign rcnt_err_raw      = !fi_latent_mask && ((round_cnt_q ^ round_cnt_n_chk) != 4'hF);
            assign fsm_fault_raw     = fsm_state_err_raw || rcnt_err_raw;
            assign fsm_inj_match     = !fi_latent_mask && ((fsm_state_q ^ fsm_state_n_chk) == 4'h0) && fsm_state_err_raw;
            assign rcnt_inj_match    = !fi_latent_mask && ((round_cnt_q ^ round_cnt_n_chk) == 4'h0) && rcnt_err_raw;
`endif
        end else begin : gen_no_dr_chk
            assign fsm_state_err_raw = 1'b0;
            assign rcnt_err_raw      = 1'b0;
            assign fsm_fault_raw     = 1'b0;
            assign fsm_inj_match     = 1'b0;
            assign rcnt_inj_match    = 1'b0;
            wire _unused_dr = &{1'b0, fsm_state_n_q, round_cnt_n_q,
                                fsm_state_err_raw, rcnt_err_raw,
                                st_active_q, legit_st_state, unauth_st_entry,
                                st_fsm_test_cyc, st_rcnt_test_cyc,
                                st_inj_par1, st_inj_par2, st_inj_fsm, st_inj_rcnt,
                                fi_par_inj, fi_fsm_inj, fi_latent_mask,
                                retry_en_i, key_reloaded_i, self_test_start_i};
        end
    endgenerate

    // -------------------------------------------------------------------------
    // Hybrid Safety + Security Fault Evaluation
    // -------------------------------------------------------------------------
    logic in_st_states, legit_st_state, unauth_st_entry;
    logic st_fsm_test_cyc, st_rcnt_test_cyc;
    logic in_init_state, in_round_states, in_idle_done;
    assign in_st_states     = (fsm_state_q >= ST_ST_PAR1) && (fsm_state_q <= ST_ST_EVAL);
    assign legit_st_state   = st_active_q && in_st_states;
    assign unauth_st_entry  = !st_active_q && in_st_states;
    assign st_fsm_test_cyc  = st_active_q && (fsm_state_q == ST_ST_FSM);
    assign st_rcnt_test_cyc = st_active_q && (fsm_state_q == ST_ST_RCNT);
    assign in_init_state    = (fsm_state_q == ST_INIT);
    assign in_round_states  = (fsm_state_q == ST_ROUND) || (fsm_state_q == ST_FINAL) || (fsm_state_q == ST_DONE);
    assign in_idle_done     = (fsm_state_q == ST_IDLE) && done_q;

    logic datapath_fault_active;
    assign datapath_fault_active = (CFG_MODE != 0) && !fault_alert_q && !legit_st_state && (
        (in_init_state   && par_err_in) ||
        (in_round_states && (parity_fault_raw || dmr_fault_raw)) ||
        (in_idle_done    && (par_err_in || par_err_dout || dmr_err_dout))
    );

    // Mask only the single comparator being tested on its exact self-test cycle;
    // any unauthorized jump into ST_ST_* triggers an immediate control fault.
    logic control_fault_active;
    assign control_fault_active = (CFG_MODE != 0) && !fault_alert_q && (
        unauth_st_entry ||
        (!st_fsm_test_cyc && !st_rcnt_test_cyc && fsm_fault_raw) ||
        (st_fsm_test_cyc  && rcnt_err_raw) ||
        (st_rcnt_test_cyc && fsm_state_err_raw)
    );

    logic ext_fault_active;
    assign ext_fault_active = (CFG_MODE != 0) && !fault_alert_q && !legit_st_state && ext_fault_i;

    assign any_runtime_fault = datapath_fault_active || control_fault_active || ext_fault_active;

    logic fault_escalate;
    assign fault_escalate = any_runtime_fault && (!retry_en_i || retry_active_q || session_retry_used_q);

    logic st_eval_fail;
    assign st_eval_fail = (CFG_MODE != 0) && st_active_q && (fsm_state_q == ST_ST_EVAL) &&
                          !(st_par1_ok_q && st_par2_ok_q && st_fsm_ok_q && st_rcnt_ok_q);

    assign zeroize_en_o = sw_zeroize_i || fault_escalate || st_eval_fail;

    // -------------------------------------------------------------------------
    // Next-State Logic (Dual-Rail Synchronized)
    // -------------------------------------------------------------------------
    always_comb begin
        next_fsm_state = fsm_state_q;
        next_round_cnt = round_cnt_q;

        if (zeroize_en_o) begin
            next_fsm_state = ST_IDLE;
            next_round_cnt = 4'd0;
        end else if (any_runtime_fault) begin
            next_fsm_state = ST_RETRY;
            next_round_cnt = 4'd0;
        end else begin
            case (fsm_state_q)
                ST_IDLE: begin
                    next_round_cnt = 4'd0;
                    if (!fault_alert_q) begin
                        if (start_i) begin
                            next_fsm_state = ST_INIT;
                        end else if ((CFG_MODE != 0) && self_test_start_i) begin
                            next_fsm_state = ST_ST_PAR1;
                        end
                    end
                end
                ST_RETRY: begin
                    next_fsm_state = ST_INIT;
                    next_round_cnt = 4'd0;
                end
                ST_INIT: begin
                    next_fsm_state = ST_ROUND;
                    next_round_cnt = 4'd1;
                end
                ST_ROUND: begin
                    if (round_cnt_q == 4'd13) begin
                        next_fsm_state = ST_FINAL;
                        next_round_cnt = 4'd14;
                    end else begin
                        next_fsm_state = ST_ROUND;
                        next_round_cnt = round_cnt_q + 4'd1;
                    end
                end
                ST_FINAL: begin
                    next_fsm_state = ST_DONE;
                    next_round_cnt = 4'd0;
                end
                ST_DONE: begin
                    next_fsm_state = ST_IDLE;
                    next_round_cnt = 4'd0;
                end
                ST_ST_PAR1: next_fsm_state = ST_ST_PAR2;
                ST_ST_PAR2: next_fsm_state = ST_ST_FSM;
                ST_ST_FSM:  next_fsm_state = ST_ST_RCNT;
                ST_ST_RCNT: next_fsm_state = ST_ST_EVAL;
                ST_ST_EVAL: next_fsm_state = ST_IDLE;
                default: begin
                    next_fsm_state = ST_IDLE;
                    next_round_cnt = 4'd0;
                end
            endcase
        end
    end

    // -------------------------------------------------------------------------
    // Sequential Update & 1-Cycle Synchronous Zeroization
    // -------------------------------------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            fsm_state_q          <= ST_IDLE;
            fsm_state_n_q        <= ~ST_IDLE;
            round_cnt_q          <= 4'd0;
            round_cnt_n_q        <= ~4'd0;
            state_reg            <= 128'h0;
            state_p_reg          <= 16'h0;
            ks_reg               <= 256'h0;
            ks_p_reg             <= 32'h0;
            dout_reg             <= 128'h0;
            dout_p_reg           <= 16'h0;
            busy_q               <= 1'b0;
            done_q               <= 1'b0;
            retry_active_q       <= 1'b0;
            retry_occurred_q     <= 1'b0;
            session_retry_used_q <= 1'b0;
            fault_alert_q        <= 1'b0;
            self_test_pass_q     <= 1'b0;
            self_test_fail_q     <= 1'b0;
            zeroized_q           <= 1'b0;
            parity_fault_flag_q  <= 1'b0;
            fsm_fault_flag_q     <= 1'b0;
            dmr_fault_flag_q     <= 1'b0;
            fault_count_q        <= 4'd0;
            st_active_q          <= 1'b0;
            st_par1_ok_q         <= 1'b0;
            st_par2_ok_q         <= 1'b0;
            st_fsm_ok_q          <= 1'b0;
            st_rcnt_ok_q         <= 1'b0;
        end else begin
            fsm_state_q   <= next_fsm_state;
            fsm_state_n_q <= ~next_fsm_state;
            round_cnt_q   <= next_round_cnt;
            round_cnt_n_q <= ~next_round_cnt;

            if (zeroize_en_o) begin
                // 1-Cycle Synchronous Zeroization of all core secret registers
                state_reg      <= 128'h0;
                state_p_reg    <= 16'h0;
                ks_reg         <= 256'h0;
                ks_p_reg       <= 32'h0;
                dout_reg       <= 128'h0;
                dout_p_reg     <= 16'h0;
                busy_q         <= 1'b0;
                done_q         <= 1'b0;
                retry_active_q <= 1'b0;
                st_active_q    <= 1'b0;
                zeroized_q     <= 1'b1;

                if (fault_escalate) begin
                    fault_alert_q <= 1'b1;
                    if (fault_count_q != 4'hF) begin
                        fault_count_q <= fault_count_q + 4'd1;
                    end
                    if (parity_fault_raw || ext_fault_active) parity_fault_flag_q <= 1'b1;
                    if (fsm_fault_raw)                        fsm_fault_flag_q    <= 1'b1;
                    if (dmr_fault_raw)                        dmr_fault_flag_q    <= 1'b1;
                end else if (st_eval_fail) begin
                    fault_alert_q    <= 1'b1;
                    self_test_fail_q <= 1'b1;
                    self_test_pass_q <= 1'b0;
                end
            end else if (any_runtime_fault) begin
                // B2: Clear stale datapath/key registers when entering ST_RETRY
                state_reg            <= 128'h0;
                state_p_reg          <= 16'h0;
                ks_reg               <= 256'h0;
                ks_p_reg             <= 32'h0;
                dout_reg             <= 128'h0;
                dout_p_reg           <= 16'h0;
                retry_active_q       <= 1'b1;
                retry_occurred_q     <= 1'b1;
                session_retry_used_q <= 1'b1;
                st_active_q          <= 1'b0;
                busy_q               <= 1'b1;
                done_q               <= 1'b0;
                if (fault_count_q != 4'hF) begin
                    fault_count_q <= fault_count_q + 4'd1;
                end
                if (parity_fault_raw || ext_fault_active) parity_fault_flag_q <= 1'b1;
                if (fsm_fault_raw)                        fsm_fault_flag_q    <= 1'b1;
                if (dmr_fault_raw)                        dmr_fault_flag_q    <= 1'b1;
            end else begin
                case (fsm_state_q)
                    ST_IDLE: begin
                        if (!fault_alert_q && start_i) begin
                            busy_q           <= 1'b1;
                            done_q           <= 1'b0;
                            retry_active_q   <= 1'b0;
                            retry_occurred_q <= 1'b0;
                            zeroized_q       <= 1'b0;
                            if (key_reloaded_i) begin
                                session_retry_used_q <= 1'b0;
                            end
                        end else if (!fault_alert_q && (CFG_MODE != 0) && self_test_start_i) begin
                            busy_q           <= 1'b1;
                            done_q           <= 1'b0;
                            self_test_pass_q <= 1'b0;
                            st_active_q      <= 1'b1;
                            st_par1_ok_q     <= 1'b0;
                            st_par2_ok_q     <= 1'b0;
                            st_fsm_ok_q      <= 1'b0;
                            st_rcnt_ok_q     <= 1'b0;
                        end
                    end

                    ST_RETRY: begin
                        busy_q <= 1'b1;
                        done_q <= 1'b0;
                    end

                    ST_INIT: begin
                        state_reg   <= din_in ^ key_in[255:128];
                        state_p_reg <= (CFG_MODE == 1) ? (din_p_in ^ key_p_in[31:16]) : 16'h0;
                        ks_reg      <= key_in;
                        ks_p_reg    <= (CFG_MODE == 1) ? key_p_in : 32'h0;
                    end

                    ST_ROUND: begin
                        state_reg   <= round_next_state;
                        state_p_reg <= (CFG_MODE == 1) ? round_next_p : 16'h0;
                        ks_reg      <= ks_next_eff;
                        ks_p_reg    <= (CFG_MODE == 1) ? ks_p_next : 32'h0;
                    end

                    ST_FINAL: begin
                        dout_reg    <= final_next_state;
                        dout_p_reg  <= (CFG_MODE == 1) ? final_next_p : 16'h0;
                    end

                    ST_DONE: begin
                        done_q         <= 1'b1;
                        busy_q         <= 1'b0;
                        retry_active_q <= 1'b0;
                    end

                    ST_ST_PAR1: begin
                        if (CFG_MODE == 1) begin
                            st_par1_ok_q <= par_err_state && par_err_ks && par_err_din && par_err_key &&
                                            parity_fault_raw && !fsm_inj_match && !rcnt_inj_match;
                        end else if (CFG_MODE == 2) begin
                            st_par1_ok_q <= dmr_err_state && dmr_err_ks && dmr_err_dout &&
                                            par_err_din_even && par_err_din_odd &&
                                            par_err_key_even && par_err_key_odd && parity_fault_raw &&
                                            dmr_fault_raw && !fsm_inj_match && !rcnt_inj_match;
                        end
                    end

                    ST_ST_PAR2: begin
                        if (CFG_MODE == 1) begin
                            st_par2_ok_q <= par_err_dout && ext_fault_i && !fi_latent_mask;
                        end else if (CFG_MODE == 2) begin
                            st_par2_ok_q <= dmr_err_dout && ext_fault_i && !fi_latent_mask;
                        end
                    end

                    ST_ST_FSM: begin
                        st_fsm_ok_q <= fsm_inj_match && fsm_fault_raw;
                    end

                    ST_ST_RCNT: begin
                        st_rcnt_ok_q <= rcnt_inj_match && fsm_fault_raw;
                    end

                    ST_ST_EVAL: begin
                        self_test_pass_q <= 1'b1;
                        st_active_q      <= 1'b0;
                        busy_q           <= 1'b0;
                        done_q           <= 1'b0;
                    end

                    default: ;
                endcase
            end
        end
    end

    // M1: Simultaneous T=16 capture strobe for aes256_axi.dout_regs
    assign enc_done_pulse_o = (fsm_state_q == ST_DONE) && !any_runtime_fault && !zeroize_en_o;
    assign dout_capture_o   = dout_reg;
    assign dout_p_capture_o = dout_p_reg;

    // Output Gating: DOUT forced to 0 whenever BUSY, retrying, FAULT_ALERT, zeroized, or !DONE
    wire dout_unmask = done_q && !busy_q && !retry_active_q && !fault_alert_q && !zeroized_q;
    assign dout_o              = dout_unmask ? dout_reg   : 128'h0;
    assign dout_p_o            = dout_unmask ? dout_p_reg : 16'h0;
    assign busy_o              = busy_q;
    assign done_o              = done_q;
    assign retry_active_o      = retry_active_q;
    assign retry_occurred_o    = retry_occurred_q;
    assign fault_alert_o       = fault_alert_q;
    assign self_test_pass_o    = self_test_pass_q;
    assign self_test_fail_o    = self_test_fail_q;
    assign zeroized_o          = zeroized_q;
    assign parity_fault_flag_o = parity_fault_flag_q;
    assign fsm_fault_flag_o    = fsm_fault_flag_q;
    assign dmr_fault_flag_o    = dmr_fault_flag_q;
    assign fault_count_o       = fault_count_q;

`ifdef FORMAL
    reg f_past_valid = 1'b0;
    reg f_enc_active = 1'b0;
    reg [4:0] f_enc_cnt = 5'd0;
    reg f_fault_free_run = 1'b0;

    wire f_in_par_ok = (CFG_MODE == 0) ||
        ((CFG_MODE == 1) && (key_p_in == calc_p32(key_in)) && (din_p_in == calc_p16(din_in))) ||
        ((CFG_MODE == 2) && (key_p_in     == calc_p32(key_in & {32{8'h55}})) &&
                            (key_p_odd_in == calc_p32(key_in & {32{8'hAA}})) &&
                            (din_p_in     == calc_p16(din_in & {16{8'h55}})) &&
                            (din_p_odd_in == calc_p16(din_in & {16{8'hAA}})));
    wire f_start_fire = (fsm_state_q == ST_IDLE) && start_i && !fault_alert_q && !sw_zeroize_i;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
        if (!rst_n) begin
            assert(dout_o == 128'h0);
        end
        // Output gating must always hold unconditionally
        if (busy_o || retry_active_o || fault_alert_o || zeroized_o || !done_o) begin
            assert(dout_o == 128'h0);
        end
        // Dual-rail control invariants & self-test active invariant
        if (f_past_valid && rst_n) begin
            assert((fsm_state_q ^ fsm_state_n_q) == 4'hF);
            assert((round_cnt_q ^ round_cnt_n_q) == 4'hF);
            assert(st_active_q == in_st_states);
            assert(!(st_active_q && f_enc_active && f_fault_free_run));
            assert(!f_enc_active || (f_enc_cnt >= 5'd1 && f_enc_cnt <= 5'd16));
        end
    end

    always @(posedge clk) begin
        f_past_valid <= 1'b1;

        if (!rst_n) begin
            f_enc_active     <= 1'b0;
            f_enc_cnt        <= 5'd0;
            f_fault_free_run <= 1'b0;
        end else begin
            // Track fault-free 16-cycle encryption window without blocking fault covers
            if (zeroize_en_o || any_runtime_fault) begin
                f_enc_active     <= 1'b0;
                f_enc_cnt        <= 5'd0;
                f_fault_free_run <= 1'b0;
            end else if (f_start_fire) begin
                f_enc_active     <= 1'b1;
                f_enc_cnt        <= 5'd1;
                f_fault_free_run <= f_in_par_ok && !ext_fault_i;
            end else if (f_enc_active) begin
                if (ext_fault_i || !f_in_par_ok) f_fault_free_run <= 1'b0;
                if (f_enc_cnt == 5'd16) begin
                    f_enc_active     <= 1'b0;
                    f_enc_cnt        <= 5'd0;
                    f_fault_free_run <= 1'b0;
                end else begin
                    f_enc_cnt <= f_enc_cnt + 5'd1;
                end
            end

            // Constant 16-cycle latency assertions on every fault-free run
            if (f_enc_active && f_fault_free_run) begin
                assert(busy_o == 1'b1);
                assert(done_o == 1'b0);
                assert(!fault_alert_q);
                assert(!retry_active_q);
                assert(!st_active_q);
                if (f_enc_cnt == 5'd1) begin
                    assert(fsm_state_q == ST_INIT);
                    assert(round_cnt_q == 4'd0);
                end else if (f_enc_cnt >= 5'd2 && f_enc_cnt <= 5'd14) begin
                    assert(fsm_state_q == ST_ROUND);
                    assert({1'b0, round_cnt_q} == (f_enc_cnt - 5'd1));
                end else if (f_enc_cnt == 5'd15) begin
                    assert(fsm_state_q == ST_FINAL);
                    assert(round_cnt_q == 4'd14);
                end else if (f_enc_cnt == 5'd16) begin
                    assert(fsm_state_q == ST_DONE);
                    assert(round_cnt_q == 4'd0);
                end
            end

            if (f_past_valid && $past(rst_n)) begin
                // Exact completion at edge 16 -> 17
                if ($past(f_enc_active && f_fault_free_run && f_enc_cnt == 5'd16) &&
                    !$past(zeroize_en_o) && !$past(any_runtime_fault)) begin
                    assert(done_o == 1'b1);
                    assert(busy_o == 1'b0);
                    assert(fsm_state_q == ST_IDLE);
                end

                // 1-cycle synchronous zeroization of 100% of core secret & parity FFs
                if ($past(zeroize_en_o)) begin
                    assert(state_reg   == 128'h0);
                    assert(ks_reg      == 256'h0);
                    assert(dout_reg    == 128'h0);
                    assert(state_p_reg == 16'h0);
                    assert(ks_p_reg    == 32'h0);
                    assert(dout_p_reg  == 16'h0);
                    if (CFG_MODE == 2) begin
                        assert(state_b_reg == 128'h0);
                        assert(ks_b_reg    == 256'h0);
                        assert(dout_b_reg  == 128'h0);
                    end
                    assert(busy_o     == 1'b0);
                    assert(done_o     == 1'b0);
                    assert(dout_o     == 128'h0);
                    assert(zeroized_o == 1'b1);
                end

                // Non-vacuous reachability covers
                cover($past(f_enc_active && f_fault_free_run && f_enc_cnt == 5'd16) && done_o && !busy_o);
                cover($past(zeroize_en_o && (state_reg != 128'h0 || ks_reg != 256'h0)) && zeroized_o);
                if (CFG_MODE != 0) begin
                    cover(self_test_pass_o && !fault_alert_o);
                    cover(fsm_state_q == ST_ST_EVAL);
`ifdef FORMAL_CORE_TOP
                    cover(fsm_state_q == ST_RETRY);
                    cover(fault_alert_o);
`endif
                end
            end
        end
    end
`endif

endmodule
