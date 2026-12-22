#!/usr/bin/env bash
# run_ff_sweep.sh
# Runs the exhaustive single-bit flip-flop sweep of aes256_axi for CFG_MODE 0/1/2 (measurement, not a pass/fail gate on SDC).
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT="${1:-reports/phase4b}"
mkdir -p "$OUT"
{
  echo "Commit: $(git rev-parse HEAD) dirty_rtl_tb=$(git status --porcelain --untracked-files=no -- rtl tb | wc -l)"
  sweep() {
    local cfg="$1" obj
    obj="sim_build/ff_sweep/cfg$cfg"
    rm -rf "$obj" "$OUT/ff_sweep_cfg$cfg.csv"
    mkdir -p "$obj"
    verilator --cc --exe --build -j 4 -O3 -Wno-fatal -DSYNTHESIS --public-flat-rw "-GCFG_MODE=$cfg" -CFLAGS -O2 \
      -f rtl/filelists/synth.f --top-module aes256_axi tb/verilator/tb_aes256_ff_sweep.cpp --Mdir "$obj" > "$obj/build.log" 2>&1
    "$obj/Vaes256_axi" "$cfg" "$OUT/ff_sweep_cfg$cfg.csv" > "$obj/sweep.log"
  }
  pids=()
  for cfg in 0 1 2; do sweep "$cfg" & pids+=("$!"); done
  for pid in "${pids[@]}"; do wait "$pid"; done
  cat sim_build/ff_sweep/cfg{0,1,2}/sweep.log
  echo "FF_SWEEP_EXIT=0"
} | tee "$OUT/ff_sweep.log"
