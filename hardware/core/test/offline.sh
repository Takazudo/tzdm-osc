#!/usr/bin/env bash
# Core board checks that need only the Python standard library.
set -euo pipefail
python3 "$(dirname "$0")/fit.py" --mutate
