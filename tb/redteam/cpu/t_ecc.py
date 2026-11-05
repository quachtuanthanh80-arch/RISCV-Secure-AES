from asm import *
def seq(l, base=0): return {base+i:w for i,w in enumerate(l)}
def clean(o): return "\n".join(l for l in o.splitlines() if not l.startswith("WARNING") and "finish" not in l)
print("== E1 SEU bit3 in x5 at cycle 8, add x6,x5,x5 afterwards; handler=mret only")
p=seq([addi(5,0,1),NOP,NOP,NOP,NOP,NOP,NOP,NOP,NOP,add(6,5,5),addi(7,0,1)]); p[16]=MRET
print(clean(run(p,["FLIP_AT=8","FLIP_REG=5","FLIP_BIT=3","NCYC=60"])))
print("== E2 handler reads x5 itself (e.g. spill of saved regs): original mepc clobbered")
p=seq([addi(5,0,1),NOP,NOP,NOP,NOP,NOP,NOP,NOP,NOP,add(6,5,5),addi(7,0,1)]); p[16]=add(8,5,0); p[17]=MRET
print(clean(run(p,["FLIP_AT=8","FLIP_REG=5","FLIP_BIT=3","NCYC=60"])))
print("== E3 double flip same byte (bit3, bit4 of x5) -> undetected SDC")
p=seq([addi(5,0,1),NOP,NOP,NOP,NOP,NOP,NOP,NOP,NOP,add(6,5,5),addi(7,0,1)]); p[16]=MRET
print(clean(run(p,["FLIP_AT=8","FLIP_REG=5","FLIP_BIT=3","NCYC=40"]).replace("x","x")))
