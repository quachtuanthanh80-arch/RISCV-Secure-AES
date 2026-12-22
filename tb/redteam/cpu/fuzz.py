import random,sys
from asm import *
M=0xffffffff
def s(x): return x-(1<<32) if x>>31 else x
def gen(seed,n=36,regs=range(1,8)):
    r=random.Random(seed); prog=[]  # list of instr words; also model ops
    ops=[]
    # init
    for k in regs:
        v=r.getrandbits(32)
        prog.append(U(v>>12,k)); ops.append(("lui",k,v>>12<<12))
        prog.append(addi(k,k,(v&0xfff) if (v&0xfff)<2048 else (v&0xfff)-4096)); ops.append(("addi",k,k,(v&0xfff) if (v&0xfff)<2048 else (v&0xfff)-4096))
    while len(prog)<n+2*len(regs):
        c=r.choice(["alu","alu","alui","alui","lw","sw","sub_l","sub_l","sub_s","sub_s","br","jal","auipcjalr","lui"])
        a,b,d=r.choice(regs),r.choice(regs),r.choice(regs)
        if c=="alu":
            op=r.choice(["add","sub","and","or","xor","slt","sltu","sll","srl","sra"])
            f=dict(add=(0,0),sub=(0x20,0),**{"and":(0,7),"or":(0,6),"xor":(0,4),"slt":(0,2),"sltu":(0,3),"sll":(0,1),"srl":(0,5),"sra":(0x20,5)})[op]
            prog.append(R(f[0],b,a,f[1],d)); ops.append(("r",op,d,a,b))
        elif c=="alui":
            op=r.choice(["addi","andi","ori","xori","slti","sltiu","slli","srli","srai"])
            imm=r.randrange(-2048,2048)
            if op in("slli","srli","srai"): imm=r.randrange(32)
            f3=dict(addi=0,andi=7,ori=6,xori=4,slti=2,sltiu=3,slli=1,srli=5,srai=5)[op]
            enc=imm&0xfff
            if op=="srai": enc|=0x400
            prog.append(I(enc,a,f3,d)); ops.append(("i",op,d,a,imm))
        elif c=="lui":
            v=r.getrandbits(20); prog.append(U(v,d)); ops.append(("lui",d,v<<12))
        elif c=="lw":
            off=0x100+4*r.randrange(8); prog.append(lw(d,0,off)); ops.append(("lw",d,off))
        elif c=="sw":
            off=0x100+4*r.randrange(8); prog.append(sw(a,0,off)); ops.append(("sw",a,off))
        elif c=="sub_l":
            f3,size=r.choice([(0,1),(4,1),(1,2),(5,2)])
            off=0x100+size*r.randrange(32//size); prog.append(I(off,0,f3,d,0x03)); ops.append(("sub_l",f3,d,off))
        elif c=="sub_s":
            f3,size=r.choice([(0,1),(1,2)])
            off=0x100+size*r.randrange(32//size); prog.append(S(off,a,0,f3)); ops.append(("sub_s",f3,a,off))
        elif c=="br":
            f3=r.choice([0,1,4,5,6,7]); skip=r.choice([1,2,3])  # skip skip instrs after branch
            # skipped region filled with addi that would corrupt
            prog.append(B((skip+1)*4,b,a,f3)); ops.append(("br",f3,a,b,skip))
            for _ in range(skip):
                x=r.choice(regs); prog.append(addi(x,x,r.randrange(1,50))); ops.append(("addi_skip",x))
        elif c=="jal":
            skip=r.choice([0,1,2]); prog.append(J((skip+1)*4,d)); ops.append(("jal",d,skip))
            for _ in range(skip):
                x=r.choice(regs); prog.append(addi(x,x,r.randrange(1,50))); ops.append(("addi_skip",x))
        elif c=="auipcjalr":
            t=r.choice(regs); prog.append(U(0,t,0x17)); prog.append(jalr(d,t,r.choice([8,9,12,13]))); ops.append(("auipcjalr",t,d))
            prog.append(addi(1,1,77)); ops.append(("addi_skip",1))   # executed for offset 8/9, skipped for 12/13
    return prog,ops
def model(prog,ops,regs=range(1,8)):
    # Interpret directly from machine code for fidelity
    R_=[0]*32; mem={}; pc=0
    steps=0
    while pc//4 < len(prog) and steps<5000:
        steps+=1; w=prog[pc//4]; op=w&0x7f; rd=(w>>7)&31; f3=(w>>12)&7; rs1=(w>>15)&31; rs2=(w>>20)&31; f7=w>>25
        immi=s(w>>20) if False else ((w>>20)-(1<<12) if (w>>31) else (w>>20))
        npc=pc+4; v=None
        a=R_[rs1]; b=R_[rs2]
        if op==0x33:
            sh=b&31
            v={(0,0):(a+b),(0x20,0):(a-b),(0,7):a&b,(0,6):a|b,(0,4):a^b,(0,2):int(s(a)<s(b)),(0,3):int(a<b),(0,1):a<<sh,(0,5):a>>sh,(0x20,5):s(a)>>sh}[(f7,f3)]
        elif op==0x13:
            sh=immi&31
            if f3==0:v=a+immi
            elif f3==7:v=a&immi
            elif f3==6:v=a|immi
            elif f3==4:v=a^immi
            elif f3==2:v=int(s(a)<immi)
            elif f3==3:v=int(a<(immi&M))
            elif f3==1:v=a<<sh
            elif f3==5:v=(s(a)>>sh) if (w>>30)&1 else a>>sh
        elif op==0x37: v=w&0xfffff000
        elif op==0x17: v=pc+(w&0xfffff000)
        elif op==0x03:
            ea=(a+immi)&M; n={0:1,1:2,2:4,4:1,5:2}[f3]
            v=sum(mem.get(ea+k,0)<<(8*k) for k in range(n))
            if f3 in (0,1) and v>>(8*n-1): v-=1<<(8*n)
        elif op==0x23:
            imms=((w>>25)<<5)|((w>>7)&31); imms=imms-4096 if imms&0x800 else imms
            for k in range({0:1,1:2,2:4}[f3]): mem[((a+imms)&M)+k]=(b>>(8*k))&0xff
        elif op==0x63:
            immb=((w>>31)<<12)|(((w>>7)&1)<<11)|(((w>>25)&0x3f)<<5)|(((w>>8)&0xf)<<1); immb=immb-8192 if immb&0x1000 else immb
            t={0:a==b,1:a!=b,4:s(a)<s(b),5:s(a)>=s(b),6:a<b,7:a>=b}[f3]
            if t:npc=pc+immb
        elif op==0x6f:
            imm=((w>>31)<<20)|(((w>>12)&0xff)<<12)|(((w>>20)&1)<<11)|(((w>>21)&0x3ff)<<1); imm=imm-(1<<21) if imm&(1<<20) else imm
            v=pc+4; npc=pc+imm
        elif op==0x67: v=pc+4; npc=(a+immi)&M&~1
        if v is not None and rd!=0: R_[rd]=v&M
        pc=npc
    words={}
    for ea,byte in mem.items(): words[ea&~3]=words.get(ea&~3,0)|(byte<<(8*(ea&3)))
    return R_,words
def sim(prog,plus):
    words={i:w for i,w in enumerate(prog)}
    words[len(prog)]=J(0,0)
    out=run(words,plus)
    R_=[0]*32; mem={}
    for l in out.splitlines():
        if l.startswith("x") and "=" in l: k,v=l.split("="); R_[int(k[1:])]=int(v,16)
        if l.startswith("dm["): k,v=l.split("="); mem[(int(k[3:-1])-64)*4+0x100]=int(v,16)
    return R_,mem
if __name__=="__main__":
    lat=sys.argv[1] if len(sys.argv)>1 else "0"
    bad=0
    for seed in range(int(sys.argv[2]) if len(sys.argv)>2 else 200):
        prog,ops=gen(seed)
        mr,mm=model(prog,ops)
        sr,sm=sim(prog,[f"LAT={lat}",f"NCYC={len(prog)*5+40}"])
        diffs=[k for k in range(1,32) if mr[k]!=sr[k]]
        mdiff=[a for a in set(mm)|set(sm) if mm.get(a,0)!=sm.get(a,0)]
        if diffs or mdiff:
            bad+=1
            if bad<=5: print("seed",seed,"regdiff",[(k,hex(mr[k]),hex(sr[k])) for k in diffs],"memdiff",[(hex(a),hex(mm.get(a,0)),hex(sm.get(a,0))) for a in mdiff])
    print("LAT",lat,"mismatching seeds:",bad)
