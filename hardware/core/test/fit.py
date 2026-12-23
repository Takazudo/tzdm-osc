#!/usr/bin/env python3
"""Fit, placement and track rules of the committed core board file. Standard library only.

    python3 hardware/core/test/fit.py [--mutate] [--report]

Everything is read back from the .kicad_pcb file, not from layout.py. The limits are calculations from drawings, project
choices and trial values; none of it is fit proof or a measurement. --report writes fit-report.md.
"""
from __future__ import annotations

import copy
import heapq
import json
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'cad'), str(HERE.parents[1] / 'assembly')]
import layout as L  # noqa: E402  (names of nets, trimmers and probes only)
import trial  # noqa: E402
from core import child, children, parse  # noqa: E402
G, I, spec = L.G, L.I, L.spec

PCB = HERE.parent / f'cad/{L.VARIANT}.kicad_pcb'
CONTROL_PCB = HERE.parents[1] / f'control/cad/{spec.CONTROL}.kicad_pcb'
REPORT = HERE / 'fit-report.md'
ORIGIN = 100.0              # board_tools.ORIGIN, which needs pcbnew to import
PART_GAP = 0.20             # between bodies, and between a body and a solder joint
EDGE = 0.50                 # package to the board edge
STACK_GAP = 0.50            # between a solder joint or part and the other board
DECOUPLING_MAX = 3.0        # capacitor pad to supply pin, copper edge to copper edge
IRON_ROOM = 1.0             # free board beside the pads of U1
# U1, U2 and Q1 to U3 (0.11 W) and to the diodes and fuses (below 20 mW each)
HEAT = {('U3',): 25.0, ('D1', 'D2', 'F1', 'F2'): 12.0}
LENGTH_MAX = {'/vco/TIMING': 5, 'SUM': 20, '/vco/SCALE': 5, '/vco/LIN_REF': 8, '/vco/LFO_CAP': 5, '/vco/SCALE1': 5, '/vco/SCALE2': 5, '/vco/HF_TRACK': 5}
TIMING_TO_NOISE, SUM_TO_NOISE = 0.8, 1.0
RETURN_MAX = 0.5            # mV at the octave tap
SQUARE = 0.0005             # ohm per square, 35 um copper
SUPPLY = {'C201': ('1', 'U1', '16'), 'C202': ('1', 'U1', '3'), 'C105': ('1', 'U6', '4'), 'C106': ('1', 'U6', '11'), 'C207': ('1', 'U4', '13'),
          'C208': ('1', 'U4', '4'), 'C212': ('1', 'U5', '8'), 'C304': ('1', 'U7', '4'), 'C305': ('1', 'U7', '11'), 'C405': ('1', 'U8', '4'),
          'C406': ('1', 'U8', '11'), 'C5': ('1', 'U2', '2'), 'C6': ('1', 'U2', '5'), 'C3': ('2', 'U3', '2'), 'C4': ('2', 'U3', '1')}


