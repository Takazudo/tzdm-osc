#!/usr/bin/env python3
"""Fit of the whole module from the three committed board files: both boards, panel, connectors, spacers, cable. Standard library only.

    python3 hardware/assembly/fit.py [--mutate] [--report]

Positions, sides, pin nets and holes are read back from the .kicad_pcb files. Heights come from drawings, maximum part
heights and project trial values, so this is a calculation and not fit proof. --report writes fit-report.md.
"""
from __future__ import annotations

import copy
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'shared/gen')]
import interface as I  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402
import trial  # noqa: E402
from core import child, children, parse  # noqa: E402

REPORT = HERE / 'fit-report.md'
ORIGIN = 100.0              # board_tools.ORIGIN, which needs pcbnew to import
FILES = {**{b: HERE.parent / f'{s}/cad/{b}.kicad_pcb' for b, s in I.SHORT.items()}, 'panel': HERE.parent / f'control/cad/{spec.CONTROL}-panel.kicad_pcb'}
PIN_TOL, SOCKET_TOL = 0.20, 0.15    # printed on the drawings of plug and socket
PIN_REACH_MIN = 4.0                 # trial: shortest pin in the socket, as in trial.py
SCREW = 6.0                         # trial: M3 x 6, one from each side of a spacer
SCREW_GRIP_MIN = 3.0                # trial: one thread diameter of engagement
DRIVER, HANDLE = 3.0, 8.0           # trial: screwdriver shaft beside parts, handle beside the mated cable
P, TRIM_TOP = G.P, G.HEIGHTS[spec.TRIM_FP]


def read(path: Path) -> dict:
    tree = parse(path.read_text())
    net = lambda pad: (child(pad, 'net') or [''])[-1]
    parts, holes = {}, {}
    for fp in children(tree, 'footprint'):
        ref = next(p[2] for p in children(fp, 'property') if p[1] == 'Reference')
        at = [float(v) for v in child(fp, 'at')[1:]] + [0.0]
        x, y, name = round(at[0] - ORIGIN, 4), round(at[1] - ORIGIN, 4), fp[1].split(':')[-1]
        if name in G.KIND or name in G.HEIGHTS:
            parts[ref] = dict(ref=ref, x=x, y=y, rot=at[2], rear=child(fp, 'layer')[1] == 'B.Cu', footprint=name,
                              nets={p[1]: spec.plain(net(p)) for p in children(fp, 'pad') if p[1]})
        else:
            holes[ref] = (x, y, max(float(v) for v in child(children(fp, 'pad')[0], 'drill')[1:] if v != 'oval'))
    edge = [float(v) - ORIGIN for s in children(tree, 'gr_line') if child(s, 'layer')[1] == 'Edge.Cuts' for k in ('start', 'end') for v in child(s, k)[1:3]]
    xs, ys = edge[::2], edge[1::2]
    return dict(parts=parts, holes=holes, outline=(min(xs), min(ys), max(xs), max(ys)), thickness=float(child(child(tree, 'general'), 'thickness')[1]))


