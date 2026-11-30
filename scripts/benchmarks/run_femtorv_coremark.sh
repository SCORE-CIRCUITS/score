#!/usr/bin/env bash
# Run FemtoRV32 CoreMark on Verilator; write score.benchmark_results.v1 JSON.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/common_benchmark.sh"
score_benchmark_setup_path

FEMTO_DIR="$PROJECT_ROOT/tools/femtorv"
PROFILE="${SCORE_BENCHMARK_PROFILE:-mcu_verilator}"
CONFIG="${SCORE_BENCHMARK_CONFIG:-quark}"
ITERATIONS="${SCORE_COREMARK_ITERATIONS:-1}"

usage() {
    cat <<EOF
Usage: $(basename "$0")

Runs FemtoRV32 CoreMark benchmark in Verilator.
Output: datasets/femtorv/<commit>/benchmarks/coremark_${CONFIG}.json
EOF
}

[[ "${1:-}" == "-h" || "${1:-}" == "--help" ]] && { usage; exit 0; }

[[ -d "$FEMTO_DIR/FemtoRV/RTL" ]] || { log_error "missing $FEMTO_DIR/FemtoRV/RTL — run install_femtorv.sh"; exit 1; }
score_benchmark_require_cmd python3
score_benchmark_require_cmd verilator

COMMIT="$(score_benchmark_get_commit "$FEMTO_DIR")"
BENCH_DIR="$PROJECT_ROOT/datasets/femtorv/$COMMIT/benchmarks"
mkdir -p "$BENCH_DIR"
LOG="$BENCH_DIR/coremark_${CONFIG}.log"

log_error "FemtoRV CoreMark source is not bundled in $FEMTO_DIR/FemtoRV/FIRMWARE; cannot execute genuine CoreMark RTL simulation (use run_femtorv_dhrystone.sh or cite literature_reported)."
exit 1
