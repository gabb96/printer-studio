#!/bin/bash
# Double-click to run Printer Studio on macOS (pass --demo for simulation).
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
exec .venv/bin/python run.py "$@"
