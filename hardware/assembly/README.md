# Assembly

Both boards and the panel together. Digital work on physical hold.

| Path | Purpose |
| --- | --- |
| `trial.py` | Trial placement of every part of both boards against the frozen interface: collisions, depth, room on the core board (`--mutate` proves that faults are rejected) |
| `width_study.py` | Writes `width-study.md`: why 8HP (`--check` compares) |
| `test/offline.sh` | Runs both, and the interface check, without KiCad |

The trial uses the interface positions and a packed placement, not board files. The check of the real boards follows when both are laid out ([issue 5](https://github.com/Takazudo/tzdm-osc/issues/5)).

See the [assembly page](../../doc/src/content/docs/project/assembly/index.mdx).
