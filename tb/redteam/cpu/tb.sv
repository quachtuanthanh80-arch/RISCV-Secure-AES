`timescale 1ns/1ps
module tb;
  reg clk=0, rst_n=0; always #5 clk=~clk;
  wire [31:0] mem_addr, mem_wdata, mem_rdata; wire [3:0] mem_wstrb; wire mem_write, mem_valid, mem_ready;
  reg irq=0;
  wire reg_write; wire [4:0] rd_addr, rs1_addr, rs2_addr; wire [31:0] alu_out, pc, pc_next; wire mem_read;
  riscv_cpu u_cpu(.clk(clk),.rst_n(rst_n),.mem_addr(mem_addr),.mem_write(mem_write),.mem_wdata(mem_wdata),.mem_wstrb(mem_wstrb),
    .mem_valid(mem_valid),.mem_ready(mem_ready),.mem_rdata(mem_rdata),
    .irq(irq),.reg_write(reg_write),.rd_addr(rd_addr),.rs1_addr(rs1_addr),.rs2_addr(rs2_addr),.alu_out(alu_out),
    .pc(pc),.mem_read(mem_read),.pc_next(pc_next));
  reg [31:0] dm [0:255];
  integer k;
  initial for (k=0;k<256;k=k+1) dm[k]=0;
  assign mem_rdata = dm[mem_addr[9:2]];
  integer LAT=0, cyc=0, IRQ_AT=-1, IRQ_LEN=1, NCYC=60, FLIP_AT=-1, FLIP_REG=5, FLIP_BIT=3, SECBIT=-1, TRACE=0, ecc_cnt=0, PIPE_AT=-1, PIPE_BIT=0, PIPE_SEL=0;
  reg [7:0] cnt=0;
  assign mem_ready = !mem_valid || (cnt >= LAT);
  always @(posedge clk) begin
    if (mem_valid && !mem_ready) cnt<=cnt+1; else cnt<=0;
    if (mem_write && mem_valid && mem_ready) begin
      if (mem_wstrb[0]) dm[mem_addr[9:2]][7:0]   <= mem_wdata[7:0];
      if (mem_wstrb[1]) dm[mem_addr[9:2]][15:8]  <= mem_wdata[15:8];
      if (mem_wstrb[2]) dm[mem_addr[9:2]][23:16] <= mem_wdata[23:16];
      if (mem_wstrb[3]) dm[mem_addr[9:2]][31:24] <= mem_wdata[31:24];
    end
  end
  always @(posedge clk) begin
    cyc <= cyc+1;
    if (cyc==IRQ_AT) irq<=1; if (cyc==IRQ_AT+IRQ_LEN) irq<=0;
    if (cyc==FLIP_AT) u_cpu.u_regfile.registers[FLIP_REG] = u_cpu.u_regfile.registers[FLIP_REG] ^ (1<<FLIP_BIT) ^ ((SECBIT>=0)?(1<<SECBIT):0);
    if (u_cpu.ecc_trap_fire) ecc_cnt <= ecc_cnt+1;
    if (TRACE) $display("c%0d pc_if=%h pc_id=%h instr_id=%h irq=%b stall_id=%b flush_ex=%b trap=%b mret=%b", cyc, u_cpu.PC_IF, u_cpu.PC_ID, u_cpu.Instr_ID, irq, u_cpu.stall_ID, u_cpu.flush_EX, u_cpu.trap_pending, u_cpu.is_mret);
  end
  always @(negedge clk) begin
    if (cyc==PIPE_AT+0) begin if (PIPE_SEL==0) u_cpu.u_pipe_id_ex.rs1_data_out[PIPE_BIT] = ~u_cpu.u_pipe_id_ex.rs1_data_out[PIPE_BIT]; else if (PIPE_SEL==1) u_cpu.u_pipe_id_ex.MemWrite_out = ~u_cpu.u_pipe_id_ex.MemWrite_out; else if (PIPE_SEL==2) u_cpu.PC_IF[PIPE_BIT] = ~u_cpu.PC_IF[PIPE_BIT]; else if (PIPE_SEL==3) u_cpu.csr_mepc[PIPE_BIT] = ~u_cpu.csr_mepc[PIPE_BIT]; end
  end
  integer i; reg [1023:0] hexf;
  initial begin
    if ($value$plusargs("LAT=%d",LAT)); if ($value$plusargs("IRQ_AT=%d",IRQ_AT)); if ($value$plusargs("IRQ_LEN=%d",IRQ_LEN));
    if ($value$plusargs("NCYC=%d",NCYC)); if ($value$plusargs("FLIP_AT=%d",FLIP_AT)); if ($value$plusargs("FLIP_REG=%d",FLIP_REG));
    if ($value$plusargs("FLIP_BIT=%d",FLIP_BIT)); if ($value$plusargs("SECBIT=%d",SECBIT)); if ($value$plusargs("TRACE=%d",TRACE)); if ($value$plusargs("PIPE_AT=%d",PIPE_AT)); if ($value$plusargs("PIPE_BIT=%d",PIPE_BIT)); if ($value$plusargs("PIPE_SEL=%d",PIPE_SEL));
    #1;
    for (i=0;i<64;i=i+1) u_cpu.u_imem.RAM[i] = 32'h00000013;
    $readmemh("prog.hex", u_cpu.u_imem.RAM);
    #20 rst_n=1;
    repeat(NCYC) @(posedge clk);
    #1;
    for (i=1;i<32;i=i+1) $display("x%0d=%h", i, u_cpu.u_regfile.registers[i]);
    for (i=0;i<16;i=i+1) $display("dm[%0d]=%h", 64+i, dm[64+i]);
    $display("pc=%h mstatus=%h mepc=%h mcause=%h mtvec=%h ecc_traps=%0d", u_cpu.PC_IF, u_cpu.csr_mstatus, u_cpu.csr_mepc, u_cpu.csr_mcause, u_cpu.csr_mtvec, ecc_cnt);
    $finish;
  end
endmodule
