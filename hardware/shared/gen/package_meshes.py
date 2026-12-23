#!/usr/bin/env python3
"""Display meshes for packages that tzdm-ao does not have, from the KiCad official 3D library (tag 10.0.9).

    /usr/bin/python3 package_meshes.py      # fetch (pinned), convert, write lib/packages/*.glb; then run library.py

After tzdm-ao@ba6106f hardware/shared/gen/package_meshes.py. kicad-cli tessellates each STEP file on a temporary board with
one footprint; the result is moved to the footprint frame (x and z = KiCad x and y, y = height above the mounting face, mm).
They are generic package models for display: they do not prove the fitted part.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LIBDIR = HERE.parent / 'lib'
CACHE = ROOT / '.circuit-cache/kicad-packages3d-10.0.9'
TAG = '10.0.9'
URL = 'https://gitlab.com/kicad/libraries/kicad-packages3D/-/raw/{tag}/{path}'
# footprint: (library path, STEP SHA-256, note)
PACKAGES = {
    'SOIC-16_3.9x9.9mm_P1.27mm': ('Package_SO.3dshapes/SOIC-16_3.9x9.9mm_P1.27mm.step', 'd5eeddb4c0b304dc61950919b126fc61d7586abd5f16ab71a2a79759ec6498bf', 'generic SOIC-16'),
    'SOIC-8_3.9x4.9mm_P1.27mm': ('Package_SO.3dshapes/SOIC-8_3.9x4.9mm_P1.27mm.step', '07f46cff378d30e6c27dfd5a03092c795323f86d91c71fc7e743f4f418dc553a', 'generic SOIC-8'),
    'TSSOP-16_4.4x5mm_P0.65mm': ('Package_SO.3dshapes/TSSOP-16_4.4x5mm_P0.65mm.step', '6ad5e98224d02a427d9a6b929a28dbc158b9925fba5adec12db05079f1016948', 'generic TSSOP-16'),
    'SOT-363_SC-70-6': ('Package_TO_SOT_SMD.3dshapes/SOT-363_SC-70-6.step', '045cc95e18ee7a13d1623c3ce6604fc833049bdb4f952f68c26e3c5767d122e4', 'generic SOT-363'),
}
BOARD_T = 0.8
SEAT = 0.085      # kicad-cli seats a model this far above the bare board body (outer copper and mask)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch(path: str, want: str) -> Path:
    target = CACHE / path
    if target.exists():
        data = target.read_bytes()
    else:
        request = urllib.request.Request(URL.format(tag=TAG, path=path), headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(request, timeout=60).read()
    if (got := sha(data)) != want:
        raise SystemExit(f'{path}: sha256 {got} differs from the pinned {want}')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def convert(footprint: str, step: Path) -> bytes:
    import numpy as np
    import trimesh
    text = (LIBDIR / f'tzdm-osc.pretty/{footprint}.kicad_mod').read_text()
    text = re.sub(r'\n\s*\(model .*?\n\s*\)\s*(?=\n\))', '', text, flags=re.S)
    text = text.rstrip()[:-1] + f'(model "{step}" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0))))'
    text = re.sub(r'\(layer "F\.Cu"\)', '(layer "F.Cu") (at 0 0)', text.replace('(footprint "', '(footprint "tzdm-osc:', 1), count=1)
    with tempfile.TemporaryDirectory() as d:
        pcb = Path(d) / 'p.kicad_pcb'
        pcb.write_text(f'(kicad_pcb (version 20260206) (generator "package_meshes") (general (thickness {BOARD_T})) (paper "A4")\n'
                       f' (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))\n {text}\n'
                       ' (gr_rect (start -8 -8) (end 8 8) (layer "Edge.Cuts") (stroke (width 0.1) (type solid))))\n')

        def scene(name, flag):
            subprocess.run(['kicad-cli', 'pcb', 'export', 'glb', '-f', flag, '-o', f'{d}/{name}.glb', str(pcb)], check=True, capture_output=True)
            return trimesh.load(f'{d}/{name}.glb', force='scene')
        top, model = scene('board', '--board-only').bounds[1][1], scene('model', '--no-board-body')
    pieces = []
    for part in model.dump():
        mesh = trimesh.Trimesh(vertices=part.vertices, faces=part.faces, process=False)
        colour = np.array(getattr(part.visual.material, 'main_color', (200, 200, 200, 255)), dtype=float)
        mesh.visual.vertex_colors = np.tile(np.round(colour).astype(np.uint8), (len(mesh.vertices), 1))
        pieces.append(mesh)
    mesh = trimesh.util.concatenate(pieces)
    mesh.vertices = np.round((mesh.vertices - [0, top, 0]) * 1000 - [0, SEAT, 0], 4)
    if abs(low := float(mesh.bounds[0][1])) > 0.002:
        raise SystemExit(f'{footprint}: lowest point {low:.4f} mm above the mounting face')
    return mesh.export(file_type='glb')


def main() -> int:
    for footprint, (path, want, _) in PACKAGES.items():
        data = convert(footprint, fetch(path, want))
        (LIBDIR / f'packages/{footprint}.glb').write_bytes(data)
        print(footprint, len(data), 'bytes')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
