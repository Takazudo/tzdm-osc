#!/usr/bin/env python3
"""Mechanical fit, octave order and routing distances of the committed control board and panel. Standard library only.

    python3 hardware/control/test/fit.py [--mutate] [--report]

Everything is read back from the .kicad_pcb files and compared with hardware/shared/interface.json. The collision check of
hardware/assembly/trial.py runs on the real control board against the trial placement of the core board. Every limit is a
calculation from drawings, maximum part heights and project trial values; none of it is fit proof.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CAD, SHARED = HERE.parent / 'cad', HERE.parents[1] / 'shared'
sys.path[:0] = [str(CAD), str(SHARED / 'gen'), str(HERE.parents[1] / 'assembly')]
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402
import trial  # noqa: E402
from core import child, children, parse  # noqa: E402

ORIGIN = 100.0              # board_tools.ORIGIN, which needs pcbnew to import
AXIS_ERR = 0.10             # placement error of a part, as used for tzdm-ao
BORE_TOL = 0.10             # diameter of a panel hole
THREAD_TOL = {'jack': 0.15, 'octave': 0.10, 'toggle': 0.25, 'pot': 0.0, 'small': 0.0}     # title blocks; the octave drawing prints none, trial
BODY_TOL = {'jack': 0.15, 'octave': 0.2, 'toggle': 0.25, 'pot': 0.2, 'small': 0.2}        # 0.2 is a trial value where no tolerance is printed
PANEL_T_TOL = 0.10          # relative
NUT_TOL = 0.10
WEB_MIN = 1.0               # trial panel material beside a hole
SLOT_WEB_MIN = 0.5          # trial panel material between a screw slot and the panel side
SPARE_THREAD_MIN = {'jack': 0.3, 'octave': 0.0, 'toggle': 0.3}     # trial: the whole nut is on the thread; the octave nut may end level with it
SOLDER_GAP = 0.5            # trial room between a small part and a hand-soldered pad
PLUG_D, PLUG_D_WIDE, PLUG_ALLOW = 8.0, 10.0, 0.6    # trial plug barrels, only the first is a limit; allowance as for tzdm-ao
KNOBS, FINGER = (10.0, 12.0), 4.0                   # trial knob diameters; trial room for a finger beside the larger knob
LEVER_SWING = math.tan(math.radians(15)) * G.P['toggle']['lever_h']     # trial angle, the drawing prints none
NUT_TOOL_WALL = 1.0         # trial wall of a nut driver
NAMES = {'pot': 'pot', 'small': 'small pot'}
QUIET = {'PITCH_IN', 'OCT_SEL', 'TUNE_W', 'FINE_W'}
NOISY = {'SAW', 'PUL', 'SYNC_IN', 'SYNC_GATE', 'SOFT_DRV', 'HARD_DRV'}
QUIET_GAP = 2.0             # trial distance of quiet from noisy tracks, on any layer
QUIET_LENGTH = {'PITCH_IN': 30.0, 'OCT_SEL': 30.0}      # trial limits
INTERFACE = json.loads((SHARED / 'interface.json').read_text())
KIND = {ref: G.KIND[p['footprint']] for ref, p in INTERFACE['panel_parts'].items()}
JACKS = [r for r, k in KIND.items() if k == 'jack']


def _rect(tree):
    points = [(float(p[1]) - ORIGIN, float(p[2]) - ORIGIN) for s in children(tree, 'gr_line') if child(s, 'layer')[1] == 'Edge.Cuts'
              for p in (child(s, 'start'), child(s, 'end'))]
    xs, ys = zip(*points)
    return ('rect', min(xs), min(ys), max(xs), max(ys))


def _parts(tree):
    out = {}
    for fp in children(tree, 'footprint'):
        name = {p[1]: p[2] for p in children(fp, 'property')}
        at = [float(v) for v in child(fp, 'at')[1:]]
        holes = [[float(v) for v in child(p, 'drill')[1:] if isinstance(v, str) and v != 'oval'] for p in children(fp, 'pad') if child(p, 'drill')]
        out[name['Reference']] = dict(ref=name['Reference'], x=round(at[0] - ORIGIN, 4), y=round(at[1] - ORIGIN, 4), rot=(at + [0.0])[2] % 360,
                                      value=name['Value'], mpn=name.get('MPN', ''), rear=child(fp, 'layer')[1] == 'B.Cu',
                                      footprint=fp[1].split(':')[-1], holes=holes,
                                      nets={p[1]: child(p, 'net')[-1] for p in children(fp, 'pad') if child(p, 'net')})
    return out


def read() -> dict:
    board, panel = (parse((CAD / f'{L.NAME}{s}.kicad_pcb').read_text()) for s in ('', '-panel'))
    at = lambda node, key: tuple(float(v) - ORIGIN for v in child(node, key)[1:3])
    parts, holes = _parts(board), _parts(panel)
    return dict(card=_rect(board), face=_rect(panel), thickness=tuple(float(child(child(t, 'general'), 'thickness')[1]) for t in (board, panel)),
                parts={r: p for r, p in parts.items() if r[0] != 'M'}, spacers={r: (p['x'], p['y'], p['holes'][0][0]) for r, p in parts.items() if r[0] == 'M'},
                holes=holes,
                tracks=[(child(t, 'net')[-1], child(t, 'layer')[1], float(child(t, 'width')[1]), at(t, 'start'), at(t, 'end')) for t in children(board, 'segment')],
                vias=[(child(v, 'net')[-1], *at(v, 'at'), float(child(v, 'size')[1])) for v in children(board, 'via')])


def interface_errors(d: dict) -> list[str]:
    """Differences between the two board files and the frozen interface."""
    out, want = [], INTERFACE
    near = lambda a, b: all(abs(p - q) < 1e-3 for p, q in zip(a, b))
    b, p = want['boards'], want['panel']
    if not near(d['card'][1:], (b['outline_x'][0], b['outline_y'][0], b['outline_x'][1], b['outline_y'][1])):
        out.append(f'interface: board outline is {d["card"][1:]}')
    if not near(d['face'][1:], (0, 0, p['width'], p['height'])):
        out.append(f'interface: panel outline is {d["face"][1:]}')
    if not near(d['thickness'], (b['thickness'], p['thickness'])):
        out.append(f'interface: thicknesses are {d["thickness"]}')
    have = d['parts']
    for ref, w in want['panel_parts'].items():
        q = have.get(ref)
        if not q or not near((q['x'], q['y'], q['rot']), (w['x'], w['y'], w['rotation'])) or q['rear'] or (q['mpn'], q['footprint']) != (w['MPN'], w['footprint']):
            out.append(f'interface: {ref} differs')
    for ref, w in want['connectors'].items():
        q, plug = have.get(ref), w['control_board_rear']
        if not q or not near((q['x'], q['y'], q['rot']), (w['pin1_x'], w['pin1_y'], w['rotation'])) or not q['rear'] or (q['mpn'], q['footprint']) != (plug['MPN'], plug['footprint']):
            out.append(f'interface: {ref} differs')
        elif {n: spec.plain(net) for n, net in q['nets'].items()} != w['pins']:
            out.append(f'interface: {ref} pins differ')
    s = want['spacers']
    if {r: v[:2] for r, v in d['spacers'].items()} != {r: tuple(v) for r, v in s['positions'].items()} or any(v[2] != s['hole_diameter'] for v in d['spacers'].values()):
        out.append('interface: spacer holes differ')
    fix = {r: (h['x'], h['y']) for r, h in d['holes'].items() if r[0] == 'H'}
    if fix != {r: tuple(v) for r, v in p['fixing_slots'].items()} or any(h['holes'] != [p['fixing_slot_size']] for r, h in d['holes'].items() if r[0] == 'H'):
        out.append('interface: screw slots differ')
    return out


def octave_errors(d: dict) -> list[str]:
    """Terminals 2 to 7 must follow each other clockwise, seen from the front, with rising ladder taps.

    The contact turns with the shaft: Alps Alpine Drawing No.7, circuit diagram viewed from the shaft side."""
    sw, pads = d['parts']['SW1'], G.pads(spec.SWITCH_FP)
    angle = {}
    for n in '234567':
        x, y = G.xform(*pads[n]['at'], 0, 0, sw['rot'], sw['rear'])
        angle[n] = math.degrees(math.atan2(y, x)) % 360     # Y points down, so a rising angle is clockwise
    turns = [(angle[b] - angle[a]) % 360 for a, b in zip('23456', '34567')]
    out = []
    if not all(0 < t < 180 for t in turns) or sum(turns) >= 360:
        out.append(f'octave: terminals 2 to 7 are not in clockwise order, steps {[round(t) for t in turns]}')
    volt = {spec.REF_RTN: 0}
    ladder = [{spec.plain(n) for n in p['nets'].values()} for r, p in d['parts'].items() if r[0] == 'R' and r[1] != 'V']
    while step := [(a, b) for pair in ladder for a, b in (sorted(pair), sorted(pair)[::-1]) if a in volt and b not in volt]:
        volt[step[0][1]] = volt[step[0][0]] + 1
    levels = [volt.get(spec.plain(sw['nets'][n])) for n in '234567']
    if levels != [0, 1, 2, 3, 4, 5] or volt.get(spec.REF5) != 5:
        out.append(f'octave: clockwise levels are {levels} V')
    if any(spec.plain(sw['nets'].get(n, '')) != 'OCT_SEL' for n in ('1', '10')):
        out.append('octave: a common terminal is not on OCT_SEL')
    return out


def between(a, b, c, e) -> float:
    """Distance of two segments."""
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    if side(a, b, c) * side(a, b, e) < 0 and side(c, e, a) * side(c, e, b) < 0:
        return 0.0
    return min(to_segment(a, c, e), to_segment(b, c, e), to_segment(c, a, b), to_segment(e, a, b))


def to_segment(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1)))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def inside(shape, rect) -> float:
    """Smallest distance from a shape to the inside of a rectangle; negative when it sticks out."""
    box = (shape[1] - shape[3] / 2, shape[2] - shape[3] / 2, shape[1] + shape[3] / 2, shape[2] + shape[3] / 2) if shape[0] == 'circle' else shape[1:]
    return min(box[0] - rect[1], box[1] - rect[2], rect[3] - box[2], rect[4] - box[3])


def measure(d: dict) -> list[tuple[str, float, float, str]]:
    """(check, nominal, what is left after the allowance, meaning of the allowance). Left over below 0 fails."""
    rows = []

    def row(name, nominal, allowance, why):
        rows.append((name, round(nominal, 3) + 0.0, round(nominal - allowance, 3) + 0.0, why))

    parts, holes = d['parts'], d['holes']
    circle = lambda ref, dia: ('circle', parts[ref]['x'], parts[ref]['y'], dia)
    pairs = lambda refs: [(a, b) for i, a in enumerate(refs) for b in refs[:i]]
    body = {r: G.place(G.features(p['footprint'])[0]['shape'], p['x'], p['y'], p['rot'], p['rear']) for r, p in parts.items() if p['footprint'] in G.KIND}
    pads = {r: {n: G.place(G.pad_shape(n, p['footprint']), p['x'], p['y'], p['rot'], p['rear']) for n in G.pads(p['footprint'])} for r, p in parts.items()}

    # Bodies on the front
    a, b = min(pairs(JACKS), key=lambda ab: G.clearance(body[ab[0]], body[ab[1]]))
    row('jack body to the next jack body', G.clearance(body[a], body[b]), 2 * BODY_TOL['jack'] + 2 * AXIS_ERR, 'body 0.15 and position 0.10, both jacks')
    row('jack body to the next jack pad', min(G.clearance(body[a], s) for a in JACKS for b in JACKS if a != b for s in pads[b].values()),
        BODY_TOL['jack'] + AXIS_ERR, 'body 0.15, position 0.10')
    row('jack body to the board edge', min(inside(body[r], d['card']) for r in JACKS), 0.0, 'none; the panel side is the limit')
    row('jack body inside the panel sides', min(inside(body[r], d['face']) for r in JACKS), BODY_TOL['jack'] + AXIS_ERR, 'body 0.15, position 0.10')
    others = [r for r in KIND if KIND[r] != 'jack']
    row('other bodies to each other and to the jacks', min(G.clearance(body[a], body[b]) for a, b in pairs(list(KIND)) if {a, b} & set(others)),
        0.4 + 2 * AXIS_ERR, 'body 0.2 and position 0.10, both parts')
    row('any body to a pad of another panel part', min(G.clearance(body[a], s) for a in others for b in KIND if a != b for s in pads[b].values()),
        0.25 + AXIS_ERR, 'body 0.25, position 0.10')
    row('front bodies to a plug joint', min(G.clearance(body[a], s) for a in KIND for c in spec.CONNECTORS for s in pads[c].values()), SOLDER_GAP, 'trial 0.5')
    row('plug body to a hand-soldered pad', min(G.clearance(body[c], s) for c in spec.CONNECTORS for a in KIND for s in pads[a].values()), SOLDER_GAP, 'trial 0.5')
    small = [r for r in parts if parts[r]['footprint'] not in spec.THROUGH_FP]
    court = lambda r: G.place(G.courtyard(parts[r]['footprint']), parts[r]['x'], parts[r]['y'], parts[r]['rot'], True)
    row('ladder resistor to a hand-soldered pad', min(G.clearance(court(r), s) for r in small for a in parts if a not in small for s in pads[a].values()), SOLDER_GAP, 'trial 0.5')

    # Panel holes
    bores = {r[2:]: h for r, h in holes.items() if r.startswith('B_')}
    if set(bores) != set(KIND) or any(len(h['holes']) != 1 or len(h['holes'][0]) != 1 for h in bores.values()):
        raise SystemExit('FAIL panel bores do not match the 16 panel parts')
    dia = {r: h['holes'][0][0] for r, h in bores.items()}
    off = {r: math.dist((h['x'], h['y']), (parts[r]['x'], parts[r]['y'])) for r, h in bores.items()}
    row('panel hole centre to part axis (0.01 limit)', 0.01 - max(off.values()), 0.0, 'none')
    thread = {'jack': G.P['jack']['thread_d'], 'octave': G.P['octave']['bushing_d'], 'toggle': G.P['toggle']['bushing_d'], 'pot': G.P['pot']['shaft_d'],
              'small': G.P['small']['shaft_d']}
    for kind in thread:
        row(f'{NAMES.get(kind, kind)} {"shaft" if kind in NAMES else "thread"} in its panel hole, radial', min((dia[r] - thread[kind]) / 2 - off[r] for r in KIND if KIND[r] == kind),
            (BORE_TOL + THREAD_TOL[kind]) / 2 + AXIS_ERR, f'hole 0.10 and part {THREAD_TOL[kind]:.2f} on diameter, position 0.10')
    row('jack step beyond the edge of its panel hole, at the corners', math.hypot(G.P['jack']['step_w'], G.P['jack']['step_l']) / 2 - max(dia[r] for r in JACKS) / 2,
        (min(dia[r] for r in JACKS) - thread['jack'] + BORE_TOL) / 2 + BODY_TOL['jack'] + 0.5, 'thread at the side of its hole 0.55, step 0.15, trial 0.5')
    for kind in ('jack', 'octave', 'toggle'):
        half = max(dia[r] for r in KIND if KIND[r] == kind) / 2
        row(f'{kind} washer beyond the edge of its panel hole', G.P[kind]['washer_d'] / 2 - half, half - thread[kind] / 2 + BORE_TOL / 2 + 0.1, 'part at the side of its hole, hole 0.10, trial 0.1')
    slot = holes['K_SW1']
    sl, sw = slot['holes'][0]
    key = next(f for f in G.features(spec.SWITCH_FP) if f['name'] == 'key')
    at = parts['SW1']
    k = G.place(key['shape'], at['x'], at['y'], at['rot'])
    straight = (sl - sw) / 2 + math.sqrt(max((sw / 2) ** 2 - ((k[4] - k[2]) / 2) ** 2, 0))     # half length of the slot at the edge of the key
    row('octave key in its panel slot, across', sw / 2 - max(abs(k[2] - slot['y']), abs(k[4] - slot['y'])), BORE_TOL / 2 + AXIS_ERR, 'slot 0.10, position 0.10')
    row('octave key in its panel slot, along', straight - max(abs(k[1] - slot['x']), abs(k[3] - slot['x'])), BORE_TOL / 2 + AXIS_ERR, 'slot 0.10, position 0.10')
    slot_box = ('rect', slot['x'] - sl / 2, slot['y'] - sw / 2, slot['x'] + sl / 2, slot['y'] + sw / 2)
    screws = [('rect', h['x'] - a / 2, h['y'] - b / 2, h['x'] + a / 2, h['y'] + b / 2) for r, h in holes.items() if r[0] == 'H' for a, b in h['holes']]
    round_or_key = [('circle', h['x'], h['y'], h['holes'][0][0]) for h in bores.values()] + [slot_box]
    every = round_or_key + screws
    row('panel material beside a hole', min(inside(h, d['face']) for h in round_or_key), WEB_MIN, 'trial 1.0')
    row('panel material beside a screw slot', min(inside(s, d['face']) for s in screws), SLOT_WEB_MIN + BORE_TOL / 2, 'trial 0.5 at the round end of the slot, slot 0.10')
    row('panel material between holes', min(G.clearance(a, b) for a, b in pairs(every)), WEB_MIN, 'trial 1.0')

    # Heights
    front = G.FRONT_Z
    for kind, reach in (('octave', G.P['octave']['body_depth']), ('toggle', G.P['toggle']['body_depth']), ('pot', G.P['pot']['housing_depth'] + G.P['pot']['front_feature']),
                        ('small', G.P['small']['collar_h'])):
        row(f'{NAMES.get(kind, kind)} body behind the panel', front - reach, BODY_TOL[kind], f'body {BODY_TOL[kind]}')
    for t in (INTERFACE['panel']['thickness'],):
        for kind in ('jack', 'octave', 'toggle'):
            row(f'{kind} thread left in front of the nut, {t} panel', thread_left(kind, t), 0.15 + t * PANEL_T_TOL + NUT_TOL + SPARE_THREAD_MIN[kind],
                f'part 0.15, panel 10 %, nut 0.10, trial {SPARE_THREAD_MIN[kind]} left')

    # Hands, knobs, tools and plugs
    knobs = [r for r in KIND if KIND[r] in NAMES]
    big = {'pot': max(KNOBS), 'small': G.P['small']['knob_d']}
    knob = {r: circle(r, big[KIND[r]]) for r in knobs} | {'SW1': circle('SW1', G.P['octave']['knob_d'])}
    row('knob to knob, 12 mm, 6 mm for small pots and 15 mm at OCT', min(G.clearance(knob[a], knob[b]) for a, b in pairs(list(knob))), FINGER, 'trial 4.0 for a finger')
    lever = {}
    for r in KIND:
        if KIND[r] == 'toggle':
            half, s = G.P['toggle']['lever_d'] / 2, LEVER_SWING
            lever[r] = G.place(('rect', -half - s, -half, half + s, half), parts[r]['x'], parts[r]['y'], parts[r]['rot'])
    row('toggle lever to a knob', min(G.clearance(a, b) for a in lever.values() for b in knob.values()), FINGER, 'trial 4.0 for a finger')
    row('knob to a 10 mm plug', min(G.clearance(a, circle(j, PLUG_D_WIDE)) for a in knob.values() for j in JACKS), FINGER, 'trial 4.0 for a finger')
    row('8 mm plug to the next plug', min(G.clearance(circle(a, PLUG_D), circle(b, PLUG_D)) for a, b in pairs(JACKS)), PLUG_ALLOW, 'trial 0.6')
    row('8 mm plug to the panel side', min(inside(circle(j, PLUG_D), d['face']) for j in JACKS), 0.0, 'none')
    heads = [('circle', h['x'], h['y'], 6.0) for r, h in holes.items() if r[0] == 'H']
    row('fixing screw head to a knob or plug', min(G.clearance(a, b) for a in heads for b in [*knob.values(), *(circle(j, PLUG_D_WIDE) for j in JACKS)]), PLUG_ALLOW, 'trial 0.6')
    tool = {r: circle(r, G.P[KIND[r]]['nut_d'] + 2 * NUT_TOOL_WALL) for r in KIND if KIND[r] not in NAMES}
    stands = {r: circle(r, G.P[KIND[r]].get('nut_d', G.P['pot']['shaft_d'])) for r in KIND}
    row('nut driver to the next nut or shaft', min(G.clearance(t, s) for r, t in tool.items() for q, s in stands.items() if q != r), 0.2, 'trial 0.2; driver wall 1.0')

    # Copper
    keep = [(to_segment(at[:2], a, b) - w / 2) for at in d['spacers'].values() for net, _, w, a, b in d['tracks'] if net != spec.GND]
    keep += [math.dist(at[:2], (x, y)) - s / 2 for at in d['spacers'].values() for _, x, y, s in d['vias']]
    row('tracks and vias outside the spacers', min(keep) - L.KEEP_OUT / 2, 0.0, 'none')
    by = lambda names: [(w, a, b) for net, _, w, a, b in d['tracks'] if net in names]
    row('pitch, octave, TUNE and FINE to SAW, PUL and sync tracks, on any layer',
        min(between(a, b, c, e) - (w + v) / 2 for w, a, b in by(QUIET) for v, c, e in by(NOISY)), QUIET_GAP, 'trial 2.0')
    for net, limit in QUIET_LENGTH.items():
        row(f'{net} shorter than {limit:.0f} mm', limit - sum(math.dist(a, b) for _, a, b in by({net})), 0.0, 'all its tracks')
    return rows


def thread_left(kind: str, panel_t: float) -> float:
    p = G.P[kind]
    behind = G.FRONT_Z - p['body_depth']
    return p['bushing_h'] - behind - panel_t - p['washer_h'] - p['nut_h']


def stack_errors(d: dict) -> list[str]:
    """The collision check of the frozen interface, with the real control board."""
    placed = trial.placement()
    placed[spec.CONTROL] = {r: p for r, p in d['parts'].items()}
    return [f'stack: {i}' for i in dict.fromkeys(trial.check(placed, panel_t=INTERFACE['panel']['thickness']))]


def failures(d: dict, stack: bool = True) -> list[str]:
    return interface_errors(d) + octave_errors(d) + (stack_errors(d) if stack else []) + [f'{name}: {left:+.3f} left' for name, _, left, _ in measure(d) if left < -1e-6]


def reported(d: dict) -> list[str]:
    xy = lambda r: (d['parts'][r]['x'], d['parts'][r]['y'])
    pitch = min(math.dist(xy(a), xy(b)) for a in JACKS for b in JACKS if a != b)
    top = {'OCT shaft': G.P['octave']['body_depth'] + G.P['octave']['shaft_l'], 'pot shafts': G.P['pot']['shaft_l'],
           'toggle levers': G.P['toggle']['body_depth'] + G.P['toggle']['bushing_h'] + G.P['toggle']['lever_h'], 'jack threads': G.P['jack']['body_depth'] + G.P['jack']['bushing_h']}
    total = {n: sum(math.dist(a, b) for net, _, _, a, b in d['tracks'] if net == n) for n in (*QUIET_LENGTH, 'TUNE_W', 'FINE_W')}
    return [*(f'in front of a {t} panel: ' + ', '.join(f'{k} {v - G.FRONT_Z - t:.1f}' for k, v in top.items()) for t in (INTERFACE['panel']['thickness'],)),
            f'10 mm plugs: {pitch - PLUG_D_WIDE:.2f} between plugs in a row',
            'track lengths: ' + ', '.join(f'{k} {v:.1f}' for k, v in total.items())]


def _part(d, ref, **change):
    d['parts'][ref].update(change)


def _shift(d, ref, dx=0.0, dy=0.0):
    """A part together with its panel hole."""
    for p in (d['parts'][ref], d['holes'].get(f'B_{ref}', {})):
        if p:
            p.update(x=p['x'] + dx, y=p['y'] + dy)


def _swap(d, ref, a, b):
    n = d['parts'][ref]['nets']
    n[a], n[b] = n[b], n[a]


def _hole(d, ref, *size, **change):
    d['holes'][ref].update(change)
    if size:
        d['holes'][ref]['holes'] = [list(size)]


MUTATIONS = {
    'a moved potentiometer': ('interface: RV2', lambda d: _shift(d, 'RV2', dx=0.1)),
    'a shifted plug': ('interface: P1 differs', lambda d: _part(d, 'P1', x=d['parts']['P1']['x'] + 2.54)),
    'two plug pins exchanged': ('interface: P2 pins', lambda d: _swap(d, 'P2', '1', '2')),
    'a moved spacer hole': ('interface: spacer', lambda d: d['spacers'].update(M1=(5.0, 36.3, 3.2))),
    'a moved screw slot': ('interface: screw slots', lambda d: _hole(d, 'H1', x=36.3)),
    'a screw slot at the side': ('beside a screw slot', lambda d: _hole(d, 'H2', x=3.3)),
    'a screw slot near a knob': ('fixing screw head', lambda d: _hole(d, 'H1', y=16.0)),
    'a wider board': ('interface: board outline', lambda d: d.update(card=(*d['card'][:3], d['card'][3] + 0.3, d['card'][4]))),
    'a thick panel': ('interface: thicknesses', lambda d: d.update(thickness=(1.6, 3.0))),
    'two octave positions exchanged': ('octave: clockwise levels', lambda d: _swap(d, 'SW1', '3', '4')),
    'an octave switch wired backwards': ('octave: clockwise levels', lambda d: [_swap(d, 'SW1', a, b) for a, b in (('2', '7'), ('3', '6'), ('4', '5'))]),
    'an octave switch on the rear': ('octave: terminals', lambda d: _part(d, 'SW1', rear=True)),
    'a common terminal on a tap': ('octave: a common', lambda d: _swap(d, 'SW1', '1', '3')),
    'jacks that are too close': ('next jack body', lambda d: _shift(d, 'J2', dx=-0.7)),
    'a jack against a sleeve pad': ('next jack pad', lambda d: _shift(d, 'J1', dy=1.3)),
    'a jack over the panel side': ('jack body inside the panel sides', lambda d: _shift(d, 'J4', dx=0.3)),
    'a toggle against a potentiometer': ('other bodies', lambda d: _shift(d, 'SW2', dx=-4.6)),
    'a potentiometer over the plug joints': ('front bodies to a plug joint', lambda d: _shift(d, 'RV4', dy=6.0)),
    'a plug over switch terminals': ('plug body to a hand-soldered pad', lambda d: _part(d, 'P1', y=33.6)),
    'a resistor beside a switch terminal': ('ladder resistor', lambda d: _part(d, 'R2', y=28.8)),
    'a resistor in a solder joint': ('stack: control board', lambda d: _part(d, 'R1', x=5.0, y=102.0)),
    'a shifted panel hole': ('panel hole centre', lambda d: _hole(d, 'B_J6', x=15.15)),
    'a small jack hole': ('jack thread in its', lambda d: _hole(d, 'B_J6', 6.3)),
    'a wide jack hole': ('jack step beyond', lambda d: _hole(d, 'B_J6', 9.0)),
    'a toggle hole wider than its washer': ('toggle washer beyond', lambda d: _hole(d, 'B_SW2', 6.8)),
    'a small octave hole': ('octave thread in its', lambda d: _hole(d, 'B_SW1', 9.2)),
    'a toggle hole with the drawing size': ('toggle thread in its', lambda d: _hole(d, 'B_SW2', 4.95)),
    'a small potentiometer hole': ('pot shaft in its', lambda d: _hole(d, 'B_RV1', 6.2)),
    'a key slot at the wrong side': ('octave key in its panel slot, across', lambda d: _hole(d, 'K_SW1', y=14.4)),
    'a short key slot': ('octave key in its panel slot, along', lambda d: _hole(d, 'K_SW1', 3.0, 1.6)),
    'a key slot beside the bushing': ('panel material between holes', lambda d: _hole(d, 'K_SW1', y=28.0)),
    'a plug track under a spacer': ('outside the spacers', lambda d: d['tracks'].append(('SAW', 'F.Cu', 0.25, (33.0, 80.0), (33.0, 90.0)))),
    'a saw track over the pitch track': ('pitch, octave, TUNE', lambda d: d['tracks'].append(('SAW', 'F.Cu', 0.25, (9.0, 95.0), (12.0, 95.0)))),
    'a long pitch track': ('PITCH_IN shorter', lambda d: d['tracks'].append(('PITCH_IN', 'B.Cu', 0.25, (1.0, 40.0), (1.0, 60.0)))),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    ap.add_argument('--report', action='store_true', help='print every value as a Markdown table')
    a = ap.parse_args()
    good = read()
    rows = measure(good)
    if a.report:
        print('| Check | Nominal | Left after allowance | Allowance |\n| --- | --- | --- | --- |')
        for name, nominal, left, why in rows:
            print(f'| {name[0].upper() + name[1:]} | {nominal:.3f} | {left:.3f} | {why} |')
    for line in reported(good):
        print('REPORT', line)
    if bad := failures(good):
        print('\n'.join(f'FAIL {b}' for b in bad))
        return 1
    print(f'PASS control board and panel: interface {INTERFACE["revision"]}, octave order, stack, {len(rows)} fit and routing checks')
    failed = 0
    for label, (want, change) in MUTATIONS.items() if a.mutate else ():
        d = copy.deepcopy(good)
        change(d)
        found = failures(d, want.startswith('stack'))     # the stack check takes most of the time
        if not any(want in f for f in found):
            print(f'FAIL accepts {label}: {found}')
            failed = 1
    if a.mutate and not failed:
        print(f'PASS rejects {len(MUTATIONS)} deliberate faults')
    return failed


if __name__ == '__main__':
    raise SystemExit(main())
