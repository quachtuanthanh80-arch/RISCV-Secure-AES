#!/usr/bin/env python3
# interface_fi_report.py
# Effect of interface parity on escaping faults of the secworks/aes variants, with the H5 rules fixed before measuring.

import argparse
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

from matched_fi_report import ROOT, common, coverage, load, select, workloads
from third_party_fi_report import NAMES, middle

BASE = ROOT / "reports" / "paper1"


def residual(rows: list[dict], cfg: int, mode: str, workload: int, observer: str) -> int:
    return coverage(select(rows, cfg=cfg, mode=mode, workload=workload), observer)["residual"]


def within(rows: list[dict], cfgs: tuple, modes: tuple, observer: str, percent: int) -> bool:
    return all(100 * residual(rows, cfg, mode + "_if", w, observer) <= percent * residual(rows, cfg, mode, w, observer)
               for cfg in cfgs for mode in modes for w in workloads(rows))


def h5a(rows: list[dict]) -> bool:
    return within(rows, (1, 2), ("live", "commit"), "sw_fixed", 10)


def h5b(rows: list[dict]) -> bool:
    return within(rows, (1, 2), ("commit",), "sw_now", 50)


def h5c(rows: list[dict]) -> bool:
    return all(100 * residual(rows, 0, mode + "_if", w, "sw_fixed") >= 90 * residual(rows, 0, mode, w, "sw_fixed")
               for mode in ("live", "commit") for w in workloads(rows))


def h5d(flops: dict) -> bool:
    return 100 * flops[(1, 1)] <= 105 * flops[(1, 0)]


def flip_flops(log: str) -> dict:
    found = re.findall(r"FF_COUNT (?:ifp=(\d) )?prot=(\d) commit=\d yosys=(\d+)", log)
    return {(int(prot), int(ifp or 0)): int(count) for ifp, prot, count in found}


def alerts(rows: list[dict]) -> int:
    return sum(row["count"] for row in rows if row["sw_fixed"] == "detected")


def render(rows: list[dict], flops: dict, header: str) -> str:
    verdict = {"H5a (driver B còn tối đa 10%)": h5a(rows), "H5b (driver A, commit, còn tối đa 50%)": h5b(rows),
               "H5c (chỉ giao diện là không đủ)": h5c(rows), "H5d (flip-flop tăng tối đa 5%)": h5d(flops)}
    lines = ["# Bảo vệ giao diện trên lõi secworks/aes", "", f"- {header}", f"- {len(workloads(rows))} khối dữ liệu. Mỗi ô: trung vị [nhỏ nhất, lớn nhất].", ""]
    lines += [f"- **{name}: {'ĐẠT' if ok else 'KHÔNG ĐẠT'}**" for name, ok in verdict.items()]
    lines += ["", "| Chính sách | Lõi | Parity giao diện | Flip-flop | Lỗi dư, driver A | Lỗi dư, driver B | DC driver B (%) | Báo động |", "|:--|:--|:--|--:|--:|--:|--:|--:|"]
    for mode in ("live", "commit"):
        for cfg in NAMES:
            for ifp in (0, 1):
                parts = [select(rows, cfg=cfg, mode=mode + ("_if" if ifp else ""), workload=w) for w in workloads(rows)]
                got = {o: [coverage(part, o) for part in parts] for o in ("sw_now", "sw_fixed")}
                lines.append(f"| {mode} | {NAMES[cfg]} | {'có' if ifp else 'không'} | {flops[(cfg, ifp)]} | {middle([g['residual'] for g in got['sw_now']], 0)} | "
                             f"{middle([g['residual'] for g in got['sw_fixed']], 0)} | {middle([g['dc'] for g in got['sw_fixed']], 2)} | "
                             f"{statistics.median([alerts(part) for part in parts]):.0f} |")
    lines += ["", "## Lỗi dư còn lại theo thanh ghi khi có parity giao diện, trung bình mỗi khối", "", "| Chính sách | Lõi | Thanh ghi | Driver A | Driver B |", "|:--|:--|:--|--:|--:|"]
    for mode in ("live_if", "commit_if"):
        for cfg in (1, 2):
            total = {o: Counter() for o in ("sw_now", "sw_fixed")}
            for row in select(rows, cfg=cfg, mode=mode):
                for o in total:
                    if row[o] not in ("correct", "recovered", "detected"):
                        total[o][row["register"]] += row["count"] / len(workloads(rows))
            for name in sorted(total["sw_now"] | total["sw_fixed"], key=lambda n: (-total["sw_fixed"][n], -total["sw_now"][n])):
                lines.append(f"| {mode} | {NAMES[cfg]} | `{name}` | {total['sw_now'][name]:.1f} | {total['sw_fixed'][name]:.1f} |")
    return "\n".join(lines) + "\n"


def complete(folder: Path) -> str | None:
    log = (folder / "swaes_fi.log").read_text(encoding="utf-8")
    count = len(list(folder.glob("swaes_p*_w*.csv")))
    return log if count and "THIRD_PARTY_FI_EXIT=0" in log and " dirty_rtl_tb=0" in log and log.count("SWAES_FI_DONE") == count else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Interface protection report")
    parser.add_argument("--step4", type=Path, default=BASE / "step4")
    parser.add_argument("--recheck", type=Path, default=BASE / "step5" / "base")
    parser.add_argument("--dir", type=Path, default=BASE / "step5" / "if")
    args = parser.parse_args(argv)
    logs = [complete(folder) for folder in (args.step4, args.recheck, args.dir)]
    if not all(logs) or logs[1].splitlines()[0] != logs[2].splitlines()[0]:
        print("INTERFACE_REPORT_FAIL a log is incomplete, dirty or from another commit")
        return 1
    changed = [path.name for path in args.recheck.glob("*.csv") if path.read_bytes() != (args.step4 / path.name).read_bytes()]
    if changed:
        print("INTERFACE_REPORT_FAIL step 4 is not reproduced: " + ", ".join(changed))
        return 1
    rows = common(load(sorted(args.step4.glob("swaes_p*_w*.csv")) + sorted(args.dir.glob("swaes_p*_w*.csv"))))
    flops = flip_flops(logs[1]) | flip_flops(logs[2])
    (args.dir.parent / "interface_report.md").write_text(render(rows, flops, logs[2].splitlines()[0]), encoding="utf-8", newline="\n")
    print(f"STEP4_REPRODUCED H5a={h5a(rows)} H5b={h5b(rows)} H5c={h5c(rows)} H5d={h5d(flops)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
