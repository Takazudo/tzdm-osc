#!/usr/bin/env python3
"""Trial placement of both boards and the collision check behind the frozen interface. Standard library only.

    python3 trial.py [--mutate]

It proves that every part of both boards has room at the frozen positions, with part tails and solder joints in the gap.
The positions of the small parts are a packing test and not a layout: each board owns its own placement.
"""
from __future__ import annotations

import copy
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'shared/gen'))
import interface as I  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402

PART_GAP = 0.20         # between bodies and between a body and another part's solder joint
COPPER_GAP = 0.25       # between pads of different parts
EDGE = 0.50             # package or pad to the board edge
STACK_GAP = 0.50        # height left between parts of the two boards
JACK_EDGE = 0.10        # the jack bodies may stand almost at the edge, their pads may not
MATED = {frozenset((f'control.{r}', f'core.{r}')) for r in spec.CONNECTORS}
# Trial position of the power header: pins 1-2 (-12 V) at the bottom, on the rear of the core board.
POWER = {'P3': (18.88, 104.0, 0)}
LADDER = {f'R{n + 1}': (6.5 + 2.6 * n, 25.0, 90) for n in range(5)}      # rear of the control board, under the octave switch


def entry(board: str, ref: str, at) -> dict:
    part = spec.placed(board)[ref]
    fp = part['footprint']
    return dict(ref=ref, x=at[0], y=at[1], rot=at[2], rear=fp not in spec.FRONT_FP, footprint=fp, mpn=part['MPN'])


def blocked(features) -> list:
    """Rectangles that a rear surface-mount part of the core board must avoid."""
    out = []
    for f in features:
        s = f['shape']
        out.append(G.grow(('rect', s[1] - s[3] / 2, s[2] - s[3] / 2, s[1] + s[3] / 2, s[2] + s[3] / 2) if s[0] == 'circle' else s, PART_GAP + 0.05))
    return out


def pack(refs: list[str], obstacles: list) -> dict[str, tuple[float, float, float]]:
    """First free place for every part on a 0.25 grid, row by row, in the given order."""
    step = 0.25
    (x0, x1), (y0, y1) = I.BOARD_X, I.BOARD_Y
    x0, x1, y0, y1 = x0 + EDGE, x1 - EDGE, y0 + EDGE, y1 - EDGE
    columns, rows = int((x1 - x0) / step), int((y1 - y0) / step)
    used = [0] * rows

    def mark(rect):
        a, b = max(0, math.floor((rect[1] - x0) / step)), min(columns, math.ceil((rect[3] - x0) / step))
        for r in range(max(0, math.floor((rect[2] - y0) / step)), min(rows, math.ceil((rect[4] - y0) / step))):
            if b > a:
                used[r] |= ((1 << (b - a)) - 1) << a
    for rect in obstacles:
        mark(rect)
    out = {}
    for ref in refs:
        fp = spec.placed(spec.CORE)[ref]['footprint']
        found = None
        for rot in (0, 90):
            box = G.place(G.courtyard(fp), 0, 0, rot, True)
            w, h = math.ceil((box[3] - box[1] + PART_GAP) / step), math.ceil((box[4] - box[2] + PART_GAP) / step)
            for r in range(rows - h + 1):
                row = 0
                for k in range(h):
                    row |= used[r + k]
                c = next((c for c in range(columns - w + 1) if not (row >> c) & ((1 << w) - 1)), None)
                if c is not None:
                    if found is None or (r, c) < found[0]:
                        found = ((r, c), rot, box, w, h)
                    break
        if found is None:
            raise SystemExit(f'FAIL no room for {ref} on the core board')
        (r, c), rot, box, w, h = found
        out[ref] = (round(x0 + c * step - box[1] + PART_GAP / 2, 3), round(y0 + r * step - box[2] + PART_GAP / 2, 3), rot)
        for k in range(h):
            used[r + k] |= ((1 << w) - 1) << c
    return out


def positions(board: str) -> dict[str, tuple[float, float, float]]:
    """A place for every part of a board."""
    if board == spec.CONTROL:
        return {**I.PANEL_PARTS, **I.CONNECTORS, **LADDER}
    fixed = {**I.CONNECTORS, **POWER}
    through = [f for ref, at in fixed.items() for f in G.placed_features(entry(board, ref, at), I.BOARD_T)
               if f['z'][0] < -I.BOARD_T and not f['name'].startswith(('idc', 'cable'))]
    screws = [dict(shape=('circle', *at, I.SPACER_KEEP_OUT)) for at in I.SPACERS.values()]
    refs = [r for r in dict.fromkeys(p.ref for _, p in spec.parts(board)) if r not in fixed]
    return {**fixed, **pack(refs, blocked(through + screws))}


