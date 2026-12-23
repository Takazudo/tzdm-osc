# tzdm-osc

A Eurorack 3U, 8HP voltage-controlled oscillator for Takazudo Modular (tzdm), with a six-position octave switch, exponential FM, pulse-width modulation, sync and four outputs. Two boards sit behind one panel.

**Work in progress on physical hold.** The circuit, its simulation and the shared interface of the two boards are done; the boards are not laid out yet. Nothing is ordered, built or measured, and no oscillator of this design has ever been built. The documentation site <https://tzdm-osc.zudolab.dev> is not live yet.

| Path | Purpose |
| --- | --- |
| [`doc/src/content/docs/`](doc/src/content/docs/project/index.mdx) | Documentation; start with the project page |
| [`hardware/shared/`](hardware/shared/README.md) | The only circuit source, generators, checks, simulation, frozen interface |
| [`hardware/control/`](hardware/control/README.md) | Control board and panel |
| [`hardware/core/`](hardware/core/README.md) | Core board |
| [`hardware/assembly/`](hardware/assembly/README.md) | Both boards together: placement, collisions, width study |
| `circuit/` | [Workflow](circuit/WORKFLOW.md), publication lists, geometry receipts |
| `.claude/skills/component-*/` | Evidence for every part |
| `verification/` | `validate.sh` (offline) and `kicad.sh` (KiCad 10.0.9), as CI runs them |

`pnpm install`, then `pnpm dev` starts the site locally.

It continues the oscillator of the paused [zudo-osc-hole-field](https://github.com/Takazudo/zudo-osc-hole-field) project as a separate module.
