#!/usr/bin/env python3
"""Write every generated core board file from layout.py and routes.json (KiCad's python + trimesh).

    /usr/bin/python3 hardware/core/cad/build.py [--renders DIR]

--renders also writes KiCad pictures to DIR. They are for looking at and are not committed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
CAD = Path(__file__).resolve().parent
sys.path[:0] = [str(CAD), str(CAD.parents[1] / 'shared/gen')]
import pcbnew  # noqa: E402

import board_tools as T  # noqa: E402
import exports as X  # noqa: E402
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402

PCB = CAD / f'{L.VARIANT}.kicad_pcb'
LAYERS = {L.F: pcbnew.F_Cu, L.IN1: pcbnew.In1_Cu, L.IN2: pcbnew.In2_Cu, L.B: pcbnew.B_Cu}


def pour(board, net, layer, inset=L.POUR_INSET, priority=0):
    (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
    z = pcbnew.ZONE(board)
    z.SetLayer(LAYERS[layer])
    z.SetNet(board.FindNet(net))
    z.SetZoneName(f'{net} {layer}')
    z.SetLocalClearance(T.mm(L.CLEARANCE))
    z.SetMinThickness(T.mm(0.2))
    z.SetThermalReliefGap(T.mm(0.25))
    z.SetThermalReliefSpokeWidth(T.mm(0.4))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.AddPolygon(pcbnew.VECTOR_VECTOR2I([T.at(x0 + inset, y0 + inset), T.at(x1 - inset, y0 + inset),
                                         T.at(x1 - inset, y1 - inset), T.at(x0 + inset, y1 - inset)]))
    board.Add(z)


def probe(board, net, x, y):
    """Bare copper disc on the rear. It is part of the net, not a component."""
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_CIRCLE)
    s.SetLayer(pcbnew.B_Cu)
    s.SetFilled(True)
    s.SetWidth(0)
    s.SetCenter(T.at(x, y))
    s.SetEnd(T.at(x + L.PROBE_D / 2, y))
    s.SetHasSolderMask(True)
    s.SetNet(board.FindNet(net))
    board.Add(s)


def draw_board(routes=None):
    routes = routes or json.loads((CAD / 'routes.json').read_text())
    board = T.new_board(L.BOARD_T, L.VARIANT, L.REVISION, 4)
    T.place_parts(board, L.VARIANT, L.positions())
    T.spacer_holes(board, L.SPACERS)
    T.outline(board, L.BOARD_X[0], L.BOARD_Y[0], L.BOARD_X[1], L.BOARD_Y[1])
    for net, layer, width, points in routes['tracks']:
        T.track(board, net, points, LAYERS[layer], width)
    for net, x, y in routes['vias']:
        T.via(board, net, x, y)
    for net, x, y in L.PROBES.values():
        probe(board, net, x, y)
    for net, layer in (('GND', L.F), ('VCC', L.IN1), ('GND', L.IN2), ('GND', L.B)):
        pour(board, net, layer)
    silk(board)
    return board


def silk(board):
    for ref, label in L.TRIMMERS.items():
        T.text(board, label, *L.label_spot(ref))
    for label, (_, x, y) in L.PROBES.items():
        T.text(board, label, x, y + 1.5)
    for value, x, y, size, angle in L.MARKS:
        T.text(board, value, x, y, size=size, thickness=0.15 * size, angle=angle)
    x, y = L.VCO_PIN1
    T.circle(board, pcbnew.B_SilkS, (x, y), 0.5, 0.3)


def write(board, path: Path = PCB) -> None:
    T.save(board, path)


def build() -> None:
    write(draw_board())


def export() -> None:
    drawings, fab = CAD / 'drawings', CAD / 'fab'
    drawings.mkdir(exist_ok=True)
    fab.mkdir(exist_ok=True)
    X.gerbers(PCB, fab / 'gerber')
    X.bom(PCB, fab / f'{L.VARIANT}-bom.csv')
    X.placement(PCB, fab / f'{L.VARIANT}-placement.csv')
    X.check_placement(PCB, fab / f'{L.VARIANT}-bom.csv', fab / f'{L.VARIANT}-placement.csv')
    X.assembly_drawing(PCB, drawings / f'{L.VARIANT}-assembly.svg', f'{L.VARIANT} {L.REVISION}', L.DRAWING_NOTES)
    for name, layer in (('front-copper', L.F), ('inner-1-vcc', L.IN1), ('inner-2-ground', L.IN2), ('rear-copper', L.B)):
        X.layer_svg(PCB, drawings / f'{L.VARIANT}-{name}.svg', f'{layer},Edge.Cuts', mirror=layer == L.B)
    X.layer_svg(PCB, drawings / f'{L.VARIANT}-rear-marks.svg', 'B.Mask,B.Silkscreen,Edge.Cuts', mirror=True)
    boards = [dict(name='core', pcb=PCB, parts=X.parts(PCB), board_t=L.BOARD_T, front_z=L.I.FRONT_Z[L.VARIANT])]
    G.write_glb(CAD / f'assembly/{L.VARIANT}.glb', boards)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--renders', type=Path)
    a = ap.parse_args()
    build()
    export()
    if a.renders:
        a.renders.mkdir(parents=True, exist_ok=True)
        for side, view in (('top', 'front'), ('bottom', 'rear')):
            X.render(PCB, a.renders / f'core-{view}.png', side, 900, 2200)


if __name__ == '__main__':
    main()
