#!/usr/bin/env bash
# Runs each test file in its own process, at the same time. Usage: bash scripts/test.sh
cd "$(dirname "$0")/.." || exit 1
PY=.venv/bin/python; [ -x .venv/Scripts/python.exe ] && PY=.venv/Scripts/python.exe
pids=()
for f in tests/test_*.py; do "$PY" -m pytest -q -p no:cacheprovider "$f" & pids+=($!); done
status=0
for p in "${pids[@]}"; do wait "$p" || status=1; done
exit $status
