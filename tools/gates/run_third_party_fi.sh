#!/usr/bin/env bash
# run_third_party_fi.sh
# Lints, self-tests and measures the flip-flop fault list on the secworks/aes wrapper (measurement, not a pass/fail gate on coverage).
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT="${1:-reports/paper1/step4}"
export IFP="${2:-0}"
WORKLOADS="${3:-0 1 2 3}"
FILES="third_party/secworks_aes_ft/swaes_ft.sv $(echo third_party/secworks_aes_ft/*_par.v) $(echo third_party/secworks_aes/rtl/aes_*.v)"
# Objects live on the Linux file system: building through /mnt is several times slower.
export BUILD="${TMPDIR:-/tmp}/swaes_fi"
mkdir -p "$OUT"
rm -f "$OUT"/swaes_p*_w*.csv
build() {
  local prot=$1 commit=$2 obj="$BUILD/p$1c$2i$IFP"
  rm -rf "$obj"; mkdir -p "$obj"
  verilator --lint-only -Wall "-GPROT=$prot" "-GCOMMIT=$commit" "-GIFP=$IFP" --top-module swaes_ft $FILES > "$obj/lint.log" 2>&1 || { cat "$obj/lint.log"; return 1; }
  yosys -p "read_verilog -sv $FILES; chparam -set PROT $prot -set COMMIT $commit -set IFP $IFP swaes_ft; hierarchy -top swaes_ft; proc; flatten; opt_clean; memory_collect; memory_map; opt_clean; simplemap t:\$dff t:\$adff t:\$dffe t:\$adffe; opt_clean; select -count t:\$_*DFF*" > "$obj/ff.log" 2>&1 || { tail -3 "$obj/ff.log"; return 1; } &
  local ff=$!
  verilator --cc --exe --build -j 2 -O3 -Wno-fatal --public-flat-rw "-GPROT=$prot" "-GCOMMIT=$commit" "-GIFP=$IFP" -CFLAGS "-O2 -std=c++17 -DPROT=$prot -DIFP=$IFP" \
    --top-module swaes_ft $FILES tb/verilator/tb_swaes_fi.cpp --Mdir "$obj" > "$obj/build.log" 2>&1 || { grep -m5 -i error "$obj/build.log"; return 1; }
  wait "$ff"
  echo "FF_COUNT ifp=$IFP prot=$prot commit=$commit yosys=$(grep -oE '^[0-9]+ objects' "$obj/ff.log" | tail -1 | cut -d' ' -f1)"
  "$obj/Vswaes_ft" "$prot" "$commit" 0 selftest
}
{
  echo "Commit: $(git rev-parse HEAD) dirty_rtl_tb=$(git status --porcelain -- rtl tb third_party tools/gates | grep -vc '^?? rtl/graphify-out/' || true)"
  pids=()
  for prot in 0 1 2; do for commit in 0 1; do build "$prot" "$commit" & pids+=($!); done; done
  for pid in "${pids[@]}"; do wait "$pid"; done
  if [ "${SELFTEST_ONLY:-0}" = 0 ]; then
    for prot in 2 1 0; do for commit in 0 1; do for w in $WORKLOADS; do echo "$prot $commit $w"; done; done; done |
      xargs -P "${JOBS:-6}" -L 1 bash -c '"$BUILD"/p$1c$2i$IFP/Vswaes_ft "$1" "$2" "$3" "$0/swaes_p$1c$2_w$3.csv"' "$OUT"
  fi
  echo "THIRD_PARTY_FI_EXIT=0"
} | tee "$OUT/swaes_fi.log"
