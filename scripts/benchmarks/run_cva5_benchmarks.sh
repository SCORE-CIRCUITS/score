#!/usr/bin/env bash
# CVA5 is a literature_calibrated reference target in SCORE (not locally simulated in Verilator).
set -euo pipefail
echo "Error: CVA5 is archived as literature_calibrated in datasets/cva5/; no local Verilator simulation runner is implemented." >&2
exit 1
