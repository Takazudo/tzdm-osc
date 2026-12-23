#!/usr/bin/env python3
"""Write the 3D model of the whole module from the real board files (KiCad's python + trimesh).

    /usr/bin/python3 hardware/assembly/cad/build.py [--check]
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile

import trimesh

sys.dont_write_bytecode = True
HARDWARE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(HARDWARE / folder) for folder in ('shared/gen', 'shared/panel', 'control/cad')]
import board_tools as T  # noqa: E402
import exports as X  # noqa: E402
import interface as I  # noqa: E402
import model_geometry as G  # noqa: E402
import panel_art as A  # noqa: E402
from panel import PANEL as FACE  # noqa: E402
import spec  # noqa: E402

OUT = HARDWARE / 'assembly/cad/tzdm-osc-assembly.glb'
PCB = {b: HARDWARE / f'{I.SHORT[b]}/cad/{b}.kicad_pcb' for b in (spec.CONTROL, spec.CORE)}


def write(out: Path) -> None:
    boards = [dict(name=I.SHORT[b], pcb=pcb, parts=X.parts(pcb), board_t=I.BOARD_T, front_z=I.FRONT_Z[b]) for b, pcb in PCB.items()]
    # Part positions of the board files include the drawing origin; the interface does not.
    spacers = [dict(f, shape=(f['shape'][0], f['shape'][1] + T.ORIGIN[0], f['shape'][2] + T.ORIGIN[1], f['shape'][3])) for f in I.spacer_features()]
    G.write_glb(out, boards, A.meshes(FACE, 0.0), I.PANEL_T, spacers,
                nuts={f'{I.SHORT[spec.CONTROL]}.{ref}': rgb for ref, rgb in A.nut_colours(FACE).items()})
    x, _, y = trimesh.load(str(out), force='scene').extents * 1000
    if x > I.PANEL_W + 0.01 or y > I.PANEL_H + 0.01:
        raise SystemExit(f'FAIL the model is {x:.1f} x {y:.1f} mm, larger than the panel')


def main() -> int:
    if sys.argv[1:] != ['--check']:
        write(OUT)
        return 0
    with tempfile.TemporaryDirectory() as d:
        write(Path(d) / OUT.name)
        if (Path(d) / OUT.name).read_bytes() != OUT.read_bytes():
            print(f'FAIL {OUT.name} differs from the board files; run {Path(__file__).name}')
            return 1
    print(f'PASS {OUT.name} matches both board files and the panel')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
