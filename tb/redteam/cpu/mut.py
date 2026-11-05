import os
import shutil
import subprocess
import sys
from pathlib import Path

# Dynamically locate repo root without hardcoded paths
script_dir = Path(__file__).resolve().parent
repo_root = script_dir.parent.parent.parent  # tb/redteam/cpu -> D:/NCKH

# Ensure script_dir is on sys.path for asm and fuzz
if str(script_dir) not in sys.path:
    sys.path.insert(0, str(script_dir))

from asm import J, NOP
from fuzz import gen, model

src_path = repo_root / "rtl" / "cpu" / "hazard_unit.sv"
src = src_path.read_text(encoding="utf-8")

muts = {
    "M1 drop load-use stall": (
        "end else if (load_use_hazard || branch_raw_hazard) begin",
        "end else if (branch_raw_hazard) begin",
    ),
    "M2 rs2 x0 forwarding from MEM allowed": (
        "if (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs2_addr_EX)) begin",
        "if (RegWrite_MEM && (rd_addr_MEM == rs2_addr_EX)) begin",
    ),
    "M3 rs1 WB forward ignores x0 check": (
        "end else if (RegWrite_WB && (rd_addr_WB != 5'd0) && (rd_addr_WB == rs1_addr_EX)) begin",
        "end else if (RegWrite_WB && (rd_addr_WB == rs1_addr_EX)) begin",
    ),
    "M4 WB beats MEM for rs2 (priority swap)": None,
    "M5 load-use stall w/o flush_EX (no bubble)": (
        "            stall_IF = 1'b1;\n            stall_ID = 1'b1;\n            flush_EX = 1'b1;\n        end else if (Branch_ID",
        "            stall_IF = 1'b1;\n            stall_ID = 1'b1;\n        end else if (Branch_ID",
    ),
    "M6 no flush on jump": (
        "end else if (branch_taken_ID || jump_ID) begin",
        "end else if (branch_taken_ID) begin",
    ),
    "M7 load-use only checks rs1": (
        "((rd_addr_EX == rs1_addr_ID) || (rd_addr_EX == rs2_addr_ID))",
        "(rd_addr_EX == rs1_addr_ID)",
    ),
}

R = repo_root / "rtl" / "cpu"
files = [
    str(R / f)
    for f in [
        "alu.sv",
        "branch_cmp.sv",
        "control_unit.sv",
        "hazard_unit_sva.sv",
        "imem.sv",
        "instruction_decoder.sv",
        "pipe_if_id.sv",
        "pipe_id_ex.sv",
        "pipe_ex_mem.sv",
        "pipe_mem_wb.sv",
        "regfile.sv",
        "riscv_cpu.sv",
    ]
]

mut_dir = repo_root / "sim_build" / "redteam" / "mut"
mut_dir.mkdir(parents=True, exist_ok=True)

# Change to sim_build/redteam so generated prog.hex and mut.vvp stay in sim_build/redteam
work_dir = repo_root / "sim_build" / "redteam"
work_dir.mkdir(parents=True, exist_ok=True)
os.chdir(str(work_dir))

total_caught = 0
total_mutants = len(muts)

for name, m in muts.items():
    if m is None:
        a = (
            "if (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs2_addr_EX)) begin\n"
            "            forwardB_EX = 2'b10;\n"
            "        end else if (RegWrite_WB && (rd_addr_WB != 5'd0) && (rd_addr_WB == rs2_addr_EX)) begin\n"
            "            forwardB_EX = 2'b01;"
        )
        b = (
            "if (RegWrite_WB && (rd_addr_WB != 5'd0) && (rd_addr_WB == rs2_addr_EX)) begin\n"
            "            forwardB_EX = 2'b01;\n"
            "        end else if (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs2_addr_EX)) begin\n"
            "            forwardB_EX = 2'b10;"
        )
    else:
        a, b = m

    s = src.replace("\r\n", "\n")
    assert a in s, f"Mutation target not found in source for {name}"
    (mut_dir / "hazard_unit.sv").write_text(s.replace(a, b), encoding="utf-8")

    compile_cmd = [
        "iverilog",
        "-g2012",
        "-I", str(repo_root / "rtl" / "include"),
        "-o", "mut.vvp",
        "-s", "tb",
        str(script_dir / "tb.sv"),
        str(mut_dir / "hazard_unit.sv"),
    ] + files

    r = subprocess.run(compile_cmd, capture_output=True, text=True)
    if r.returncode:
        print(name, "COMPILE FAIL", r.stderr[:200])
        continue

    sva = 0
    wrong = 0
    N = 60

    for seed in range(N):
        prog, ops = gen(seed)
        words = {i: w for i, w in enumerate(prog)}
        words[len(prog)] = J(0, 0)
        with open("prog.hex", "w") as f:
            f.write("\n".join("%08x" % (w & 0xFFFFFFFF) for w in [words.get(i, NOP) for i in range(64)]) + "\n")

        proc = subprocess.run(["vvp", "mut.vvp", f"+NCYC={len(prog)*5+40}"], capture_output=True, text=True)
        combined_out = proc.stdout + "\n" + proc.stderr
        if "SVA-HAZARD FAIL" in combined_out or "SVA-FAIL" in combined_out:
            sva += 1

        mr, mm = model(prog, ops)
        sr = [0] * 32
        for line in proc.stdout.splitlines():
            if line.startswith("x") and "=" in line and line[1].isdigit():
                k, v = line.split("=")
                sr[int(k[1:])] = int(v, 16)
        if any(mr[k] != sr[k] for k in range(1, 32)):
            wrong += 1

    print(f"{name}: SVA-caught seeds={sva}/{N}, functionally wrong seeds={wrong}/{N}")
    if sva > 0:
        total_caught += 1

print(f"\nTotal mutants caught: {total_caught}/{total_mutants}")
if total_caught == total_mutants:
    print("[PASS] 7/7 mutants caught by SVA!")
    sys.exit(0)
else:
    print(f"[FAIL] Only {total_caught}/{total_mutants} mutants caught!")
    sys.exit(1)
