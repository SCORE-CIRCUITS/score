#!/usr/bin/env bash
# Cheshire IHP130 is a literature_reported reference target in SCORE (not locally simulated in Verilator).
set -euo pipefail
echo "Error: Cheshire IHP130 is archived as literature_reported in datasets/; no local Verilator simulation runner is implemented." >&2
exit 1
