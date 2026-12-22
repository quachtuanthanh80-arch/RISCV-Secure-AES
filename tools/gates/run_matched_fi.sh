#!/usr/bin/env bash
# run_matched_fi.sh
# Runs the matched flip-flop fault list for CFG_MODE 0/1/2 and eight workloads (measurement, not a pass/fail gate on coverage).
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT="${1:-reports/paper1/step1}"
mkdir -p "$OUT"
rm -f "$OUT"/matched_cfg*_w*.csv
{
  echo "Commit: $(git rev-parse HEAD) dirty_rtl_tb=$(git status --porcelain --untracked-files=no -- rtl tb | wc -l)"
  pids=()
  for cfg in 0 1 2; do
    obj="sim_build/matched_fi/cfg$cfg"
    rm -rf "$obj"
    mkdir -p "$obj"
    verilator --cc --exe --build -j 2 -O3 -Wno-fatal -DSYNTHESIS --public-flat-rw "-GCFG_MODE=$cfg" -CFLAGS "-O2 -std=c++17" \
      -f rtl/filelists/synth.f --top-module aes256_axi tb/verilator/tb_aes256_matched_fi.cpp --Mdir "$obj" > "$obj/build.log" 2>&1 &
    pids+=($!)
  done
  for pid in "${pids[@]}"; do wait "$pid"; done
  for cfg in 2 1 0; do for w in 0 1 2 3 4 5 6 7; do echo "$cfg $w"; done; done |
    xargs -P "${JOBS:-6}" -L 1 bash -c 'sim_build/matched_fi/cfg$1/Vaes256_axi "$1" "$2" "$0/matched_cfg$1_w$2.csv"' "$OUT"
  echo "MATCHED_FI_EXIT=0"
} | tee "$OUT/matched_fi.log"
