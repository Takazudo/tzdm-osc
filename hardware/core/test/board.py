#!/usr/bin/env python3
"""Core board checks with KiCad: rebuild, design rules, nets, model and failing mutations.

    /usr/bin/python3 hardware/core/test/board.py
"""
from __future__ import annotations

import filecmp
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]


def tree(cad: Path) -> set[str]:
    return {f.relative_to(cad).as_posix() for f in cad.rglob('*') if f.is_file() and f.suffix not in ('.pyc', '.kicad_prl', '.lck')}


def main() -> int:
    committed = REPO / 'hardware/core/cad'
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(REPO / 'hardware', Path(d) / 'hardware')
        cad = Path(d) / 'hardware/core/cad'
        shutil.rmtree(cad / 'fab')
        shutil.rmtree(cad / 'drawings')
        shutil.rmtree(cad / 'assembly')
        for suffix in ('.kicad_pcb', '.kicad_dru'):
            (cad / f'tzdm-osc-core{suffix}').unlink()
        sys.path[:0] = [str(cad), str(cad.parent / 'test')]
        import build as B
        import fit
        import route
        import verify
        T, L = B.T, B.L

        if json.loads(route.OUT.read_text())['input_sha256'] != route.digest():
            raise SystemExit('FAIL routes.json was made from another layout; run route.py')
        B.build()
        B.export()
        if tree(cad) != tree(committed):
            raise SystemExit(f'FAIL generated files differ: {sorted(tree(cad) ^ tree(committed))}')
        _, changed, errors = filecmp.cmpfiles(cad, committed, sorted(tree(cad)), shallow=False)
        if changed or errors:
            raise SystemExit(f'FAIL rebuild differs from the committed files: {changed + errors}')
        print(f'PASS rebuild: all {len(tree(cad))} files are identical')

        glb = (cad / f'assembly/{L.VARIANT}.glb').read_bytes()
        nodes = {n.get('name', '') for n in json.loads(glb[20:20 + struct.unpack('<I', glb[12:16])[0]])['nodes']}
        missing = [r for r in L.positions() if not any(n.startswith(f'core.{r}~') for n in nodes)]
        missing += [n for n in ('idc-socket', 'cable-bend') if not any(n in name for name in nodes)]
        findings = [f'missing from the model: {missing}'] if missing else []
        gerbers = {f.name.rsplit('-', 1)[-1].split('.')[0] for f in (cad / 'fab/gerber').iterdir()}
        if not {'F_Cu', 'In1_Cu', 'In2_Cu', 'B_Cu'} <= gerbers:
            findings.append(f'copper layers missing from the Gerbers: {sorted(gerbers)}')
        findings += T.drc(B.PCB) + verify.check_nets(L.VARIANT, T.pad_nets(B.PCB))
        if findings:
            raise SystemExit('FAIL\n  ' + '\n  '.join(findings))
        print('PASS design rules with schematic parity: 0 violations, 0 unconnected; pad nets pass the circuit rules; model complete')

        good = json.loads(route.OUT.read_text())

        def without(net):
            return dict(good, tracks=[t for t in good['tracks'] if t[0] != net])

        def pads(ref, name):
            return list(fit.middle(fit.pads(fit.read(committed / f'{L.VARIANT}.kicad_pcb'), ref)[name]))

        def bridge(ref, a, b):
            net = T.spec.nets(L.VARIANT)[ref, a]
            return dict(good, tracks=good['tracks'] + [[net, L.B, 0.25, [pads(ref, a), pads(ref, b)]]])

        def far_part(board):
            board.FindFootprintByReference('C201').SetPosition(T.at(20.0, 16.0))

        def no_plane(board):
            for z in list(board.Zones()):
                if z.GetNetname() == 'VCC':
                    board.Delete(z)

        def wrong_net(board):
            for pad in board.FindFootprintByReference('R103').Pads():
                if pad.GetNumber() == '1':
                    pad.SetNet(board.FindNet('GND'))
        same = lambda board: None
        faults = {
            'the TIMING track missing': (without('/vco/TIMING'), same, ('unconnected_items', 'TIMING')),
            'pins 14 and 15 of U1 bridged': (bridge('U1', '14', '15'), same, ('shorting_items', 'SUM')),
            'the VCC plane missing': (good, no_plane, ('unconnected_items', 'VCC')),
            'a pad on another net than the schematic': (good, wrong_net, ('schematic_parity', 'R103')),
            'a moved part': (good, far_part, ('unconnected_items', 'C201')),
        }
        for label, (routes, change, want) in faults.items():
            board = B.draw_board(routes)
            change(board)
            B.write(board)
            seen = [f for f in T.drc(B.PCB) if all(w in f for w in want)]
            if not seen:
                raise SystemExit(f'FAIL accepts {label}')
            print(f'PASS rejects {label}: {seen[0][:120]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
