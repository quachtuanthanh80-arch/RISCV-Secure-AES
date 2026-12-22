// swaes_ft.sv
// Register wrapper around secworks/aes: selectable core protection, result policy and interface parity, with one automatic retry.

`default_nettype none

module swaes_ft #(
    parameter int PROT   = 0,  // 0: none, 1: parity core, 2: two unmodified cores compared at their outputs
    parameter int COMMIT = 0,  // 0: result follows the core and checks never stop, 1: result latched on completion, checks only while busy
    parameter int IFP    = 0   // 1: byte parity on the key, block, configuration and result registers
) (
    input  wire         clk,
    input  wire         reset_n,
    input  wire         cs,
    input  wire         we,
    input  wire  [7:0]  address,
    input  wire  [31:0] write_data,
    output logic [31:0] read_data
);
    typedef enum logic [2:0] {ST_RUN, ST_RESET, ST_REINIT, ST_WAIT_KEY, ST_RENEXT} st_e;
    typedef enum logic [1:0] {OP_NONE, OP_INIT, OP_NEXT} op_e;

    // Same address map as the original aes.v.
    localparam logic [7:0] ADDR_CTRL = 8'h08, ADDR_STATUS = 8'h09, ADDR_CONFIG = 8'h0a;

    logic [31:0]  key_reg [0:7];
    logic [31:0]  block_reg [0:3];
    logic         encdec_reg, keylen_reg;
    logic         init_req_q, next_req_q;
    logic [127:0] result_reg;
    logic         valid_reg;
    st_e          st_q;
    op_e          op_q;
    logic         core_rst_q, retry_used_q, retry_occurred_q, alert_q;

    // Parity of the interface registers, taken from the bus data so that it covers the whole stay in the register.
    logic [3:0]   key_par [0:7];
    logic [3:0]   block_par [0:3];
    logic         cfg_par;
    logic [15:0]  result_par;

    function automatic logic [3:0] par32(input logic [31:0] x);
        par32 = {^x[31:24], ^x[23:16], ^x[15:8], ^x[7:0]};
    endfunction

    function automatic logic [15:0] par128(input logic [127:0] x);
        par128 = {par32(x[127:96]), par32(x[95:64]), par32(x[63:32]), par32(x[31:0])};
    endfunction

    wire [255:0] key   = {key_reg[0], key_reg[1], key_reg[2], key_reg[3], key_reg[4], key_reg[5], key_reg[6], key_reg[7]};
    wire [127:0] block = {block_reg[0], block_reg[1], block_reg[2], block_reg[3]};

    wire         core_reset_n = reset_n && !core_rst_q;
    wire         core_ready, core_valid, core_fault;
    wire [127:0] core_result;

    // A request waits here until the core can take it, so a retry never swallows it.
    wire accept_init = (st_q == ST_RUN) && core_ready && !alert_q && init_req_q;
    wire accept_next = (st_q == ST_RUN) && core_ready && !alert_q && next_req_q && !init_req_q;
    wire core_init   = accept_init || (st_q == ST_REINIT);
    wire core_next   = accept_next || (st_q == ST_RENEXT);

    generate
        if (PROT == 1) begin : g_core
            aes_core_par u_a (.clk(clk), .reset_n(core_reset_n), .encdec(encdec_reg), .init(core_init), .next(core_next),
                              .ready(core_ready), .key(key), .keylen(keylen_reg), .block(block), .result(core_result),
                              .result_valid(core_valid), .fault(core_fault));
        end else if (PROT == 2) begin : g_core
            wire         ready_b, valid_b;
            wire [127:0] result_b;
            aes_core u_a (.clk(clk), .reset_n(core_reset_n), .encdec(encdec_reg), .init(core_init), .next(core_next),
                          .ready(core_ready), .key(key), .keylen(keylen_reg), .block(block), .result(core_result),
                          .result_valid(core_valid));
            aes_core u_b (.clk(clk), .reset_n(core_reset_n), .encdec(encdec_reg), .init(core_init), .next(core_next),
                          .ready(ready_b), .key(key), .keylen(keylen_reg), .block(block), .result(result_b),
                          .result_valid(valid_b));
            assign core_fault = {core_ready, core_valid, core_result} != {ready_b, valid_b, result_b};
        end else begin : g_core
            aes_core u_a (.clk(clk), .reset_n(core_reset_n), .encdec(encdec_reg), .init(core_init), .next(core_next),
                          .ready(core_ready), .key(key), .keylen(keylen_reg), .block(block), .result(core_result),
                          .result_valid(core_valid));
            assign core_fault = 1'b0;
        end
    endgenerate

    wire busy      = (st_q != ST_RUN) || !core_ready || init_req_q || next_req_q;
    wire finishing = core_valid && !valid_reg;

    logic key_bad, block_bad;
    always_comb begin
        key_bad   = 1'b0;
        block_bad = 1'b0;
        for (int i = 0; i < 8; i++) key_bad |= par32(key_reg[i]) != key_par[i];
        for (int i = 0; i < 4; i++) block_bad |= par32(block_reg[i]) != block_par[i];
    end

    // Inputs are checked while the core uses them. They cannot be recomputed, so the only safe reaction is an alert.
    wire key_use    = ((op_q == OP_INIT) && !core_ready) || (st_q == ST_REINIT) || (st_q == ST_WAIT_KEY);
    wire block_use  = (op_q == OP_NEXT) && !core_ready && (st_q == ST_RUN);
    wire cfg_bad    = (op_q != OP_NONE) && ((encdec_reg ^ keylen_reg) != cfg_par);
    wire input_err  = (IFP != 0) && !alert_q && ((key_use && key_bad) || (block_use && block_bad) || cfg_bad);
    wire result_bad = (IFP != 0) && (par128(result_reg) != result_par);
    wire core_err   = core_fault && ((COMMIT == 0) || busy || finishing);
    wire err        = (core_err || result_bad) && !core_rst_q && !alert_q;

    always_ff @(posedge clk or negedge reset_n) begin
        if (!reset_n) begin
            for (int i = 0; i < 8; i++) key_reg[i] <= 32'h0;
            for (int i = 0; i < 4; i++) block_reg[i] <= 32'h0;
            for (int i = 0; i < 8; i++) key_par[i] <= 4'h0;
            for (int i = 0; i < 4; i++) block_par[i] <= 4'h0;
            cfg_par          <= 1'b0;
            result_par       <= 16'h0;
            encdec_reg       <= 1'b0;
            keylen_reg       <= 1'b0;
            init_req_q       <= 1'b0;
            next_req_q       <= 1'b0;
            result_reg       <= 128'h0;
            valid_reg        <= 1'b0;
            st_q             <= ST_RUN;
            op_q             <= OP_NONE;
            core_rst_q       <= 1'b0;
            retry_used_q     <= 1'b0;
            retry_occurred_q <= 1'b0;
            alert_q          <= 1'b0;
        end else begin
            if (accept_init) begin
                init_req_q       <= 1'b0;
                op_q             <= OP_INIT;
                retry_used_q     <= 1'b0;
                retry_occurred_q <= 1'b0;
            end
            if (accept_next) begin
                next_req_q <= 1'b0;
                op_q       <= OP_NEXT;
            end

            if (cs && we) begin
                if (address == ADDR_CTRL) begin
                    init_req_q <= write_data[0];
                    next_req_q <= write_data[1];
                end
                if (address == ADDR_CONFIG) begin
                    {keylen_reg, encdec_reg} <= write_data[1:0];
                    cfg_par                  <= ^write_data[1:0];
                end
                if (address[7:3] == 5'b00010) begin
                    key_reg[address[2:0]] <= write_data;
                    key_par[address[2:0]] <= par32(write_data);
                end
                if (address[7:2] == 6'b001000) begin
                    block_reg[address[1:0]] <= write_data;
                    block_par[address[1:0]] <= par32(write_data);
                end
            end

            if (COMMIT == 0) begin
                valid_reg  <= core_valid && (st_q == ST_RUN);
                result_reg <= core_valid && (st_q == ST_RUN) ? core_result : 128'h0;
                result_par <= core_valid && (st_q == ST_RUN) ? par128(core_result) : 16'h0;
            end else if (accept_init || accept_next) begin
                valid_reg <= 1'b0;
            end else if (finishing && (st_q == ST_RUN)) begin
                valid_reg  <= 1'b1;
                result_reg <= core_result;
                result_par <= par128(core_result);
            end

            case (st_q)
                ST_RESET: begin
                    core_rst_q <= 1'b0;
                    st_q       <= (op_q == OP_NONE) ? ST_RUN : ST_REINIT;
                end
                ST_REINIT:   st_q <= ST_WAIT_KEY;
                ST_WAIT_KEY: if (core_ready) st_q <= (op_q == OP_NEXT) ? ST_RENEXT : ST_RUN;
                ST_RENEXT:   st_q <= ST_RUN;
                default:     st_q <= ST_RUN;
            endcase

            // Last assignments win: a detected fault overrides everything above.
            if (err || input_err) begin
                valid_reg  <= 1'b0;
                result_reg <= 128'h0;
                result_par <= 16'h0;
                core_rst_q <= 1'b1;
                st_q       <= ST_RESET;
                if (input_err || (retry_used_q && (op_q != OP_NONE) && !accept_init)) begin
                    alert_q <= 1'b1;
                    op_q    <= OP_NONE;
                    for (int i = 0; i < 8; i++) key_reg[i] <= 32'h0;
                    for (int i = 0; i < 4; i++) block_reg[i] <= 32'h0;
                    for (int i = 0; i < 8; i++) key_par[i] <= 4'h0;
                    for (int i = 0; i < 4; i++) block_par[i] <= 4'h0;
                end else if ((op_q != OP_NONE) && !accept_init) begin
                    retry_used_q     <= 1'b1;
                    retry_occurred_q <= 1'b1;
                end
            end
        end
    end

    always_comb begin
        read_data = 32'h0;
        if (cs && !we) begin
            if (address == ADDR_STATUS) read_data = {28'h0, alert_q, retry_occurred_q, valid_reg && !busy, !busy};
            if (address[7:2] == 6'b001100) read_data = result_reg[{2'd3 - address[1:0], 5'd0} +: 32];
        end
    end
endmodule

`default_nettype wire
