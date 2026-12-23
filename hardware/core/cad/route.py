#!/usr/bin/env python3
"""Make the tracks of the core board: writes routes.json from layout.py with the grid router in route.cpp.

    python3 hardware/core/cad/route.py          # needs g++; about a minute

Only needed after a change of layout.py or of the circuit. build.py reads routes.json, and the board test compares the
digest in it with the current input, so stale tracks are reported.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
CAD = Path(__file__).resolve().parent
sys.path.insert(0, str(CAD))
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402

OUT = CAD / 'routes.json'
STEP = 0.1
GND, VCC = 'GND', 'VCC'


def copper() -> list[dict]:
    """Every pad and probe: net, routed layers it is on, shape."""
    nets, out = L.spec.nets(L.VARIANT), []
    for ref, (x, y, rot) in sorted(L.positions().items()):
        fp = L.spec.placed(L.VARIANT)[ref]['footprint']
        rear = fp not in L.spec.FRONT_FP
        for name, pad in G.pads(fp).items():
            through = max(pad['drill']) > 0
            out.append(dict(ref=ref, pad=name, net=nets[ref, name], layers=7 if through else 4, through=through,
                            shape=G.place(G.pad_shape(name, fp), x, y, rot, rear)))
    for label, (net, x, y) in L.PROBES.items():
        out.append(dict(ref=f'probe {label}', pad='1', net=net, layers=4, through=False, shape=('circle', x, y, L.PROBE_D)))
    return out


def _shape(s) -> str:
    return f'0 {s[1]:.4f} {s[2]:.4f} {s[3] / 2:.4f} 0' if s[0] == 'circle' else '1 ' + ' '.join(f'{v:.4f}' for v in s[1:])


def problem() -> tuple[str, list[str]]:
    pads = copper()
    names = sorted({p['net'] for p in pads if p['net']})
    number = {n: i for i, n in enumerate(names)}
    rows = [f'{L.BOARD_X[0]} {L.BOARD_Y[0]} {L.BOARD_X[1]} {L.BOARD_Y[1]} {len(L.WIDTHS)}', ' '.join(str(w / 2) for w in L.WIDTHS), str(len(pads))]
    # An open pin gets a number of its own, so nothing connects to it.
    rows += [f'{number[p["net"]] if p["net"] else 1000 + i} {p["layers"]} {_shape(p["shape"])}' for i, p in enumerate(pads)]
    blocks = [f'7 0 0 {x} {y} {L.I.SPACER_KEEP_OUT / 2 + 0.1} 0' for x, y in L.SPACERS.values()]
    routes, owner = [], []                      # (name, net, width, layers, plane, via cost, pads)

    def add(name, net, width, layers, plane, via, members):
        routes.append(f'{name.replace(" ", "_")} {number[net]} {L.WIDTHS.index(width)} {layers} {int(plane)} {via} {len(members)} {" ".join(map(str, members))}')
        owner.append(net)
    members = {n: [i for i, p in enumerate(pads) if p['net'] == n] for n in names}
    for net in L.SENSITIVE:
        add(net, net, 0.25, 4, False, 1, members[net])
    for net, width in L.PLANES.items():
        for i in members[net]:
            if not pads[i]['through']:
                add(f'{net}:{pads[i]["ref"]}.{pads[i]["pad"]}', net, width, 4, True, 1, [i])
    for net, width in {**L.POWER_NETS, **L.RAIL_NETS}.items():
        add(net, net, width, 7, False, 25, members[net])
    span = lambda net: sum(max(c) - min(c) for c in zip(*[(p['shape'][1], p['shape'][2]) for i in members[net] for p in [pads[i]]]))
    done = {*L.SENSITIVE, *L.PLANES, *L.POWER_NETS, *L.RAIL_NETS}
    for net in sorted((n for n in names if n not in done and len(members[n]) > 1), key=span):
        add(net, net, 0.25, 7, False, 15, members[net])
    # Extra cost keeps other tracks off the sensitive pads and fast edges out of the oscillator area.
    others = [i for i, n in enumerate(owner) if n not in L.SENSITIVE and n not in L.PLANES]
    fast = [i for i, n in enumerate(owner) if n in L.NOISY]
    soft = [(3, 0.9, 4, p['shape'], others) for p in pads if p['net'] in L.SENSITIVE]
    soft.append((5, 0.1, 7, ('rect', *L.QUIET_AREA), fast))
    # Room for the thermal spokes of the ground pins on the outer layers.
    soft += [(6, 1.0, 5, p['shape'], [i for i, n in enumerate(owner) if n not in L.PLANES]) for p in pads if p['through'] and p['net'] == GND]
    rows += [str(len(blocks)), *blocks, str(len(routes)), *routes, str(len(soft))]
    rows += [f'{cost} {reach} {layers} {_shape(shape)} {len(who)} {" ".join(map(str, who))}' for cost, reach, layers, shape, who in soft]
    return '\n'.join([*rows, str(number[GND])]) + '\n', owner


def digest() -> str:
    return hashlib.sha256(problem()[0].encode() + (CAD / 'route.cpp').read_bytes()).hexdigest()


def main() -> int:
    text, owner = problem()
    widths = {**{n: 0.25 for n in owner}, **L.PLANES, **L.POWER_NETS, **L.RAIL_NETS}
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / 'in').write_text(text)
        subprocess.run(['g++', '-O2', '-std=c++17', '-o', d / 'route', CAD / 'route.cpp'], check=True)
        if subprocess.run([d / 'route', d / 'in', d / 'out']).returncode:
            print('FAIL routing is not complete; routes.json is unchanged')
            return 1
        tracks, vias = [], []
        for line in (d / 'out').read_text().splitlines():
            kind, *v = line.split()
            v = [int(x) for x in v]
            mm = [round(x * STEP, 1) for x in v]
            if kind == 'track':
                tracks.append([owner[v[0]], L.ROUTED[v[1]], widths[owner[v[0]]], [[a, b] for a, b in zip(mm[2::2], mm[3::2])]])
            elif kind == 'via':
                vias.append([owner[v[0]], *mm[1:]])
            else:
                vias.append([GND, *mm])
    lines = lambda rows: ',\n'.join('  ' + json.dumps(r) for r in rows)
    OUT.write_text(f'{{"input_sha256": "{digest()}",\n "tracks": [\n{lines(tracks)}],\n "vias": [\n{lines(vias)}]}}\n')
    print(f'{len(tracks)} tracks, {len(vias)} vias')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
