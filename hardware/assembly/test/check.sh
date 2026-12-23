#!/usr/bin/env bash
# Module check that needs KiCad 10.0.9. PYTHON must import numpy and trimesh.
set -euo pipefail
"${PYTHON:-/usr/bin/python3}" "$(dirname "$0")/../cad/build.py" --check
