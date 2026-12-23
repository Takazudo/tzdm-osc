# Assembly

Both boards and the panel together. Digital work on physical hold.

| Path | Purpose |
| --- | --- |
| `fit.py` | Fit of the three committed board files: collisions, pin nets, mating depth, spacers, trimmer access, depth (`--mutate` proves that faults are rejected, `--report` writes `fit-report.md`) |
| `cad/build.py` | Writes the 3D model `cad/tzdm-osc-assembly.glb` from the board files with KiCad's Python (`--check` compares). Then run `pnpm viewer:pin` |
| `trial.py` | The collision check itself, and the trial placement behind the frozen interface |
| `width_study.py` | Writes `width-study.md`: why 8HP (`--check` compares) |
| `test/offline.sh` | Runs all checks that need no KiCad |
| `test/check.sh` | Compares the 3D model |

After a change of either board or the panel, run `fit.py --report`, `cad/build.py` and `pnpm viewer:pin`, and commit the results.

See the [assembly page](../../doc/src/content/docs/project/assembly/index.mdx).
