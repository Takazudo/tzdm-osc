# Control board and panel

Everything on the panel, and five resistors: SW1 to SW3, RV1 to RV5, J1 to J8, the octave ladder R1 to R5, and the plugs P1 and P2 to the core board. Digital work on physical hold.

- Positions of the panel parts, connectors and spacers come from [`interface.json`](../shared/interface.json). Do not move them.
- `cad/layout.py` is the only source of the rest: panel holes, ladder positions, every track and via. After a change, run `/usr/bin/python3 cad/build.py` (KiCad 10.0.9, trimesh) and `python3 ../../verification/bom_pages.py`, then commit every file they write. `--renders DIR` also writes pictures to look at.
- `cad/panel.py` holds the names on the panel and the signal path of its lines. Positions come from `interface.json`, the look from `hardware/shared/panel/`.
- `cad/*.kicad_sch` and `cad/tzdm-osc-control.kicad_pro` come from [`hardware/shared/gen/`](../shared/README.md). Do not edit them.
- `cad/fab/` holds Gerbers, drill files, the parts list and the placement file for review only. `cad/assembly/` holds the 3D model.
- `test/check.sh` (needs KiCad) covers the rebuild, design rules, nets and copper isolation. `test/offline.sh` (Python standard library) covers the interface, octave order, collisions, fit and routing distances. Both include failing mutations. `python3 test/fit.py --report` prints every value.

See the [control board page](../../doc/src/content/docs/project/control/index.mdx) for results and holds.
