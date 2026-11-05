from asm import *
def seq(l, base=0): return {base+i:w for i,w in enumerate(l)}
def clean(o): return "\n".join(l for l in o.splitlines() if not l.startswith("WARNING") and "finish" not in l)
HANDLER=[csrrs(20,MEPC,0),MRET]
setup=[addi(5,0,0x800),NOP,NOP,csrrs(0,MIE,5),addi(6,0,8),NOP,NOP,csrrs(0,MSTATUS,6),NOP,NOP]
print("== T8 IRQ 1-cycle pulse during mem_busy (LAT=4): lw in MEM, addi x7 in EX, addi x8 in ID")
p=seq(setup); p[10]=lw(9,0,0x100); p[11]=addi(7,0,9); p[12]=addi(8,0,10); p[13]=addi(12,0,1); p[14]=J((24-14)*4,0); p.update(seq(HANDLER,16)); p[24]=addi(11,0,1); p[25]=J(0,0)
for at in range(11,20):
    o=clean(run(p,[f"IRQ_AT={at}","IRQ_LEN=1","LAT=4","NCYC=80"]))
    ks=("x7","x8","x12","x20")
    print(at,[l for l in o.splitlines() if l.split("=")[0] in ks],[l[:40] for l in o.splitlines() if l.startswith("pc=")])
print("== T9 trap_pending coincident with mret (nested irq on mret): original mepc should survive")
# handler at 0x40 (word16): csrrs x20,mepc ; mret  -- irq level held 3 cycles
p=seq(setup); p[10]=addi(1,1,1); p[11]=addi(1,1,1); p[12]=J((24-12)*4,0); p.update(seq(HANDLER,16)); p[24]=addi(11,0,1); p[25]=J(0,0)
for at,ln in [(15,12),(16,12),(17,12),(18,12)]:
    o=clean(run(p,[f"IRQ_AT={at}",f"IRQ_LEN={ln}","NCYC=90"]))
    print(at,ln,[l for l in o.splitlines() if l.split("=")[0] in ("x1","x20","x11")],[l[:70] for l in o.splitlines() if l.startswith("pc=")])
