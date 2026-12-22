#!/usr/bin/env bash
# File: tools/gates/run_phase3_gates.sh
# Chức năng: Chạy lại Gate 1, 2, 2B, 3 trong WSL và ghi log có commit vào reports/phase3/.
#
# Dùng (từ Windows):  wsl -d Ubuntu -- bash /mnt/d/NCKH/tools/gates/run_phase3_gates.sh [all|1|2|2b|3]
# Gate 2B cần chạy trước 'python sw/build_bench.py' trên Windows (toolchain RISC-V của Vivado) để có hex.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
LOGDIR="reports/phase3"
BUILD="sim_build/phase3"
mkdir -p "$LOGDIR" "$BUILD"
COMMIT="$(git rev-parse HEAD 2>/dev/null || echo UNKNOWN)"
DIRTY="$(git status --porcelain --untracked-files=no -- rtl tb/verilator sw/src 2>/dev/null | wc -l)"
VLT="$(verilator --version 2>/dev/null | head -1)"

stamp() {
    echo "Tool: ${VLT}"
    echo "Commit: ${COMMIT} (dirty_files_in_rtl_tb_sw=${DIRTY})"
    echo "Date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo
}

gate1() {
    local log="$LOGDIR/gate1_lint.log" fail=0 n=0 warn=0
    { echo "=== GATE 1: Verilator --lint-only -Wall (synth.f, 6 variants x 2 tops) ==="; stamp; } > "$log"
    for cfg in 0 1 2; do
        for fi in 0 1; do
            local fi_def="" fi_tag="NO_FI"
            [ "$fi" -eq 1 ] && fi_def="-DENABLE_FI_DEMO" && fi_tag="-DENABLE_FI_DEMO"
            for top in top_module_axi aes256_axi; do
                n=$((n + 1))
                echo "--- [${n}/12] ${top} CFG_MODE=${cfg} ${fi_tag} ---" >> "$log"
                verilator --lint-only -Wall -DSYNTHESIS $fi_def -GCFG_MODE=${cfg} \
                    -f rtl/filelists/synth.f --top-module "$top" >> "$log" 2>&1
                local rc=$?
                echo "EXIT=${rc}" >> "$log"
                [ "$rc" -ne 0 ] && fail=1
            done
        done
    done

    # Parity dont_touch cone must exist only in hardened_aes; DMR core only in dmr_aes.
    echo >> "$log"
    echo "=== PARITY dont_touch CONE CHECK (gen_sbox_par / p_y_cone) ===" >> "$log"
    for cfg in 0 1 2; do
        local xml="$BUILD/elab_cfg${cfg}.xml"
        verilator --xml-only -DSYNTHESIS -GCFG_MODE=${cfg} -f rtl/filelists/synth.f \
            --top-module top_module_axi --xml-output "$xml" > /dev/null 2>&1
        local xrc=$?
        local pyc gsp gdm
        pyc=$(grep -o "p_y_cone" "$xml" 2>/dev/null | wc -l)
        gsp=$(grep -o "gen_sbox_par" "$xml" 2>/dev/null | wc -l)
        gdm=$(grep -o "gen_dmr_core" "$xml" 2>/dev/null | wc -l)
        echo "CFG_MODE=${cfg}: xml_rc=${xrc} p_y_cone_refs=${pyc} gen_sbox_par_refs=${gsp} gen_dmr_core_refs=${gdm}" >> "$log"
        [ "$xrc" -ne 0 ] && fail=1
        if [ "$cfg" -ne 1 ] && { [ "$pyc" -ne 0 ] || [ "$gsp" -ne 0 ]; }; then fail=1; fi
        if [ "$cfg" -eq 1 ] && [ "$pyc" -eq 0 ]; then fail=1; fi
        if [ "$cfg" -ne 2 ] && [ "$gdm" -ne 0 ]; then fail=1; fi
    done

    echo >> "$log"
    echo "=== SIM FILELIST LINT (sim.f with SVA, CFG_MODE=1) ===" >> "$log"
    verilator --lint-only -Wall -GCFG_MODE=1 -f rtl/filelists/sim.f --top-module top_module_axi >> "$log" 2>&1
    local src=$?
    echo "SIM_F_LINT_EXIT=${src}" >> "$log"
    [ "$src" -ne 0 ] && fail=1

    warn=$(grep -cE "^%(Warning|Error)" "$log")
    [ "$warn" -ne 0 ] && fail=1
    { echo; echo "=== SUMMARY ==="; echo "TOTAL_RUNS=${n} WARN_OR_ERR_LINES=${warn} GATE1_FAIL_FLAG=${fail}"; } >> "$log"
    tail -1 "$log"
    return "$fail"
}

