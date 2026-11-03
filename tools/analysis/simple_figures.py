#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Plain-language versions of the paper's data figures, readable without a hardware background.

Rules followed in every figure:
  * one message per panel, written as a sentence above the panel
  * the value is printed on the bar, nobody has to read it off an axis
  * "better" is stated in words (càng cao tốt / càng thấp tốt)
  * everyday names instead of signal names; the signal name stays in brackets
  * the same colours everywhere: green = good / caught, red = bad / missed, grey = neutral
Every number is read from the measured data files used by ieee_figures.py; nothing is typed in.

Usage:  python tools/analysis/simple_figures.py [--out paper/figures_simple]
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ieee_figures as base  # noqa: E402  (data loaders and save helper)

GOOD, BAD, NEUT, BLUE = "#009E73", "#D55E00", "#BDBDBD", "#0072B2"
COL, DBL = base.COL, base.DBL

plt.rcParams.update({
    "font.size": 10, "axes.labelsize": 9.5, "xtick.labelsize": 9, "ytick.labelsize": 9,
    "legend.fontsize": 9, "axes.grid": False, "axes.spines.top": False, "axes.spines.right": False,
})


def say(ax, text, loc="top"):
    """One-sentence message above a panel."""
    ax.set_title(text, loc="left", fontsize=10, fontweight="bold", pad=8)


def hbar(ax, names, vals, colors, fmt, xmax=None):
    y = np.arange(len(names))[::-1]
    ax.barh(y, vals, 0.62, color=colors, edgecolor="black", lw=0.5)
    for yi, v in zip(y, vals):
        ax.text(v + (xmax or max(vals)) * 0.015, yi, fmt(v), va="center", fontsize=9)
    ax.set_yticks(y, names)
    ax.set_xlim(0, (xmax or max(vals)) * 1.22)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)


# ---------------------------------------------------------------------------
def fig_ppa(out):
    d, src = base.load_ppa()
    macs, socs = d["mac_architectures"], d["soc_configurations"]
    nice = {"baseline_mac": "Mạch thường", "approx_mac": "Xấp xỉ", "reso_mac": "Chạy lại 2 lần",
            "dmr_mac": "Nhân đôi (DMR)", "tmr_mac": "Nhân ba (TMR)", "secure_mac": "Secure MAC"}
    names = [nice[m["tag"]] for m in macs]
    me = [BLUE if m["tag"] == "secure_mac" else NEUT for m in macs]
    t_ns = [1000.0 / m["f_max"] + m["wns"] for m in macs]
    f_target = 1000.0 / np.mean(t_ns)

    fig, ((a, b), (c, e)) = plt.subplots(2, 2, figsize=(DBL, 4.9), gridspec_kw={"hspace": 0.55, "wspace": 0.55})
    lut = [m["lut"] for m in macs]
    hbar(a, names, lut, me, lambda v: f"{v:.0f}")
    say(a, "Mạch có to không?\n(số khối logic, càng ít càng gọn)")

    fm = [m["f_max"] for m in macs]
    f_need = 100.0  # the SoC clock target used for every Vivado run of the whole system
    cols = [GOOD if v >= f_need else BAD for v in fm]
    hbar(b, names, fm, cols, lambda v: f"{v:.0f} MHz", xmax=max(fm))
    b.axvline(f_need, color="black", ls="--", lw=1)
    b.text(f_need + 3, -0.95, f"hệ thống cần {f_need:.0f} MHz", ha="left", fontsize=8.5)
    b.set_ylim(-1.2, len(names) - 0.4)
    say(b, "Chạy có nhanh không?\n(xanh: đủ nhanh cho hệ thống)")

    pw = [m["dynamic_power_mw"] for m in macs]
    hbar(c, names, pw, me, lambda v: f"{v:g} mW")
    say(c, "Tốn bao nhiêu điện?\n(càng thấp càng tốt)")

    sl = ["Hệ thống\nkhông bảo vệ", "Hệ thống\nđã bảo vệ"]
    wns = [s["wns"] for s in socs]
    ok = [w >= 0 for w in wns]
    e.bar(range(2), [1 if o else -1 for o in ok], 0.75, color=[GOOD if o else BAD for o in ok], edgecolor="black", lw=0.5)
    for i, (w, o) in enumerate(zip(wns, ok)):
        e.text(i, 0.5 if o else -0.5, ("KỊP\ndư %.2f ns" if o else "CHƯA KỊP\nthiếu %.2f ns") % abs(w),
               ha="center", va="center", color="white", fontsize=9, fontweight="bold")
    e.axhline(0, color="black", lw=0.8)
    e.set_xticks(range(2), sl)
    e.set_yticks([])
    e.set_ylim(-1.3, 1.3)
    e.spines["left"].set_visible(False)
    say(e, "Cả hệ thống có chạy kịp 100 MHz không?")
    base.save(fig, out, "fig3_1_fpga_ppa_implementation", [src],
              "plain-language version of the Vivado numbers; same data as ieee_figures.fig_ppa")


