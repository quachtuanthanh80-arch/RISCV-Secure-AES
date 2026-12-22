#!/usr/bin/env python3
# File: formal/count_zeroize_bits.py
# Tool-derived Yosys JSON counter for active zeroized secret and parity FF bits across CFG_MODE 0/1/2.

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent

CORE_REGS: List[str] = [
    "state_reg",
    "ks_reg",
    "dout_reg",
    "state_p_reg",
    "ks_p_reg",
    "dout_p_reg",
    "state_b_reg",
    "ks_b_reg",
    "dout_b_reg",
]

AXI_REGS: List[str] = [
    "key_regs",
    "key_parity_regs",
    "key_parity_odd_regs",
    "din_regs",
    "din_parity_regs",
    "din_parity_odd_regs",
    "dout_regs",
    "dout_parity_regs",
]

EXPECTED_TOTALS: Dict[int, int] = {0: 1024, 1: 1152, 2: 1648}
CFG_NAMES: Dict[int, str] = {0: "baseline_aes", 1: "hardened_aes", 2: "dmr_aes"}

RTL_FILES: List[str] = [
    "rtl/aes/aes256_sbox.sv",
    "rtl/aes/aes256_mixcolumns.sv",
    "rtl/aes/aes256_keysched.sv",
    "rtl/aes/aes256_core.sv",
    "rtl/aes/aes256_axi.sv",
]


def count_cfg(cfg: int) -> Dict:
    with tempfile.NamedTemporaryFile(suffix=".json") as tf:
        ys = (
            f"read_verilog -sv {' '.join(RTL_FILES)}; "
            f"chparam -set CFG_MODE {cfg} aes256_axi; "
            f"hierarchy -check -top aes256_axi; "
            f"proc; opt -full; "
            f"write_json {tf.name}"
        )
        subprocess.run(["yosys", "-q", "-p", ys], cwd=ROOT_DIR, check=True)
        design = json.loads(Path(tf.name).read_text(encoding="utf-8"))

    core_stats: Dict[str, Tuple[int, int, int]] = {r: (0, 0, 0) for r in CORE_REGS}
    axi_stats: Dict[str, Tuple[int, int, int]] = {r: (0, 0, 0) for r in AXI_REGS}

    for mname, mod in design["modules"].items():
        if "aes256_core" in mname:
            target_map = core_stats
            target_list = CORE_REGS
        elif mname == "aes256_axi":
            target_map = axi_stats
            target_list = AXI_REGS
        else:
            continue

        ff_bits = set()
        for cell in mod["cells"].values():
            if "dff" in cell["type"]:
                for bit in cell["connections"].get("Q", []):
                    if isinstance(bit, int):
                        ff_bits.add(bit)

        for nname, net in mod["netnames"].items():
            base = nname.split("[")[0]
            if base not in target_list:
                continue
            bits = net["bits"]
            decl_w = len(bits)
            active_ff = sum(1 for b in bits if isinstance(b, int) and b in ff_bits)
            const_w = sum(1 for b in bits if isinstance(b, str))
            prev = target_map[base]
            target_map[base] = (prev[0] + decl_w, prev[1] + active_ff, prev[2] + const_w)

    rows = []
    for scope, stats, order in (("aes256_core", core_stats, CORE_REGS), ("aes256_axi", axi_stats, AXI_REGS)):
        for reg in order:
            decl_w, active_ff, const_w = stats[reg]
            rows.append({
                "scope": scope,
                "register": reg,
                "declared_bits": decl_w,
                "active_ff_bits": active_ff,
                "const_bits": const_w,
            })

    total_active = sum(r["active_ff_bits"] for r in rows)
    expected = EXPECTED_TOTALS[cfg]
    return {
        "cfg_mode": cfg,
        "name": CFG_NAMES[cfg],
        "registers": rows,
        "total_active_ff_bits": total_active,
        "expected_bits": expected,
        "match": (total_active == expected),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Count active zeroized FF bits via Yosys opt -full + JSON")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args()

    yosys_ver = subprocess.run(["yosys", "-V"], capture_output=True, text=True, check=True).stdout.strip()
    git_commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT_DIR, capture_output=True, text=True).stdout.strip()
    git_dirty = len(
        subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "rtl"], cwd=ROOT_DIR, capture_output=True, text=True).stdout.splitlines()
    )

    print(f"Tool: {yosys_ver}")
    print(f"Commit: {git_commit} (dirty_rtl_files={git_dirty})")
    print("Flow: read_verilog -sv -> chparam -set CFG_MODE <N> aes256_axi -> hierarchy -check -top aes256_axi -> proc -> opt -full -> write_json")
    print()

    results = {}
    all_match = True
    for cfg in (0, 1, 2):
        res = count_cfg(cfg)
        results[str(cfg)] = res
        all_match &= res["match"]

    print("| Scope | Register | Declared | CFG 0 (`baseline_aes`) | CFG 1 (`hardened_aes`) | CFG 2 (`dmr_aes`) |")
    print("| :--- | :--- | :---: | :---: | :---: | :---: |")
    n_regs = len(CORE_REGS) + len(AXI_REGS)
    for i in range(n_regs):
        r0 = results["0"]["registers"][i]
        r1 = results["1"]["registers"][i]
        r2 = results["2"]["registers"][i]
        decl = max(r0["declared_bits"], r1["declared_bits"], r2["declared_bits"])
        print(
            f"| `{r0['scope']}` | `{r0['register']}` | {decl} | "
            f"{r0['active_ff_bits']} | {r1['active_ff_bits']} | {r2['active_ff_bits']} |"
        )
    print(
        f"| **TOTAL** | **All zeroized FFs** | — | "
        f"**{results['0']['total_active_ff_bits']}** | "
        f"**{results['1']['total_active_ff_bits']}** | "
        f"**{results['2']['total_active_ff_bits']}** |"
    )
    print()
    for cfg in (0, 1, 2):
        r = results[str(cfg)]
        status = "MATCH" if r["match"] else "MISMATCH"
        print(f"ZEROIZE_BITS_CFG{cfg}={r['total_active_ff_bits']} expected={r['expected_bits']} status={status}")

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "tool": yosys_ver,
            "commit": git_commit,
            "dirty_rtl_files": git_dirty,
            "flow": "hierarchy -check -top aes256_axi; proc; opt -full; write_json",
            "configs": results,
            "all_match": all_match,
        }
        args.out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    return 0 if all_match else 1


if __name__ == "__main__":
    sys.exit(main())