gate2() {
    local fail=0
    python3 tb/verilator/gen_fips197_vectors.py "$BUILD/gate2_vectors.txt" || return 1
    for cfg in 0 1 2; do
        local log="$LOGDIR/gate2_golden_cfg${cfg}.log" mdir="$BUILD/obj_gate2_cfg${cfg}"
        # A failed build must not leave the previous binary behind to run
        rm -f "$mdir/Vaes256_axi"
        { echo "=== GATE 2: aes256_axi vs pycryptodome/cryptography golden, CFG_MODE=${cfg} ==="; stamp; } > "$log"
        verilator --cc --exe --build -j 0 -Wall -DSYNTHESIS --public-flat-rw -GCFG_MODE=${cfg} \
            -CFLAGS "-DTEST_CFG_MODE=${cfg}" -f rtl/filelists/synth.f --top-module aes256_axi \
            tb/verilator/tb_aes256_gate2.cpp --Mdir "$mdir" >> "$log" 2>&1 || fail=1
        "./$mdir/Vaes256_axi" "$BUILD/gate2_vectors.txt" >> "$log" 2>&1 || fail=1
        grep -q "TB_RESULT: GATE2_PASS" "$log" || fail=1
        grep -E "TOTAL pass=|TB_RESULT" "$log"
    done
    return "$fail"
}

gate2b() {
    local fail=0 log="$LOGDIR/gate2b_firmware.log"
    for f in bench_imem.hex bench_dmem.hex bench_golden.txt; do
        [ -f "$BUILD/$f" ] || { echo "MISSING $BUILD/$f: chạy 'python sw/build_bench.py' trên Windows trước." >&2; return 1; }
    done
    { echo "=== GATE 2B: RV32I firmware HW vs SW benchmark ==="; stamp; } > "$log"
    for cfg in 0 1 2; do
        local mdir="$BUILD/obj_gate2b_cfg${cfg}"
        rm -f "$mdir/Vtop_module_axi"
        echo "=== GATE 2B: top_module_axi (sim.f + live SVA) CFG_MODE=${cfg} ===" >> "$log"
        verilator --cc --exe --build -j 0 -Wall --assert --public-flat-rw -GCFG_MODE=${cfg} \
            -f rtl/filelists/sim.f --top-module top_module_axi \
            tb/verilator/tb_soc_bench.cpp --Mdir "$mdir" >> "$log" 2>&1 || fail=1
        "./$mdir/Vtop_module_axi" "$BUILD/bench_imem.hex" "$BUILD/bench_dmem.hex" "$BUILD/bench_golden.txt" >> "$log" 2>&1 || fail=1
    done
    [ "$(grep -c "TB_RESULT: GATE2B_PASS" "$log")" -eq 3 ] || fail=1
    grep -E "BENCH_|TB_RESULT" "$log"
    return "$fail"
}

gate3() {
    local fail=0 log="$LOGDIR/gate3_axi_neg.log"
    { echo "=== GATE 3: AXI4-Lite & security negative tests ==="; stamp; } > "$log"
    # tb_aes256_gate3.cpp loads its golden corner vector from $BUILD/gate2_vectors.txt
    python3 tb/verilator/gen_fips197_vectors.py "$BUILD/gate2_vectors.txt" >> "$log" 2>&1 || fail=1
    for cfg in 0 1 2; do
        for fi in 0 1; do
            local fi_def="" fi_tag="NO_FI"
            [ "$fi" -eq 1 ] && fi_def="-DENABLE_FI_DEMO" && fi_tag="FI_DEMO"
            local mdir="$BUILD/obj_gate3_cfg${cfg}_fi${fi}"
            rm -f "$mdir/Vaes256_axi"
            echo "=== GATE 3 aes256_axi CFG_MODE=${cfg} ${fi_tag} ===" >> "$log"
            verilator --cc --exe --build -j 0 -Wall -DSYNTHESIS $fi_def --public-flat-rw -GCFG_MODE=${cfg} \
                -CFLAGS "-DTEST_CFG_MODE=${cfg} -DTEST_ENABLE_FI_DEMO=${fi}" \
                -f rtl/filelists/synth.f --top-module aes256_axi \
                tb/verilator/tb_aes256_gate3.cpp --Mdir "$mdir" >> "$log" 2>&1 || fail=1
            "./$mdir/Vaes256_axi" >> "$log" 2>&1 || fail=1
        done
    done
    echo "=== GATE 3 interconnect + dmem_axi + aes256_axi (live SVA, CFG_MODE=1) ===" >> "$log"
    local mdir="$BUILD/obj_gate3_xbar"
    rm -f "$mdir/Vtb_xbar_wrap"
    verilator --cc --exe --build -j 0 -Wall -GCFG_MODE=1 \
        -f rtl/filelists/sim.f tb/verilator/tb_xbar_wrap.sv --top-module tb_xbar_wrap \
        tb/verilator/tb_xbar_gate3.cpp --Mdir "$mdir" >> "$log" 2>&1 || fail=1
    "./$mdir/Vtb_xbar_wrap" >> "$log" 2>&1 || fail=1
    [ "$(grep -c "TB_RESULT: GATE3_AES256_PASS" "$log")" -eq 6 ] || fail=1
    grep -q "TB_RESULT: GATE3_XBAR_PASS" "$log" || fail=1
    grep -E "GATE3_.*SUMMARY|TB_RESULT" "$log"
    return "$fail"
}

target="${1:-all}"
overall=0
run() { echo ">>> Gate $1"; "gate$1"; local rc=$?; echo "GATE_$1_EXIT=${rc}"; [ "$rc" -ne 0 ] && overall=1; }
case "$target" in
    all) run 1; run 2; run 2b; run 3 ;;
    1|2|2b|3) run "$target" ;;
    *) echo "Usage: $0 [all|1|2|2b|3]" >&2; exit 2 ;;
esac
echo "PHASE3_GATES_EXIT=${overall} commit=${COMMIT}"
exit "$overall"
