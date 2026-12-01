#!/usr/bin/env bash
# Run every QA gate locally exactly as CI does (see tools/qa/run_gates.py). Nothing is deployed.
# Usage: tools/qa/run_all.sh [--selftest] [--no-browser]
cd "$(dirname "$0")/../.." && exec python3 -I tools/qa/run_gates.py --out qa-out/public "$@"