# ---------------------------------------------------------------------------
def fig_single_bit(out):
    rows, src_tbf = base.load_tbf()
    tg = [("reg_a", "Số a vào (reg_a)"), ("reg_b", "Số b vào (reg_b)"), ("reg_c", "Số cộng thêm (reg_c)"),
          ("pipe_product", "Tích a×b (pipe_product)"), ("pipe_c", "Số cộng trong ống (pipe_c)"),
          ("pipe_mac_result", "Kết quả (pipe_mac_result)")]
    n = rows[(tg[0][0], "1-bit")]["n"]
    det = [100 * rows[(k, "1-bit")]["det"] / n for k, _ in tg]
    sdc = [100 * rows[(k, "1-bit")]["sdc"] / n for k, _ in tg]
    msk = [100 * rows[(k, "1-bit")]["msk"] / n for k, _ in tg]
    bits_f = base.ROOT / "paper/figures_src/rtl_pipe_c_bits.txt"
    import re
    bits, miss, nn = [], [], 0
    for line in bits_f.read_text(encoding="utf-8").splitlines():
        m = re.match(r"bit=(\d+) n=(\d+) det=(\d+) sdc=(\d+) msk=(\d+)", line.strip())
        if m:
            k, n_, d_, s_, _ = map(int, m.groups())
            bits.append(k); miss.append(100 * s_ / n_); nn = n_

    fig, (a, b) = plt.subplots(1, 2, figsize=(DBL, 3.4), gridspec_kw={"width_ratios": [1.0, 1.2], "wspace": 0.55})
    y = np.arange(len(tg))[::-1]
    a.barh(y, det, 0.6, color=GOOD, edgecolor="black", lw=0.5, label="Máy bắt được lỗi")
    a.barh(y, sdc, 0.6, left=det, color=BAD, edgecolor="black", lw=0.5, label="Lỗi lọt qua")
    a.barh(y, msk, 0.6, left=np.array(det) + np.array(sdc), color=NEUT, edgecolor="black", lw=0.5, label="Lỗi không ảnh hưởng")
    for yi, d_, s_ in zip(y, det, sdc):
        if d_ > 12:
            a.text(d_ / 2, yi, f"{d_:.0f}%", ha="center", va="center", color="white", fontweight="bold")
        if s_ > 12:
            a.text(d_ + s_ / 2, yi, f"{s_:.0f}%", ha="center", va="center", color="white", fontweight="bold")
    a.set_yticks(y, [t[1] for t in tg])
    a.set_xlim(0, 100); a.set_xticks([])
    a.spines["bottom"].set_visible(False)
    a.legend(loc="upper center", bbox_to_anchor=(0.45, -0.02), ncol=1, frameon=False)
    say(a, f"Lật thử 1 bit ở mỗi chỗ ({n} lần).\nMáy bắt được bao nhiêu phần?")

    colors = [BAD if v > 0 else GOOD for v in miss]
    b.bar(bits, [max(v, 0.25) for v in miss], 0.7, color=colors, edgecolor="black", lw=0.5)
    for k, v in zip(bits, miss):
        b.text(k, max(v, 0.25) + 0.25, f"{v:.1f}%" if v > 0 else "0", ha="center", fontsize=8)
    b.set_xticks(bits); b.tick_params(axis="x", labelsize=8)
    b.set_ylim(0, max(miss) * 1.35)
    b.set_yticks([])
    b.spines["left"].set_visible(False)
    b.set_xlabel("Vị trí bit bị lật (0 là bit nhỏ nhất)")
    say(b, f"Riêng pipe_c: lỗi lọt qua ở bit nào?\n(mỗi bit thử {nn} lần, đỏ là có lọt)")
    base.save(fig, out, "fig3_2_single_bit_fdr", [src_tbf, bits_f],
              "plain-language version; same RTL campaigns as ieee_figures.fig_single_bit")