def check(d: dict) -> tuple[list[str], list[tuple[str, str, str]]]:
    control, core, panel = d[spec.CONTROL], d[spec.CORE], d['panel']
    issues, rows = [], []

    def need(name, value, limit, least=True, unit='mm'):
        rows.append((name, f'{value:.2f} {unit}', f'{"at least" if least else "at most"} {limit:g} {unit}'))
        if (value < limit - 1e-6) if least else (value > limit + 1e-6):
            issues.append(f'{name}: {value:.3f} {unit}')

    # Collisions of the real boards, for both panel thicknesses
    placed = {spec.CONTROL: control['parts'], spec.CORE: core['parts']}
    found = dict.fromkeys(i for t in I.PANEL_THICKNESSES for i in trial.check(placed, panel_t=t))
    issues += found
    rows.append((f'collisions of {sum(map(len, placed.values()))} parts, spacers and mated cable', str(len(found)), 'none'))

    # Pins, net by net, from the pads of both files
    met = 0
    for ref in spec.CONNECTORS:
        a, b = control['parts'][ref], core['parts'][ref]
        pa, pb = trial.pad_shapes(a), trial.pad_shapes(b)
        centre = lambda s: s[1:3] if s[0] == 'circle' else ((s[1] + s[3]) / 2, (s[2] + s[4]) / 2)
        for pin in sorted(set(pa) | set(pb), key=int):
            if pin not in pa or pin not in pb or math.dist(centre(pa[pin]), centre(pb[pin])) > 1e-3:
                issues.append(f'pins: {ref}.{pin} has no partner')
            elif not a['nets'][pin] or a['nets'][pin] != b['nets'][pin]:
                issues.append(f'pins: {ref}.{pin} is {a["nets"][pin]} on the control board and {b["nets"][pin]} on the core board')
            else:
                met += 1
    rows.append(('connector pins that meet a pin with the same net', str(met), str(sum(map(len, spec.CONNECTORS.values())))))

    # Connector height against the spacer
    gap = P['spacer']['length']
    stack = P['plug']['insulator'] + P['socket']['body_depth']
    reach = P['plug']['insulator'] + P['plug']['pin_above'] - (gap - P['socket']['body_depth'])
    need('connector height minus spacer length, nominal', abs(stack - gap), 0.05, False)
    need('connector height minus spacer length, tallest socket', stack + SOCKET_TOL - gap, 0.2, False)
    need('pin inside the socket, shortest pin and socket', reach - PIN_TOL - SOCKET_TOL, PIN_REACH_MIN)
    need('pin tip to the core board, longest pin', P['socket']['body_depth'] - reach - PIN_TOL - SOCKET_TOL, 0.5)

    # Spacers and screws
    want = {k: (*v, P['spacer']['hole_d']) for k, v in I.SPACERS.items()}
    for name, board in (('control', control), ('core', core)):
        if {k: v for k, v in board['holes'].items() if k in want} != want:
            issues.append(f'spacers: holes of the {name} board differ from the interface')
    grip = SCREW - I.BOARD_T
    need('M3 x 6 screw inside the spacer', grip, SCREW_GRIP_MIN)
    need('room between the two screws in a spacer', gap - 2 * grip, 0.5)

    # Panel over the boards
    for ref, part in control['parts'].items():
        if part['footprint'] in spec.FRONT_FP:
            hole = panel['holes'].get(f'B_{ref}')
            if hole is None or math.dist(hole[:2], (part['x'], part['y'])) > 0.01:
                issues.append(f'panel: no hole over {ref}')
    for name, board in (('control', control), ('core', core)):
        need(f'{name} board inside the panel sides', min(board['outline'][0] - panel['outline'][0], panel['outline'][2] - board['outline'][2]), 0.1)

    # Trimmers with the module assembled and its cable plugged in
    front = I.FRONT_Z[spec.CORE]
    rear = G.stacked([f for p in core['parts'].values() for f in G.placed_features(p, I.BOARD_T)], front, 'core')
    top = I.CORE_REAR + TRIM_TOP
    cable = next(f['shape'] for f in rear if f['name'] == 'idc-socket')
    trimmers = {r: p for r, p in core['parts'].items() if p['footprint'] == spec.TRIM_FP}
    if len(trimmers) != 7 or not all(p['rear'] for p in trimmers.values()):
        issues.append('trimmers: seven are expected on the rear')
    tall = [f for f in rear if f['z'][1] > top + 1e-6 and f['name'] in ('package', 'insulator')]
    spots = {r: ('circle', p['x'], p['y'], 0.0) for r, p in trimmers.items()}
    beside = {r: min(G.clearance(s, f['shape']) for f in tall if f['ref'] != f'core.{r}') for r, s in spots.items()}
    near = min(beside, key=beside.get)
    need(f'screwdriver shaft to a taller part ({near})', beside[near] - DRIVER / 2, 0.5)
    reach_in = {r: G.clearance(s, cable) for r, s in spots.items()}
    near = min(reach_in, key=reach_in.get)
    need(f'screwdriver handle to the mated cable ({near})', reach_in[near] - HANDLE / 2, 1.0)

    # Depth
    deepest = max(f['z'][1] for f in rear if f['name'] == 'insulator')
    socket = next(f['z'][1] for f in rear if f['name'] == 'idc-socket')
    need('depth to the power header', deepest, 32.2, False)
    need('depth to the mated cable socket', socket, 41.4, False)
    need('depth with the bend of the cable, trial', next(f['z'][1] for f in rear if f['name'] == 'cable-bend'), 55.0, False)
    if I.DEPTH_HEADER != deepest or abs(I.DEPTH_CABLE - socket) > 1e-6:
        issues.append('depth: differs from the interface')
    return issues, rows


