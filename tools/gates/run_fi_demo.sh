#!/usr/bin/env bash
# run_fi_demo.sh
# Builds aes256_axi with ENABLE_FI_DEMO (CFG_MODE from $1, default 1) and runs the live fault demo.
set -euo pipefail
cd "$(dirname "$0")/../.."
cfg="${1:-1}"
obj="sim_build/fi_demo/cfg$cfg"
rm -rf "$obj"
mkdir -p "$obj"
echo "Commit: $(git rev-parse HEAD) CFG_MODE=$cfg ENABLE_FI_DEMO=1"
verilator --cc --exe --build -j 4 -Wall -DSYNTHESIS -DENABLE_FI_DEMO "-GCFG_MODE=$cfg" -f rtl/filelists/synth.f \
  --top-module aes256_axi tb/verilator/tb_aes256_fi_demo.cpp --Mdir "$obj" > "$obj/build.log" 2>&1 || { tail -20 "$obj/build.log"; exit 1; }
"$obj/Vaes256_axi"
