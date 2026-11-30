#!/usr/bin/env bash
# Run VeeR EH2 upstream Dhrystone (TEST=dhry) on Verilator; write score.benchmark_results.v1 JSON.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/common_benchmark.sh"
score_benchmark_setup_path

VEER_DIR="$PROJECT_ROOT/tools/veer-eh2"
PROFILE="${SCORE_BENCHMARK_PROFILE:-mcu_verilator}"
CONFIG="${SCORE_BENCHMARK_CONFIG:-default}"
TEST="dhry"

usage() {
    cat <<EOF
Usage: $(basename "$0")

Runs chipsalliance Cores-VeeR-EH2 TEST=dhry via tools/Makefile + Verilator.
Requires: install_veer_eh2.sh, Verilator.

Output: datasets/veer_eh2/<commit>/benchmarks/dhrystone_${CONFIG}.json
EOF
}

[[ "${1:-}" == "-h" || "${1:-}" == "--help" ]] && { usage; exit 0; }

[[ -d "$VEER_DIR/design" ]] || { log_error "missing $VEER_DIR — run install_veer_eh2.sh"; exit 1; }
[[ -f "$VEER_DIR/tools/Makefile" ]] || { log_error "missing $VEER_DIR/tools/Makefile"; exit 1; }
[[ -f "$VEER_DIR/testbench/hex/dhry.hex" ]] || {
    log_error "missing canned Dhrystone hex at $VEER_DIR/testbench/hex/dhry.hex"
    exit 1
}
score_benchmark_require_cmd python3
score_benchmark_require_cmd verilator

COMMIT="$(score_benchmark_get_commit "$VEER_DIR")"
BENCH_DIR="$PROJECT_ROOT/datasets/veer_eh2/$COMMIT/benchmarks"
mkdir -p "$BENCH_DIR"
LOG="$BENCH_DIR/dhrystone_${CONFIG}.log"

export RV_ROOT="$VEER_DIR"
export GCC_PREFIX="${GCC_PREFIX:-riscv-none-elf}"
score_benchmark_require_cmd "${GCC_PREFIX}-gcc"

TB_MAX_CYCLES="${TB_MAX_CYCLES:-5000000}"
log_info "Compiling VeeR EH2 Dhrystone (TEST=dhry)"
make -C "$VEER_DIR" -f "$VEER_DIR/tools/Makefile" clean >/dev/null 2>&1 || true
make -C "$VEER_DIR" -f "$VEER_DIR/tools/Makefile" TEST="$TEST" program.hex GCC_PREFIX="$GCC_PREFIX"

SIM_BIN="$VEER_DIR/obj_dir/Vtb_top"
if [[ ! -x "$SIM_BIN" ]]; then
    log_info "Building VeeR EH2 Verilator testbench"
    make -C "$VEER_DIR" -f "$VEER_DIR/tools/Makefile" verilator-build \
        TB_MAX_CYCLES="$TB_MAX_CYCLES" \
        VERILATOR_EXTRA_ARGS="-Wno-ASSIGNIN -GMAX_CYCLES=${TB_MAX_CYCLES} -CFLAGS -Wno-error=logical-op"
fi
[[ -x "$SIM_BIN" ]] || { log_error "missing $SIM_BIN"; exit 1; }

log_info "Running VeeR EH2 Verilator TEST=$TEST TB_MAX_CYCLES=$TB_MAX_CYCLES"
(cd "$VEER_DIR" && ./obj_dir/Vtb_top) 2>&1 | tee "$LOG"

# Parse Dhrystone metrics
CYCLES="$(grep -E "Run time = [0-9]+ clocks" "$LOG" | head -n1 | sed -E 's/.*Run time = ([0-9]+) clocks.*/\1/' || true)"
DMIPS="$(grep -E "Dhrystones per Second per MHz: [0-9.]+" "$LOG" | head -n1 | sed -E 's/.*Dhrystones per Second per MHz: ([0-9.]+).*/\1/' || true)"
MINSTRET="$(grep -E "minstret = [0-9]+" "$LOG" | head -n1 | sed -E 's/.*minstret = ([0-9]+).*/\1/' || true)"
MCYCLE="$(grep -E "mcycle = [0-9]+" "$LOG" | head -n1 | sed -E 's/.*mcycle = ([0-9]+).*/\1/' || true)"
END_TIME="$(grep -E "End_time=[0-9]+" "$LOG" | head -n1 | sed -E 's/.*End_time=([0-9]+).*/\1/' || true)"

[[ -n "$DMIPS" ]] || { log_error "Failed to parse Dhrystones per Second per MHz from $LOG"; exit 1; }
[[ -n "$CYCLES" || -n "$MCYCLE" ]] || { log_error "Failed to parse cycle count from $LOG"; exit 1; }

VER="$(score_benchmark_verilator_version)"
METRICS=$(python3 -c "
import json, pathlib
dmips_raw = float('$DMIPS')
dmips_val = dmips_raw / 1757.0
cycles_val = int('$CYCLES') if '$CYCLES'.isdigit() else int('$MCYCLE')
# VeeR-EH2 minstretl[31:8] (rvdffe) is uninitialized at reset in tb_top unless explicitly cleared;
# if minstret is out of bounds (> 2 inst/cycle), count retired instructions directly from exec.log.
raw_inst = int('$MINSTRET') if '$MINSTRET'.isdigit() else None
if raw_inst is not None and 0 < raw_inst <= 2 * cycles_val:
    inst_val = raw_inst
    cpi_val = round(cycles_val / inst_val, 3)
else:
    exec_log = pathlib.Path('$VEER_DIR/exec.log')
    end_t = int('$END_TIME') if '$END_TIME'.isdigit() else None
    if exec_log.exists() and end_t is not None:
        begin_t = end_t - cycles_val
        win_inst = 0
        for line in exec_log.open(errors='ignore'):
            if line.startswith('//'):
                continue
            parts = line.split(':', 1)
            if len(parts) == 2 and parts[0].strip().isdigit():
                c = int(parts[0].strip())
                if begin_t <= c <= end_t:
                    win_inst += 1
        inst_val = win_inst if win_inst > 0 else None
        cpi_val = round(cycles_val / inst_val, 3) if inst_val else None
    else:
        inst_val = None
        cpi_val = None

out = {
    'dmips_per_mhz': round(dmips_val, 4),
    'dhrystones_per_sec_per_mhz': dmips_raw,
    'total_cycles': cycles_val,
    'instructions': inst_val,
    'cpi': cpi_val,
    'simulator': 'verilator',
    '_verilator': '$VER',
    'validation_method': 'test_passed'
}
print(json.dumps(out))
")

OUT="$BENCH_DIR/dhrystone_${CONFIG}.json"
score_benchmark_write_result "$OUT" veer_eh2 "$COMMIT" "$PROFILE" dhrystone "$CONFIG" "$METRICS"
log_success "Wrote $OUT"
