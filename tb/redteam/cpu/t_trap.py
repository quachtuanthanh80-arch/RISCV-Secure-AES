from asm import *
import sys
def seq(l, base=0): return {base+i:w for i,w in enumerate(l)}
def clean(o): return "\n".join(l for l in o.splitlines() if not l.startswith("WARNING") and "finish" not in l)
HANDLER=[csrrs(20,MEPC,0),MRET]   # at 0x40 = word 16
# setup: mie.MEIE (0x800) and mstatus.MIE(8); spaced by NOPs
setup=[addi(5,0,0x800),NOP,NOP,csrrs(0,MIE,5),addi(6,0,8),NOP,NOP,csrrs(0,MSTATUS,6),NOP,NOP]   # words0..9
body=[addi(1,1,1)]*20     # 20 increments starting word 10
p=seq(setup); p.update(seq(body,10)); p.update(seq(HANDLER,16))   # NOTE: handler overwrites body words 16.. -> avoid
# put body so it does not overlap handler: body words 10..15 only (6 incr) then jal to 32
body=[addi(1,1,1)]*6; p=seq(setup); p.update(seq(body,10)); p.update(seq(HANDLER,16)); 
p[17]=MRET; 
# after body at word 16 would run into handler; insert jal to word 20 at word 15? simpler: body 5 incr words10-14, word15 = jal x0 -> word 24
p[15]=J(( 24-15)*4,0)
p.update(seq([NOP]*8+[addi(11,0,1)],24))
print("== T4 IRQ pulse vs addi in ID (expected x1=5 after all; mepc should be addr of interrupted instr)")
for at in range(14,26):
    o=clean(run(p,[f"IRQ_AT={at}","IRQ_LEN=1","NCYC=70"]))
    x1=[l for l in o.splitlines() if l.startswith("x1=")]
    x20=[l for l in o.splitlines() if l.startswith("x20=")]
    mc=[l for l in o.splitlines() if l.startswith("pc=")]
    print(at,x1,x20,mc[0][:60] if mc else None)
