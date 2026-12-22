#!/usr/bin/env python3
# matched_fi_report.py
# Fault coverage of one flip-flop fault list at the core output and at the software-visible result, split by scope, window and observer.

import argparse
import csv
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COVERED = ("recovered", "detected")
OBSERVERS = {"block": "Lõi (O1)", "block_late": "Lõi, lấy mẫu sau DONE 2 chu kỳ", "block_inputs": "Lõi, theo đầu vào nhận được (O2)",
             "sw_now": "Phần mềm, driver hiện tại (A)", "sw_fixed": "Phần mềm, driver đọc lại (B)"}
MODES = ("AW_with_W", "W_before_AW", "AW_before_W")
H1_GAP_POINTS = 1.0


def load(paths: list[Path]) -> list[dict]:
    rows = []
    for path in paths:
        with path.open(encoding="utf-8", newline="") as handle:
            rows += [row | {key: int(row[key]) for key in ("cfg", "workload", "bits", "gate5_target", "count")} for row in csv.DictReader(handle)]
    return rows


def common(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["phase"] != "tail"]


def coverage(rows: list[dict], observer: str) -> dict:
    counts = Counter()
    for row in rows:
        counts[row[observer]] += row["count"]
    covered = sum(counts[key] for key in COVERED)
    trials = sum(counts.values())
    residual = trials - covered - counts["correct"]
    return {"covered": covered, "residual": residual, "trials": trials,
            "dc": 100.0 * covered / (covered + residual) if covered + residual else None}


def select(rows: list[dict], **want) -> list[dict]:
    return [row for row in rows if all(row[key] == value for key, value in want.items())]


def workloads(rows: list[dict]) -> list[int]:
    return sorted({row["workload"] for row in rows})


def dc_by_workload(rows: list[dict], observer: str) -> list[float]:
    return [coverage(select(rows, workload=w), observer)["dc"] for w in workloads(rows)]


def h1_holds(rows: list[dict], cfg: int) -> bool:
    # Rule fixed before measuring: driver B is at least one point below the core output in every workload.
    rows = select(common(rows), cfg=cfg, mode="AW_with_W")
    return all(block - soft >= H1_GAP_POINTS for block, soft in zip(dc_by_workload(rows, "block"), dc_by_workload(rows, "sw_fixed")))


def spread(values: list[float]) -> str:
    return f"{statistics.median(values):.2f} [{min(values):.2f}, {max(values):.2f}]"


def render(rows: list[dict], header: str) -> str:
    rows = common(rows)
    configs = [cfg for cfg in sorted({row["cfg"] for row in rows}) if cfg]
    count = len(workloads(rows))
    lines = ["# Đo lỗi trên cùng một danh sách", "", f"- {header}",
             f"- {count} khối lượng công việc. Mỗi ô: DC trung vị [nhỏ nhất, lớn nhất], tính bằng %, giữa các khối lượng công việc.",
             "- DC = (phát hiện + sửa được) / (phát hiện + sửa được + lỗi dư). Chỉ gồm SEU 1 bit ở flip-flop.", ""]
    for cfg in configs:
        lines.append(f"- **H1, CFG {cfg}: {'ĐẠT' if h1_holds(rows, cfg) else 'KHÔNG ĐẠT'}** (DC(B) thấp hơn DC(O1) ít nhất {H1_GAP_POINTS:.0f} điểm ở mọi khối lượng công việc, AW cùng W)")
    lines += ["", "## Cùng danh sách lỗi, khác điểm quan sát", "", "| CFG | Kiểu ghi | " + " | ".join(OBSERVERS.values()) + " |",
              "|:--|:--|" + "--:|" * len(OBSERVERS)]
    for cfg in configs:
        for mode in MODES:
            part = select(rows, cfg=cfg, mode=mode)
            lines.append(f"| {cfg} | {mode} | " + " | ".join(spread(dc_by_workload(part, o)) for o in OBSERVERS) + " |")
    lines += ["", "## Phân rã theo phạm vi và cửa sổ, AW cùng W", "", "| CFG | Thanh ghi | Cửa sổ | " + " | ".join(OBSERVERS.values()) + " |",
              "|:--|:--|:--|" + "--:|" * len(OBSERVERS)]
    for cfg in configs:
        for scope, targets in (("Gate 5 có tiêm", (1,)), ("tất cả", (0, 1))):
            for window, phases in (("lúc mã hóa", ("encrypt",)), ("cả giao dịch", ("load", "encrypt", "read"))):
                part = [r for r in select(rows, cfg=cfg, mode="AW_with_W") if r["gate5_target"] in targets and r["phase"] in phases]
                lines.append(f"| {cfg} | {scope} | {window} | " + " | ".join(spread(dc_by_workload(part, o)) for o in OBSERVERS) + " |")
    lines += ["", "## Lỗi dư theo thanh ghi, AW cùng W, trung bình mỗi khối lượng công việc", "",
              "| CFG | Thanh ghi | Lõi (O1) | Driver hiện tại (A) | Driver đọc lại (B) |", "|:--|:--|--:|--:|--:|"]
    for cfg in configs:
        part = select(rows, cfg=cfg, mode="AW_with_W")
        table = {reg: [coverage(select(part, register=reg), o)["residual"] / count for o in ("block", "sw_now", "sw_fixed")]
                 for reg in dict.fromkeys(row["register"] for row in part)}
        for reg, values in sorted(table.items(), key=lambda item: -max(item[1])):
            if any(values):
                lines.append(f"| {cfg} | `{reg}` | " + " | ".join(f"{v:.1f}" for v in values) + " |")
        lines.append(f"| {cfg} | **Tổng** | " + " | ".join(f"**{sum(v[i] for v in table.values()):.1f}**" for i in range(3)) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Matched fault-list report")
    parser.add_argument("--dir", type=Path, default=ROOT / "reports" / "paper1" / "step1")
    args = parser.parse_args(argv)
    log = (args.dir / "matched_fi.log").read_text(encoding="utf-8")
    paths = sorted(args.dir.glob("matched_cfg*_w*.csv"))
    if "MATCHED_FI_EXIT=0" not in log or " dirty_rtl_tb=0" not in log or log.count("MATCHED_FI_DONE") != len(paths):
        print("MATCHED_REPORT_FAIL log is incomplete or comes from a dirty tree")
        return 1
    rows = load(paths)
    (args.dir / "matched_report.md").write_text(render(rows, log.splitlines()[0]), encoding="utf-8", newline="\n")
    for cfg in sorted({row["cfg"] for row in rows} - {0}):
        print(f"CFG_MODE={cfg} H1={'HOLDS' if h1_holds(rows, cfg) else 'FAILS'}")
    print(f"MATCHED_REPORT_WRITTEN {args.dir / 'matched_report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
