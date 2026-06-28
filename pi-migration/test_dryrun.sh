#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
out="$(bash "$HERE/run_dryrun.sh")"
echo "$out"
echo "$out" | grep -q "DRY-RUN GREEN" || { echo "FAIL: pipeline not green"; exit 1; }
echo "test_dryrun OK"
