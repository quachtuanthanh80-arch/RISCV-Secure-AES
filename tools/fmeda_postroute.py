#!/usr/bin/env python3
# fmeda_postroute.py
# FMEDA of aes256_axi weighted by Vivado post-route LUT/FF counts and the exhaustive flip-flop sweep.

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG_NAMES = {0: "baseline_aes", 1: "hardened_aes", 2: "dmr_aes"}
COMB = ("sbox", "mixcolumns", "keysched")
RESIDUAL = ("sdc", "sdc_alert_cleared", "wrong_retry_only", "retry_during_read", "zero_silent", "hang")
DETECTED = ("wrong_flagged", "correct_flagged")
NUMERIC = ("bits", "trials", *RESIDUAL, *DETECTED)


def hier_row(text: str, instance: str) -> tuple[int, int]:
    match = re.search(rf"^\|\s*{re.escape(instance)}\s*\|(.+)\|\s*$", text, re.MULTILINE)
    if not match:
        raise ValueError(f"no instance '{instance}' in hierarchical utilization report")
    cells = [cell.strip() for cell in match.group(1).split("|")]
    return int(cells[1]), int(cells[5])


def ff_metrics(rows: list[dict]) -> dict:
    trials = sum(row["trials"] for row in rows)
    residual = sum(row[key] for row in rows for key in RESIDUAL)
    detected = sum(row[key] for row in rows for key in DETECTED)
    return {"bits": sum(row["bits"] for row in rows), "trials": trials, "residual": residual, "detected": detected,
            "residual_pct": 100.0 * residual / trials, "dc_pct": 100.0 * detected / (detected + residual)}


def lut_split(core_lut: float, axi_lut: float, weights: dict, core_ff: int, cells: dict) -> dict:
    # Vivado flattens the core, so its LUTs are shared out by the Yosys cell counts of the injected blocks.
    comb_total = weights["yosys_core_cells"] - core_ff
    share = {sm: core_lut * weights["submodule_weights"][sm] / comb_total for sm in COMB}
    measured = sum(share.values())
    residual = sum(share[sm] * cells[sm]["undetected"] / cells[sm]["dangerous"] for sm in COMB)
    return {"share": share, "measured": measured, "unmeasured": core_lut - measured + axi_lut, "residual_measured": residual}


def spfm_range(ff: float, ff_residual: float, lut: dict) -> tuple[float, float]:
    total = ff + lut["measured"] + lut["unmeasured"]
    known = ff_residual + lut["residual_measured"]
    return 100.0 * (1 - (known + lut["unmeasured"]) / total), 100.0 * (1 - known / total)


def comb_cells(gate5: dict) -> dict:
    out = {sm: {"dangerous": 0, "undetected": 0} for sm in COMB}
    for cell in gate5["cells"]:
        if cell["submodule"] in out and cell["fault_model"] != "MBU_2BIT":
            undetected = cell["sdc"] + cell["hang"]
            out[cell["submodule"]]["undetected"] += undetected
            out[cell["submodule"]]["dangerous"] += undetected + cell["recovered"] + cell["zeroized_alerted"]
    return out


def analyse(cfg: int, args: argparse.Namespace, weights: dict) -> dict:
    text = (args.util / f"ip_cfg{cfg}.hier_util.txt").read_text(encoding="utf-8")
    top_lut, top_ff = hier_row(text, "aes256_axi")
    core_lut, core_ff = hier_row(text, "u_aes_core")
    gate = dict(re.findall(r"(\w+)=(\S+)", (args.util / f"ip_cfg{cfg}.gate.txt").read_text(encoding="utf-8")))
    with (args.sweep / f"ff_sweep_cfg{cfg}.csv").open(encoding="utf-8", newline="") as handle:
        rows = [row | {key: int(row[key]) for key in NUMERIC} for row in csv.DictReader(handle)]
    gate5 = json.loads((args.fi / f"gate5_fi_cfg{cfg}.json").read_text(encoding="utf-8"))
    w = weights["configs"][str(cfg)]
    yosys_core_ff = sum(row["bits"] for row in rows if row["register"].startswith("core.") and row["mode"] == "AW_with_W")
    lut = lut_split(core_lut, top_lut - core_lut, w, yosys_core_ff, comb_cells(gate5))
    modes = {}
    for mode in dict.fromkeys(row["mode"] for row in rows):
        ff = ff_metrics([row for row in rows if row["mode"] == mode])
        low, high = spfm_range(top_ff, top_ff * ff["residual_pct"] / 100.0, lut)
        modes[mode] = ff | {"spfm_low_pct": low, "spfm_high_pct": high}
    return {"cfg": cfg, "commit": gate["commit"], "lut": top_lut, "ff": top_ff, "lut_split": lut, "modes": modes,
            "rows": rows, "latent": gate5["latent"]}


