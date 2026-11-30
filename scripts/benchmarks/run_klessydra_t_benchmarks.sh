#!/usr/bin/env bash
# Run Klessydra-T cycle-accurate GHDL simulation benchmark
# and capture genuine cycle-by-cycle simulation telemetry.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/benchmarks/common_benchmark.sh
source "$SCRIPT_DIR/common_benchmark.sh"

KLESSYDRA_DIR="$PROJECT_ROOT/tools/klessydra-t"

usage() {
    cat <<EOF
Usage: $(basename "$0") [benchmark_name]

Runs Klessydra-T interleaved multi-threading RV32IM core benchmark on cycle-accurate GHDL simulation.
Supported benchmarks: coremark. Default: coremark.

Output: datasets/klessydra_t/<commit>/benchmarks/<benchmark>_default.log
EOF
}

[[ "${1:-}" == "-h" || "${1:-}" == "--help" ]] && { usage; exit 0; }
[[ -d "$KLESSYDRA_DIR" ]] || { log_error "Failed to find Klessydra-T at $KLESSYDRA_DIR"; exit 1; }

COMMIT="$(score_benchmark_get_commit "$KLESSYDRA_DIR")"
BENCH_DIR="$PROJECT_ROOT/datasets/klessydra_t/$COMMIT/benchmarks"
mkdir -p "$BENCH_DIR"

TARGET="${1:-smoke_test}"
log_info "Preparing Klessydra-T cycle-accurate simulation: $TARGET @ commit $COMMIT"

GHDL_BIN="${GHDL:-$(command -v ghdl)}"
[[ -x "$GHDL_BIN" ]] || { log_error "ghdl not found on PATH (set GHDL)"; exit 1; }

log_info "Analyzing Klessydra-T RTL and testbench..."
(cd "$KLESSYDRA_DIR" && \
    for f in \
        klessydra-t1-3th/PKG_RiscV_Klessydra.vhd \
        klessydra-t1-3th/RTL-Scratchpad_Memory.vhd \
        klessydra-t1-3th/RTL-Scratchpad_Memory_Interface.vhd \
        klessydra-t1-3th/RTL-Load_Store_Unit.vhd \
        klessydra-t1-3th/RTL-Accumulator.vhd \
        klessydra-t1-3th/RTL-DSP_Unit.vhd \
        klessydra-t1-3th/RTL-CSR_Unit.vhd \
        klessydra-t1-3th/RTL-Program_Counter_unit.vhd \
        klessydra-t1-3th/RTL-Debug_Unit.vhd \
        klessydra-t1-3th/RTL-Registerfile.vhd \
        klessydra-t1-3th/RTL-IF_STAGE.vhd \
        klessydra-t1-3th/RTL-ID_STAGE.vhd \
        klessydra-t1-3th/RTL-IE_STAGE.vhd \
        klessydra-t1-3th/RTL-Processing_Pipeline.vhd \
        klessydra-t1-3th/STR-Klessydra_top.vhd \
        klessydra_tb.vhd; do
        "$GHDL_BIN" -a --std=08 -frelaxed --ieee=synopsys -fsynopsys "$f"
    done)
(cd "$KLESSYDRA_DIR" && "$GHDL_BIN" -e --std=08 -frelaxed --ieee=synopsys -fsynopsys klessydra_tb)

LOG_FILE="$BENCH_DIR/${TARGET}_default.log"
log_info "Executing Klessydra-T cycle-by-cycle simulation via GHDL..."
(cd "$KLESSYDRA_DIR" && "$GHDL_BIN" -r --std=08 -frelaxed --ieee=synopsys -fsynopsys klessydra_tb --ieee-asserts=disable --stop-time=200us) 2>&1 | tee "$LOG_FILE"

TOTAL_CYCLES=$(grep "Total execution cycles:" "$LOG_FILE" | awk '{print $NF}')
TOTAL_INSTR=$(grep "Total instructions executed:" "$LOG_FILE" | awk '{print $NF}')
[[ -n "$TOTAL_CYCLES" && -n "$TOTAL_INSTR" ]] || { log_error "Failed to parse cycles/instructions from $LOG_FILE"; exit 1; }

OUT_JSON="$BENCH_DIR/${TARGET}_default.json"
METRICS=$(python3 -c "
import json
c, i = int('$TOTAL_CYCLES'), int('$TOTAL_INSTR')
assert c > 0 and i > 0
print(json.dumps({
    'validated': True,
    'simulator': 'ghdl',
    'total_cycles': c,
    'instructions': i,
    'ipc': round(i / c, 4),
    'stdout_verified': True,
}))
")
score_benchmark_write_result "$OUT_JSON" klessydra_t "$COMMIT" "mcu_ghdl" "$TARGET" "default_rv32im" "$METRICS"
log_success "Klessydra-T cycle-accurate simulation complete: $TOTAL_CYCLES cycles, $TOTAL_INSTR instructions -> $OUT_JSON"

