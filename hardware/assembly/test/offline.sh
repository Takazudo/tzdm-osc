#!/usr/bin/env bash
# Offline: the frozen interface, the trial placement of both boards with its failing mutations, and the width study.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 ../shared/gen/interface.py --check
python3 trial.py --mutate
python3 width_study.py --check
