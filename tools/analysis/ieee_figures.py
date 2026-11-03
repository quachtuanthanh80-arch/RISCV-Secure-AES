#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IEEE-style figure generator for the paper (paper/main.tex, paper/main_8pages.tex).

Every number plotted here is read from a measured data file; nothing is typed in.
Sources:
  synth/fpga_reports/ppa_benchmark_metrics.json   Vivado post-route reports
  reports/data/fault_injection_results.json       RTL fault campaign (tb/cocotb/secure_mac)
  reports/data/fault_injection_coverage.csv       per-bit coverage of the same campaign
  paper/figures_src/rtl_fault_campaign_tbf.txt    iverilog campaign over every datapath register
                                                  (reports/redteam_poc/redteam2/tb_f.sv)

IEEE graphics rules applied (IEEE Author Center):
  * single column 3.5 in, double column 7.16 in, no title inside the figure
  * Times-family text, >= 7 pt at final size, mathtext set in STIX
  * vector PDF with TrueType (Type 42) fonts embedded
  * colour-blind-safe palette plus hatches and markers so it reads in greyscale

Usage:  python tools/analysis/ieee_figures.py [--out paper/figures_ieee]
"""
import argparse
import csv
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D

ROOT = Path(__file__).resolve().parents[2]
COL, DBL = 3.5, 7.16  # inches

# Okabe-Ito colour-blind-safe palette
BLUE, ORANGE, GREEN, RED = "#0072B2", "#E69F00", "#009E73", "#D55E00"
SKY, PURPLE, GREY, BLACK = "#56B4E9", "#CC79A7", "#7F7F7F", "#000000"

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "STIXGeneral", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "font.size": 8,
    "axes.labelsize": 8,
    "axes.titlesize": 8,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "legend.fontsize": 7,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "xtick.major.size": 2.5,
    "ytick.major.size": 2.5,
    "lines.linewidth": 1.0,
    "lines.markersize": 4,
    "axes.grid": True,
    "grid.linewidth": 0.3,
    "grid.alpha": 0.5,
    "axes.axisbelow": True,
    "legend.frameon": False,
    "legend.handlelength": 1.6,
    "figure.dpi": 300,
    "savefig.dpi": 600,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
})

PROVENANCE = []
BW = False  # black-and-white build for the idea report


def panel(ax, tag):
    """Panel label '(a)' inside the axes, upper left."""
    ax.text(0.015, 0.97, tag, transform=ax.transAxes, ha="left", va="top",
            fontsize=8, fontweight="bold",
            bbox=dict(boxstyle="square,pad=0.15", fc="white", ec="none", alpha=0.85))


def save(fig, out, stem, sources, notes=""):
    path = out / f"{stem}.pdf"
    fig.savefig(path, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    PROVENANCE.append((stem, [str(s) for s in sources], notes))
    print(f"[OK] {path}")


# ----------------------------------------------------------------------------
# data loaders
# ----------------------------------------------------------------------------
def load_ppa():
    p = ROOT / "synth/fpga_reports/ppa_benchmark_metrics.json"
    return json.loads(p.read_text(encoding="utf-8")), p


def load_campaign():
    p = ROOT / "reports/data/fault_injection_results.json"
    return json.loads(p.read_text(encoding="utf-8")), p


def load_tbf():
    """Parse the iverilog per-register campaign log."""
    p = ROOT / "paper/figures_src/rtl_fault_campaign_tbf.txt"
    rows = {}
    pat = re.compile(r"^(\w+)\s+([\w\-\. ]+?)\s*:\s*detected=\s*(\d+)\s+SDC=\s*(\d+)\s+masked=\s*(\d+)\s+\(of (\d+)\)")
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = pat.match(line.strip())
        if m:
            tgt, mode, det, sdc, msk, n = m.groups()
            rows[(tgt, mode.strip())] = dict(det=int(det), sdc=int(sdc), msk=int(msk), n=int(n))
    if not rows:
        sys.exit(f"no rows parsed from {p}")
    return rows, p


def upper_triangle(matrix):
    """(i, j, fdr) for i < j from a 32x32 double-bit matrix."""
    m = np.array(matrix, dtype=float)
    return [(i, j, m[i, j]) for i in range(m.shape[0]) for j in range(i + 1, m.shape[1])]


# ----------------------------------------------------------------------------
# Fig 3.1  PPA, measured by Vivado
# ----------------------------------------------------------------------------
def fig_ppa(out):
    d, src = load_ppa()
    macs, socs = d["mac_architectures"], d["soc_configurations"]
    names = {"baseline_mac": "Baseline", "approx_mac": "Approx", "reso_mac": "RESO",
             "dmr_mac": "DMR", "tmr_mac": "TMR", "secure_mac": "Secure\nMAC"}
    lab = [names[m["tag"]] for m in macs]
    x = np.arange(len(macs))
    lut = [m["lut"] for m in macs]
    ff = [m["ff"] for m in macs]
    fmax = [m["f_max"] for m in macs]
    pw = [m["dynamic_power_mw"] for m in macs]
    # target period of the MAC-only runs, recovered from Fmax = 1/(T - WNS)
    t_ns = [1000.0 / m["f_max"] + m["wns"] for m in macs]
    assert max(t_ns) - min(t_ns) < 0.02, f"MAC runs use different clock targets: {t_ns}"
    f_target = 1000.0 / np.mean(t_ns)

    fig, axs = plt.subplots(2, 2, figsize=(DBL, 4.3))
    (a, b), (c, e) = axs
    w = 0.38
    a.bar(x - w / 2, lut, w, color=BLUE, edgecolor="black", lw=0.4, label="Slice LUT")
    a.bar(x + w / 2, ff, w, color=ORANGE, edgecolor="black", lw=0.4, hatch="////", label="Slice FF")
    for xi, v in zip(x - w / 2, lut):
        a.text(xi, v + 12, str(v), ha="center", va="bottom", fontsize=6.5)
    for xi, v in zip(x + w / 2, ff):
        a.text(xi, v + 12, str(v), ha="center", va="bottom", fontsize=6.5)
    a.set_ylabel("Số phần tử (cell)")
    a.set_xticks(x, lab)
    a.set_ylim(0, max(lut + ff) * 1.18)
    a.legend(loc="upper left", bbox_to_anchor=(0.09, 1.0))
    panel(a, "(a)")

    b.bar(x, fmax, 0.55, color=GREEN, edgecolor="black", lw=0.4)
    b.axhline(f_target, color=RED, ls="--", lw=0.9)
    b.text(len(x) - 0.45, f_target + 4, f"mục tiêu {f_target:.0f} MHz", color=RED, ha="right", va="bottom", fontsize=6.5)
    for xi, v in zip(x, fmax):
        b.text(xi, v - 6, f"{v:.1f}", ha="center", va="top", fontsize=6.5, color="white")
    b.set_ylabel("$F_{max}$ (MHz)")
    b.set_xticks(x, lab)
    b.set_ylim(0, f_target * 1.2)
    panel(b, "(b)")

    c.bar(x, pw, 0.55, color=PURPLE, edgecolor="black", lw=0.4)
    for xi, v in zip(x, pw):
        c.text(xi, v + 0.5, f"{v:g}", ha="center", va="bottom", fontsize=6.5)
    c.set_ylabel("Công suất động (mW)")
    c.set_xticks(x, lab)
    c.set_ylim(0, max(pw) * 1.2)
    panel(c, "(c)")

    sl = ["Baseline\nSoC", "Hardened\nSoC"]
    sx = np.arange(len(socs))
    wns = [s["wns"] for s in socs]
    cols = [GREEN if v >= 0 else RED for v in wns]
    e.bar(sx, wns, 0.5, color=cols, edgecolor="black", lw=0.4)
    e.axhline(0, color="black", lw=0.8)
    for xi, s in zip(sx, socs):
        off = 0.12 if s["wns"] >= 0 else -0.12
        e.text(xi, s["wns"] + off, f"{s['wns']:+.3f} ns\n{s['lut']} LUT, {s['ff']} FF",
               ha="center", va="bottom" if s["wns"] >= 0 else "top", fontsize=6.5)
    e.set_ylabel("WNS tại 100 MHz (ns)")
    e.set_xticks(sx, sl)
    e.set_ylim(min(wns) - 1.2, max(wns) + 1.2)
    panel(e, "(d)")
    fig.tight_layout(pad=0.4, w_pad=0.8, h_pad=0.8)
    save(fig, out, "fig3_1_fpga_ppa_implementation", [src],
         "Vivado post-route reports. DMR and TMR report the same LUT count as the baseline, "
         "which indicates the redundant copies were merged during synthesis (audit finding MAC-01); "
         "the SoC runs used a constant IMEM, which can prune logic (see GEMINI_EXECUTION_PLAN.md, T09).")


# ----------------------------------------------------------------------------
# Fig 3.2  single-bit detection by register, and per-bit coverage of pipe_c
# ----------------------------------------------------------------------------
def fig_single_bit(out):
    rows, src_tbf = load_tbf()
    tg = [("reg_a", "reg_a"), ("reg_b", "reg_b"), ("reg_c", "reg_c"),
          ("pipe_product", "pipe_\nproduct"), ("pipe_c", "pipe_c"), ("pipe_mac_result", "pipe_mac_\nresult")]
    x = np.arange(len(tg))
    det, sdc, msk = [], [], []
    for key, _ in tg:
        r = rows[(key, "1-bit")]
        det.append(100.0 * r["det"] / r["n"])
        sdc.append(100.0 * r["sdc"] / r["n"])
        msk.append(100.0 * r["msk"] / r["n"])
    n = rows[(tg[0][0], "1-bit")]["n"]

    cov = ROOT / "paper/figures_src/rtl_pipe_c_bits.txt"
    bits, bdet, bsdc, bn = [], [], [], []
    for line in cov.read_text(encoding="utf-8").splitlines():
        m = re.match(r"bit=(\d+) n=(\d+) det=(\d+) sdc=(\d+) msk=(\d+)", line.strip())
        if m:
            k_, n_, d_, s_, m_ = map(int, m.groups())
            bits.append(k_); bn.append(n_); bdet.append(100.0 * d_ / n_); bsdc.append(100.0 * s_ / n_)
    if not bits:
        sys.exit(f"no rows parsed from {cov}")
    bits = np.array(bits)

    fig, (a, b) = plt.subplots(1, 2, figsize=(DBL, 2.5), gridspec_kw={"width_ratios": [1.0, 1.25]})
    a.bar(x, det, 0.62, color=GREEN, edgecolor="black", lw=0.4, label="Phát hiện")
    a.bar(x, sdc, 0.62, bottom=det, color=RED, edgecolor="black", lw=0.4, hatch="\\\\\\\\", label="SDC")
    a.bar(x, msk, 0.62, bottom=np.array(det) + np.array(sdc), color="#BBBBBB", edgecolor="black", lw=0.4,
          label="Bị che")
    a.set_xticks(x, [t[1] for t in tg], fontsize=6.5)
    a.set_ylabel(f"Tỷ lệ trên {n} lần tiêm (%)")
    a.set_ylim(0, 128)
    a.set_yticks(range(0, 101, 25))
    a.legend(ncol=3, loc="upper center", columnspacing=0.8, handletextpad=0.4)
    panel(a, "(a)")

    b.bar(bits, bdet, 0.75, color=GREEN, edgecolor="black", lw=0.3, label="Phát hiện")
    b.bar(bits, bsdc, 0.75, bottom=bdet, color=RED, edgecolor="black", lw=0.3, hatch="\\\\\\\\", label="SDC")
    for k_, v in zip(bits, bsdc):
        if v > 0:
            b.text(k_, 101.5, f"{v:.1f}%", ha="center", va="bottom", fontsize=6, rotation=0)
    b.set_xlabel(f"Vị trí bit của thanh ghi pipe_c (0 = LSB), {bn[0]} lần tiêm mỗi bit")
    b.set_ylabel("Tỷ lệ (%)")
    b.set_xlim(-0.8, 15.8)
    b.set_ylim(0, 128)
    b.set_yticks(range(0, 101, 25))
    b.set_xticks(range(16))
    b.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, 0.93))
    panel(b, "(b)")
    fig.tight_layout(pad=0.4, w_pad=1.0)
    save(fig, out, "fig3_2_single_bit_fdr", [src_tbf, cov],
         "(a) iverilog campaign (reports/redteam_poc/redteam2/tb_f.sv), one bit flipped in each register while an "
         "operation is in flight; (b) paper/figures_src/tb_pipe_c_bits.sv, full-range operands, 16-bit RTL. "
         "The repo cocotb campaign (reports/data/fault_injection_results.json) is not used here because it injects "
         "into reg_a/reg_b after the stage that consumes them (audit finding TB-03).")


# ----------------------------------------------------------------------------
# Fig 3.3  2-bit FDR versus bit distance (measured on RTL)
# ----------------------------------------------------------------------------
def fig_distance(out):
    d, src = load_campaign()
    tri = upper_triangle(d["double_bit_matrix_32b"])
    by = {}
    for i, j, v in tri:
        by.setdefault(j - i, []).append(v)
    dist = sorted(by)
    mean = np.array([np.mean(by[k]) for k in dist])
    sd = np.array([np.std(by[k]) for k in dist])
    allv = np.array([v for _, _, v in tri])
    even = np.array([k % 2 == 0 for k in dist])

    fig, ax = plt.subplots(figsize=(COL, 2.3))
    ax.errorbar(np.array(dist)[even], mean[even], yerr=sd[even], fmt="o", color=BLUE, ms=3.2, lw=0.5,
                capsize=1.2, label="$d$ chẵn")
    ax.errorbar(np.array(dist)[~even], mean[~even], yerr=sd[~even], fmt="s", color=RED, ms=3.0, lw=0.5,
                capsize=1.2, mfc="white", label="$d$ lẻ")
    ax.axhline(allv.mean(), color=BLACK, ls="--", lw=0.8, label=f"trung bình {allv.mean():.1f}%")
    ax.set_xlabel("Khoảng cách bit $d=j-i$")
    ax.set_ylabel("FDR lỗi 2 bit (%)")
    ax.set_xlim(0, 32)
    ax.set_ylim(0, 112)
    ax.legend(loc="upper right", ncol=3, columnspacing=0.8, handletextpad=0.4)
    fig.tight_layout(pad=0.4)
    save(fig, out, "fig3_3_bit_distance_parity_spectrum", [src],
         f"mean and standard deviation over the {len(tri)} bit pairs with i<j of double_bit_matrix_32b; "
         "even d sits above odd d for small d (about 74% against 25% at d=2 and d=1) and both converge to about 50% "
         "for d above 17, so the measured spectrum is not the 100%/0% split stated by Theorem 2 (audit finding P0-24).")


# ----------------------------------------------------------------------------
# Fig 3.4  distribution of per-pair FDR
# ----------------------------------------------------------------------------
def fig_pair_hist(out):
    d, src = load_campaign()
    tri = upper_triangle(d["double_bit_matrix_32b"])
    ev = [v for i, j, v in tri if (j - i) % 2 == 0]
    od = [v for i, j, v in tri if (j - i) % 2 == 1]
    bins = np.arange(0, 105, 10)
    fig, ax = plt.subplots(figsize=(COL, 2.2))
    ax.hist([ev, od], bins=bins, color=[BLUE, RED], edgecolor="black", lw=0.4,
            label=[f"$d$ chẵn ({len(ev)} cặp)", f"$d$ lẻ ({len(od)} cặp)"])
    ax.set_xlabel("FDR của một cặp bit (%)")
    ax.set_ylabel("Số cặp bit")
    ax.set_ylim(0, ax.get_ylim()[1] * 1.22)
    ax.legend(loc="upper center", ncol=2, columnspacing=0.8, handletextpad=0.4)
    fig.tight_layout(pad=0.4)
    save(fig, out, "fig3_4_fault_classification_breakdown", [src],
         "histogram of the per-pair FDR (20 injections per pair).")


# ----------------------------------------------------------------------------
# Fig 3.5  k-bit bursts
# ----------------------------------------------------------------------------
def fig_burst(out):
    d, src = load_campaign()
    ms = d["multi_bit_scaling"]
    ks = sorted(ms, key=lambda s: int(s.split("_")[1]))
    k = [ms[s]["k_bits"] for s in ks]
    fdr = [ms[s]["fdr_percent"] for s in ks]
    sdc = [ms[s]["sdc_percent"] for s in ks]
    n = [ms[s]["injected"] for s in ks]
    fig, ax = plt.subplots(figsize=(COL, 2.3))
    ax.bar(k, fdr, 0.6, color=GREEN, edgecolor="black", lw=0.4, label="Phát hiện")
    ax.bar(k, sdc, 0.6, bottom=fdr, color=RED, edgecolor="black", lw=0.4, hatch="\\\\\\\\", label="SDC")
    for ki, f_, ni in zip(k, fdr, n):
        ax.text(ki, f_ / 2, f"{f_:.0f}", ha="center", va="center", fontsize=6.5, color="white")
        ax.text(ki, 101, f"n={ni}", ha="center", va="bottom", fontsize=6)
    ax.set_xlabel("Số bit lật đồng thời $k$")
    ax.set_ylabel("Tỷ lệ (%)")
    ax.set_ylim(0, 122)
    ax.set_yticks(range(0, 101, 25))
    ax.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(pad=0.4)
    save(fig, out, "fig3_5_multibit_burst_scaling", [src], "k-bit upsets in the 16-bit accumulator path.")


# ----------------------------------------------------------------------------
# Fig ML-03  per-bit detection profile of the 32-bit register
# ----------------------------------------------------------------------------
def fig_bit_profile(out):
    d, src = load_campaign()
    tri = upper_triangle(d["double_bit_matrix_32b"])
    acc = {b: [] for b in range(32)}
    for i, j, v in tri:
        acc[i].append(v)
        acc[j].append(v)
    mean = np.array([np.mean(acc[b]) for b in range(32)])
    sd = np.array([np.std(acc[b]) for b in range(32)])
    byte_col = [BLUE, SKY, ORANGE, PURPLE]
    cols = [byte_col[b // 8] for b in range(32)]
    fig, ax = plt.subplots(figsize=(DBL, 2.2))
    ax.bar(range(32), mean, 0.75, color=cols, edgecolor="black", lw=0.3, yerr=sd,
           error_kw=dict(lw=0.5, capsize=1.0))
    ax.axhline(np.mean([v for _, _, v in tri]), color=BLACK, ls="--", lw=0.8)
    ax.set_xlabel("Vị trí bit (0 = LSB)")
    ax.set_ylabel("FDR trung bình của\ncác cặp chứa bit đó (%)")
    ax.set_xlim(-0.8, 31.8)
    ax.set_ylim(0, 100)
    ax.set_xticks(range(0, 32, 2))
    ax.legend(handles=[Patch(fc=c, ec="black", lw=0.3, label=f"byte {i}") for i, c in enumerate(byte_col)],
              ncol=4, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(pad=0.4)
    save(fig, out, "fig_ml_03_bit_vulnerability_bar", [src],
         "mean over every 2-bit pair that contains the bit, error bars are one standard deviation.")


# ----------------------------------------------------------------------------
# Fig 2.6  waveform of a detected fault and the rollback (real RTL simulation)
# ----------------------------------------------------------------------------
def parse_vcd(path):
    """Return {name: [(t_ns, int_value)]} for the signals of a small iverilog VCD."""
    ids, vals, t = {}, {}, 0.0
    scale = 1e-3  # 1 ps units in the dump, converted to ns
    for line in path.read_text(encoding="utf-8").splitlines():
        tok = line.split()
        if not tok:
            continue
        if tok[0] == "$var":
            ids[tok[3]] = tok[4]
            vals[tok[4]] = []
        elif tok[0].startswith("#"):
            t = int(tok[0][1:]) * scale
        elif tok[0][0] == "b" and len(tok) == 2:
            v = tok[0][1:]
            vals[ids[tok[1]]].append((t, None if "x" in v or "z" in v else int(v, 2)))
        elif tok[0][0] in "01xz" and len(tok[0]) > 1 and tok[0][1:] in ids:
            c = tok[0][0]
            vals[ids[tok[0][1:]]].append((t, None if c in "xz" else int(c)))
    return vals


def fig_waveform(out):
    src = ROOT / "paper/figures_src/rollback_wave.vcd"
    v = parse_vcd(src)
    t0, t1 = 20.0, 300.0
    rows = [("clk", "clk", 1), ("start", "start", 1), ("a", "a", 8), ("b", "b", 8), ("c", "c", 16),
            ("inj", "tiêm SEU", 1), ("out", "out", 16), ("valid", "valid", 1),
            ("fd", "fault_detected", 1), ("rb", "rollback", 1)]

    def signed(x, w):
        return x - (1 << w) if x is not None and x >= 1 << (w - 1) else x

    def steps(name):
        s_ = sorted(v[name], key=lambda z: z[0])
        return s_

    fig, axs = plt.subplots(len(rows), 1, figsize=(DBL, 3.3), sharex=True,
                            gridspec_kw={"hspace": 0.0})
    for ax, (key, label, w) in zip(axs, rows):
        ev = steps(key)
        ts = [e[0] for e in ev] + [t1]
        ax.set_ylim(-0.25, 1.25)
        ax.set_yticks([])
        ax.grid(False)
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
        ax.spines["bottom"].set_visible(False)
        ax.set_ylabel(label, rotation=0, ha="right", va="center", fontsize=7, labelpad=4)
        if w == 1:
            xs, ys = [], []
            for (ta, va), tb in zip(ev, ts[1:]):
                xs += [ta, tb]
                ys += [0 if va is None else va] * 2
            col = (BLACK if BW else RED) if key in ("fd", "rb", "inj") else BLACK
            ax.plot(xs, ys, color=col, lw=0.9, drawstyle="steps-post")
            if key in ("fd", "rb", "inj"):
                ax.fill_between(xs, 0, ys, color=col, alpha=0.18, step=None)
        else:
            for (ta, va), tb in zip(ev, ts[1:]):
                a_, b_ = max(ta, t0), min(tb, t1)
                if b_ <= a_:
                    continue
                ax.plot([a_, b_], [0, 0], color=BLACK, lw=0.7)
                ax.plot([a_, b_], [1, 1], color=BLACK, lw=0.7)
                ax.plot([ta, ta], [0, 1], color=BLACK, lw=0.7) if ta >= t0 else None
                if b_ - a_ > 14:
                    sv = signed(va, w)
                    ax.text((a_ + b_) / 2, 0.5, "x" if sv is None else str(sv), ha="center", va="center",
                            fontsize=7, bbox=dict(boxstyle="square,pad=0.1", fc="white", ec="none"))
    axs[-1].spines["bottom"].set_visible(True)
    axs[-1].set_xlim(t0, t1)
    axs[-1].set_xlabel("Thời gian (ns)")
    axs[-1].tick_params(axis="x", length=2.5)
    # operation markers on the clock row
    ev = steps("start")
    starts = [t for t, x in ev if x == 1]
    for k, ts_ in enumerate(starts[:3], 1):
        axs[0].text(ts_ + 2, 1.55, f"phép {k}", fontsize=7, va="bottom")
    fig.subplots_adjust(left=0.13, right=0.99, top=0.96, bottom=0.14)
    save(fig, out, "fig2_6_waveform_rollback", [src],
         "iverilog run of paper/figures_src/tb_rollback_wave.sv on rtl/mac/secure_mac.v (16-bit). "
         "Operation 2 has bit 3 of pipe_product flipped after stage 2.")


def write_provenance(out):
    try:
        h = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                           text=True).stdout.strip()
    except OSError:
        h = "unknown"
    lines = [f"# Nguồn dữ liệu của các hình IEEE\n",
             f"Sinh bởi `tools/analysis/ieee_figures.py` ngày {date.today()}, commit `{h}` (cộng working tree).\n",
             "Mọi số trong hình đọc từ file dữ liệu bên dưới, không có số gõ tay.\n"]
    for stem, srcs, note in PROVENANCE:
        lines.append(f"\n## {stem}\n")
        for s in srcs:
            lines.append(f"- nguồn: `{Path(s).relative_to(ROOT).as_posix()}`")
        if note:
            lines.append(f"- lưu ý: {note}")
    (out / "PROVENANCE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "paper/figures_ieee"))
    ap.add_argument("--bw", action="store_true", help="only the black-and-white waveform for the idea report")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.bw:
        global BW
        BW = True
        fig_waveform(out)
        return
    for fn in (fig_ppa, fig_single_bit, fig_distance, fig_pair_hist, fig_burst, fig_bit_profile, fig_waveform):
        fn(out)
    write_provenance(out)


if __name__ == "__main__":
    main()