def placement() -> dict[str, dict[str, dict]]:
    return {b: {ref: entry(b, ref, at) for ref, at in positions(b).items()} for b in (spec.CONTROL, spec.CORE)}


def pad_shapes(part: dict) -> dict:
    where = (part['x'], part['y'], part['rot'], part['rear'])
    return {n: G.place(G.pad_shape(n, part['footprint']), *where) for n in G.pads(part['footprint'])}


def check(placed, spacers=None, front_z=None, panel_t=I.PANEL_T) -> list[str]:
    spacers, front_z = I.spacer_features() if spacers is None else spacers, front_z or I.FRONT_Z
    issues, stack = [], {}
    for board, parts in placed.items():
        if set(parts) != set(spec.placed(board)):
            issues.append(f'{board}: placed parts differ from the specification')
        short = I.SHORT[board]
        features = [f for p in parts.values() for f in G.placed_features(p, I.BOARD_T, front_z[board], panel_t if board == spec.CONTROL else None)]
        stack[board] = G.stacked(features, front_z[board], short)
        issues += [f'{short} board: {c}' for c in G.conflicts([f for f in features if f['group'] != 'hardware'], PART_GAP)]
        issues += [f'in front of the panel: {c}' for c in G.conflicts([f for f in features if f['group'] == 'hardware'])]
        for p in parts.values():
            shapes = [(EDGE, s) for s in pad_shapes(p).values()]
            shapes += [(JACK_EDGE if p['footprint'] == spec.JACK_FP else 0.3, f['shape']) for f in features
                       if f['ref'] == p['ref'] and f['group'] in ('front', 'rear') and not f['name'].startswith(('joint', 'terminal'))]
            for need, s in shapes:
                box = s[1:] if s[0] == 'rect' else (s[1] - s[3] / 2, s[2] - s[3] / 2, s[1] + s[3] / 2, s[2] + s[3] / 2)
                room = min(box[0] - I.BOARD_X[0], I.BOARD_X[1] - box[2], box[1] - I.BOARD_Y[0], I.BOARD_Y[1] - box[3])
                if room < need - 1e-6:
                    issues.append(f'{short} board: {p["ref"]} is {room:.3f} mm from the edge, needs {need:.2f}')
        copper = [(p['ref'], n, s, max(G.pads(p['footprint'])[n]['drill']) > 0, p['rear']) for p in parts.values() for n, s in pad_shapes(p).items()]
        for i, (ra, na, a, tha, reara) in enumerate(copper):
            for rb, nb, b, thb, rearb in copper[i + 1:]:
                if ra != rb and (tha or thb or reara == rearb) and G.clearance(a, b) < COPPER_GAP - 1e-6:
                    issues.append(f'{short} board: pad {ra}.{na} to {rb}.{nb} is {G.clearance(a, b):.3f} mm')
    # Bodies stay behind the panel.
    for f in stack[spec.CONTROL]:
        if f['name'] in ('body', 'plate', 'joint', 'insulator') and f['z'][0] < -1e-6:
            issues.append(f'{f["ref"]} {f["name"]} reaches {-f["z"][0]:.2f} mm into the panel')
    control, core = ([f for f in stack[b] if f['group'] != 'hardware'] for b in (spec.CONTROL, spec.CORE))
    issues += [f'between the boards: {c}' for c in G.conflicts(control + core, PART_GAP, STACK_GAP, MATED)
               if ('control.' in c and 'core.' in c)]
    # Tails, joints and rear parts of one board stay clear of the face of the other.
    own = lambda features: [f for f in features if f['ref'].split('.')[1] not in spec.CONNECTORS]
    room = {'control': front_z[spec.CORE] - max(f['z'][1] for f in own(control)),
            'core': min(f['z'][0] for f in own(core)) - front_z[spec.CONTROL] - I.BOARD_T}
    issues += [f'between the boards: parts of the {k} board come within {v:.2f} mm of the other board' for k, v in room.items() if v < STACK_GAP]
    for name, features in (('spacer', control), ('spacer', core)):
        issues += [f'{name}: {c}' for c in G.conflicts(features + spacers, PART_GAP) if any(f'{m} ' in c.replace(':', ' ') for m in I.SPACERS)
                   and sum(m in c for m in I.SPACERS) == 1]
    # Every socket pin meets the plug pin of the same number and net, and the pins reach into the socket.
    for ref in spec.CONNECTORS:
        a, b = placed[spec.CONTROL][ref], placed[spec.CORE][ref]
        pa, pb = pad_shapes(a), pad_shapes(b)
        for n in pa:
            if math.dist(pa[n][1:3] if pa[n][0] == 'circle' else ((pa[n][1] + pa[n][3]) / 2, (pa[n][2] + pa[n][4]) / 2),
                         pb[n][1:3] if pb[n][0] == 'circle' else ((pb[n][1] + pb[n][3]) / 2, (pb[n][2] + pb[n][4]) / 2)) > 1e-6:
                issues.append(f'{ref} pin {n} does not meet its partner')
            if spec.plain(spec.nets(spec.CONTROL)[ref, n]) != spec.plain(spec.nets(spec.CORE)[ref, n]):
                issues.append(f'{ref} pin {n} carries different nets')
        gap = front_z[spec.CORE] - front_z[spec.CONTROL] - I.BOARD_T
        reach = G.P['plug']['insulator'] + G.P['plug']['pin_above'] - (gap - G.P['socket']['body_depth'])
        if gap < I.GAP - 1e-6 or reach < 4.0:
            issues.append(f'{ref}: a gap of {gap:.2f} mm leaves {reach:.2f} mm of pin in the socket')
    holes = [dict(ref=k, name='fixing screw head', shape=('circle', *v, 6.0), z=(-6, 0)) for k, v in I.FIX.items()]
    knobs = [dict(f, z=(-6, 0)) for f in stack[spec.CONTROL] if f['group'] == 'hardware']
    issues += [f'in front of the panel: {c}' for c in G.conflicts(knobs + holes) if any(h in c for h in I.FIX)]
    return issues


