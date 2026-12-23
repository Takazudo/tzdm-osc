#!/usr/bin/env bash
# Offline: the frozen interface, the trial placement, the fit of the three real board files, and the width study.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 ../shared/gen/interface.py --check
python3 trial.py --mutate
python3 fit.py --mutate
python3 width_study.py --check
