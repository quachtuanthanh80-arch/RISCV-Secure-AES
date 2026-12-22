#!/usr/bin/env python3
# ppa_aes_table.py
# Builds the OOC post-route PPA table (Markdown + CSV) from the Vivado reports of run_vivado_ppa.py.

import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOPS = {"soc": "top_module_axi", "ip": "aes256_axi"}
PART, PERIOD_NS, VIVADO = "xc7z020clg400-1", 10.0, "2026.1"
CFG_NAMES = {0: "baseline_aes", 1: "hardened_aes", 2: "dmr_aes"}
UTIL_ROWS = {"lut": "Slice LUTs", "ff": "Slice Registers", "bram": "Block RAM Tile", "dsp": "DSPs"}
POWER_ROWS = {"power_total_w": "Total On-Chip Power (W)", "power_dynamic_w": "Dynamic (W)",
              "power_static_w": "Device Static (W)"}
OVERHEAD = ("lut", "ff", "power_dynamic_w")


class ReportError(Exception):
    """A report is missing, incomplete or belongs to another run."""


def table_value(path: Path, label: str) -> float:
    # Vivado marks a value changed by an opt pass with '*' after the row label.
    match = re.search(rf"^\|\s*{re.escape(label)}\*?\s*\|\s*([\d.]+)\s*\|", path.read_text(encoding="utf-8"), re.MULTILINE)
    if not match:
        raise ReportError(f"{path}: no row '{label}'")
    return float(match.group(1))


def check_timing(gate: dict, path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    match = re.search(r"\| Design Timing Summary.*?\n\s*-{5}[-\s]*\n\s*(-?\d[^\n]*)", text, re.DOTALL)
    if not match:
        raise ReportError(f"{path}: no Design Timing Summary")
    cells = match.group(1).split()
    wns, whs, tpws = float(cells[0]), float(cells[4]), float(cells[9])
    if abs(wns - float(gate["WNS_ns"])) > 0.0015 or abs(whs - float(gate["WHS_ns"])) > 0.0015:
        raise ReportError(f"{path}: WNS/WHS {wns}/{whs} differ from gate.txt")
    if wns < 0 or whs < 0 or tpws < 0:
        raise ReportError(f"{path}: timing not met, WNS={wns} WHS={whs} TPWS={tpws}")


def read_run(reports: Path, scope: str, cfg: int) -> dict:
    tag = f"{scope}_cfg{cfg}"
    files = {kind: reports / f"{tag}.{kind}.txt" for kind in ("gate", "util", "power", "summary")}
    for path in files.values():
        if not path.is_file():
            raise ReportError(f"{path}: missing")
    gate = dict(re.findall(r"(\w+)=(\S+)", files["gate"].read_text(encoding="utf-8")))
    if gate["top"] != TOPS[scope] or gate["cfg_mode"] != str(cfg) or gate["flow"] != "OOC_post_route":
        raise ReportError(f"{files['gate']}: top/cfg_mode/flow do not match tag {tag}")
    if not re.fullmatch(r"[0-9a-f]{40}", gate["commit"]) or gate["part"] != PART or float(gate["period_ns"]) != PERIOD_NS:
        raise ReportError(f"{files['gate']}: commit/part/period_ns not accepted")
    if f"Vivado v.{VIVADO} " not in files["util"].read_text(encoding="utf-8"):
        raise ReportError(f"{files['util']}: not produced by Vivado {VIVADO}")
    check_timing(gate, files["summary"])
    for kind in ("util", "power"):
        text = files[kind].read_text(encoding="utf-8")
        if not re.search(r"^\| Design State\s*:\s*(?:[Rr]outed|Physopt postRoute)\s*\|?\s*$", text, re.MULTILINE):
            raise ReportError(f"{files[kind]}: design is not routed")
    row = {"scope": scope, "cfg_mode": cfg, "config": CFG_NAMES[cfg], "commit": gate["commit"], "part": gate["part"],
           "period_ns": float(gate["period_ns"]), "wns_ns": float(gate["WNS_ns"]), "whs_ns": float(gate["WHS_ns"]),
           "fmax_mhz": float(gate["FMAX_MHz"])}
    row |= {key: table_value(files["util"], label) for key, label in UTIL_ROWS.items()}
    row |= {key: table_value(files["power"], label) for key, label in POWER_ROWS.items()}
    row["sources"] = " ".join(path.name for path in files.values())
    return row


def add_overhead(rows: list[dict]) -> None:
    base = {row["scope"]: row for row in rows if row["cfg_mode"] == 0}
    for row in rows:
        for key in OVERHEAD:
            ref = base[row["scope"]][key]
            row[f"{key}_ovh_pct"] = 100.0 * (row[key] - ref) / ref


def render(rows: list[dict], reports: str) -> str:
    lines = [f"# PPA — OOC post-route, Vivado {VIVADO}", "",
             f"- Commit: `{rows[0]['commit']}` · Part: `{rows[0]['part']}` · Chu kỳ: `{rows[0]['period_ns']:.3f} ns`",
             "- Luồng: out-of-context tới post-route, không phải bản triển khai trên board.",
             "- Công suất: ước lượng **vectorless** của `report_power`, không nạp SAIF.",
             "- Clock chưa khai vị trí nguồn (`HD.CLK_SRC`) nên skew là giá trị mô hình. WNS mức IP không gồm đường từ/tới cổng AXI.",
             f"- Overhead tính so với CFG 0 trong cùng phạm vi. Nguồn: `{reports}/`.", "",
             "| Phạm vi | CFG | LUT | FF | BRAM | DSP | WNS (ns) | WHS (ns) | Fmax (MHz) | P tổng (W) | P động (W) "
             "| LUT % | FF % | P động % | Tệp nguồn |",
             "|:--|:--|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|:--|"]
    for r in rows:
        ovh = ["—"] * 3 if r["cfg_mode"] == 0 else [f"{r[f'{key}_ovh_pct']:+.1f}" for key in OVERHEAD]
        lines.append(f"| {r['scope'].upper()} `{TOPS[r['scope']]}` | {r['cfg_mode']} `{r['config']}` | {r['lut']:.0f} | {r['ff']:.0f} "
                     f"| {r['bram']:g} | {r['dsp']:.0f} | {r['wns_ns']:.3f} | {r['whs_ns']:.3f} | {r['fmax_mhz']:.2f} "
                     f"| {r['power_total_w']:.3f} | {r['power_dynamic_w']:.3f} | {' | '.join(ovh)} "
                     f"| {', '.join(f'`{name}`' for name in r['sources'].split())} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PPA table from OOC post-route reports")
    parser.add_argument("--reports", type=Path, default=ROOT / "synth" / "fpga_reports" / "aes")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "phase5")
    args = parser.parse_args(argv)
    try:
        rows = [read_run(args.reports, scope, cfg) for scope in TOPS for cfg in (0, 1, 2)]
        for key in ("commit", "part", "period_ns"):
            values = {row[key] for row in rows}
            if len(values) != 1:
                raise ReportError(f"runs differ in {key}: {sorted(map(str, values))}")
    except (ReportError, KeyError, ValueError) as exc:
        print(f"PPA_TABLE_FAIL {exc!r}")
        return 1
    add_overhead(rows)
    shown = args.reports.resolve()
    shown = shown.relative_to(ROOT).as_posix() if shown.is_relative_to(ROOT) else shown.as_posix()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "ppa_table.md").write_text(render(rows, shown), encoding="utf-8")
    with (args.out / "ppa_table.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"PPA_TABLE_OK rows={len(rows)} commit={rows[0]['commit']} out={args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
