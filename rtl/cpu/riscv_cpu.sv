`timescale 1ns/1ps
module riscv_cpu (
    input  wire        clk,
    input  wire        rst_n,

    output wire [31:0] mem_addr,
    output wire        mem_write,
    output wire [31:0] mem_wdata,
    output wire [3:0]  mem_wstrb,
    output wire        mem_valid,
    input  wire        mem_ready,
    input  wire [31:0] mem_rdata,

    input  wire        irq,

    output wire        reg_write,
    output wire [4:0]  rd_addr,
    output wire [4:0]  rs1_addr,
    output wire [4:0]  rs2_addr,
    output wire [31:0] alu_out,
    output wire [31:0] pc,
    output wire        mem_read,
    output wire [31:0] pc_next
);

    logic [31:0] PC_IF, PCNext_IF, PCPlus4_IF;
    logic [31:0] Instr_IF;
    
    logic [31:0] PC_ID, Instr_ID;
    logic [6:0]  opcode;
    logic [2:0]  funct3;
    logic [6:0]  funct7;
    logic [4:0]  rd_addr_ID, rs1_addr_ID, rs2_addr_ID;
    logic [31:0] imm_i, imm_s, imm_b, imm_u, imm_j, Imm_ID;
    logic [31:0] rs1_data_ID, rs2_data_ID;
    
    logic RegWrite_ID, MemWrite_ID, MemRead_ID, Branch_ID, Jump_ID;
    logic [1:0] ResultSrc_ID, ALUSrcA_ID, ALUSrcB_ID;
    logic [3:0] ALUOp_ID;
    logic [2:0] ImmSrc_ID;
    
    logic branch_taken_ID, branch_cond;
    logic [31:0] PCTarget_ID;
    
    logic [31:0] PC_EX, rs1_data_EX, rs2_data_EX, Imm_EX;
    logic [4:0]  rd_addr_EX, rs1_addr_EX, rs2_addr_EX;
    logic RegWrite_EX, MemWrite_EX, MemRead_EX, Branch_EX, Jump_EX;
    logic [1:0] ResultSrc_EX, ALUSrcA_EX, ALUSrcB_EX;
    logic [3:0] ALUOp_EX;
    logic [2:0] funct3_EX;
    
    logic [31:0] ALU_A, ALU_B, ALUResult_EX;
    logic [31:0] forward_valA, forward_valB;
    logic zero_EX, carry_EX;
    logic [3:0] rs1_parity_err_unused, rs2_parity_err_unused;
    
    logic RegWrite_MEM, MemWrite_MEM, MemRead_MEM;
    logic [2:0] funct3_MEM;
    logic [1:0] ResultSrc_MEM;
    logic [31:0] ALUResult_MEM, WriteData_MEM, ReadData_MEM;
    logic [4:0]  rd_addr_MEM;
    logic [31:0] PCPlus4_MEM;
    
    logic RegWrite_WB;
    logic [1:0] ResultSrc_WB;
    logic [31:0] ALUResult_WB, ReadData_WB, Result_WB;
    logic [4:0]  rd_addr_WB;
    logic [31:0] PCPlus4_WB;
    
    logic stall_IF, stall_ID, stall_EX, stall_MEM, flush_ID, flush_EX;
    logic branch_raw_hazard, stall_data;
    logic [1:0] forwardA_EX, forwardB_EX;

    // RISC-V Privileged Architecture CSRs (Machine-Mode)
    localparam logic [11:0] CSR_MSTATUS = 12'h300;
    localparam logic [11:0] CSR_MIE     = 12'h304;
    localparam logic [11:0] CSR_MTVEC   = 12'h305;
    localparam logic [11:0] CSR_MEPC    = 12'h341;
    localparam logic [11:0] CSR_MCAUSE  = 12'h342;
    localparam logic [11:0] CSR_MIP     = 12'h344;

    logic [31:0] csr_mstatus;
    logic [31:0] csr_mie;
    logic [31:0] csr_mtvec;
    logic [31:0] csr_mepc;
    logic [31:0] csr_mcause;
    logic [31:0] csr_mip;

    assign csr_mip = {20'b0, irq, 11'b0}; // MEIP is bit 11

    wire trap_pending = csr_mip[11] & csr_mie[11] & csr_mstatus[3];

    localparam logic [6:0] OPC_R_TYPE = 7'b0110011;
    localparam logic [6:0] OPC_I_TYPE = 7'b0010011;
    localparam logic [6:0] OPC_LOAD   = 7'b0000011;
    localparam logic [6:0] OPC_STORE  = 7'b0100011;
    localparam logic [6:0] OPC_BRANCH = 7'b1100011;
    localparam logic [6:0] OPC_JALR   = 7'b1100111;

    wire is_system = (opcode == 7'b1110011);
    wire is_mret   = is_system && (funct3 == 3'b000) && (funct7 == 7'b0011000);
    wire is_csrrw  = is_system && (funct3 == 3'b001);
    wire is_csrrs  = is_system && (funct3 == 3'b010);
    wire is_csrrc  = is_system && (funct3 == 3'b011);
    wire is_csr_op = is_csrrw | is_csrrs | is_csrrc;

    wire uses_rs1 = (opcode == OPC_R_TYPE) || (opcode == OPC_I_TYPE) || (opcode == OPC_LOAD) || 
                    (opcode == OPC_STORE)  || (opcode == OPC_BRANCH) || (opcode == OPC_JALR) || is_csr_op;
    wire uses_rs2 = (opcode == OPC_R_TYPE) || (opcode == OPC_STORE)  || (opcode == OPC_BRANCH);

    // Faults found in ID (operand parity, misaligned jump target) travel to EX with their instruction and trap there:
    // the regfile read and comparator paths then end in a register instead of the IMEM address pins.
    wire  regfile_ecc_fault;
    logic ecc_fault_EX, jump_misaligned_EX;
    wire  ecc_trap_fire = ecc_fault_EX && !stall_EX;

    // Misaligned load/store is detected in EX, so the faulting access never reaches MEM and the instruction in ID
    // has not yet written a CSR. Only the two low address bits are added, off the full ALU carry chain.
    wire [1:0] ls_addr_lsb   = forward_valA[1:0] + Imm_EX[1:0];
    wire       ls_misaligned = funct3_EX[1] ? (ls_addr_lsb != 2'b00) : (funct3_EX[0] && ls_addr_lsb[0]);
    wire       ls_trap_fire  = (MemRead_EX || MemWrite_EX) && ls_misaligned && !ecc_fault_EX && !stall_EX;

    // Instruction-address-misaligned is raised by the jump itself, which then does not link.
    wire       jump_redirect   = branch_taken_ID || (Jump_ID && !branch_raw_hazard);
    wire       jump_trap_fire  = jump_misaligned_EX && !ecc_fault_EX && !stall_EX;
    wire       sync_trap_fire  = ls_trap_fire || ecc_trap_fire || jump_trap_fire;

    wire [11:0] csr_addr = Instr_ID[31:20];
    logic [31:0] csr_rdata;

    always_comb begin
        case (csr_addr)
            CSR_MSTATUS: csr_rdata = csr_mstatus;
            CSR_MIE:     csr_rdata = csr_mie;
            CSR_MTVEC:   csr_rdata = csr_mtvec;
            CSR_MEPC:    csr_rdata = csr_mepc;
            CSR_MCAUSE:  csr_rdata = csr_mcause;
            CSR_MIP:     csr_rdata = csr_mip;
            default:     csr_rdata = 32'd0;
        endcase
    end

    // CSR State Management & Trap Execution. stall_data replaces stall_ID here: a CSR instruction is never a branch, and
    // an interrupt flushes the branch in ID, so the comparator result must not gate the CSR enables.
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            csr_mstatus <= 32'h0000_0000;
            csr_mie     <= 32'h0000_0000;
            csr_mtvec   <= 32'h0000_0040;
            csr_mepc    <= 32'h0000_0000;
            csr_mcause  <= 32'h0000_0000;
        end else begin
            if (ls_trap_fire) begin
                csr_mepc       <= PC_EX;
                csr_mcause     <= MemRead_EX ? 32'd4 : 32'd6; // Load / Store address misaligned
                csr_mstatus[7] <= csr_mstatus[3]; // MPIE <= MIE
                csr_mstatus[3] <= 1'b0;          // Clear MIE
            end else if (ecc_trap_fire) begin
                csr_mepc       <= PC_EX;
                csr_mcause     <= 32'h8000_0010; // Hardware Fault Exception Trap
                csr_mstatus[7] <= csr_mstatus[3]; // MPIE <= MIE
                csr_mstatus[3] <= 1'b0;          // Clear MIE
            end else if (jump_trap_fire) begin
                csr_mepc       <= PC_EX;
                csr_mcause     <= 32'd0;         // Instruction address misaligned
                csr_mstatus[7] <= csr_mstatus[3]; // MPIE <= MIE
                csr_mstatus[3] <= 1'b0;          // Clear MIE
            end else if (trap_pending && !stall_data) begin
                csr_mepc       <= PC_IF;
                csr_mcause     <= 32'h8000_000B; // Machine External Interrupt
                csr_mstatus[7] <= csr_mstatus[3]; // MPIE <= MIE
                csr_mstatus[3] <= 1'b0;          // Clear MIE
            end else if (is_mret) begin
                csr_mstatus[3] <= csr_mstatus[7]; // MIE <= MPIE
                csr_mstatus[7] <= 1'b1;          // MPIE <= 1
            end else if (is_csr_op && !regfile_ecc_fault && !stall_data) begin
                case (csr_addr)
                    CSR_MSTATUS: begin
                        if (is_csrrw) csr_mstatus <= rs1_data_ID;
                        else if (is_csrrs) csr_mstatus <= csr_mstatus | rs1_data_ID;
                        else if (is_csrrc) csr_mstatus <= csr_mstatus & ~rs1_data_ID;
                    end
                    CSR_MIE: begin
                        if (is_csrrw) csr_mie <= rs1_data_ID;
                        else if (is_csrrs) csr_mie <= csr_mie | rs1_data_ID;
                        else if (is_csrrc) csr_mie <= csr_mie & ~rs1_data_ID;
                    end
                    CSR_MTVEC: begin
                        if (is_csrrw) csr_mtvec <= rs1_data_ID;
                        else if (is_csrrs) csr_mtvec <= csr_mtvec | rs1_data_ID;
                        else if (is_csrrc) csr_mtvec <= csr_mtvec & ~rs1_data_ID;
                    end
                    CSR_MEPC: begin
                        if (is_csrrw) csr_mepc <= rs1_data_ID;
                        else if (is_csrrs) csr_mepc <= csr_mepc | rs1_data_ID;
                        else if (is_csrrc) csr_mepc <= csr_mepc & ~rs1_data_ID;
                    end
                    CSR_MCAUSE: begin
                        if (is_csrrw) csr_mcause <= rs1_data_ID;
                        else if (is_csrrs) csr_mcause <= csr_mcause | rs1_data_ID;
                        else if (is_csrrc) csr_mcause <= csr_mcause & ~rs1_data_ID;
                    end
                    default: ;
                endcase
            end
        end
    end

    // TẦNG 1: NẠP LỆNH (IF)
    assign PCPlus4_IF = PC_IF + 32'd4;
    
    // Both possible next instructions are read at once: port A holds the sequential/trap/stall address, port B the jump
    // target. The branch comparator settles last, so it only drives the PC register and the select flop used one cycle
    // later, never the BRAM address pins. The cost stays at one bubble for either branch outcome.
    // Low bits: mtvec[1:0] is the MODE field, mepc[1:0] is zero with IALIGN=32, a misaligned target traps from EX.
    logic [31:0] pc_seq, pc_jump, fetch_seq;
    logic        pc_forced, take_jump, fetch_jump_q;
    logic [31:0] imem_rd_seq, imem_rd_jump;

    always_comb begin
        pc_forced = sync_trap_fire || trap_pending || is_mret;
        pc_jump   = {PCTarget_ID[31:2], 2'b00};
        if (sync_trap_fire || trap_pending) pc_seq = {csr_mtvec[31:2], 2'b00};
        else if (is_mret)                   pc_seq = {csr_mepc[31:2], 2'b00};
        else                                pc_seq = PCPlus4_IF;

        fetch_seq = ((stall_data || (Branch_ID && !trap_pending)) && !sync_trap_fire) ? PC_IF : pc_seq;
        take_jump = jump_redirect && !pc_forced && !stall_data;
        PCNext_IF = (jump_redirect && !pc_forced) ? pc_jump : pc_seq;
    end
    
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            PC_IF        <= 32'd0;
            fetch_jump_q <= 1'b0;
        end else begin
            PC_IF        <= take_jump ? pc_jump : fetch_seq;
            fetch_jump_q <= take_jump;
        end
    end
    
    logic [31:0] imem_addr;
    assign imem_addr = (!rst_n) ? 32'd0 : fetch_seq;
    assign Instr_IF  = fetch_jump_q ? imem_rd_jump : imem_rd_seq;

    imem #(
        .MEM_WORDS(4096)
    ) u_imem (
        .clk     (clk),
        .a       (imem_addr),
        .rd      (imem_rd_seq),
        .a_jump  (pc_jump),
        .rd_jump (imem_rd_jump)
    );
    
    // TẦNG PIPELINE: IF/ID
    wire flush_IF_ID = flush_ID | trap_pending | is_mret | sync_trap_fire;
    pipe_if_id u_pipe_if_id (
        .clk        (clk),
        .rst_n      (rst_n),
        .stall      (stall_ID),
        .flush      (flush_IF_ID),
        .pc_in      (PC_IF),
        .instr_in   (Instr_IF),
        .pc_out     (PC_ID),
        .instr_out  (Instr_ID)
    );
    
    // TẦNG 2: GIẢI MÃ LỆNH (ID)
    instruction_decoder u_decoder (
        .instr    (Instr_ID),
        .opcode   (opcode),
        .funct3   (funct3),
        .funct7   (funct7),
        .rs1      (rs1_addr_ID),
        .rs2      (rs2_addr_ID),
        .rd_addr  (rd_addr_ID),
        .imm_i    (imm_i),
        .imm_s    (imm_s),
        .imm_b    (imm_b),
        .imm_u    (imm_u),
        .imm_j    (imm_j)
    );
    
    control_unit u_control (
        .opcode   (opcode),
        .funct3   (funct3),
        .funct7   (funct7),
        .RegWrite (RegWrite_ID),
        .ResultSrc(ResultSrc_ID),
        .MemWrite (MemWrite_ID),
        .MemRead  (MemRead_ID),
        .Branch   (Branch_ID),
        .Jump     (Jump_ID),
        .ALUSrcA  (ALUSrcA_ID),
        .ALUSrcB  (ALUSrcB_ID),
        .ALUOp    (ALUOp_ID),
        .ImmSrc   (ImmSrc_ID)
    );
    
    always_comb begin
        case (ImmSrc_ID)
            3'b000: Imm_ID = imm_i;
            3'b001: Imm_ID = imm_s;
            3'b010: Imm_ID = imm_b;
            3'b011: Imm_ID = imm_j;
            3'b100: Imm_ID = imm_u;
            default: Imm_ID = 32'd0;
        endcase
    end
    
    regfile u_regfile (
        .clk               (clk),
        .rst_n             (rst_n),
        .rs1_addr          (rs1_addr_ID),
        .rs1_en            (uses_rs1),
        .rs1_data          (rs1_data_ID),
        .rs2_addr          (rs2_addr_ID),
        .rs2_en            (uses_rs2),
        .rs2_data          (rs2_data_ID),
        .reg_write         (RegWrite_WB),
        .rd_addr           (rd_addr_WB),
        .rd_data           (Result_WB),
        .regfile_ecc_fault (regfile_ecc_fault),
        .rs1_parity_err    (rs1_parity_err_unused),
        .rs2_parity_err    (rs2_parity_err_unused)
    );
    
    wire is_jalr_ID = (opcode == 7'b1100111);
    wire branch_eval_en = Branch_ID & ~branch_raw_hazard;

    branch_cmp u_branch_cmp (
        .a             (rs1_data_ID),
        .b             (rs2_data_ID),
        .funct3        (funct3),
        .branch_en     (1'b1),
        .branch_taken  (branch_cond)
    );
    assign branch_taken_ID = branch_eval_en & branch_cond;
    
    // Lệnh JALR có đích là (rs1 + imm), bit 0 bị xóa ở pc_jump. Lệnh Branch/JAL có đích là PC + imm.
    assign PCTarget_ID = is_jalr_ID ? (rs1_data_ID + Imm_ID) : (PC_ID + Imm_ID);
    
    logic RegWrite_ID_eff;
    logic [1:0] ResultSrc_ID_eff, ALUSrcA_ID_eff, ALUSrcB_ID_eff;
    logic [3:0] ALUOp_ID_eff;
    logic [31:0] Imm_ID_eff;

    always_comb begin
        if (is_csr_op) begin
            Imm_ID_eff       = csr_rdata;
            RegWrite_ID_eff  = (rd_addr_ID != 5'd0);
            ResultSrc_ID_eff = 2'b00;
            ALUSrcA_ID_eff   = 2'b10; // 0
            ALUSrcB_ID_eff   = 2'b01; // imm
            ALUOp_ID_eff     = 4'b0000; // ADD
        end else begin
            Imm_ID_eff       = Imm_ID;
            RegWrite_ID_eff  = RegWrite_ID;
            ResultSrc_ID_eff = ResultSrc_ID;
            ALUSrcA_ID_eff   = ALUSrcA_ID;
            ALUSrcB_ID_eff   = ALUSrcB_ID;
            ALUOp_ID_eff     = ALUOp_ID;
        end
    end

    // TẦNG PIPELINE: ID/EX (có hỗ trợ stall_EX giữ trạng thái khi có memory wait-state)
    wire        pipe_id_ex_RegWrite_in  = stall_EX ? RegWrite_EX  : RegWrite_ID_eff;
    wire [1:0]  pipe_id_ex_ResultSrc_in = stall_EX ? ResultSrc_EX : ResultSrc_ID_eff;
    wire        pipe_id_ex_MemWrite_in  = stall_EX ? MemWrite_EX  : MemWrite_ID;
    wire        pipe_id_ex_MemRead_in   = stall_EX ? MemRead_EX   : MemRead_ID;
    wire        pipe_id_ex_Branch_in    = stall_EX ? Branch_EX    : Branch_ID;
    wire        pipe_id_ex_Jump_in      = stall_EX ? Jump_EX      : Jump_ID;
    wire [1:0]  pipe_id_ex_ALUSrcA_in   = stall_EX ? ALUSrcA_EX   : ALUSrcA_ID_eff;
    wire [1:0]  pipe_id_ex_ALUSrcB_in   = stall_EX ? ALUSrcB_EX   : ALUSrcB_ID_eff;
    wire [3:0]  pipe_id_ex_ALUOp_in     = stall_EX ? ALUOp_EX     : ALUOp_ID_eff;
    wire [2:0]  pipe_id_ex_funct3_in    = stall_EX ? funct3_EX    : funct3;
    wire        pipe_id_ex_ecc_in       = stall_EX ? ecc_fault_EX : regfile_ecc_fault;
    wire        pipe_id_ex_jump_mis_in  = stall_EX ? jump_misaligned_EX : (jump_redirect && PCTarget_ID[1]);

    wire [31:0] pipe_id_ex_pc_in        = stall_EX ? PC_EX        : PC_ID;
    wire [31:0] pipe_id_ex_rs1_data_in  = stall_EX ? forward_valA : rs1_data_ID;
    wire [31:0] pipe_id_ex_rs2_data_in  = stall_EX ? forward_valB : rs2_data_ID;
    wire [31:0] pipe_id_ex_imm_in       = stall_EX ? Imm_EX       : Imm_ID_eff;
    wire [4:0]  pipe_id_ex_rs1_addr_in  = stall_EX ? rs1_addr_EX  : rs1_addr_ID;
    wire [4:0]  pipe_id_ex_rs2_addr_in  = stall_EX ? rs2_addr_EX  : rs2_addr_ID;
    wire [4:0]  pipe_id_ex_rd_addr_in   = stall_EX ? rd_addr_EX   : rd_addr_ID;

    pipe_id_ex u_pipe_id_ex (
        .clk           (clk),
        .rst_n         (rst_n),
        .flush         (flush_EX | trap_pending | sync_trap_fire),
        
        .RegWrite_in   (pipe_id_ex_RegWrite_in),
        .ResultSrc_in  (pipe_id_ex_ResultSrc_in),
        .MemWrite_in   (pipe_id_ex_MemWrite_in),
        .MemRead_in    (pipe_id_ex_MemRead_in),
        .Branch_in     (pipe_id_ex_Branch_in),
        .Jump_in       (pipe_id_ex_Jump_in),
        .ALUSrcA_in    (pipe_id_ex_ALUSrcA_in),
        .ALUSrcB_in    (pipe_id_ex_ALUSrcB_in),
        .ALUOp_in      (pipe_id_ex_ALUOp_in),
        .funct3_in     (pipe_id_ex_funct3_in),
        .ecc_fault_in  (pipe_id_ex_ecc_in),
        .jump_misaligned_in (pipe_id_ex_jump_mis_in),
        
        .pc_in         (pipe_id_ex_pc_in),
        .rs1_data_in   (pipe_id_ex_rs1_data_in),
        .rs2_data_in   (pipe_id_ex_rs2_data_in),
        .imm_in        (pipe_id_ex_imm_in),
        .rs1_addr_in   (pipe_id_ex_rs1_addr_in),
        .rs2_addr_in   (pipe_id_ex_rs2_addr_in),
        .rd_addr_in    (pipe_id_ex_rd_addr_in),
        
        .RegWrite_out  (RegWrite_EX),
        .ResultSrc_out (ResultSrc_EX),
        .MemWrite_out  (MemWrite_EX),
        .MemRead_out   (MemRead_EX),
        .Branch_out    (Branch_EX),
        .Jump_out      (Jump_EX),
        .ALUSrcA_out   (ALUSrcA_EX),
        .ALUSrcB_out   (ALUSrcB_EX),
        .ALUOp_out     (ALUOp_EX),
        .funct3_out    (funct3_EX),
        .ecc_fault_out (ecc_fault_EX),
        .jump_misaligned_out (jump_misaligned_EX),
        
        .pc_out        (PC_EX),
        .rs1_data_out  (rs1_data_EX),
        .rs2_data_out  (rs2_data_EX),
        .imm_out       (Imm_EX),
        .rs1_addr_out  (rs1_addr_EX),
        .rs2_addr_out  (rs2_addr_EX),
        .rd_addr_out   (rd_addr_EX)
    );
    
    // Result_MEM selection for forwarding from MEM stage (CPU-23)
    logic [31:0] Result_MEM;
    always_comb begin
        case (ResultSrc_MEM)
            2'b00: Result_MEM = ALUResult_MEM;
            2'b10: Result_MEM = PCPlus4_MEM;
            default: Result_MEM = ALUResult_MEM;
        endcase
    end

    // TẦNG 3: THỰC THI LỆNH (EX)
    always_comb begin
        case (forwardA_EX)
            2'b00: forward_valA = rs1_data_EX;
            2'b01: forward_valA = Result_WB;
            2'b10: forward_valA = Result_MEM;
            default: forward_valA = rs1_data_EX;
        endcase
        
        case (forwardB_EX)
            2'b00: forward_valB = rs2_data_EX;
            2'b01: forward_valB = Result_WB;
            2'b10: forward_valB = Result_MEM;
            default: forward_valB = rs2_data_EX;
        endcase
    end

`ifndef SYNTHESIS
    // CPU-23 SVA: forwardX == 10 requires valid forwarding source in MEM stage
    always @(posedge clk or negedge rst_n) begin
        if (rst_n) begin
            if (forwardA_EX == 2'b10 && ResultSrc_MEM != 2'b00 && ResultSrc_MEM != 2'b10) begin
                $fatal(1, "[SVA FAIL] CPU-23: forwardA_EX is 2'b10 but ResultSrc_MEM is invalid for forwarding!");
            end
            if (forwardB_EX == 2'b10 && ResultSrc_MEM != 2'b00 && ResultSrc_MEM != 2'b10) begin
                $fatal(1, "[SVA FAIL] CPU-23: forwardB_EX is 2'b10 but ResultSrc_MEM is invalid for forwarding!");
            end
        end
    end
`endif
    
    always_comb begin
        case (ALUSrcA_EX)
            2'b00: ALU_A = forward_valA;
            2'b01: ALU_A = PC_EX;
            2'b10: ALU_A = 32'd0;
            default: ALU_A = forward_valA;
        endcase
        
        case (ALUSrcB_EX)
            2'b00: ALU_B = forward_valB;
            2'b01: ALU_B = Imm_EX;
            2'b10: ALU_B = 32'd4;
            default: ALU_B = forward_valB;
        endcase
    end
    
    alu u_alu (
        .alu_op (ALUOp_EX),
        .a      (ALU_A),
        .b      (ALU_B),
        .result (ALUResult_EX),
        .zero   (zero_EX),
        .carry  (carry_EX)
    );
    
    // TẦNG PIPELINE: EX/MEM (có hỗ trợ stall_MEM giữ trạng thái khi có memory wait-state)
    wire        pipe_ex_mem_RegWrite_in   = stall_MEM ? RegWrite_MEM   : (RegWrite_EX && !sync_trap_fire);
    wire [1:0]  pipe_ex_mem_ResultSrc_in  = stall_MEM ? ResultSrc_MEM  : ResultSrc_EX;
    wire        pipe_ex_mem_MemWrite_in   = stall_MEM ? MemWrite_MEM   : (MemWrite_EX && !sync_trap_fire);
    wire        pipe_ex_mem_MemRead_in    = stall_MEM ? MemRead_MEM    : (MemRead_EX && !sync_trap_fire);
    wire [2:0]  pipe_ex_mem_funct3_in     = stall_MEM ? funct3_MEM     : funct3_EX;
    wire [31:0] pipe_ex_mem_alu_result_in = stall_MEM ? ALUResult_MEM  : ALUResult_EX;
    wire [31:0] pipe_ex_mem_rs2_data_in   = stall_MEM ? WriteData_MEM  : forward_valB;
    wire [4:0]  pipe_ex_mem_rd_addr_in    = stall_MEM ? rd_addr_MEM    : rd_addr_EX;
    wire [31:0] pipe_ex_mem_pc_plus_4_in  = stall_MEM ? PCPlus4_MEM    : (PC_EX + 32'd4);

    pipe_ex_mem u_pipe_ex_mem (
        .clk             (clk),
        .rst_n           (rst_n),
        
        .RegWrite_in     (pipe_ex_mem_RegWrite_in),
        .ResultSrc_in    (pipe_ex_mem_ResultSrc_in),
        .MemWrite_in     (pipe_ex_mem_MemWrite_in),
        .MemRead_in      (pipe_ex_mem_MemRead_in),
        .funct3_in       (pipe_ex_mem_funct3_in),
        
        .alu_result_in   (pipe_ex_mem_alu_result_in),
        .rs2_data_in     (pipe_ex_mem_rs2_data_in),
        .rd_addr_in      (pipe_ex_mem_rd_addr_in),
        .pc_plus_4_in    (pipe_ex_mem_pc_plus_4_in),
        
        .RegWrite_out    (RegWrite_MEM),
        .ResultSrc_out   (ResultSrc_MEM),
        .MemWrite_out    (MemWrite_MEM),
        .MemRead_out     (MemRead_MEM),
        .funct3_out      (funct3_MEM),
        
        .alu_result_out  (ALUResult_MEM),
        .rs2_data_out    (WriteData_MEM),
        .rd_addr_out     (rd_addr_MEM),
        .pc_plus_4_out   (PCPlus4_MEM)
    );
    
    // TẦNG 4: TRUY XUẤT BỘ NHỚ (MEM)
    // The bus sees word addresses only: the byte lane is carried by mem_wstrb on stores and selected here on loads.
    assign mem_addr  = {ALUResult_MEM[31:2], 2'b00};
    assign mem_write = MemWrite_MEM;
    assign mem_valid = MemRead_MEM | MemWrite_MEM;

    logic [31:0] store_data;
    logic [3:0]  store_strb;
    logic [7:0]  load_byte;
    logic [15:0] load_half;

    always_comb begin
        case (funct3_MEM[1:0])
            2'b00: begin // SB
                store_data = {4{WriteData_MEM[7:0]}};
                store_strb = 4'b0001 << ALUResult_MEM[1:0];
            end
            2'b01: begin // SH
                store_data = {2{WriteData_MEM[15:0]}};
                store_strb = ALUResult_MEM[1] ? 4'b1100 : 4'b0011;
            end
            default: begin // SW
                store_data = WriteData_MEM;
                store_strb = 4'b1111;
            end
        endcase

        load_half = ALUResult_MEM[1] ? mem_rdata[31:16] : mem_rdata[15:0];
        load_byte = ALUResult_MEM[0] ? load_half[15:8] : load_half[7:0];
        case (funct3_MEM)
            3'b000:  ReadData_MEM = {{24{load_byte[7]}}, load_byte};   // LB
            3'b001:  ReadData_MEM = {{16{load_half[15]}}, load_half};  // LH
            3'b100:  ReadData_MEM = {24'd0, load_byte};               // LBU
            3'b101:  ReadData_MEM = {16'd0, load_half};               // LHU
            default: ReadData_MEM = mem_rdata;                        // LW
        endcase
    end

    assign mem_wdata = store_data;
    assign mem_wstrb = MemWrite_MEM ? store_strb : 4'b0000;

`ifndef SYNTHESIS
    always @(posedge clk or negedge rst_n) begin
        if (rst_n) begin
            if ((take_jump ? pc_jump : fetch_seq) != ((!stall_IF || (trap_pending && !stall_data) || sync_trap_fire) ? PCNext_IF : PC_IF)) begin
                $fatal(1, "SVA-FAIL [SVA-CPU FAIL] next fetch PC differs from the stall/redirect reference!");
            end
            if (PC_IF[1:0] != 2'b00) begin
                $fatal(1, "SVA-FAIL [SVA-CPU FAIL] CPU-08: PC_IF is not word aligned!");
            end
            if (mem_valid && ((funct3_MEM[1] && ALUResult_MEM[1:0] != 2'b00) ||
                              (funct3_MEM[1:0] == 2'b01 && ALUResult_MEM[0]))) begin
                $fatal(1, "SVA-FAIL [SVA-CPU FAIL] CPU-18: misaligned access reached MEM!");
            end
        end
    end
`endif

    // TẦNG PIPELINE: MEM/WB (chèn bubble khi MEM đang chờ bus phản hồi mem_ready)
    wire pipe_mem_wb_RegWrite_in = stall_MEM ? 1'b0 : RegWrite_MEM;

    pipe_mem_wb u_pipe_mem_wb (
        .clk             (clk),
        .rst_n           (rst_n),
        
        .RegWrite_in     (pipe_mem_wb_RegWrite_in),
        .ResultSrc_in    (ResultSrc_MEM),
        
        .alu_result_in   (ALUResult_MEM),
        .mem_rdata_in    (ReadData_MEM),
        .rd_addr_in      (rd_addr_MEM),
        .pc_plus_4_in    (PCPlus4_MEM),
        
        .RegWrite_out    (RegWrite_WB),
        .ResultSrc_out   (ResultSrc_WB),
        
        .alu_result_out  (ALUResult_WB),
        .mem_rdata_out   (ReadData_WB),
        .rd_addr_out     (rd_addr_WB),
        .pc_plus_4_out   (PCPlus4_WB)
    );
    
    // TẦNG 5: GHI LẠI KẾT QUẢ (WB)
    always_comb begin
        case (ResultSrc_WB)
            2'b00: Result_WB = ALUResult_WB;
            2'b01: Result_WB = ReadData_WB;
            2'b10: Result_WB = PCPlus4_WB;
            default: Result_WB = ALUResult_WB;
        endcase
    end
    
    // KHỐI XỬ LÝ RỦI RO (HAZARD UNIT)
    hazard_unit u_hazard (
        .clk             (clk),
        .rst_n           (rst_n),
        
        .rs1_addr_EX     (rs1_addr_EX),
        .rs2_addr_EX     (rs2_addr_EX),
        .rd_addr_MEM     (rd_addr_MEM),
        .RegWrite_MEM    (RegWrite_MEM),
        .rd_addr_WB      (rd_addr_WB),
        .RegWrite_WB     (RegWrite_WB),
        
        .MemRead_EX      (MemRead_EX),
        .rd_addr_EX      (rd_addr_EX),
        .RegWrite_EX     (RegWrite_EX),
        .rs1_addr_ID     (rs1_addr_ID),
        .rs2_addr_ID     (rs2_addr_ID),
        .Branch_ID       (Branch_ID),
        .branch_taken_ID (branch_taken_ID),
        .jump_ID         (Jump_ID),
        .is_jalr_ID      (is_jalr_ID),
        
        .mem_valid       (mem_valid),
        .mem_ready       (mem_ready),
        
        .forwardA_EX     (forwardA_EX),
        .forwardB_EX     (forwardB_EX),
        
        .stall_IF        (stall_IF),
        .stall_ID        (stall_ID),
        .stall_EX        (stall_EX),
        .stall_MEM       (stall_MEM),
        .flush_ID        (flush_ID),
        .flush_EX        (flush_EX),
        .branch_raw_hazard(branch_raw_hazard),
        .stall_data      (stall_data)
    );
    
    assign reg_write = RegWrite_WB;
    assign rd_addr   = rd_addr_WB;
    assign rs1_addr  = rs1_addr_ID;
    assign rs2_addr  = rs2_addr_ID;
    assign alu_out   = ALUResult_EX;
    assign pc        = PC_IF;
    assign mem_read  = MemRead_MEM;
    assign pc_next   = PCNext_IF;

    wire _unused_cpu = &{1'b0, stall_IF, PCTarget_ID[0], zero_EX, carry_EX, Branch_EX, Jump_EX,
                         rs1_parity_err_unused, rs2_parity_err_unused};

endmodule
