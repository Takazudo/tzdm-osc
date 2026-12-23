#!/usr/bin/env python3
"""Write every generated file of the control board and the panel from layout.py (KiCad's python + trimesh).

    /usr/bin/python3 hardware/control/cad/build.py [--renders DIR]

--renders also writes KiCad pictures to DIR. They are for looking at and are not committed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
CAD = Path(__file__).resolve().parent
sys.path[:0] = [str(CAD), str(CAD.parents[1] / 'shared/gen')]
import pcbnew  # noqa: E402

import board_tools as T  # noqa: E402
import exports as X  # noqa: E402
import interface as I  # noqa: E402
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402

PCB, PANEL = CAD / f'{L.NAME}.kicad_pcb', CAD / f'{L.NAME}-panel.kicad_pcb'
LAYERS = {L.F: pcbnew.F_Cu, L.B: pcbnew.B_Cu}


def draw_board():
    board = T.new_board(I.BOARD_T, L.NAME, L.REVISION)
    T.place_parts(board, L.NAME, L.positions())
    (x0, x1), (y0, y1) = I.BOARD_X, I.BOARD_Y
    T.outline(board, x0, y0, x1, y1)
    T.spacer_holes(board, I.SPACERS)
    tracks, vias = L.copper()
    for net, layer, width, points in tracks:
        T.track(board, net, points, LAYERS[layer], width)
    for net, x, y in vias:
        T.via(board, net, x, y)
    T.gnd_pour(board, x0 + L.POUR_INSET, y0 + L.POUR_INSET, x1 - L.POUR_INSET, y1 - L.POUR_INSET)
    silk(board)
    return board


def silk(board):
    """Names of the controls and jacks on the rear, where they are soldered."""
    spec = T.spec
    label = lambda value, x, y, **kw: T.text(board, value, x, y, **kw)
    label(f'{L.NAME} {L.REVISION}', 28.2, 11.2, size=1.2, thickness=0.18)
    label('UP', 38.0, 14.2)
    for wing in (-0.7, 0.7):
        T.line(board, pcbnew.B_SilkS, (38.0, 12.0), (38.0 + wing, 13.0))
    label('SW1 OCT', 12.6, 15.9)
    for ref, (name, *_) in spec.POTS.items():
        x, y, _ = I.PANEL_PARTS[ref]
        label(f'{ref} {name}', x, y + (4.4 if ref != 'RV2' else 4.0))
    label('SW2 RANGE', 20.15, 43.7)
    label('LFO', 22.9, 50.94)
    label('SW3 SYNC', 20.15, 63.4)
    label('HARD', 17.0, 65.86)
    label('COM', 17.0, 68.4)
    label('SOFT', 17.0, 70.94)
    for ref, (name, _) in spec.JACKS.items():
        x, y, _ = I.PANEL_PARTS[ref]
        label(f'{ref} {name}', x, y + 1.0)
    for ref, (x, y, _) in I.CONNECTORS.items():
        label(ref, x - 3.0, y + 2.54)
        label('1', x - 3.0, y)
    for ref, (x, y, rot) in L.LADDER.items():
        label(ref, x + (0 if ref != 'R4' else 2.0), y - (2.3 if ref != 'R4' else 0), size=1.0)


def slot(board, ref, x, y, length, width, value):
    """Unplated horizontal slot."""
    T.npth(board, ref, x, y, width, value)
    fp = next(f for f in board.GetFootprints() if f.GetReference() == ref)
    fp.SetFPID(pcbnew.LIB_ID('panel', f'NPTH_Slot_{length:.2f}x{width:.2f}'))
    for pad in fp.Pads():
        size = pcbnew.VECTOR2I(T.mm(length), T.mm(width))
        pad.SetShape(pcbnew.PAD_SHAPE_OVAL)
        pad.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        pad.SetSize(size)
        pad.SetDrillSize(size)


def draw_panel():
    panel = T.new_board(I.PANEL_T, 'tzdm-osc panel', L.REVISION)
    T.outline(panel, 0, 0, I.PANEL_W, I.PANEL_H)
    for ref, (x, y, d) in L.bores().items():
        T.npth(panel, f'B_{ref}', x, y, d, ref)
    slot(panel, 'K_SW1', *L.KEY_SLOT, 'SW1 key')
    for ref, (x, y) in I.FIX.items():
        T.npth(panel, ref, x, y, I.FIX_D, 'M3')
    return panel


def write(board, path: Path = PCB) -> None:
    T.save(board, path, T.INTERLOCKED_JACKS)


def build() -> None:
    write(draw_board())
    T.panel_project(PANEL.with_suffix('.kicad_pro'))
    T.save(draw_panel(), PANEL, None)


def export() -> None:
    drawings, fab = CAD / 'drawings', CAD / 'fab'
    drawings.mkdir(exist_ok=True)
    fab.mkdir(exist_ok=True)
    X.gerbers(PCB, fab / 'gerber')
    X.gerbers(PANEL, fab / 'panel-gerber')
    X.bom(PCB, fab / f'{L.NAME}-bom.csv')
    X.placement(PCB, fab / f'{L.NAME}-placement.csv')
    X.assembly_drawing(PCB, drawings / f'{L.NAME}-assembly.svg', f'{L.NAME} {L.REVISION}, draft for review, physical hold',
                       ['Order: R1 to R5; then P1 and P2, soldered from the front; then the panel parts,',
                        'bolted to the panel first and soldered from the rear. Fill the 1.5 mm at SW1 with a shim.'])
    X.layer_svg(PCB, drawings / 'board-front-copper.svg', 'F.Cu,Edge.Cuts')
    X.layer_svg(PCB, drawings / 'board-rear-copper.svg', 'B.Cu,Edge.Cuts', mirror=True)
    X.layer_svg(PANEL, drawings / 'panel-front.svg', 'F.Cu,F.Mask,Edge.Cuts')
    G.write_glb(CAD / f'assembly/{L.NAME}-assembly.glb',
                [dict(name='control', pcb=PCB, parts=X.parts(PCB), board_t=I.BOARD_T, front_z=I.CONTROL_FRONT)], PANEL, I.PANEL_T)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--renders', type=Path)
    a = ap.parse_args()
    build()
    export()
    if a.renders:
        a.renders.mkdir(parents=True, exist_ok=True)
        for pcb, name in ((PCB, 'board'), (PANEL, 'panel')):
            for side, view in (('top', 'front'), ('bottom', 'rear')):
                X.render(pcb, a.renders / f'{name}-{view}.png', side, 800, 1900)


if __name__ == '__main__':
    main()
