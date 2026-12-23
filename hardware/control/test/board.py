#!/usr/bin/env python3
"""Control board checks with KiCad: rebuild, design rules, nets, copper isolation and failing mutations.

    /usr/bin/python3 hardware/control/test/board.py
"""
from __future__ import annotations

import filecmp
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]
NAME = 'tzdm-osc-control'
SOURCES = {'layout.py', 'panel.py', 'build.py', 'fp-lib-table', 'sym-lib-table', 'connectors.kicad_sch', 'panel.kicad_sch', f'{NAME}.kicad_pro', f'{NAME}.kicad_sch'}


def tree(cad: Path) -> set[str]:
    return {f.relative_to(cad).as_posix() for f in cad.rglob('*') if f.is_file() and f.suffix not in ('.pyc', '.kicad_prl', '.lck')}


def main() -> int:
    committed = REPO / 'hardware/control/cad'
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(REPO / 'hardware', Path(d) / 'hardware')
        cad = Path(d) / 'hardware/control/cad'
        for name in tree(cad) - SOURCES:
            (cad / name).unlink()
        sys.path[:0] = [str(cad), str(cad.parent / 'test')]
        import build as B
        import copper
        import verify
        T, L, I = B.T, B.L, B.I

        B.build()
        B.export()
        if tree(cad) != tree(committed):
            raise SystemExit(f'FAIL generated files differ: {sorted(tree(cad) ^ tree(committed))}')
        _, changed, errors = filecmp.cmpfiles(cad, committed, sorted(tree(cad)), shallow=False)
        if changed or errors:
            raise SystemExit(f'FAIL rebuild differs from the committed files: {changed + errors}')
        print(f'PASS rebuild: {len(tree(cad) - SOURCES)} generated files are identical, with the assembly model and part lists')

        nets = T.spec.nets(NAME)

        def findings():
            return ([f'rules: {f}' for f in T.drc(B.PCB)] + [f'circuit: {f}' for f in verify.check_nets(NAME, T.pad_nets(B.PCB))]
                    + copper.check(B.PCB, nets))
        bad = findings() + T.drc(B.PANEL, parity=False)
        if bad:
            raise SystemExit('FAIL\n  ' + '\n  '.join(bad))
        print('PASS design rules with schematic parity: 0 violations, 0 unconnected on board and panel; pad nets pass the circuit rules')
        print(f'PASS copper traced without net names: {len(set(nets.values()) - {None})} separate nets, every open pin alone, ground poured on both sides')

        front, rear = B.LAYERS[L.F], B.LAYERS[L.B]

        def drop(net):
            def change(pcb):
                for t in list(pcb.GetTracks()):
                    if t.GetNetname() == net:
                        pcb.Delete(t)
            return change

        def bridge(pcb):    # drawn on net SAW, so only its copper tells
            (x, y), (x2, y2) = ((I.PANEL_PARTS[r][0], I.PANEL_PARTS[r][1] + 4.92) for r in ('J7', 'J8'))
            T.track(pcb, 'SAW', [(x, y), (x2, y2)], front)

        def dummy(pcb):     # open terminals 8 and 9 of the octave switch
            x, y, _ = I.PANEL_PARTS['SW1']
            T.track(pcb, 'REF5', [(x - 2.5, y - 9.15), (x, y - 9.15)], rear)

        def swap(pcb):      # two octave positions exchanged on the pads and on their tracks
            pads = {p.GetNumber(): p for fp in pcb.GetFootprints() if fp.GetReference() == 'SW1' for p in fp.Pads()}
            a, b = pads['3'].GetNet(), pads['4'].GetNet()
            pads['3'].SetNet(b)
            pads['4'].SetNet(a)

        def no_ground(pcb):
            for z in list(pcb.Zones()):
                pcb.Delete(z)

        faults = {'a bridge from SAW to PUL': (bridge, 'copper: PUL'), 'a missing pitch track': (drop('PITCH_IN'), 'copper: PITCH_IN'),
                  'a missing reference return': (drop('REF_RTN'), 'copper: REF_RTN'), 'a connected dummy terminal': (dummy, 'copper: unconnected SW1.8'),
                  'two octave positions exchanged': (swap, 'octave switch: no single ladder resistor'), 'missing ground copper': (no_ground, 'copper: the ground pour on F.Cu')}
        for label, (change, want) in faults.items():
            pcb = B.draw_board()
            change(pcb)
            B.write(pcb)
            found = findings()
            seen, rules = [f for f in found if want in f], [f for f in found if f.startswith('rules')]
            if not seen or not rules:
                raise SystemExit(f'FAIL accepts {label}: {found}')
            print(f'PASS rejects {label}: {seen[0]}; design rules report {len(rules)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
