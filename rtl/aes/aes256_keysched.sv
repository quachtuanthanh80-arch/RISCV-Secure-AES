`timescale 1ns/1ps
// AES-256 On-the-Fly Key Schedule Step with Optional Byte-Level Parity Prediction
module aes256_keysched #(
    parameter bit ENABLE_PARITY = 1'b1
)(
    input  logic [255:0] ks_in,
    input  logic [31:0]  ks_p_in,
    input  logic         use_rot_rcon,
    input  logic [7:0]   rcon_byte,
    output logic [255:0] ks_out,
    output logic [31:0]  ks_p_out
);

    // Upper 128 bits hold {W[4k-8], W[4k-7], W[4k-6], W[4k-5]}
    // Lower 128 bits hold {W[4k-4], W[4k-3], W[4k-2], W[4k-1]}
    logic [31:0] w0, w1, w2, w3, w4, w5, w6, w7;
    assign {w0, w1, w2, w3, w4, w5, w6, w7} = ks_in;

    logic [31:0] sub_in_word;
    assign sub_in_word = use_rot_rcon ? {w7[23:0], w7[31:24]} : w7;

    logic [31:0] sub_out_word;
    logic [3:0]  sub_out_p;

    genvar b;
    generate
        for (b = 0; b < 4; b++) begin : gen_subword
            if (ENABLE_PARITY) begin : gen_sb_par
                aes256_sbox #(
                    .ENABLE_PARITY (1'b1)
                ) u_sb (
                    .a   (sub_in_word[31 - 8*b -: 8]),
                    .y   (sub_out_word[31 - 8*b -: 8]),
                    .p_y (sub_out_p[3 - b])
                );
            end else begin : gen_sb_nopar
                logic p_byte_unused;
                aes256_sbox #(
                    .ENABLE_PARITY (1'b0)
                ) u_sb (
                    .a   (sub_in_word[31 - 8*b -: 8]),
                    .y   (sub_out_word[31 - 8*b -: 8]),
                    .p_y (p_byte_unused)
                );
                assign sub_out_p[3 - b] = 1'b0;
                wire _unused_sb = &{1'b0, p_byte_unused};
            end
        end
    endgenerate

    logic [31:0] temp_word;
    assign temp_word = sub_out_word ^ (use_rot_rcon ? {rcon_byte, 24'h00_0000} : 32'h0);

    logic [31:0] nw0, nw1, nw2, nw3;
    assign nw0 = w0 ^ temp_word;
    assign nw1 = w1 ^ nw0;
    assign nw2 = w2 ^ nw1;
    assign nw3 = w3 ^ nw2;

    assign ks_out = {w4, w5, w6, w7, nw0, nw1, nw2, nw3};

    generate
        if (ENABLE_PARITY) begin : gen_ks_par
            logic [3:0] pw0, pw1, pw2, pw3, pw4, pw5, pw6, pw7;
            assign {pw0, pw1, pw2, pw3, pw4, pw5, pw6, pw7} = ks_p_in;

            logic [3:0] p_temp;
            assign p_temp = sub_out_p ^ (use_rot_rcon ? {^rcon_byte, 3'b000} : 4'b0000);

            logic [3:0] pnw0, pnw1, pnw2, pnw3;
            assign pnw0 = pw0 ^ p_temp;
            assign pnw1 = pw1 ^ pnw0;
            assign pnw2 = pw2 ^ pnw1;
            assign pnw3 = pw3 ^ pnw2;

            assign ks_p_out = {pw4, pw5, pw6, pw7, pnw0, pnw1, pnw2, pnw3};
        end else begin : gen_ks_nopar
            assign ks_p_out = 32'h0;
            wire _unused_p = &{1'b0, ks_p_in, sub_out_p};
        end
    endgenerate

endmodule
