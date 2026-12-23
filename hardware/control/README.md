# Control board and panel

Everything on the panel, and five resistors: SW1 to SW3, RV1 to RV5, J1 to J8, the octave ladder R1 to R5, and the plugs P1 and P2 to the core board. Digital work on physical hold.

- `cad/tzdm-osc-control.kicad_sch` and `.kicad_pro` come from [`hardware/shared/gen/`](../shared/README.md). Do not edit them.
- Positions of the panel parts, connectors and spacers come from [`interface.json`](../shared/interface.json). Do not move them.
- The board and the panel are not laid out yet ([issue 3](https://github.com/Takazudo/tzdm-osc/issues/3)).
- Put checks that need KiCad in `test/check.sh` and offline checks in `test/offline.sh`; `verification/` finds them there.

See the [control board page](../../doc/src/content/docs/project/control/index.mdx).
