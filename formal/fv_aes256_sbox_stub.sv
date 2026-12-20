`timescale 1ns/1ps
// File: formal/fv_aes256_sbox_stub.sv
// Identical bijective formal abstraction of aes256_sbox (shared across Core A and Core B in DMR).
module aes256_sbox #(
    parameter bit ENABLE_PARITY = 1'b1
)(
    input  logic [7:0] a,
    output logic [7:0] y,
    output logic       p_y
);
    assign y   = {a[6:0], a[7]} ^ 8'h63;
    assign p_y = ENABLE_PARITY ? (^y) : 1'b0;
endmodule
