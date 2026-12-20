`timescale 1ns/1ps
// File: formal/fv_aes256_parity_exact.sv
// Compositional depth-1 formal proofs of byte-parity prediction for S-Box, MixColumns, and KeySched.
module fv_aes256_parity_sbox (
    input logic [7:0] sb_in
);

    logic [7:0] sb_y;
    logic       sb_py;

    aes256_sbox #(.ENABLE_PARITY(1'b1)) u_sbox (
        .a   (sb_in),
        .y   (sb_y),
        .p_y (sb_py)
    );

    always @(*) begin
        assert(^sb_y == sb_py);
        cover(sb_in == 8'h00 && sb_y == 8'h63 && sb_py == 1'b0);
        cover(sb_in == 8'h53 && sb_y == 8'hed && sb_py == 1'b0);
    end

endmodule

module fv_aes256_parity_mc (
    input logic [7:0]   byte_a,
    input logic [7:0]   byte_b,
    input logic [127:0] mc_in,
    input logic [15:0]  mc_p_in
);

    function automatic logic [7:0] xtime_ref(input logic [7:0] b);
        xtime_ref = {b[6:0], 1'b0} ^ (b[7] ? 8'h1b : 8'h00);
    endfunction

    function automatic logic [7:0] mul3_ref(input logic [7:0] b);
        mul3_ref = xtime_ref(b) ^ b;
    endfunction

    logic [127:0] mc_out;
    logic [15:0]  mc_p_out;

    aes256_mixcolumns #(.ENABLE_PARITY(1'b1)) u_mc (
        .state_in   (mc_in),
        .parity_in  (mc_p_in),
        .state_out  (mc_out),
        .parity_out (mc_p_out)
    );

    genvar c;
    generate
        for (c = 0; c < 4; c++) begin : gen_col_chk
            wire [7:0] s0 = mc_in[127 - 32*c      -: 8];
            wire [7:0] s1 = mc_in[127 - 32*c -  8 -: 8];
            wire [7:0] s2 = mc_in[127 - 32*c - 16 -: 8];
            wire [7:0] s3 = mc_in[127 - 32*c - 24 -: 8];

            wire [7:0] o0 = mc_out[127 - 32*c      -: 8];
            wire [7:0] o1 = mc_out[127 - 32*c -  8 -: 8];
            wire [7:0] o2 = mc_out[127 - 32*c - 16 -: 8];
            wire [7:0] o3 = mc_out[127 - 32*c - 24 -: 8];

            wire p0 = mc_p_in[15 - 4*c];
            wire p1 = mc_p_in[14 - 4*c];
            wire p2 = mc_p_in[13 - 4*c];
            wire p3 = mc_p_in[12 - 4*c];

            wire op0 = mc_p_out[15 - 4*c];
            wire op1 = mc_p_out[14 - 4*c];
            wire op2 = mc_p_out[13 - 4*c];
            wire op3 = mc_p_out[12 - 4*c];

            always @(*) begin
                // FIPS-197 MixColumns data equations
                assert(o0 == (xtime_ref(s0) ^ mul3_ref(s1) ^ s2 ^ s3));
                assert(o1 == (s0 ^ xtime_ref(s1) ^ mul3_ref(s2) ^ s3));
                assert(o2 == (s0 ^ s1 ^ xtime_ref(s2) ^ mul3_ref(s3)));
                assert(o3 == (mul3_ref(s0) ^ s1 ^ s2 ^ xtime_ref(s3)));

                // Composed GF(2^8) byte-parity equations (unconstrained mc_p_in)
                assert(op0 == (p0 ^ p2 ^ p3 ^ s0[7] ^ s1[7]));
                assert(op1 == (p0 ^ p1 ^ p3 ^ s1[7] ^ s2[7]));
                assert(op2 == (p0 ^ p1 ^ p2 ^ s2[7] ^ s3[7]));
                assert(op3 == (p1 ^ p2 ^ p3 ^ s3[7] ^ s0[7]));
            end
        end
    endgenerate

    always @(*) begin
        // Atomic GF(2^8) parity lemmas checked exhaustively by Z3
        assert(^(byte_a ^ byte_b) == ((^byte_a) ^ (^byte_b)));
        assert(^xtime_ref(byte_a) == ((^byte_a) ^ byte_a[7]));
        assert(^mul3_ref(byte_a) == byte_a[7]);
    end

endmodule

module fv_aes256_parity_ks (
    input logic [255:0] ks_in,
    input logic [31:0]  ks_p_in,
    input logic         use_rot_rcon,
    input logic [7:0]   rcon_byte
);

    function automatic logic [7:0] sbox_stub_fn(input logic [7:0] a);
        sbox_stub_fn = {a[6:0], a[7]} ^ 8'h63;
    endfunction

    logic [255:0] ks_out;
    logic [31:0]  ks_p_out;

    aes256_keysched #(.ENABLE_PARITY(1'b1)) u_ks (
        .ks_in        (ks_in),
        .ks_p_in      (ks_p_in),
        .use_rot_rcon (use_rot_rcon),
        .rcon_byte    (rcon_byte),
        .ks_out       (ks_out),
        .ks_p_out     (ks_p_out)
    );

    wire [31:0] w0, w1, w2, w3, w4, w5, w6, w7;
    assign {w0, w1, w2, w3, w4, w5, w6, w7} = ks_in;

    wire [31:0] sub_in_ref = use_rot_rcon ? {w7[23:0], w7[31:24]} : w7;
    wire [7:0] sb0 = sbox_stub_fn(sub_in_ref[31:24]);
    wire [7:0] sb1 = sbox_stub_fn(sub_in_ref[23:16]);
    wire [7:0] sb2 = sbox_stub_fn(sub_in_ref[15:8]);
    wire [7:0] sb3 = sbox_stub_fn(sub_in_ref[7:0]);

    wire [31:0] sub_out_ref = {sb0, sb1, sb2, sb3};
    wire [3:0]  sub_p_ref   = {^sb0, ^sb1, ^sb2, ^sb3};

    wire [31:0] temp_ref = sub_out_ref ^ (use_rot_rcon ? {rcon_byte, 24'h00_0000} : 32'h0);
    wire [31:0] nw0 = w0 ^ temp_ref;
    wire [31:0] nw1 = w1 ^ nw0;
    wire [31:0] nw2 = w2 ^ nw1;
    wire [31:0] nw3 = w3 ^ nw2;

    wire [3:0] pw0, pw1, pw2, pw3, pw4, pw5, pw6, pw7;
    assign {pw0, pw1, pw2, pw3, pw4, pw5, pw6, pw7} = ks_p_in;

    wire [3:0] p_temp_ref = sub_p_ref ^ (use_rot_rcon ? {^rcon_byte, 3'b000} : 4'b0000);
    wire [3:0] pnw0 = pw0 ^ p_temp_ref;
    wire [3:0] pnw1 = pw1 ^ pnw0;
    wire [3:0] pnw2 = pw2 ^ pnw1;
    wire [3:0] pnw3 = pw3 ^ pnw2;

    always @(*) begin
        assert(ks_out == {w4, w5, w6, w7, nw0, nw1, nw2, nw3});
        assert(ks_p_out == {pw4, pw5, pw6, pw7, pnw0, pnw1, pnw2, pnw3});
    end

endmodule
