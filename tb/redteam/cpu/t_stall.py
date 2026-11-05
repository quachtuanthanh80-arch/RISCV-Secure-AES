from asm import *
def seq(l, base=0): return {base+i:w for i,w in enumerate(l)}
def clean(o): return "\n".join(l for l in o.splitlines() if not l.startswith("WARNING") and "finish" not in l)
def show(o,keys): return [l for l in clean(o).splitlines() if l.split("=")[0] in keys or l.startswith("pc=")]
print("== T6 stale operand after mem_busy: x5=3; P: addi x5,x0,7 ; M: lw x6 ; C: addi x7,x5,1  (expect x7=8)")
p=seq([addi(5,0,3),NOP,NOP,NOP,addi(5,0,7),lw(6,0,0x100),addi(7,5,1)])
for lat in (0,1,2,3):
    print("LAT",lat,show(run(p,[f"LAT={lat}","NCYC=40"]),("x5","x7")))
print("== T6b same with store as M")
p=seq([addi(5,0,3),NOP,NOP,NOP,addi(5,0,7),sw(0,0,0x100),addi(7,5,1)])
for lat in (0,2): print("LAT",lat,show(run(p,[f"LAT={lat}","NCYC=40"]),("x5","x7")))
print("== T6c rs2 / store data path: P: addi x5,7; M: lw ; C: sw x5,0x104")
p=seq([addi(5,0,3),NOP,NOP,NOP,addi(5,0,7),lw(6,0,0x100),sw(5,0,0x104)])
for lat in (0,2): print("LAT",lat,[l for l in clean(run(p,[f"LAT={lat}","NCYC=40"])).splitlines() if l.startswith("dm")])
print("== T7 mret in ID while mem_busy: mepc=0x60, lw, nop, mret, addi x8 (must be skipped)")
p=seq([addi(5,0,0x60),NOP,NOP,csrrw(0,MEPC,5),NOP,NOP,lw(6,0,0x100),NOP,MRET,addi(8,0,5),addi(8,0,6)]); p[24]=addi(9,0,1)
for lat in (0,2,4): print("LAT",lat,show(run(p,[f"LAT={lat}","NCYC=40"]),("x8","x9")))