def heights(placed) -> dict[str, float]:
    """How far each kind of control stands in front of a panel of the drawn thickness."""
    out = {}
    for ref in ('SW1', 'RV1', 'SW2', 'J1'):
        body = [f for f in G.placed_features(placed[spec.CONTROL][ref], I.BOARD_T) if f['group'] == 'front']
        out[ref] = round(max(f['z'][1] for f in body) - I.CONTROL_FRONT - I.PANEL_T, 2)
    return out


def mutations(placed) -> int:
    def moved(board, ref, **change):
        out = copy.deepcopy(placed)
        out[board][ref].update(change)
        return out
    cases = {
        'a spacer screw under a potentiometer': dict(placed=placed, spacers=[dict(f, shape=(*f['shape'][:1], *I.PANEL_PARTS['RV2'][:2], f['shape'][3])) if f['ref'] == 'M1' else f
                                                                             for f in I.spacer_features()], want='RV2'),
        'a potentiometer over the plug joints': dict(placed=moved(spec.CONTROL, 'RV2', y=I.PANEL_PARTS['RV2'][1] - 6, x=13.0), want='joint'),
        'a plug that is one pin off': dict(placed=moved(spec.CONTROL, 'P1', x=I.CONNECTORS['P1'][0] + 2.54), want='does not meet'),
        'boards 2 mm closer': dict(placed=placed, front_z={spec.CONTROL: I.CONTROL_FRONT, spec.CORE: I.CORE_FRONT - 2}, want='gap of 9.00'),
        'a resistor in a jack joint': dict(placed=moved(spec.CONTROL, 'R1', x=I.JACK_X[0], y=I.JACK_Y[0] + 4.92), want='joint-T'),
        'a jack over the board edge': dict(placed=moved(spec.CONTROL, 'J4', x=36.0), want='from the edge'),
        'a missing part': dict(placed={b: {r: p for r, p in v.items() if r != 'U1'} for b, v in placed.items()}, want='differ from the specification'),
        'the core board shallow against the switch tails': dict(placed=placed, front_z={spec.CONTROL: I.CONTROL_FRONT, spec.CORE: I.CONTROL_FRONT + 3}, want='come within'),
    }
    failed = 0
    for name, case in cases.items():
        want = case.pop('want')
        if not any(want in i for i in check(**case)):
            print(f'FAIL not detected: {name}')
            failed += 1
    if not failed:
        print(f'PASS {len(cases)} mutations of the trial placement are detected')
    return failed


def main() -> int:
    placed = placement()
    issues = [i for t in I.PANEL_THICKNESSES for i in check(placed, panel_t=t)]
    for i in dict.fromkeys(issues):
        print('FAIL', i)
    if issues:
        return 1
    area = sum((b[3] - b[1]) * (b[4] - b[2]) for p in placed[spec.CORE].values() for b in [G.courtyard(p['footprint'])] if p['rear'])
    print(f'PASS trial placement: {len(placed[spec.CONTROL])} and {len(placed[spec.CORE])} parts fit; rear parts fill {area / I.BOARD_W / I.BOARD_H:.0%} of the core board')
    print(f'     depth {I.DEPTH_HEADER:.1f} mm to the header, {I.DEPTH_CABLE:.1f} mm to the mated cable; heights in front of the panel {heights(placed)}')
    return mutations(placed) if '--mutate' in sys.argv else 0


if __name__ == '__main__':
    raise SystemExit(main())
