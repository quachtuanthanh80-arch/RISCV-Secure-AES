`timescale 1ns/1ps
// AES MixColumns with Exact Byte-Level Even-Parity Prediction:
//   xtime(b) = (b << 1) ^ (b[7] ? 8'h1b : 8'h00)
//   parity(xtime(b)) = parity(b) ^ b[7]
//   parity(3*b)      = b[7]
module aes256_mixcolumns #(
    parameter bit ENABLE_PARITY = 1'b1
)(
    input  logic [127:0] state_in,
    input  logic [15:0]  parity_in,
    output logic [127:0] state_out,
    output logic [15:0]  parity_out
);

    function automatic logic [7:0] xtime(input logic [7:0] b);
        xtime = {b[6:0], 1'b0} ^ (b[7] ? 8'h1b : 8'h00);
    endfunction

    function automatic logic [7:0] mul3(input logic [7:0] b);
        mul3 = xtime(b) ^ b;
    endfunction

    genvar c;
    generate
        for (c = 0; c < 4; c++) begin : gen_col
            logic [7:0] s0, s1, s2, s3;
            logic [7:0] o0, o1, o2, o3;

            assign s0 = state_in[127 - 32*c      -: 8];
            assign s1 = state_in[127 - 32*c -  8 -: 8];
            assign s2 = state_in[127 - 32*c - 16 -: 8];
            assign s3 = state_in[127 - 32*c - 24 -: 8];

            assign o0 = xtime(s0) ^ mul3(s1)  ^ s2        ^ s3;
            assign o1 = s0        ^ xtime(s1) ^ mul3(s2)  ^ s3;
            assign o2 = s0        ^ s1        ^ xtime(s2) ^ mul3(s3);
            assign o3 = mul3(s0)  ^ s1        ^ s2        ^ xtime(s3);

            assign state_out[127 - 32*c -: 32] = {o0, o1, o2, o3};

            if (ENABLE_PARITY) begin : gen_par
                logic p0, p1, p2, p3;
                logic op0, op1, op2, op3;

                assign p0 = parity_in[15 - 4*c];
                assign p1 = parity_in[14 - 4*c];
                assign p2 = parity_in[13 - 4*c];
                assign p3 = parity_in[12 - 4*c];

                assign op0 = p0 ^ p2 ^ p3 ^ s0[7] ^ s1[7];
                assign op1 = p0 ^ p1 ^ p3 ^ s1[7] ^ s2[7];
                assign op2 = p0 ^ p1 ^ p2 ^ s2[7] ^ s3[7];
                assign op3 = p1 ^ p2 ^ p3 ^ s3[7] ^ s0[7];

                assign parity_out[15 - 4*c -: 4] = {op0, op1, op2, op3};
            end else begin : gen_no_par
                assign parity_out[15 - 4*c -: 4] = 4'b0000;
            end
        end
    endgenerate

    if (!ENABLE_PARITY) begin : gen_unused_pin
        wire _unused = &{1'b0, parity_in};
    end

endmodule
