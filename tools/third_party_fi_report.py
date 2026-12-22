#!/usr/bin/env python3
# third_party_fi_report.py
# Coverage and absolute escaping faults of the protected secworks/aes variants, with the H4 rules fixed before measuring.

import argparse
import statistics
import sys
from collections import Counter
from pathlib import Path

from matched_fi_report import ROOT, common, coverage, load, select, workloads

NAMES = {0: "không bảo vệ", 1: "parity", 2: "DMR"}
OBSERVERS = {"block": "Thanh ghi kết quả", "sw_now": "Driver A", "sw_fixed": "Driver B"}


def pairs(rows: list[dict], mode: str, observer: str):
    for w in workloads(rows):
        yield tuple(coverage(select(rows, cfg=cfg, mode=mode, workload=w), observer) for cfg in (1, 2))


def h4a(rows: list[dict]) -> bool:
    return all(dmr["dc"] - par["dc"] >= 0.5 and 100 * dmr["residual"] >= 95 * par["residual"] for par, dmr in pairs(rows, "live", "sw_fixed"))


def h4b(rows: list[dict]) -> bool:
    return all(100 * dmr["residual"] >= 110 * par["residual"] for par, dmr in pairs(rows, "live", "sw_now"))


def h4c(rows: list[dict]) -> bool:
    return all(100 * now[i]["residual"] <= 105 * fixed[i]["residual"]
               for now, fixed in zip(pairs(rows, "commit", "sw_now"), pairs(rows, "commit", "sw_fixed")) for i in (0, 1))


def middle(values: list[float], digits: int) -> str:
    return f"{statistics.median(values):.{digits}f} [{min(values):.{digits}f}, {max(values):.{digits}f}]"


def render(rows: list[dict], header: str) -> str:
    rows = common(rows)
    verdict = {"H4a (pha loãng)": h4a(rows), "H4b (retry lúc đọc)": h4b(rows), "H4c (chốt kết quả)": h4c(rows)}
    lines = ["# Đo lỗi trên lõi secworks/aes", "", f"- {header}", f"- {len(workloads(rows))} khối dữ liệu. Mỗi ô: trung vị [nhỏ nhất, lớn nhất].",
             "- SEU 1 bit ở mọi flip-flop, mọi chu kỳ từ KEY0 đến khi driver A đọc xong. Mô phỏng RTL, chưa tính LUT.", ""]
    lines += [f"- **{name}: {'ĐẠT' if ok else 'KHÔNG ĐẠT'}**" for name, ok in verdict.items()]
    lines += ["", "| Chính sách | Bảo vệ | Điểm quan sát | Vị trí lỗi | DC (%) | Lỗi dư | Lỗi dư / vị trí (%) |", "|:--|:--|:--|--:|--:|--:|--:|"]
    for mode in ("live", "commit"):
        for cfg in NAMES:
            for key, label in OBSERVERS.items():
                got = [coverage(select(rows, cfg=cfg, mode=mode, workload=w), key) for w in workloads(rows)]
                lines.append(f"| {mode} | {NAMES[cfg]} | {label} | {got[0]['trials']} | {middle([g['dc'] for g in got], 2)} | "
                             f"{middle([g['residual'] for g in got], 0)} | {statistics.median([100 * g['residual'] / g['trials'] for g in got]):.3f} |")
    for key, title in (("phase", "giai đoạn"), ("register", "thanh ghi")):
        lines += ["", f"## Lỗi dư theo {title}, trung bình mỗi khối", "", f"| Chính sách | Bảo vệ | {title.capitalize()} | Driver A | Driver B |", "|:--|:--|:--|--:|--:|"]
        for mode in ("live", "commit"):
            for cfg in (1, 2):
                total = {o: Counter() for o in ("sw_now", "sw_fixed")}
                for row in select(rows, cfg=cfg, mode=mode):
                    for o in total:
                        if row[o] not in ("correct", "recovered", "detected"):
                            total[o][row[key]] += row["count"] / len(workloads(rows))
                for name, _ in (total["sw_now"] | total["sw_fixed"]).most_common():
                    lines.append(f"| {mode} | {NAMES[cfg]} | `{name}` | {total['sw_now'][name]:.1f} | {total['sw_fixed'][name]:.1f} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Third-party AES fault report")
    parser.add_argument("--dir", type=Path, default=ROOT / "reports" / "paper1" / "step4")
    args = parser.parse_args(argv)
    log = (args.dir / "swaes_fi.log").read_text(encoding="utf-8")
    paths = sorted(args.dir.glob("swaes_p*_w*.csv"))
    if "THIRD_PARTY_FI_EXIT=0" not in log or " dirty_rtl_tb=0" not in log or not paths or log.count("SWAES_FI_DONE") != len(paths):
        print("THIRD_PARTY_REPORT_FAIL log is incomplete or comes from a dirty tree")
        return 1
    rows = load(paths)
    (args.dir / "swaes_report.md").write_text(render(rows, log.splitlines()[0]), encoding="utf-8", newline="\n")
    part = common(rows)
    print(f"H4a={h4a(part)} H4b={h4b(part)} H4c={h4c(part)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