def read(path: Path = PCB) -> dict:
    tree = parse(path.read_text())
    number = lambda item, key: [float(v) - ORIGIN for v in child(item, key)[1:3]]
    net = lambda item: (child(item, 'net') or ['', ''])[-1]
    parts, holes = {}, {}
    for fp in children(tree, 'footprint'):
        ref = next(p[2] for p in children(fp, 'property') if p[1] == 'Reference')
        at = child(fp, 'at')
        entry = dict(ref=ref, x=round(float(at[1]) - ORIGIN, 4), y=round(float(at[2]) - ORIGIN, 4), rot=float(at[3]) if len(at) > 3 else 0.0, rear=child(fp, 'layer')[1] == 'B.Cu',
                     footprint=fp[1].split(':')[-1], nets={p[1]: net(p) for p in children(fp, 'pad') if p[1]})
        if ref[0] == 'M':
            holes[ref] = (entry['x'], entry['y'], float(child(children(fp, 'pad')[0], 'drill')[1]))
        else:
            parts[ref] = entry
    edge = [number(s, k) for s in children(tree, 'gr_line') if child(s, 'layer')[1] == 'Edge.Cuts' for k in ('start', 'end')]
    xs, ys = zip(*edge)
    probes = [dict(net=net(c), at=number(c, 'center'), d=2 * math.dist(number(c, 'center'), number(c, 'end')), mask='B.Mask' in str(c))
              for c in children(tree, 'gr_circle') if 'B.Cu' in str(child(c, 'layer') or child(c, 'layers'))]
    return dict(
        control=read(CONTROL_PCB)['parts'] if path == PCB else None, parts=parts, holes=holes, outline=(min(xs), min(ys), max(xs), max(ys)), thickness=float(child(child(tree, 'general'), 'thickness')[1]),
        layers=[v[1] for v in child(tree, 'layers')[1:] if v[1].endswith('.Cu')], probes=probes,
        texts={t[1]: number(t, 'at') for t in children(tree, 'gr_text')},
        tracks=[dict(net=net(s), layer=child(s, 'layer')[1], w=float(child(s, 'width')[1]), a=number(s, 'start'), b=number(s, 'end')) for s in children(tree, 'segment')],
        vias=[dict(net=net(v), at=number(v, 'at')) for v in children(tree, 'via')],
        zones=[(net(z) or (child(z, 'net_name') or ['', ''])[1], (child(z, 'layer') or child(z, 'layers'))[1], len(children(z, 'filled_polygon'))) for z in children(tree, 'zone')])


def pads(d, ref):
    p = d['parts'][ref]
    return {n: G.place(G.pad_shape(n, p['footprint']), p['x'], p['y'], p['rot'], p['rear']) for n in G.pads(p['footprint'])}


def middle(s):
    return (s[1], s[2]) if s[0] == 'circle' else ((s[1] + s[3]) / 2, (s[2] + s[4]) / 2)


def copper(d, nets) -> list:
    """Capsules (a, b, radius) of tracks and pads on the rear layer, as fine points for distances."""
    out = []
    for t in d['tracks']:
        if t['net'] in nets and t['layer'] == L.B:
            n = max(1, math.ceil(math.dist(t['a'], t['b']) / 0.1))
            out += [(t['a'][0] + (t['b'][0] - t['a'][0]) * i / n, t['a'][1] + (t['b'][1] - t['a'][1]) * i / n, t['w'] / 2) for i in range(n + 1)]
    out += [(*v['at'], 0.3) for v in d['vias'] if v['net'] in nets]
    return out


def track_gap(a, b) -> float:
    return min(math.hypot(p[0] - q[0], p[1] - q[1]) - p[2] - q[2] for p in a for q in b)


