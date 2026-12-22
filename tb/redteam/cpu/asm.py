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
def lhu(rd,rs1,imm): return I(imm,rs1,5,rd,0x03)
def sw(rs2,rs1,imm): return S(imm,rs2,rs1,2)
def sb(rs2,rs1,imm): return S(imm,rs2,rs1,0)
def sh(rs2,rs1,imm): return S(imm,rs2,rs1,1)
def jalr(rd,rs1,imm): return I(imm,rs1,0,rd,0x67)
def csrrw(rd,csr,rs1): return I(csr,rs1,1,rd,0x73)
def csrrs(rd,csr,rs1): return I(csr,rs1,2,rd,0x73)
MRET=0x30200073
MSTATUS,MIE,MTVEC,MEPC,MCAUSE=0x300,0x304,0x305,0x341,0x342

import subprocess, os, tempfile
from pathlib import Path

CPU_DIR = Path(__file__).resolve().parent
ROOT_DIR = CPU_DIR.parents[2]
SIM_BUILD = ROOT_DIR / "sim_build" / "redteam"
SIM_BUILD.mkdir(parents=True, exist_ok=True)
SIM_VVP = SIM_BUILD / "cpu_sim.vvp"

_compiled = False
RTL_OVERRIDES = {}  # RTL file name -> replacement path, used by tools/mutate_rtl.py

def ensure_compiled():
    # Rebuild once per process: a leftover SIM_VVP from an older RTL revision must never be reused.
    global _compiled
    if not _compiled:
        rtl_cpu = ROOT_DIR / "rtl" / "cpu"
        cmd = [
            "iverilog", "-g2012", "-I", str(ROOT_DIR / "rtl" / "include"),
            "-o", str(SIM_VVP), "-s", "tb", str(CPU_DIR / "tb.sv"),
            str(rtl_cpu / "hazard_unit.sv"), str(rtl_cpu / "alu.sv"),
            str(rtl_cpu / "branch_cmp.sv"), str(rtl_cpu / "control_unit.sv"),
            str(rtl_cpu / "hazard_unit_sva.sv"), str(rtl_cpu / "imem.sv"),
            str(rtl_cpu / "instruction_decoder.sv"), str(rtl_cpu / "pipe_if_id.sv"),
            str(rtl_cpu / "pipe_id_ex.sv"), str(rtl_cpu / "pipe_ex_mem.sv"),
            str(rtl_cpu / "pipe_mem_wb.sv"), str(rtl_cpu / "regfile.sv"),
            str(rtl_cpu / "riscv_cpu.sv"),
        ]
        cmd = [str(RTL_OVERRIDES.get(Path(c).name, c)) for c in cmd]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise RuntimeError(f"Failed to compile CPU simulation: {r.stderr}")
        _compiled = True

def run(prog, plus=(), name="t"):
    ensure_compiled()
    words = [NOP] * 64
    for k, v in prog.items():
        words[k] = v
    # A private directory per run keeps prog.hex apart, so runs may execute in parallel.
    with tempfile.TemporaryDirectory(dir=SIM_BUILD, prefix="run_") as run_dir:
        hex_path = Path(run_dir) / "prog.hex"
        hex_path.write_text("\n".join("%08x" % (w & 0xffffffff) for w in words) + "\n", encoding="utf-8")
        out = subprocess.run(
            ["vvp", str(SIM_VVP)] + ["+" + p for p in plus],
            cwd=run_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace"
        ).stdout
    return out
