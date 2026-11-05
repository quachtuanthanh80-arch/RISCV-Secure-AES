from asm import *
def seq(l, base=0): return {base+i:w for i,w in enumerate(l)}
def clean(o): return "\n".join(l for l in o.splitlines() if not l.startswith("WARNING") and "finish" not in l)
p=seq([addi(5,0,0x60),NOP,NOP,csrrw(0,MEPC,5),NOP,NOP,lw(6,0,0x100),NOP,MRET,addi(8,0,5),addi(8,0,6)]); p[24]=addi(9,0,1)
# make MPIE visible: set mstatus.MPIE=0 before (mstatus bit7=0 default) -> after mret MIE should be 0
o=clean(run(p,["LAT=2","NCYC=24","TRACE=1"]))
print(o)
