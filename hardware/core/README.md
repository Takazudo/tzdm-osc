# Core board

Power entry, reference, oscillator chip, pitch summing, pulse width, sync and output shaping, with the seven trimmers on its rear. Digital work on physical hold.

- `cad/tzdm-osc-core.kicad_sch`, its five sheets and `.kicad_pro` come from [`hardware/shared/gen/`](../shared/README.md). Do not edit them.
- Positions of the connectors and spacers come from [`interface.json`](../shared/interface.json). Do not move them.
- The board is not laid out yet ([issue 4](https://github.com/Takazudo/tzdm-osc/issues/4)).
- Put checks that need KiCad in `test/check.sh` and offline checks in `test/offline.sh`; `verification/` finds them there.

See the [core board page](../../doc/src/content/docs/project/core/index.mdx).
