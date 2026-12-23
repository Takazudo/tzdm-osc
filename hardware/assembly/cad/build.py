#!/usr/bin/env python3
"""Write the 3D model of the whole module from the real board files (KiCad's python + trimesh).

    /usr/bin/python3 hardware/assembly/cad/build.py [--check]
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
HARDWARE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HARDWARE / 'shared/gen'))
import exports as X  # noqa: E402
import interface as I  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402

OUT = HARDWARE / 'assembly/cad/tzdm-osc-assembly.glb'
PCB = {b: HARDWARE / f'{I.SHORT[b]}/cad/{b}.kicad_pcb' for b in (spec.CONTROL, spec.CORE)}
PANEL = HARDWARE / f'control/cad/{spec.CONTROL}-panel.kicad_pcb'


def write(out: Path) -> None:
    boards = [dict(name=I.SHORT[b], pcb=pcb, parts=X.parts(pcb), board_t=I.BOARD_T, front_z=I.FRONT_Z[b]) for b, pcb in PCB.items()]
    G.write_glb(out, boards, PANEL, I.PANEL_T, I.spacer_features())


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