def render(results: list[dict], sweep_commit: str) -> str:
    lines = [
        "# FMEDA với diện tích post-route — `aes256_axi`", "",
        f"- Diện tích: Vivado 2026.1 OOC post-route, commit `{results[0]['commit']}`. Quét flip-flop: commit `{sweep_commit}`.",
        "- Đây là đánh giá theo chỉ tiêu ISO 26262-5 ASIL-D, không phải chứng nhận.",
        "- **Quét flip-flop:** lật từng bit của mọi thanh ghi được mô hình, ở mọi chu kỳ của một giao dịch nạp khóa → mã hóa → đọc.",
        "  Ba kiểu ghi AXI: AW cùng lúc với W, W trước AW, AW trước W (khe 2 chu kỳ). RETRY_EN=1, IRQ_EN=1, không chạy self-test.",
        "  `STATUS` được đọc sau START và đọc lại sau `DOUT`; phần mềm không đọc lại phải dựa vào `irq`.",
        "- **Lỗi dư** = DOUT sai mà không có FAULT_ALERT hay lỗi bus (kể cả khi chỉ có RETRY_OCCURRED, hoặc retry bắt đầu giữa lúc đọc `DOUT`), DOUT đọc ra 0 mà không có cờ, hoặc treo. DC = phát hiện / (phát hiện + lỗi dư).",
        "- **SPFM** = 1 − Σλ dư / Σλ, coi mỗi LUT và mỗi FF có cùng λ (giả định, chưa có nguồn).",
        "- **LUT:** Vivado làm phẳng lõi nên LUT của S-box/MixColumns/KeySched được chia theo tỉ lệ cell Yosys. LUT còn lại (điều khiển, bộ so,",
        "  parity, AXI) chưa được tiêm lỗi: cận dưới coi tất cả là lỗi dư, cận trên coi tất cả là an toàn.",
        "- **LFM toàn IP:** không tính. Chỉ báo DC_MPF,L trên các bộ kiểm đã tiêm. **PMHF:** không báo, `CHƯA CÓ NGUỒN FIT` cho FF và chưa có số bit cấu hình thiết yếu.", "",
        "| CFG | LUT | FF | Kiểu ghi | FF: lỗi dư | FF: SPFM | FF: DC | SPFM toàn IP [dưới, trên] | LUT chưa tiêm | DC_MPF,L (đã tiêm) |",
        "|:--|--:|--:|:--|--:|--:|--:|:--|--:|:--|"]
    for r in results:
        latent = r["latent"]
        caught = f"{latent['total'] - latent['latent_undetected']}/{latent['total']}" if r["cfg"] else "không có cơ chế"
        for mode, m in r["modes"].items():
            lines.append(f"| {r['cfg']} `{CFG_NAMES[r['cfg']]}` | {r['lut']} | {r['ff']} | {mode} | {m['residual']}/{m['trials']} "
                         f"| {100 - m['residual_pct']:.2f}% | {m['dc_pct']:.2f}% | [{m['spfm_low_pct']:.1f}%, {m['spfm_high_pct']:.1f}%] "
                         f"| {r['lut_split']['unmeasured']:.0f} | {caught} |")
    for r in results[1:]:
        lines += ["", f"## Thanh ghi còn lỗi dư — CFG {r['cfg']} `{CFG_NAMES[r['cfg']]}`", "",
                  "| Kiểu ghi | Thanh ghi | Bit | Gate 5 có tiêm | SDC không cờ | SDC chỉ có RETRY | Retry giữa lúc đọc | DOUT = 0 không cờ | Treo | Số lần tiêm |", "|:--|:--|--:|:--|--:|--:|--:|--:|--:|--:|"]
        lines += [f"| {row['mode']} | `{row['register']}` | {row['bits']} | {'có' if row['gate5_target'] == '1' else 'không'} "
                  f"| {row['sdc'] + row['sdc_alert_cleared']} | {row['wrong_retry_only']} | {row['retry_during_read']} | {row['zero_silent']} | {row['hang']} | {row['trials']} |"
                  for row in r["rows"] if any(row[key] for key in RESIDUAL)]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FMEDA with post-route area")
    parser.add_argument("--fi", type=Path, default=ROOT / "reports" / "phase4")
    parser.add_argument("--sweep", type=Path, default=ROOT / "reports" / "phase4b")
    parser.add_argument("--util", type=Path, default=ROOT / "synth" / "fpga_reports" / "aes")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "phase4b" / "fmeda_final.md")
    args = parser.parse_args(argv)
    weights = json.loads((args.fi / "yosys_area_weights.json").read_text(encoding="utf-8"))
    log = (args.sweep / "ff_sweep.log").read_text(encoding="utf-8")
    if "FF_SWEEP_EXIT=0" not in log or " dirty_rtl_tb=0" not in log:
        print("FMEDA_FAIL ff_sweep.log is incomplete or comes from a dirty tree")
        return 1
    results = [analyse(cfg, args, weights) for cfg in (0, 1, 2)]
    if len({r["commit"] for r in results}) != 1:
        print("FMEDA_FAIL utilization reports come from different commits")
        return 1
    args.out.write_text(render(results, re.search(r"Commit: (\w+)", log).group(1)), encoding="utf-8")
    for r in results:
        for mode, m in r["modes"].items():
            print(f"CFG_MODE={r['cfg']} {mode}: FF_residual={m['residual']}/{m['trials']} FF_SPFM={100 - m['residual_pct']:.2f}% "
                  f"FF_DC={m['dc_pct']:.2f}% IP_SPFM=[{m['spfm_low_pct']:.1f},{m['spfm_high_pct']:.1f}]%")
    print(f"FMEDA_WRITTEN {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
