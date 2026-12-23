# Core board

Power entry, reference, oscillator chip, pitch summing, pulse width, sync and output shaping, with the seven trimmers on its rear. Digital work on physical hold.

- `cad/tzdm-osc-core.kicad_sch`, its five sheets and `.kicad_pro` come from [`hardware/shared/gen/`](../shared/README.md). Do not edit them.
- Positions of the connectors and spacers come from [`interface.json`](../shared/interface.json). Do not move them.
- `cad/layout.py` is the only source of the placement, marks and track rules. `cad/routes.json` holds the tracks: `cad/route.py` makes it with the grid router `cad/route.cpp` (needs `g++`, same input gives the same tracks). Run it after every change of the layout or circuit.
- `cad/build.py` writes the board, drawings, review files and 3D model. Run it with KiCad's Python after `route.py`. Do not edit its output.
- `test/check.sh` rebuilds everything and runs KiCad's checks. `test/offline.sh` checks fit, distances and returns from the board file; `test/fit.py --report` rewrites `fit-report.md`.
- The probe pads are copper discs drawn by `build.py`, not parts, so they are not in the schematic or the parts list.

See the [core board page](../../doc/src/content/docs/project/core/index.mdx).
