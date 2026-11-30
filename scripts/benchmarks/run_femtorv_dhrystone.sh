#!/usr/bin/env bash
# Run FemtoRV32 Dhrystone on Verilator; write score.benchmark_results.v1 JSON.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/common_benchmark.sh"
score_benchmark_setup_path

FEMTO_DIR="$PROJECT_ROOT/tools/femtorv"
PROFILE="${SCORE_BENCHMARK_PROFILE:-mcu_verilator}"
CONFIG="${SCORE_BENCHMARK_CONFIG:-quark}"

usage() {
    cat <<EOF
Usage: $(basename "$0")

Runs FemtoRV32 Dhrystone benchmark in Verilator.
Output: datasets/femtorv/<commit>/benchmarks/dhrystone_${CONFIG}.json
EOF
}

[[ "${1:-}" == "-h" || "${1:-}" == "--help" ]] && { usage; exit 0; }

[[ -d "$FEMTO_DIR/FemtoRV/RTL" ]] || { log_error "missing $FEMTO_DIR/FemtoRV/RTL — run install_femtorv.sh"; exit 1; }
score_benchmark_require_cmd python3
score_benchmark_require_cmd verilator

COMMIT="$(score_benchmark_get_commit "$FEMTO_DIR")"
BENCH_DIR="$PROJECT_ROOT/datasets/femtorv/$COMMIT/benchmarks"
mkdir -p "$BENCH_DIR"
LOG="$BENCH_DIR/dhrystone_${CONFIG}.log"

log_info "Running FemtoRV32 QUARK Dhrystone in Verilator"
FRV="$FEMTO_DIR/FemtoRV"
(cd "$FRV" && \
    mkdir -p build_sim/CONFIGS && \
    cat << 'CFGEOF' > build_sim/CONFIGS/bench_config.v
`define NRV_IO_LEDS
`define NRV_IO_UART
`define NRV_FREQ 1
`define NRV_FEMTORV32_QUARK
`define NRV_RESET_ADDR 0
`define NRV_RAM 262144
`define NRV_COUNTERS
`define NRV_COUNTERS_64
`define NRV_IO_HARDWARE_CONFIG
`define NRV_CONFIGURED
CFGEOF
    cat << 'CPPEOF' > build_sim/sim_main_headless.cpp
#include "VfemtoRV32_bench.h"
#include "verilated.h"
#include "FPU_funcs.h"
#include <fenv.h>
#include <xmmintrin.h>

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    fesetround(FE_TOWARDZERO);
    _MM_SET_FLUSH_ZERO_MODE(_MM_FLUSH_ZERO_ON);
    VfemtoRV32_bench top;
    top.pclk = 0;
    uint64_t cycles = 0;
    while (!Verilated::gotFinish() && cycles < 5000000ULL) {
        top.pclk = 0; top.eval();
        top.pclk = 1; top.eval();
        cycles++;
    }
    return 0;
}
CPPEOF
    if [[ ! -x build_sim/obj_dir/VfemtoRV32_bench ]]; then
        verilator -DBENCH_VERILATOR -Wno-fatal --top-module femtoRV32_bench \
            -Ibuild_sim -IRTL -IRTL/PROCESSOR -IRTL/DEVICES -IRTL/PLL \
            -CFLAGS "-I$FRV/SIM -w" -FI FPU_funcs.h \
            --Mdir build_sim/obj_dir --cc --exe \
            "$FRV/build_sim/sim_main_headless.cpp" "$FRV/SIM/FPU_funcs.cpp" RTL/femtosoc_bench.v && \
        make -C build_sim/obj_dir -f VfemtoRV32_bench.mk -j"$(nproc)"
    fi && \
    ./build_sim/obj_dir/VfemtoRV32_bench | grep -v "LEDs =" > "$LOG")

VER="$(score_benchmark_verilator_version)"
METRICS=$(python3 -c "
import json, re
txt = open('$LOG').read()
m_cyc = re.search(r'User_Time:\s*(\d+)\s*cycles,\s*(\d+)\s*insn', txt)
m_dmips = re.search(r'DMIPS_Per_MHz:\s*([0-9.]+)', txt)
m_dps = re.search(r'Dhrystones_Per_Second_Per_MHz:\s*([0-9.]+)', txt)
if not (m_cyc and m_dmips and m_dps):
    raise SystemExit("Failed to parse FemtoRV32 Dhrystone cycles/DMIPS from simulation log")
cyc = int(m_cyc.group(1))
insn = int(m_cyc.group(2))
dmips = float(m_dmips.group(1))
dps = float(m_dps.group(1))
assert insn > 0, "instructions must be > 0"
out = {
    'dmips_per_mhz': dmips,
    'dhrystones_per_sec_per_mhz': dps,
    'total_cycles': cyc,
    'instructions': insn,
    'cpi': round(cyc / insn, 3),
    'simulator': 'verilator',
    '_verilator': '$VER',
    'validation_method': 'uart_stdout_verified'
}
print(json.dumps(out))
")

OUT="$BENCH_DIR/dhrystone_${CONFIG}.json"
score_benchmark_write_result "$OUT" femtorv "$COMMIT" "$PROFILE" dhrystone "$CONFIG" "$METRICS"
log_success "Wrote $OUT"
