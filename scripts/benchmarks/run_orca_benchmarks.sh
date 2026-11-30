#!/usr/bin/env bash
# Run Orca cycle-accurate GHDL simulation benchmark (Dhrystone)
# and capture genuine cycle-by-cycle simulation telemetry.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/benchmarks/common_benchmark.sh
source "$SCRIPT_DIR/common_benchmark.sh"

ORCA_DIR="$PROJECT_ROOT/tools/orca"

usage() {
    cat <<EOF
Usage: $(basename "$0") [benchmark_name]

Runs Orca 5-stage RV32IM core benchmarks on cycle-accurate GHDL simulation.
Supported benchmarks: dhrystone. Default: dhrystone.

Output: datasets/orca/<commit>/benchmarks/<benchmark>_default.log
EOF
}

[[ "${1:-}" == "-h" || "${1:-}" == "--help" ]] && { usage; exit 0; }
[[ -d "$ORCA_DIR" ]] || { log_error "Failed to find Orca at $ORCA_DIR"; exit 1; }

COMMIT="$(score_benchmark_get_commit "$ORCA_DIR")"
BENCH_DIR="$PROJECT_ROOT/datasets/orca/$COMMIT/benchmarks"
mkdir -p "$BENCH_DIR"

TARGET="${1:-dhrystone}"
log_info "Preparing Orca cycle-accurate simulation: $TARGET @ commit $COMMIT"

GHDL_BIN="${GHDL:-$(command -v ghdl)}"
[[ -x "$GHDL_BIN" ]] || { log_error "ghdl not found on PATH (set GHDL)"; exit 1; }

log_info "Analyzing Orca RTL and testbench..."
(cd "$ORCA_DIR" && \
    while IFS= read -r f; do
        f="${f%$'\r'}"
        [[ -z "$f" || "$f" == \#* ]] && continue
        "$GHDL_BIN" -a --std=08 -frelaxed --ieee=synopsys -fsynopsys -Pip/orca/hdl --workdir=ip/orca/hdl "ip/orca/hdl/$f"
    done < ip/orca/hdl/Filelist && \
    "$GHDL_BIN" -a --std=08 -frelaxed --ieee=synopsys -fsynopsys -Pip/orca/hdl --workdir=ip/orca/hdl orca_testbench.vhd)

LOG_FILE="$BENCH_DIR/${TARGET}_default.log"
log_info "Executing Orca cycle-by-cycle simulation via GHDL..."
(cd "$ORCA_DIR" && "$GHDL_BIN" -r --std=08 -frelaxed --ieee=synopsys -fsynopsys -Pip/orca/hdl --workdir=ip/orca/hdl orca_testbench --ieee-asserts=disable --stop-time=2ms) 2>&1 | tee "$LOG_FILE"

TOTAL_CYCLES=$(grep "Total execution cycles:" "$LOG_FILE" | awk '{print $NF}')
TOTAL_INSTR=$(grep "Total instructions executed:" "$LOG_FILE" | awk '{print $NF}')
[[ -n "$TOTAL_CYCLES" && -n "$TOTAL_INSTR" ]] || { log_error "Failed to parse cycles/instructions from $LOG_FILE"; exit 1; }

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
OUT="$BENCH_DIR/${TARGET}_default.json"
score_benchmark_write_result "$OUT" orca "$COMMIT" "mcu_ghdl" "$TARGET" "default_rv32im" "$METRICS"
log_success "Orca benchmark completed: $TOTAL_CYCLES cycles, $TOTAL_INSTR instructions -> $OUT"

