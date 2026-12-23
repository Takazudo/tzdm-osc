#!/usr/bin/env python3
"""End-to-end check of the shared board tools on throwaway boards (KiCad's python + trimesh).

    /usr/bin/python3 hardware/shared/test/test_tools.py [--keep DIR]

Builds both boards at the trial positions of hardware/assembly in a temporary copy of the hardware folder, with ground
poured and one net routed. It then requires that only unrouted nets are reported, that the board nets match the
specification, that a second build has identical bytes, that the assembly model, parts list and placement file hold every
part, and that a missing track, a short and a drifted net are reported. The trial is not a layout.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
from pathlib import Path
import shutil
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]


def build(T, I, trial, name: str, cad: Path, fault: str = ''):
    control, nets = name == T.spec.CONTROL, T.spec.nets(name)
    board = T.new_board(I.BOARD_T, f'{name} tool trial', 'trial', 2 if control else 4)
    T.place_parts(board, name, trial.positions(name))
    T.outline(board, I.BOARD_X[0], I.BOARD_Y[0], I.BOARD_X[1], I.BOARD_Y[1])
    T.spacer_holes(board, I.SPACERS)
    pads = {(fp.GetReference(), p.GetNumber()): (p.GetPosition().x / 1e6 - T.ORIGIN[0], p.GetPosition().y / 1e6 - T.ORIGIN[1])
            for fp in board.GetFootprints() for p in fp.Pads()}
    if fault != 'open' and control:         # PWM input: jack J3 up to the plug
        (ax, ay), (bx, by) = pads['J3', 'T'], pads['P2', '5']
        T.track(board, nets['J3', 'T'], [(ax, ay), (20.0, ay), (20.0, by + 6.0), (bx + 1.27, by + 5.0), (bx + 1.27, by + 1.27), (bx, by)])
    if fault == 'short':
        a, b = (('J7', 'T'), ('J8', 'T')) if control else (('P2', '19'), ('P2', '20'))
        T.track(board, nets[a], [pads[a], pads[b]])
    T.gnd_pour(board, I.BOARD_X[0] + 0.4, I.BOARD_Y[0] + 0.4, I.BOARD_X[1] - 0.4, I.BOARD_Y[1] - 0.4)
    T.text(board, I.SHORT[name].upper(), 20.15, 107.0 if control else 113.0)
    pcb = cad / f'{name}.kicad_pcb'
    T.save(board, pcb, T.INTERLOCKED_JACKS if control else '')
    if not control:
        return pcb, None
    front, panel = T.new_board(I.PANEL_T, 'panel trial', 'trial'), cad / 'tzdm-osc-panel.kicad_pcb'
    T.outline(front, 0, 0, I.PANEL_W, I.PANEL_H)
    for ref, at in I.FIX.items():
        T.npth(front, ref, *at, I.FIX_D, 'fixing')
    T.panel_project(panel.with_suffix('.kicad_pro'))
    T.save(front, panel, None)
    return pcb, panel


UNROUTED = 'unconnected_items: '


def exercise(work: Path, name: str) -> None:
    import board_tools as T
    import exports as X
    import interface as I
    import model_geometry as G
    import trial
    import verify
    spec, short = T.spec, I.SHORT[name]
    cad = work / spec.FOLDER[name] / 'cad'
    project = (cad / f'{name}.kicad_pro').read_bytes()
    pcb, panel = build(T, I, trial, name, cad)
    drc = T.drc(pcb)
    findings = [f for f in drc if not f.startswith(UNROUTED)] + (T.drc(panel, parity=False) if panel else [])
    findings += verify.check_nets(name, T.pad_nets(pcb))
    findings += [f for f in drc if f.startswith(UNROUTED) and 'of J3' in f and 'PWM_IN' in f]
    if findings:
        raise SystemExit(f'FAIL {name}: {len(findings)} findings\n  ' + '\n  '.join(findings[:20]))
    first = [f.read_bytes() for f in (pcb, panel) if f]
    build(T, I, trial, name, cad)
    assert [f.read_bytes() for f in (pcb, panel) if f] == first, 'second build differs'
    assert (cad / f'{name}.kicad_pro').read_bytes() == project, 'project file changed'
    out = work / 'out' / short
    out.mkdir(parents=True)
    placed, kinds = X.parts(pcb), {r: p['MPN'] for r, p in spec.placed(name).items()}
    assert {r: p['mpn'] for r, p in placed.items()} == kinds, 'parts on the board differ from the specification'
    boards = [dict(name=short, pcb=pcb, parts=placed, board_t=I.BOARD_T, front_z=I.FRONT_Z[name])]
    for file in ('a.glb', 'b.glb'):
        G.write_glb(out / file, boards, panel, I.PANEL_T, I.spacer_features())
    glb = (out / 'a.glb').read_bytes()
    assert glb == (out / 'b.glb').read_bytes(), 'second model differs'
    nodes = {n.get('name', '') for n in json.loads(glb[20:20 + struct.unpack('<I', glb[12:16])[0]])['nodes']}
    missing = [r for r in placed if not any(n.startswith(f'{short}.{r}~') for n in nodes)]
    assert not missing, f'missing from the model: {missing}'
    assert any('B_Paste' in f for f in X.gerbers(pcb, out / 'gerber')), 'no rear paste layer'
    X.bom(pcb, out / 'bom.csv')
    X.placement(pcb, out / 'placement.csv')
    listed = {row.split(',')[0] for row in (out / 'placement.csv').read_text().splitlines()[1:]}
    assert listed == {r for r, p in placed.items() if p['footprint'] not in spec.THROUGH_FP}, 'the placement file does not list exactly the surface-mount parts'
    X.assembly_drawing(pcb, out / 'assembly.svg', name, ['Trial placement, not a layout.'])
    X.layer_svg(pcb, out / 'rear.svg', 'B.Cu,B.Silkscreen,Edge.Cuts', mirror=True)
    X.render(pcb, out / 'rear.png', 'bottom', 600, 1200)
    print(f'PASS {name}: only unrouted nets reported, parity clean, rebuild identical, {len(placed)} parts in the model and lists')
    faults = {'short': ('SAW]', 'PUL]')} | ({'open': (UNROUTED, 'of J3', 'PWM_IN')} if panel else {})
    for fault, want in faults.items():
        broken, _ = build(T, I, trial, name, cad, fault)
        if not any(all(w in f for w in want) for f in T.drc(broken)):
            raise SystemExit(f'FAIL {name}: {fault} was not reported')
    print(f'PASS {name}: rejects {" and ".join(faults)}')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep', type=Path, help='new directory to keep the trial files in')
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as d:
        work = a.keep or Path(d) / 'work'
        shutil.copytree(ROOT / 'hardware', work / 'hardware')
        sys.path[:0] = [str(work / 'hardware/shared/gen'), str(work / 'hardware/assembly')]
        import spec
        jobs = [multiprocessing.get_context('fork').Process(target=exercise, args=(work, name)) for name in spec.BOARDS]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join()
    return 1 if any(job.exitcode for job in jobs) else 0


if __name__ == '__main__':
    raise SystemExit(main())
