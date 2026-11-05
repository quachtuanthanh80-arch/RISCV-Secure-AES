def R(f7,rs2,rs1,f3,rd,op=0x33): return (f7<<25)|(rs2<<20)|(rs1<<15)|(f3<<12)|(rd<<7)|op
def I(imm,rs1,f3,rd,op=0x13): return ((imm&0xfff)<<20)|(rs1<<15)|(f3<<12)|(rd<<7)|op
def S(imm,rs2,rs1,f3=2): return (((imm>>5)&0x7f)<<25)|(rs2<<20)|(rs1<<15)|(f3<<12)|((imm&0x1f)<<7)|0x23
def B(off,rs2,rs1,f3):
    return (((off>>12)&1)<<31)|(((off>>5)&0x3f)<<25)|(rs2<<20)|(rs1<<15)|(f3<<12)|(((off>>1)&0xf)<<8)|(((off>>11)&1)<<7)|0x63
def J(off,rd):
    return (((off>>20)&1)<<31)|(((off>>1)&0x3ff)<<21)|(((off>>11)&1)<<20)|(((off>>12)&0xff)<<12)|(rd<<7)|0x6f
def U(imm,rd,op=0x37): return ((imm&0xfffff)<<12)|(rd<<7)|op
NOP=0x13
def addi(rd,rs1,imm): return I(imm,rs1,0,rd)
def add(rd,a,b): return R(0,b,a,0,rd)
def lw(rd,rs1,imm): return I(imm,rs1,2,rd,0x03)
def lb(rd,rs1,imm): return I(imm,rs1,0,rd,0x03)
def lbu(rd,rs1,imm): return I(imm,rs1,4,rd,0x03)
def lh(rd,rs1,imm): return I(imm,rs1,1,rd,0x03)
def sw(rs2,rs1,imm): return S(imm,rs2,rs1,2)
def sb(rs2,rs1,imm): return S(imm,rs2,rs1,0)
def sh(rs2,rs1,imm): return S(imm,rs2,rs1,1)
def jalr(rd,rs1,imm): return I(imm,rs1,0,rd,0x67)
def csrrw(rd,csr,rs1): return I(csr,rs1,1,rd,0x73)
def csrrs(rd,csr,rs1): return I(csr,rs1,2,rd,0x73)
MRET=0x30200073
MSTATUS,MIE,MTVEC,MEPC,MCAUSE=0x300,0x304,0x305,0x341,0x342
import subprocess,re,os
def run(prog, plus=(), name="t"):
    words=[NOP]*64
    for k,v in prog.items(): words[k]=v
    open("prog.hex","w").write("\n".join("%08x"%(w&0xffffffff) for w in words)+"\n")
    out=subprocess.run(["vvp","sim.vvp"]+["+"+p for p in plus],capture_output=True,text=True).stdout
    return out