# ---------------------------------------------------------------------------
def fig_distance(out):
    d, src = base.load_campaign()
    tri = base.upper_triangle(d["double_bit_matrix_32b"])
    bins = [(1, 4), (5, 8), (9, 16), (17, 31)]
    ev, od = [], []
    for lo, hi in bins:
        ev.append(np.mean([v for i, j, v in tri if lo <= j - i <= hi and (j - i) % 2 == 0]))
        od.append(np.mean([v for i, j, v in tri if lo <= j - i <= hi and (j - i) % 2 == 1]))
    fig, ax = plt.subplots(figsize=(COL, 3.0))
    x = np.arange(len(bins)); w = 0.36
    ax.bar(x - w / 2, ev, w, color=BLUE, edgecolor="black", lw=0.5, label="Hai bit cách nhau số chẵn")
    ax.bar(x + w / 2, od, w, color=NEUT, edgecolor="black", lw=0.5, label="Hai bit cách nhau số lẻ")
    for xi, v in zip(x - w / 2, ev):
        ax.text(xi, v + 1.5, f"{v:.0f}%", ha="center", fontsize=9)
    for xi, v in zip(x + w / 2, od):
        ax.text(xi, v + 1.5, f"{v:.0f}%", ha="center", fontsize=9)
    ax.set_xticks(x, [f"{lo}–{hi}" for lo, hi in bins])
    ax.set_xlabel("Hai bit bị lỗi cách nhau bao xa")
    ax.set_ylim(0, 112); ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.legend(loc="upper center", ncol=1, frameon=False, bbox_to_anchor=(0.5, 1.0))
    say(ax, "Lỗi 2 bit cùng lúc: máy bắt được bao nhiêu %?")
    base.save(fig, out, "fig3_3_bit_distance_parity_spectrum", [src],
              "mean over bit pairs grouped by distance; same data as ieee_figures.fig_distance")


def fig_pair_hist(out):
    d, src = base.load_campaign()
    tri = base.upper_triangle(d["double_bit_matrix_32b"])
    v = np.array([t[2] for t in tri])
    levels = [("Rất ít bắt được\n(dưới 30%)", (v < 30).sum(), BAD),
              ("Bắt được một nửa\n(30% đến 70%)", ((v >= 30) & (v <= 70)).sum(), NEUT),
              ("Bắt được nhiều\n(trên 70%)", (v > 70).sum(), GOOD)]
    fig, ax = plt.subplots(figsize=(COL, 2.9))
    for i, (name, cnt, col) in enumerate(levels):
        ax.bar(i, cnt, 0.6, color=col, edgecolor="black", lw=0.5)
        ax.text(i, cnt + 6, f"{cnt}", ha="center", fontsize=10, fontweight="bold")
    ax.set_xticks(range(3), [l[0] for l in levels])
    ax.set_yticks([]); ax.spines["left"].set_visible(False)
    ax.set_ylim(0, max(l[1] for l in levels) * 1.18)
    say(ax, f"{len(v)} cặp bit có thể cùng bị lỗi.\nBao nhiêu cặp được bắt tốt?")
    base.save(fig, out, "fig3_4_fault_classification_breakdown", [src], "pairs grouped by catch rate")


def fig_burst(out):
    d, src = base.load_campaign()
    ms = d["multi_bit_scaling"]
    ks = sorted(ms, key=lambda s: int(s.split("_")[1]))
    k = [ms[s]["k_bits"] for s in ks]
    fdr = [ms[s]["fdr_percent"] for s in ks]
    sdc = [ms[s]["sdc_percent"] for s in ks]
    fig, ax = plt.subplots(figsize=(COL, 3.0))
    ax.bar(k, fdr, 0.65, color=GOOD, edgecolor="black", lw=0.5, label="Bắt được")
    ax.bar(k, sdc, 0.65, bottom=fdr, color=BAD, edgecolor="black", lw=0.5, label="Lọt qua")
    for ki, f_, s_ in zip(k, fdr, sdc):
        ax.text(ki, f_ / 2, f"{f_:.0f}%", ha="center", va="center", color="white", fontweight="bold")
        if s_ > 8:
            ax.text(ki, f_ + s_ / 2, f"{s_:.0f}%", ha="center", va="center", color="white", fontweight="bold")
    ax.set_xticks(k)
    ax.set_xlabel("Số bit bị lỗi cùng lúc")
    ax.set_ylim(0, 128); ax.set_yticks([]); ax.spines["left"].set_visible(False)
    ax.legend(loc="upper center", ncol=2, frameon=False)
    say(ax, "Càng nhiều bit lỗi cùng lúc,\nmáy bắt được bao nhiêu %?")
    base.save(fig, out, "fig3_5_multibit_burst_scaling", [src], "same data as ieee_figures.fig_burst")