def paths(d, net, start):
    """Resistance paths of a routed net from one pad: {(ref, pad): {edge: ohm}} along the least resistance."""
    graph: dict = {}

    def link(a, b, r):
        graph.setdefault(a, {})[b] = min(r, graph.get(a, {}).get(b, 9))
        graph.setdefault(b, {})[a] = graph[a][b]
    key = lambda layer, p: (layer, round(p[0] * 10), round(p[1] * 10))
    for t in d['tracks']:
        if t['net'] == net:
            a, b = key(t['layer'], t['a']), key(t['layer'], t['b'])
            n = max(abs(a[1] - b[1]), abs(a[2] - b[2]))
            cells = [(a[0], a[1] + (b[1] - a[1]) * i // n, a[2] + (b[2] - a[2]) * i // n) for i in range(n + 1)]
            for p, q in zip(cells, cells[1:]):
                link(p, q, math.dist(p[1:], q[1:]) / 10 / t['w'] * SQUARE)
    for v in d['vias']:
        if v['net'] == net:
            here = [key(layer, v['at']) for layer in L.ROUTED]
            for q in here[1:]:
                link(here[0], q, 0.001)
    ends = {}
    for ref, part in d['parts'].items():
        for n, s in pads(d, ref).items():
            if part['nets'].get(n) == net:
                ends[ref, n] = (ref, n)
                through = max(G.pads(part['footprint'])[n]['drill']) > 0
                for cell in list(graph):
                    if isinstance(cell[1], int) and (through or cell[0] == L.B) and G.clearance(s, ('circle', cell[1] / 10, cell[2] / 10, 0)) <= 1e-6:
                        link((ref, n), cell, 0.0)
    best, before, queue = {start: 0.0}, {}, [(0.0, str(start), start)]
    while queue:
        r, _, node = heapq.heappop(queue)
        if r > best[node]:
            continue
        for other, step in graph.get(node, {}).items():
            if r + step < best.get(other, 9e9):
                best[other], before[other] = r + step, node
                heapq.heappush(queue, (r + step, str(other), other))
    out = {}
    for end in ends:
        edges, node = {}, end
        while node in before:
            edges[frozenset((node, before[node]))] = graph[node][before[node]]
            node = before[node]
        out[end] = edges if end in best else None
    return out


def return_error(d) -> tuple[float, float]:
    """(mV at the pins of P1 that the octave ladder returns to, mV at the base trimmer) from the direct currents of the board."""
    way = paths(d, 'REF_RTN', ('U2', '4'))
    # Ladder 1 mA and three potentiometers 0.5 mA each return over P1, taken once on each of its two pins; RV102 0.5 mA.
    def drop(at, currents):
        return 1000 * sum(i * sum(r for e, r in way[at].items() if e in way[src]) for src, i in currents.items())
    worst = max(drop(('P1', pin), {('P1', pin): 0.0025, ('RV102', '1'): 0.0005}) for pin in ('2', '9'))
    return worst, drop(('RV102', '1'), {('P1', '2'): 0.0025, ('RV102', '1'): 0.0005})


def features(d):
    out = []
    for p in d['parts'].values():
        out += G.placed_features(p, d['thickness'])
    front = I.FRONT_Z[L.VARIANT]
    return G.stacked(out, front, 'core')


def check(d) -> tuple[list[str], list[tuple[str, str, str]]]:
    issues, rows = [], []

    def need(name, value, limit, least=True, unit='mm', digits=2):
        rows.append((name, f'{value:.{digits}f} {unit}', f'{"at least" if least else "at most"} {limit:g} {unit}'))
        if (value < limit - 1e-6) if least else (value > limit + 1e-6):
            issues.append(f'{name}: {value:.3f} {unit}, needs {"at least" if least else "at most"} {limit:g}')

    # Frozen interface
    face = json.loads((HERE.parents[1] / 'shared/interface.json').read_text())
    x, y = face['boards']['outline_x'], face['boards']['outline_y']
    if any(abs(a - b) > 1e-6 for a, b in zip(d['outline'], (x[0], y[0], x[1], y[1]))) or d['thickness'] != face['boards']['thickness']:
        issues.append('interface: board outline or thickness differs')
    if {k: (round(v[0], 3), round(v[1], 3)) for k, v in d['holes'].items()} != {k: tuple(v) for k, v in face['spacers']['positions'].items()}:
        issues.append('interface: spacer holes differ')
    for ref, c in face['connectors'].items():
        p = d['parts'][ref]
        if (round(p['x'], 3), round(p['y'], 3), p['rot'], p['rear'], p['footprint']) != (c['pin1_x'], c['pin1_y'], c['rotation'], False, c['core_board_front']['footprint']):
            issues.append(f'interface: {ref} position, side or footprint differs')
        if {n: spec.plain(v) for n, v in p['nets'].items()} != c['pins']:
            issues.append(f'interface: {ref} pin nets differ')
    # Sides and layers
    for ref, p in d['parts'].items():
        if p['rear'] == (ref in face['connectors']):
            issues.append(f'{ref} is on the wrong side')
    if d['layers'] not in (list(L.LAYERS), [L.F, L.B, L.IN1, L.IN2]):
        issues.append(f'layers are {d["layers"]}')
    planes = {(net, layer): n for net, layer, n in d['zones']}
    for net, layer in (('GND', L.F), ('VCC', L.IN1), ('GND', L.IN2), ('GND', L.B)):
        if (net, layer) not in planes:
            issues.append(f'layer order: no {net} area on {layer}')
    if planes.get(('GND', L.IN2)) != 1:
        issues.append('layer order: the ground plane is not one piece')
    if any(t['layer'] == L.IN2 for t in d['tracks']):
        issues.append('layer order: a track cuts the ground plane')
    # Bodies, joints, cable, screws
    solid = features(d)
    spacers = [f for f in I.spacer_features() if f['name'] != 'screw-front']
    issues += [f'fit: {c}' for c in G.conflicts(solid + spacers, PART_GAP)]
    flat = [f for f in solid if f['group'] == 'rear' and f['name'] in ('package', 'insulator')]
    x0, y0, x1, y1 = d['outline']
    need('package to the board edge', min(min(s[1] - x0, x1 - s[3], s[2] - y0, y1 - s[4]) for f in flat for s in [f['shape']]), EDGE)
    screws = [f for f in spacers if f['name'] == 'screw-rear']
    need('rear part to a spacer screw head', min(G.clearance(f['shape'], s['shape']) for f in flat for s in screws), PART_GAP)
    cable = next(f for f in solid if f['name'] == 'idc-socket')
    need('mated cable socket to another part, in plan', min(G.clearance(f['shape'], cable['shape']) for f in flat if f['ref'] != 'core.P3'), 1.0)
    need('tallest rear part besides P3', max(G.HEIGHTS[p['footprint']] for r, p in d['parts'].items() if p['footprint'] in G.HEIGHTS), 8.9, False)
    tails = min(f['z'][0] for f in solid if f['ref'][5:] not in face['connectors'])
    need('header joints to the control board', tails - I.CONTROL_FRONT - I.BOARD_T, STACK_GAP)
    # The same collision check as hardware/assembly, with both real boards
    issues += [f'module: {i}' for i in trial.check({spec.CONTROL: d['control'], spec.CORE: d['parts']})]
    # Oscillator chip
    u1 = pads(d, 'U1')
    need('room beside the pads of U1 for an iron', min(G.clearance(f['shape'], s) for f in flat if f['ref'] != 'core.U1' for s in u1.values()), IRON_ROOM)
    centre = lambda r: (d['parts'][r]['x'], d['parts'][r]['y'])
    for ref in ('U1', 'U2', 'Q1'):
        for warm, limit in HEAT.items():
            need(f'{ref} to {"U3" if len(warm) == 1 else "the nearest diode or fuse"}', min(math.dist(centre(ref), centre(w)) for w in warm), limit, digits=0)
    for cap, (own, ref, pin) in SUPPLY.items():
        if d['parts'][cap]['nets'][own] != d['parts'][ref]['nets'][pin]:
            issues.append(f'decoupling: {cap} is not on the net of {ref} pin {pin}')
    far = {c: G.clearance(pads(d, c)[own], pads(d, ref)[pin]) for c, (own, ref, pin) in SUPPLY.items()}
    worst = max(far, key=far.get)
    need(f'farthest supply capacitor, {worst} to {SUPPLY[worst][1]}', far[worst], DECOUPLING_MAX, False)
    # Sensitive nets
    for net in L.SENSITIVE:
        if any(t['net'] == net and t['layer'] != L.B for t in d['tracks']) or any(v['net'] == net for v in d['vias']):
            issues.append(f'sensitive: {spec.plain(net)} leaves the rear layer')
    for net, limit in LENGTH_MAX.items():
        length = sum(math.dist(t['a'], t['b']) for t in d['tracks'] if t['net'] == net)
        need(f'track length of {spec.plain(net)}', length, limit, False, digits=1)
    noise = copper(d, L.NOISY)
    need('TIMING track to a fast track on the rear', track_gap(copper(d, ('/vco/TIMING',)), noise), TIMING_TO_NOISE)
    need('SUM track to a fast track on the rear', track_gap(copper(d, ('SUM',)), noise), SUM_TO_NOISE)
    q = L.QUIET_AREA
    inside = [t for t in d['tracks'] if t['net'] in L.NOISY and any(q[0] < p[0] < q[2] and q[1] < p[1] < q[3] for p in (t['a'], t['b']))]
    if inside:
        issues.append(f'sensitive: fast tracks {sorted({t["net"] for t in inside})} enter the oscillator area')
    # Returns
    base = paths(d, 'VEE5', ('U1', '3'))
    for ref, pin in (('R202', '2'), ('RV201', '1')):
        need(f'{ref} back to pin 3 of U1', 1000 * sum(base[ref, pin].values()), 25, False, 'mΩ', 1)
    tap, trimmer = return_error(d)
    need('return drop at P1 for 2.5 mA', tap, RETURN_MAX, False, 'mV', 3)
    need('return drop at the base trimmer', trimmer, RETURN_MAX, False, 'mV', 3)
    joint = [r for r, p in d['parts'].items() if set(p['nets'].values()) == {'REF_RTN', 'GND'}]
    if joint != ['R2']:
        issues.append(f'returns: REF_RTN and GND are joined by {joint}')
    need('R2 to pin 4 of U2', G.clearance(pads(d, 'R2')['1'], pads(d, 'U2')['4']), 5.0, False)
    ground = [s for n, s in pads(d, 'P3').items() if d['parts']['P3']['nets'][n] == 'GND']
    for cap, pin in (('C1', '2'), ('C2', '1')):
        need(f'{cap} ground pad to a ground pin of P3', min(G.clearance(pads(d, cap)[pin], s) for s in ground), 12.0, False)
    # Trimmers and probe pads
    for ref, label in L.TRIMMERS.items():
        if label not in d['texts'] or math.dist(d['texts'][label], centre(ref)) > 4.0:
            issues.append(f'marks: {ref} has no label {label} beside it')
        if G.clearance(G.place(G.courtyard(spec.TRIM_FP), *centre(ref), d['parts'][ref]['rot'], True), cable['shape']) < 2.0:
            issues.append(f'marks: {ref} is under the cable')
    for label, (net, *_) in L.PROBES.items():
        found = [p for p in d['probes'] if p['net'] == net]
        if len(found) != 1 or not found[0]['mask'] or found[0]['d'] < 1.4:
            issues.append(f'marks: no open probe pad for {label}')
            continue
        disc = ('circle', *found[0]['at'], found[0]['d'])
        if label not in d['texts'] or math.dist(d['texts'][label], found[0]['at']) > 2.0:
            issues.append(f'marks: probe pad {label} has no label')
        if min(G.clearance(f['shape'], disc) for f in flat + screws) < 0.3 or G.clearance(cable['shape'], disc) < 2.0:
            issues.append(f'marks: probe pad {label} is not free')
    return issues, rows


def mutations(d) -> int:
    def case(change):
        m = copy.deepcopy(d)
        change(m)
        return m

    def shift(ref, **by):
        return lambda m: m['parts'][ref].update({k: m['parts'][ref][k] + v for k, v in by.items()})

    def swap_pins(m):
        n = m['parts']['P1']['nets']
        n['4'], n['5'] = n['5'], n['4']

    def add_track(net, layer, a, b):
        return lambda m: m['tracks'].append(dict(net=net, layer=layer, w=0.25, a=a, b=b))
    u1, cap = d['parts']['U1'], pads(d, 'U1')['11']
    cases = {
        'a socket moved by 0.1 mm': (shift('P2', x=0.1), 'interface: P2 position'),
        'two socket pins exchanged': (swap_pins, 'interface: P1 pin nets'),
        'a moved spacer hole': (lambda m: m['holes'].update(M1=(5.0, 36.3, 3.2)), 'spacer holes differ'),
        'a wider board': (lambda m: m.update(outline=(0.0, *d['outline'][1:])), 'outline'),
        'a control board resistor under the core board socket': (lambda m: m['control']['R1'].update(x=20.0, y=36.3), 'module: '),
        'a control board plug one pin off': (lambda m: m['control']['P1'].update(x=m['control']['P1']['x'] + 2.54), 'module: P1 pin'),
        'a resistor on the front': (lambda m: m['parts']['R101'].update(rear=False), 'wrong side'),
        'ground and supply layers exchanged': (lambda m: m.update(zones=[(n, {L.IN1: L.IN2, L.IN2: L.IN1}.get(a, a), c) for n, a, c in m['zones']]), 'layer order'),
        'a track in the ground plane': (add_track('VEE', L.IN2, (10, 60), (30, 60)), 'cuts the ground plane'),
        'a part under a spacer screw': (lambda m: m['parts']['R101'].update(x=4.9, y=34.0), 'M1'),
        'a part in the power header': (lambda m: m['parts']['C2'].update(x=6.0, y=108.0), 'P3'),
        'a part at the board edge': (lambda m: m['parts']['R101'].update(x=1.0, y=60.0), 'board edge'),
        'a part beside the pads of U1': (lambda m: m['parts']['R101'].update(x=u1['x'] + 4.8, y=u1['y']), 'iron'),
        'the regulator beside U1': (lambda m: m['parts']['U3'].update(x=30.0, y=60.0), 'U1 to U3'),
        'a distant supply capacitor': (shift('C105', y=-8), 'C105 to U6'),
        'a supply capacitor on another net': (lambda m: m['parts']['C201']['nets'].update({'1': 'VEE'}), 'decoupling: C201'),
        'a sensitive net on the front': (add_track('SUM', L.F, (15, 44), (16, 44)), 'SUM leaves the rear'),
        'a long timing track': (add_track('/vco/TIMING', L.B, (5, 55), (18, 55)), 'length of TIMING'),
        'a sync track along TIMING': (add_track('SYNC_GATE', L.B, (middle(cap)[0] - 3, middle(cap)[1] + 0.5), middle(cap)), 'TIMING track to a fast track'),
        'a pulse track through the oscillator area': (add_track('PULSE_RAW', L.F, (10, 50), (15, 50)), 'enter the oscillator area'),
        'a thin reference return': (lambda m: [t.update(w=0.05) for t in m['tracks'] if t['net'] == 'REF_RTN'], 'return drop'),
        'a second joint of the returns': (lambda m: m['parts']['R105']['nets'].update({'1': 'GND'}), 'joined by'),
        'exchanged trimmer labels': (lambda m: m['texts'].update({'BASE': m['texts']['LEVEL'], 'LEVEL': m['texts']['BASE']}), 'no label BASE'),
        'a masked probe pad': (lambda m: m['probes'][0].update(mask=False), 'no open probe pad'),
        'a probe pad under a part': (lambda m: m['probes'][0].update(at=[u1['x'], u1['y']]), 'marks'),
    }
    failed = 0
    for name, (change, want) in cases.items():
        found = [i for i in check(case(change))[0] if want in i]
        if not found:
            print(f'FAIL not detected: {name}')
            failed += 1
    if not failed:
        print(f'PASS {len(cases)} mutations of the core board are detected')
    return failed


def report(rows) -> str:
    return ('# Core board: measured from the board file\n\nWritten by `fit.py --report`. Calculations from drawings and the board file, not measurements of a real board.\n\n'
            '| Check | Value | Limit |\n| --- | --- | --- |\n' + ''.join(f'| {a} | {b} | {c} |\n' for a, b, c in rows))


def main() -> int:
    d = read()
    issues, rows = check(d)
    for i in issues:
        print('FAIL', i)
    if '--report' in sys.argv:
        REPORT.write_text(report(rows))
    elif not REPORT.exists() or REPORT.read_text() != report(rows):
        issues.append('report')
        print('FAIL fit-report.md differs from the board; run fit.py --report')
    if '-v' in sys.argv or '--report' in sys.argv:
        for row in rows:
            print('    ' + ' | '.join(row))
    if issues:
        return 1
    print(f'PASS core board: {len(d["parts"])} parts, {len(rows)} measured limits, interface {I.REVISION}')
    return mutations(d) if '--mutate' in sys.argv else 0


if __name__ == '__main__':
    raise SystemExit(main())
