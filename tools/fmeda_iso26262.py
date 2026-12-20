#!/usr/bin/env python3
"""
File: tools/fmeda_iso26262.py
ISO 26262-5:2018 FMEDA calculator (SPFM, LFM, DC_SPF, DC_MPF,L) for riscv-secure-aes.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List

CFG_NAMES = {0: "baseline_aes", 1: "hardened_aes", 2: "dmr_aes"}


def compute_config_fmeda(fi: Dict, weights: Dict, lambda_total_fit: float) -> Dict:
    sub_w: Dict[str, int] = weights["submodule_weights"]
    total_w = float(sum(sub_w.values()))

    by_sub: Dict[str, Dict[str, Dict]] = {}
    for cell in fi["cells"]:
        by_sub.setdefault(cell["submodule"], {})[cell["fault_model"]] = cell

    rows: List[Dict] = []
    sum_lam_spf_det = 0.0
    total_single_bit_sdc = 0
    total_mbu_sdc = 0
    total_mbu_eff = 0
    total_mbu_intra_sdc = 0
    total_mbu_intra = 0
    total_mbu_inter_sdc = 0
    total_mbu_inter = 0

    for sm, w in sub_w.items():
        lam_frac = w / total_w
        lam_fit = lambda_total_fit * lam_frac
        seu = by_sub[sm]["SEU"]
        sa  = by_sub[sm]["SA0_SA1"]
        mbu = by_sub[sm]["MBU_2BIT"]

        sb_det = seu["recovered"] + seu["zeroized_alerted"] + sa["recovered"] + sa["zeroized_alerted"]
        sb_sdc = seu["sdc"] + sa["sdc"]
        sb_dang = sb_det + sb_sdc
        dc_spf = (sb_det / sb_dang * 100.0) if sb_dang > 0 else 100.0

        sum_lam_spf_det += lam_fit * (dc_spf / 100.0)
        total_single_bit_sdc += sb_sdc

        mbu_det = mbu["recovered"] + mbu["zeroized_alerted"]
        mbu_dang = mbu_det + mbu["sdc"]
        mbu_dc = (mbu_det / mbu_dang * 100.0) if mbu_dang > 0 else 100.0
        total_mbu_sdc += mbu["sdc"]
        total_mbu_eff += mbu["eff_trials"]
        total_mbu_intra_sdc += mbu["intra_mbu_sdc"]
        total_mbu_intra += mbu["intra_mbu_total"]
        total_mbu_inter_sdc += mbu["inter_mbu_sdc"]
        total_mbu_inter += mbu["inter_mbu_total"]

        rows.append({
            "submodule": sm,
            "weight": w,
            "lambda_pct": lam_frac * 100.0,
            "seu_eff": seu["eff_trials"],
            "seu_noop": seu["no_op"],
            "seu_rec": seu["recovered"],
            "seu_zero": seu["zeroized_alerted"],
            "seu_sdc": seu["sdc"],
            "sa_eff": sa["eff_trials"],
            "sa_noop": sa["no_op"],
            "sa_rec": sa["recovered"],
            "sa_zero": sa["zeroized_alerted"],
            "sa_sdc": sa["sdc"],
            "dc_spf_pct": dc_spf,
            "mbu_eff": mbu["eff_trials"],
            "mbu_sdc": mbu["sdc"],
            "mbu_dc_pct": mbu_dc,
        })

    spfm = (sum_lam_spf_det / lambda_total_fit) * 100.0
    dc_mpf_l = float(fi["latent"]["dc_mpf_l_pct"])
    # LFM equals empirical DC_MPF,L across all instrumented latent safety-mechanism comparators
    # (for baseline CFG_MODE=0 there is no safety mechanism -> LFM = 0.0%).
    lfm = dc_mpf_l if fi["cfg_mode"] != 0 else 0.0
    residual_fit = lambda_total_fit * (1.0 - spfm / 100.0)

    return {
        "cfg_mode": fi["cfg_mode"],
        "name": CFG_NAMES[fi["cfg_mode"]],
        "seed": fi["seed"],
        "hybrid_policy_pass": bool(fi["hybrid_policy_pass"]),
        "yosys_core_cells": weights["yosys_core_cells"],
        "yosys_axi_cells": weights["yosys_axi_cells"],
        "total_weight_units": int(total_w),
        "single_bit_sdc": total_single_bit_sdc,
        "mbu_sdc": total_mbu_sdc,
        "mbu_eff": total_mbu_eff,
        "mbu_intra_sdc": total_mbu_intra_sdc,
        "mbu_intra_total": total_mbu_intra,
        "mbu_inter_sdc": total_mbu_inter_sdc,
        "mbu_inter_total": total_mbu_inter,
        "spfm_pct": spfm,
        "dc_mpf_l_pct": dc_mpf_l,
        "lfm_pct": lfm,
        "residual_spf_fit_illustrative": residual_fit,
        "lambda_base_fit_illustrative": lambda_total_fit,
        "latent_detail": fi["latent"],
        "submodules": rows,
    }


def gate5_ok(c: Dict) -> bool:
    return (c["single_bit_sdc"] == 0 and c["spfm_pct"] >= 99.0 and c["dc_mpf_l_pct"] >= 95.0
            and c["lfm_pct"] >= 90.0 and c["hybrid_policy_pass"])


def gate_verdict(c: Dict) -> str:
    if c["cfg_mode"] == 0:
        return "baseline (no mechanism)"
    return "PASS" if gate5_ok(c) else "FAIL"


def render_markdown(summary: Dict, weights_source: str) -> str:
    lines = [
        "# ISO 26262-5 FMEDA Report — `riscv-secure-aes` (Phase 4)",
        "",
        f"- **Area weights source:** {weights_source}",
        f"- **Illustrative base FIT (relative scaling only):** `{summary['lambda_base_fit_illustrative']:.1f} FIT` *(not a foundry measurement)*",
        "",
        "## 1. Cross-Configuration Comparison (`CFG_MODE=0 / 1 / 2`)",
        "",
        "| `CFG_MODE` | Config | Single-Bit SDC (SEU+SA0/1) | `SPFM` (target ≥99%) | `DC_MPF,L` (target ≥95%) | `LFM` (target ≥90%) | Adjacent 2-bit MBU SDC | Hybrid Policy | Gate 5 (0 SB-SDC, SPFM/LFM) |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for cfg_key in ("0", "1", "2"):
        c = summary["configs"][cfg_key]
        lines.append(
            f"| `{c['cfg_mode']}` | `{c['name']}` | `{c['single_bit_sdc']}` | "
            f"`{c['spfm_pct']:.2f}%` | `{c['dc_mpf_l_pct']:.2f}%` | `{c['lfm_pct']:.2f}%` | "
            f"`{c['mbu_sdc']}/{c['mbu_eff']}` (intra `{c['mbu_intra_sdc']}/{c['mbu_intra_total']}`, inter `{c['mbu_inter_sdc']}/{c['mbu_inter_total']}`) | "
            f"{'PASS' if c['hybrid_policy_pass'] else 'FAIL'} | "
            f"{gate_verdict(c)} |"
        )

    for cfg_key in ("1", "2"):
        c = summary["configs"][cfg_key]
        lines.extend([
            "",
            f"## 2.{cfg_key}. Per-Submodule FMEDA — `CFG_MODE={c['cfg_mode']}` (`{c['name']}`)",
            "",
            "| Submodule | Weight | λ% | SEU (eff / rec / zero / SDC) | SA0/1 (eff / rec / zero / SDC) | `DC_SPF` | 2-bit MBU SDC |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for r in c["submodules"]:
            lines.append(
                f"| `{r['submodule']}` | {r['weight']} | {r['lambda_pct']:.2f}% | "
                f"{r['seu_eff']} / {r['seu_rec']} / {r['seu_zero']} / {r['seu_sdc']} | "
                f"{r['sa_eff']} / {r['sa_rec']} / {r['sa_zero']} / {r['sa_sdc']} | "
                f"**{r['dc_spf_pct']:.2f}%** | {r['mbu_sdc']}/{r['mbu_eff']} ({r['mbu_dc_pct']:.1f}%) |"
            )

    lines.extend([
        "",
        "## 3. Known Architectural Limitations & Unfavorable Results (R22)",
        "",
        "- **Intra-byte 2-bit MBU in `CFG_MODE=1` (`hardened_aes`):** Even byte-level parity mathematically misses even-weight flips within the same byte (`intra_byte` MBU), while catching 100% of `inter_byte` adjacent 2-bit MBUs.",
        "- **Shared input registers in `CFG_MODE=2` (`dmr_aes`):** `key_regs`/`din_regs` sit upstream of both lockstep cores, so their faults are common-mode and invisible to the DMR comparator. They carry byte parity checked by `gen_in_parity_chk` (single-bit SEU/SA0/SA1 fully detected); even-weight intra-byte 2-bit MBUs in these registers remain undetected, as in `CFG_MODE=1`.",
        "- **BIST stimulus scope (`CTRL.SELF_TEST`):** `ST_ST_PAR1`/`ST_ST_PAR2` inject single-bit mask `128'h1`/`256'h1` into checker comparators (sufficient to detect comparator SA0/SA1, not exhaustive per-byte XOR tree fault simulation).",
        "- **Weights note:** Phase 4 uses Yosys 0.52 generic cell counts + FF counts; Phase 5 will recompute final weights from Vivado 2026.1 Post-Route `xc7z020clg400-1` hierarchical utilization.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="ISO 26262-5 FMEDA calculator for riscv-secure-aes")
    parser.add_argument("--fi-dir", type=Path, default=Path("reports/phase4"))
    parser.add_argument("--weights", type=Path, default=Path("reports/phase4/yosys_area_weights.json"))
    parser.add_argument("--out-md", type=Path, default=Path("reports/phase4/fmeda_report.md"))
    parser.add_argument("--out-json", type=Path, default=Path("reports/phase4/fmeda_summary.json"))
    parser.add_argument("--lambda-fit", type=float, default=10.0)
    args = parser.parse_args()

    weights_data = json.loads(args.weights.read_text(encoding="utf-8"))
    summary = {
        "weights_source": weights_data["source"],
        "lambda_base_fit_illustrative": args.lambda_fit,
        "configs": {},
    }

    for cfg in (0, 1, 2):
        fi_path = args.fi_dir / f"gate5_fi_cfg{cfg}.json"
        fi_data = json.loads(fi_path.read_text(encoding="utf-8"))
        summary["configs"][str(cfg)] = compute_config_fmeda(
            fi_data, weights_data["configs"][str(cfg)], args.lambda_fit
        )

    args.out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    args.out_md.write_text(render_markdown(summary, weights_data["source"]), encoding="utf-8")

    c1 = summary["configs"]["1"]
    c2 = summary["configs"]["2"]
    print(f"CFG_MODE=0 (baseline): SPFM={summary['configs']['0']['spfm_pct']:.2f}% LFM={summary['configs']['0']['lfm_pct']:.2f}% SB_SDC={summary['configs']['0']['single_bit_sdc']}")
    print(f"CFG_MODE=1 (hardened): SPFM={c1['spfm_pct']:.2f}% DC_MPF_L={c1['dc_mpf_l_pct']:.2f}% LFM={c1['lfm_pct']:.2f}% SB_SDC={c1['single_bit_sdc']} MBU_SDC={c1['mbu_sdc']}/{c1['mbu_eff']}")
    print(f"CFG_MODE=2 (dmr)     : SPFM={c2['spfm_pct']:.2f}% DC_MPF_L={c2['dc_mpf_l_pct']:.2f}% LFM={c2['lfm_pct']:.2f}% SB_SDC={c2['single_bit_sdc']} MBU_SDC={c2['mbu_sdc']}/{c2['mbu_eff']}")

    ok_c1 = gate5_ok(c1)
    ok_c2 = gate5_ok(c2)
    print(f"FMEDA_GATE_CFG1={'PASS' if ok_c1 else 'FAIL'}")
    print(f"FMEDA_GATE_CFG2={'PASS' if ok_c2 else 'FAIL'}")
    return 0 if (ok_c1 and ok_c2) else 1


if __name__ == "__main__":
    raise SystemExit(main())
