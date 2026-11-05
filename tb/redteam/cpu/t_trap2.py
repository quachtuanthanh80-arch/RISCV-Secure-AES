from asm import *
def seq(l, base=0): return {base+i:w for i,w in enumerate(l)}
def clean(o): return "\n".join(l for l in o.splitlines() if not l.startswith("WARNING") and "finish" not in l)
HANDLER=[csrrs(20,MEPC,0),MRET]
setup=[addi(5,0,0x800),NOP,NOP,csrrs(0,MIE,5),addi(6,0,8),NOP,NOP,csrrs(0,MSTATUS,6),NOP,NOP]
# words 10..14: addi x1,x1,1 x5 ; word15: jal x0 to 24 ; 24: marker ; handler at 16
p=seq(setup); p.update(seq([addi(1,1,1)]*5,10)); p[15]=J((24-15)*4,0); p.update(seq(HANDLER,16)); p[24]=addi(11,0,1); p[25]=J(0,0)
print("== trace IRQ_AT=14")
o=clean(run(p,["IRQ_AT=14","IRQ_LEN=1","NCYC=40","TRACE=1"]))
print("\n".join(l for l in o.splitlines() if l.startswith("c") and 12<=int(l.split()[0][1:])<=26 or not l.startswith("c")))
# branch in ID dropped: beq x0,x0,+8 skips wrong-path addi x2
print("== T5 taken branch in ID when IRQ hits: wrong-path executes after mret?")
setup2=setup
p=seq(setup2); p[10]=NOP; p[11]=B(8,0,0,0); p[12]=addi(2,0,99); p[13]=addi(3,0,1); p[14]=J((24-14)*4,0); p.update(seq(HANDLER,16)); p[24]=addi(11,0,1); p[25]=J(0,0)
for at in range(11,17):
    o=clean(run(p,[f"IRQ_AT={at}","IRQ_LEN=1","NCYC=60"]))
    print(at,[l for l in o.splitlines() if l.split("=")[0] in ("x2","x3","x20")])
# JAL w/ link dropped
print("== T5b JAL x1 in ID when IRQ hits: link / jump lost?")
p=seq(setup); p[10]=NOP; p[11]=J(12,1); p[12]=addi(2,0,99); p[13]=addi(2,0,98); p[14]=addi(3,0,1); p[15]=J((24-15)*4,0); p.update(seq(HANDLER,16)); p[24]=addi(11,0,1); p[25]=J(0,0)
for at in range(11,17):
    o=clean(run(p,[f"IRQ_AT={at}","IRQ_LEN=1","NCYC=60"]))
    print(at,[l for l in o.splitlines() if l.split("=")[0] in ("x1","x2","x3","x20")])