def mutations(d: dict) -> int:
    def part(board, ref, **by):
        return lambda m: m[board]['parts'][ref].update({k: m[board]['parts'][ref][k] + v if isinstance(v, float) else v for k, v in by.items()})

    def swap(m):
        nets = m[spec.CORE]['parts']['P2']['nets']
        nets['15'], nets['16'] = nets['16'], nets['15']

    def fault(change):
        m = copy.deepcopy(d)
        change(m)
        return m
    cases = {
        'two exchanged socket nets': (swap, 'pins: P2.15 is SIN'),
        'a socket one pin off': (part(spec.CORE, 'P1', x=2.54), 'pins: P1.'),
        'a socket on the rear': (part(spec.CORE, 'P1', rear=True), 'P1'),
        'a spacer hole moved on one board': (lambda m: m[spec.CORE]['holes'].update(M2=(35.0, 36.3, 3.2)), 'holes of the core board'),
        'a panel hole moved': (lambda m: m['panel']['holes'].update(B_J3=(25.6, 97.4, 6.6)), 'no hole over J3'),
        'a trimmer beside the power header': (lambda m: m[spec.CORE]['parts']['RV401'].update(x=10.6, y=103.0), 'screwdriver'),
        'a trimmer on the front': (part(spec.CORE, 'RV203', rear=False), 'trimmers: seven'),
        'a core part in the plug joints': (lambda m: m[spec.CORE]['parts']['R101'].update(x=20.0, y=36.3), 'R101'),
        'a control resistor under a socket': (lambda m: m[spec.CONTROL]['parts']['R1'].update(x=20.0, y=36.3), 'R1'),
        'a wide core board': (lambda m: m[spec.CORE].update(outline=(0.0, *m[spec.CORE]['outline'][1:])), 'core board inside'),
        'a missing part': (lambda m: m[spec.CORE]['parts'].pop('U1'), 'differ from the specification'),
    }
    missed = [name for name, (change, want) in cases.items() if not any(want in i for i in check(fault(change))[0])]
    for name in missed:
        print(f'FAIL not detected: {name}')
    if not missed:
        print(f'PASS {len(cases)} faults of the assembled module are rejected')
    return len(missed)


def report(rows) -> str:
    return '\n'.join(['# Module: measured from the three board files', '',
                      'Written by `fit.py --report`. Calculations from drawings, board files and trial sizes, not measurements of real parts.', '',
                      '| Check | Value | Limit |', '| --- | --- | --- |', *(f'| {a} | {b} | {c} |' for a, b, c in rows), ''])


def main() -> int:
    d = {name: read(path) for name, path in FILES.items()}
    issues, rows = check(d)
    for i in issues:
        print('FAIL', i)
    if '--report' in sys.argv:
        REPORT.write_text(report(rows))
    elif not REPORT.exists() or REPORT.read_text() != report(rows):
        issues.append('report')
        print('FAIL fit-report.md is stale; run fit.py --report')
    if issues:
        return 1
    print(f'PASS module fit: {len(rows)} checks on both real boards and the panel')
    return mutations(d) if '--mutate' in sys.argv else 0


if __name__ == '__main__':
    raise SystemExit(main())