def fig_bit_profile(out):
    d, src = base.load_campaign()
    tri = base.upper_triangle(d["double_bit_matrix_32b"])
    acc = {b: [] for b in range(32)}
    for i, j, v in tri:
        acc[i].append(v); acc[j].append(v)
    by = [np.mean([x for b in range(8 * k, 8 * k + 8) for x in acc[b]]) for k in range(4)]
    allm = np.mean([t[2] for t in tri])
    fig, ax = plt.subplots(figsize=(DBL, 2.9))
    names = ["Nhóm 1\n(bit 0–7, nhỏ nhất)", "Nhóm 2\n(bit 8–15)", "Nhóm 3\n(bit 16–23)", "Nhóm 4\n(bit 24–31, lớn nhất)"]
    ax.bar(range(4), by, 0.55, color=BLUE, edgecolor="black", lw=0.5)
    for i, v in enumerate(by):
        ax.text(i, v + 1.5, f"{v:.0f}%", ha="center", fontsize=10, fontweight="bold")
    ax.set_xticks(range(4), names)
    ax.set_ylim(0, 100); ax.set_yticks([]); ax.spines["left"].set_visible(False)
    say(ax, f"Lỗi 2 bit: nhóm bit nào cũng chỉ bắt được khoảng một nửa (trung bình {allm:.0f}%)")
    base.save(fig, out, "fig_ml_03_bit_vulnerability_bar", [src], "bits grouped by byte")


# ---------------------------------------------------------------------------
def fig_waveform(out):
    src = base.ROOT / "paper/figures_src/rollback_wave.vcd"
    v = base.parse_vcd(src)
    t0, t1 = 20.0, 300.0

    def ev(name):
        return sorted(v[name], key=lambda z: z[0])

    def level(name, t):
        cur = 0
        for tt, val in ev(name):
            if tt <= t:
                cur = 0 if val is None else val
        return cur

    fig, ax = plt.subplots(figsize=(DBL, 3.6))
    lanes = [("Lệnh tính (start)", "start", BLUE), ("Lỗi bị chèn vào", "inj", BAD),
             ("Máy báo lỗi", "fd", BAD), ("Quay về giá trị cũ", "rb", BAD)]
    ys = {name: 4.1 - i * 1.0 for i, (_, name, _) in enumerate(lanes)}
    ts = np.arange(t0, t1, 0.5)
    for lab, name, col in lanes:
        y0 = ys[name]
        ax.fill_between(ts, y0, y0 + np.array([level(name, t) for t in ts]) * 0.7, step="post", color=col, alpha=0.85)
        ax.plot([t0, t1], [y0, y0], color="black", lw=0.6)
        ax.text(t0 - 4, y0 + 0.3, lab, ha="right", va="center", fontsize=9.5)
    # result lane drawn as value boxes
    yr = 0.0
    ax.text(t0 - 4, yr + 0.35, "Kết quả ra (out)", ha="right", va="center", fontsize=9.5)
    out_ev = ev("out")
    for (ta, va), tb in zip(out_ev, [e[0] for e in out_ev][1:] + [t1]):
        a_, b_ = max(ta, t0), min(tb, t1)
        if b_ > a_ and va is not None and b_ - a_ > 12:
            sv = va - (1 << 16) if va >= 1 << 15 else va
            ax.add_patch(plt.Rectangle((a_, yr), b_ - a_, 0.7, fc="#EEEEEE", ec="black", lw=0.8))
            ax.text((a_ + b_) / 2, yr + 0.35, str(sv), ha="center", va="center", fontsize=11, fontweight="bold")
    starts = [t for t, x in ev("start") if x == 1]
    notes = ["Phép 1: bình thường\nkết quả 150", "Phép 2: bị lỗi!\nmáy báo lỗi, giữ 150\n(không lấy số sai 260)", "Phép 3: bình thường\nkết quả 24"]
    for ts_, txt in zip(starts[:3], notes):
        ax.annotate(txt, xy=(ts_ + 5, ys["start"] + 0.75), xytext=(ts_ + 5, 5.35), ha="center", va="bottom", fontsize=9.5,
                    arrowprops=dict(arrowstyle="-", color="gray", lw=0.8))
    ax.set_xlim(t0 - 1, t1); ax.set_ylim(-0.4, 6.7)
    ax.set_xlabel("Thời gian (ns)")
    ax.set_yticks([])
    for sp in ("left", "top", "right"):
        ax.spines[sp].set_visible(False)
    base.save(fig, out, "fig2_6_waveform_rollback", [src], "annotated waveform from the real RTL run")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(base.ROOT / "paper/figures_simple"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for fn in (fig_ppa, fig_single_bit, fig_distance, fig_pair_hist, fig_burst, fig_bit_profile, fig_waveform):
        fn(out)


if __name__ == "__main__":
    main()
