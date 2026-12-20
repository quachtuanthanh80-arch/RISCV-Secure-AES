#!/usr/bin/env bash
# File: tools/gates/run_gate5_fi.sh
# Gate 5: builds the Verilator FI harness per CFG_MODE, runs the campaign and the FMEDA calculator.
set -uo pipefail
cd "$(dirname "$0")/../.."

OUT="reports/phase4"
BUILD="sim_build/phase4"
mkdir -p "$OUT" "$BUILD"
COMMIT="$(git rev-parse HEAD)"
DIRTY="$(git status --porcelain rtl tb/verilator tools | wc -l)"

if [ ! -f sim_build/phase3/gate2_vectors.txt ]; then
  mkdir -p sim_build/phase3
  python3 tb/verilator/gen_fips197_vectors.py > sim_build/phase3/gate2_vectors.txt || exit 10
fi

rc=0
for cfg in 0 1 2; do
  MDIR="$BUILD/obj_gate5_cfg${cfg}"
  LOG="$OUT/gate5_fi_cfg${cfg}.log"
  JSON="$OUT/gate5_fi_cfg${cfg}.json"
  echo "Commit: ${COMMIT} dirty_files=${DIRTY} cfg=${cfg}" > "$LOG"
  if ! verilator --cc --exe --build -j 0 -Wall -DSYNTHESIS -DVERILATOR_FI --public-flat-rw -GCFG_MODE=${cfg} \
      -CFLAGS "-DTEST_CFG_MODE=${cfg}" -f rtl/filelists/synth.f --top-module aes256_axi \
      tb/verilator/tb_aes256_gate5_fi.cpp --Mdir "$MDIR" >> "$LOG" 2>&1; then
    echo "GATE5_BUILD_FAIL cfg=${cfg}"; rc=11; continue
  fi
  "./$MDIR/Vaes256_axi" sim_build/phase3/gate2_vectors.txt "$JSON" >> "$LOG" 2>&1
  trc=$?
  grep -E "TB_RESULT|SINGLE_BIT_SDC|LATENT_SUMMARY" "$LOG" | sed "s/^/cfg${cfg}: /"
  [ $trc -ne 0 ] && rc=12
done

python3 tools/fmeda_iso26262.py --fi-dir "$OUT" --weights "$OUT/yosys_area_weights.json" \
  --out-md "$OUT/fmeda_report.md" --out-json "$OUT/fmeda_summary.json" | tee "$OUT/fmeda.log"
[ "${PIPESTATUS[0]}" -ne 0 ] && rc=13

echo "GATE5_EXIT=${rc} commit=${COMMIT} dirty_files=${DIRTY}"
exit $rc
