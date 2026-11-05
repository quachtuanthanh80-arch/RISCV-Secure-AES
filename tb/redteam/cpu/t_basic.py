from asm import *
def seq(l, base=0): return {base+i:w for i,w in enumerate(l)}
# T0 sanity: forwarding chain + x0 write
print("== T0 sanity")
p=seq([addi(1,0,5),addi(2,1,1),add(3,2,1),addi(0,0,7),add(4,0,0),addi(5,3,0)])
print(run(p,["NCYC=20"]))
# T1 JALR bit0
print("== T1 JALR odd target (0x21 -> should land 0x20 = word 8 marker)")
p=seq([addi(5,0,0x21),NOP,NOP,jalr(1,5,0),addi(9,0,1),addi(9,0,2),NOP,NOP,addi(10,0,0x55)])  # word 8 = 0x20 marker
print(run(p,["NCYC=25","TRACE=0"]))
# T2 CSR RAW
print("== T2 CSR write rs1 RAW: addi x5,0x100; csrrw x0,mtvec,x5 ; (read back after nops)")
p=seq([addi(5,0,0x100),csrrw(0,MTVEC,5),NOP,NOP,NOP,csrrs(6,MTVEC,0)])
print(run(p,["NCYC=20"]))
print("== T2b with 2 nops spacing (producer in MEM)")
p=seq([addi(5,0,0x100),NOP,csrrw(0,MTVEC,5),NOP,NOP,NOP,csrrs(6,MTVEC,0)])
print(run(p,["NCYC=20"]))
print("== T2c with 3 nops spacing")
p=seq([addi(5,0,0x100),NOP,NOP,csrrw(0,MTVEC,5),NOP,NOP,NOP,csrrs(6,MTVEC,0)])
print(run(p,["NCYC=20"]))
# T3 subword
print("== T3 subword: x1=0x12345678 -> sw 0x100 ; lb/lbu/lh ; sb into word")
p=seq([U(0x12345,1),addi(1,1,0x678),sw(1,0,0x100),NOP,lb(2,0,0x101),lbu(3,0,0x103),lh(4,0,0x102),
       addi(7,0,0x1AA&0x7ff),addi(7,7,0) , sb(7,0,0x104) , lw(8,0,0x104), NOP, NOP])
print(run(p,["NCYC=40"]))
# T5 MUL decoded as ADD and illegal
print("== T5 MUL x3,x1,x2 (0x022081B3) / illegal 0xFFFFFFFF / ecall")
p=seq([addi(1,0,3),addi(2,0,4),0x022081B3 if False else R(1,2,1,0,3),0xFFFFFFFF,0x00000073,addi(9,0,1)])
print(run(p,["NCYC=20"]))
