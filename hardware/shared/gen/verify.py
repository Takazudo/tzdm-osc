#!/usr/bin/env python3
"""Schematic gate for both boards, from KiCad's own ERC and netlist exports.

    python3 verify.py [--mutate]

check_nets() traces each board from its connectors with the data sheet pin numbers below, without reading the specification: it
also runs on the pad nets of a board file. check_mating() compares the connector pins of the two boards. The netlist is then
compared with the specification, and every part with the component inventory. --mutate breaks a copy once per rule and requires
the matching finding.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec  # noqa: E402

REPO = HERE.parents[2]
KICAD = '10.0.9'
INVENTORY = REPO / '.claude/skills/component-spec-audit/references/inventory.json'
FIELDS = ('MPN', 'Manufacturer', 'LCSC')
KINDS = {line[3]: kind for kind, line in spec.LINES.items()}

# Data sheet pins.
HEADER = {'-12': ('1', '2'), 'gnd': ('3', '4', '5', '6', '7', '8'), '+12': ('9', '10')}  # Doepfer A-100 10-pin bus
OPA = (('1', '2', '3'), ('7', '6', '5'), ('8', '9', '10'), ('14', '13', '12'))           # OPA4197 PW (SBOS737): out, in-, in+; V+ 4, V- 11
LM393 = (('1', '2', '3'), ('7', '6', '5'))                                                # LM393B PW (SNOSBJ6): out, in-, in+; V+ 8, GND 4
VCO = dict(scale1='1', scale2='2', vee='3', pulse='4', pwm='5', hard='6', hf='7', saw='8', soft='9', tri='10', cap='11', gnd='12',
           linear='13', scale='14', freq='15', vcc='16')                                  # AS3340 data sheet 2020 v7, printed page 2
REF = dict(vin='2', gnd='4', nr='5', out='6')                                             # REF5050 DGK (SBOS410)
REG = dict(out='1', gnd='5', vin=('2', '3', '6', '7'))                                    # MC79L05 D (SLVS011)
MUX = dict(s1='3', sel1='1', d1='2', vdd='13', vss='4', gnd='5')                          # TMUX6112 PW: channel 1 and supplies
MUX_SPARE = ('14', '16', '15', '11', '9', '10', '6', '8', '7')
PAIR = ({'e': '1', 'b': '2', 'c': '6'}, {'e': '4', 'b': '5', 'c': '3'})                    # BCM847BS SOT363
LOW, HIGH, MID = '1', '2', '3'                       # BAV199 and BAT54S, SOT-23: anode 1, cathode 2, series midpoint 3
CATHODE, ANODE = '1', '2'                            # D_SMA footprint: pad 1 is the cathode band
CCW, WIPER, CW = '1', '2', '3'                       # PTV09A and TC33X
OCTAVE = dict(common=('1', '10'), taps=('2', '3', '4', '5', '6', '7'), dummy=('8', '9'), mount=('MP1', 'MP2'))  # SRBV160803 drawing 7


def kicad(*args) -> str:
    r = subprocess.run(['kicad-cli', *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f'kicad-cli {" ".join(map(str, args))} failed: {r.stdout}{r.stderr}')
    return r.stdout.strip()


def read_netlist(path: Path):
    """({net name: set of (ref, pin)}, {ref: (MPN, manufacturer, LCSC code, footprint)})."""
    root = ET.parse(path).getroot()
    nets = {n.get('name'): {(x.get('ref'), x.get('pin')) for x in n.iter('node')} for n in root.iter('net')}
    parts = {c.get('ref'): (*(c.findtext(f'fields/field[@name="{f}"]') or '' for f in FIELDS), c.findtext('footprint').split(':')[-1])
             for c in root.iter('comp')}
    return nets, parts


class Trace:
    """Follows nets through parts, and collects findings instead of stopping."""

    def __init__(self, nets, kinds):
        self.nets, self.kinds, self.errors = nets, kinds, []
        self.at = {node: name for name, nodes in nets.items() for node in nodes}

    def need(self, ok, message):
        if not ok:
            self.errors.append(message)
        return ok

    def one(self, kind) -> str:
        found = [r for r, k in self.kinds.items() if k == kind]
        self.need(len(found) == 1, f'expected one {kind}, found {found}')
        return found[0] if found else ''

    def ends(self, ref):
        """The two nets of a two-pin part, or of a trimmer wired as a variable resistor."""
        a, b, c = (self.at.get((ref, p)) for p in '123')
        if self.kinds.get(ref, '').startswith('trim'):
            return (a, c) if b in (a, c) and a != c else (None, None)
        return a, b

    def beyond(self, net, kind):
        """{ref: far net} of the two-pin parts of one kind on a net."""
        out = {}
        for ref in sorted({r for r, _ in self.nets.get(net, ()) if self.kinds.get(r) == kind}):
            a, b = self.ends(ref)
            if net in (a, b):
                out[ref] = b if net == a else a
        return out

    def chain(self, net, kinds, end, label):
        """Exactly one series path of these parts from net to end; the nets between hold nothing else."""
        paths = [(net, ())]
        for n, kind in enumerate(kinds):
            paths = [(far, (*seen, ref)) for at, seen in paths for ref, far in self.beyond(at, kind).items()
                     if ref not in seen and (n == len(kinds) - 1 or len({r for r, _ in self.nets.get(far, ())}) == 2)]
        arrived = [seen for far, seen in paths if far == end]
        self.need(len(arrived) == 1, f'{label}: {len(arrived)} paths {" + ".join(kinds)} from {net} to {end}, expected one; they reach {sorted({str(p[0]) for p in paths})}')

    def only(self, net, want, label):
        """The kinds of the parts on a net, each with its count."""
        have = sorted(self.kinds[r] for r in {r for r, _ in self.nets.get(net, ())})
        self.need(have == sorted(want), f'{label}: {net} holds {have}, expected {sorted(want)}')

    def amp(self, plus, label):
        """(output net, inverting net) of the only amplifier whose non-inverting input is on a net."""
        found = [(r, o, i) for r, k in self.kinds.items() if k == 'opamp' for o, i, p in OPA if self.at.get((r, p)) == plus]
        if not self.need(len(found) == 1, f'{label}: expected one amplifier input on {plus}, found {[f[0] for f in found]}'):
            return None, None
        ref, o, i = found[0]
        return self.at.get((ref, o)), self.at.get((ref, i))

    def follower(self, plus, label):
        out, minus = self.amp(plus, label)
        self.need(out is not None and out == minus, f'{label}: not a follower')
        return out

    def loose(self, node):
        net = self.at.get(node)
        return net is None or (len(self.nets[net]) == 1 and net.startswith('unconnected-'))


def _control(t: Trace) -> None:
    g, rtn, ref5 = spec.GND, spec.REF_RTN, spec.REF5
    sw = t.one('octave')
    for p in OCTAVE['common']:
        t.need(t.at.get((sw, p)) == 'OCT_SEL', f'octave switch: common terminal {p} is on {t.at.get((sw, p))}')
    taps = [t.at.get((sw, p)) for p in OCTAVE['taps']]
    t.need(taps[0] == rtn and taps[-1] == ref5, f'octave switch: terminals 2 and 7 are on {taps[0]} and {taps[-1]}')
    for n, (a, b) in enumerate(zip(taps, taps[1:])):
        t.need(list(t.beyond(b, '1k0.1').values()).count(a) == 1, f'octave switch: no single ladder resistor from terminal {n + 2} to {n + 3}')
    for p in taps[1:-1]:
        t.need(len(t.nets.get(p, ())) == 3, f'octave switch: ladder tap {p} is loaded')
    for p in OCTAVE['dummy']:
        t.need(t.loose((sw, p)), f'octave switch: dummy terminal {p} is on {t.at.get((sw, p))}')
    for p in OCTAVE['mount']:
        t.need(t.at.get((sw, p)) == g, f'octave switch: mounting leg {p} is on {t.at.get((sw, p))}')
    pots = {}
    for r, k in t.kinds.items():
        if k in ('pot click', 'small click', 'small'):
            pots[t.at.get((r, WIPER))] = (t.at.get((r, CCW)), t.at.get((r, CW)), k.endswith('click'))
            t.need(t.at.get((r, '4')) == t.at.get((r, '5')) == g, f'{r}: mounting tabs are not on GND')
    want = {'TUNE_W': (rtn, ref5, True), 'FINE_W': (rtn, ref5, True), 'PW_W': (rtn, ref5, False), 'FM_W': (g, 'FM_BUF', True), 'PWM_W': (g, 'PWM_BUF', True)}
    for name, ends in want.items():
        t.need(pots.get(name) == ends, f'pot {name}: ends counter-clockwise and clockwise, and centre click are {pots.get(name)}, expected {ends}')
    two, three = t.one('toggle2'), t.one('toggle3')
    t.need([t.at.get((two, p)) for p in '23'] == ['RANGE_CTL', ref5] and t.loose((two, '1')), 'range toggle: wrong terminals')
    t.need([t.at.get((three, p)) for p in '123'] == ['HARD_DRV', 'SYNC_GATE', 'SOFT_DRV'], 'sync toggle: wrong terminals')
    tips = {}
    for r, k in t.kinds.items():
        if k == 'jack':
            tips[t.at.get((r, 'T'))] = r
            t.need(t.at.get((r, 'S')) == g, f'{r}: sleeve is on {t.at.get((r, "S"))}')
    for name in ('PITCH_IN', 'FM_IN', 'PWM_IN', 'SYNC_IN', 'SIN', 'TRI', 'SAW', 'PUL'):
        r = tips.get(name)
        if t.need(r is not None, f'no jack on {name}'):
            t.need(t.at.get((r, 'TN')) == g if name.endswith('_IN') else t.loose((r, 'TN')), f'{r} {name}: switch contact is on {t.at.get((r, "TN"))}')


def _power(t: Trace, vee5) -> None:
    g, vcc, vee, rtn, ref5 = spec.GND, spec.VCC, spec.VEE, spec.REF_RTN, spec.REF5
    header = t.one('power')
    rail = {name: {t.at.get((header, p)) for p in pins} for name, pins in HEADER.items()}
    t.need(rail['gnd'] == {g}, f'power header ground pins are on {rail["gnd"]}')
    for name, supply, first in (('+12', vcc, ANODE), ('-12', vee, CATHODE)):
        if not t.need(len(rail[name]) == 1, f'power header {name} V pins are on {rail[name]}'):
            continue
        raw = next(iter(rail[name]))
        diode = t.beyond(raw, 'schottky')
        t.need(len(diode) == 1 and t.at.get((next(iter(diode)), first)) == raw, f'{name} V entry: the Schottky diode is missing or reversed')
        t.chain(raw, ('schottky', 'fuse'), supply, f'{name} V entry')
        t.need(g in t.beyond(supply, '10u').values(), f'{supply} has no bulk capacitor')
    u = t.one('reg-5')
    t.need({t.at.get((u, p)) for p in REG['vin']} == {vee} and t.at.get((u, REG['gnd'])) == g, '-5 V regulator: input or ground pin is wrong')
    for net in (vee, vee5):
        t.need(list(t.beyond(net, '1u').values()) == [g], f'-5 V regulator: no 1 uF capacitor on {net}')
    u = t.one('reference')
    t.need([t.at.get((u, REF[p])) for p in ('vin', 'gnd', 'out')] == [vcc, rtn, ref5], '5 V reference: supply, ground or output pin is wrong')
    t.need(rtn in t.beyond(t.at.get((u, REF['nr'])), '1u').values(), '5 V reference: no noise capacitor on pin 5')
    t.chain(ref5, ('1.2R', '10u'), rtn, '5 V reference output capacitor')
    joints = [r for r, k in t.kinds.items() if k == '0R' and set(t.ends(r)) == {g, rtn}]
    t.need(len(joints) == 1 and g != rtn, f'REF_RTN and GND are joined by {joints}')


def _input(t: Trace, net, label):
    """Series node behind the 4.7 k of a protected input."""
    t.need(spec.GND in t.beyond(net, '100k').values(), f'{label}: no 100 k load')
    far = list(t.beyond(net, '4.7k').values())
    if not t.need(len(far) == 1, f'{label}: expected one 4.7 k on {net}'):
        return None
    clamps = [r for r, p in t.nets[far[0]] if t.kinds[r] == 'clamp' and p == MID]
    t.need(len(clamps) == 1 and t.at.get((clamps[0], LOW)) == spec.VEE and t.at.get((clamps[0], HIGH)) == spec.VCC,
           f'{label}: the clamp is missing or not between the rails')
    return far[0]


def _attenuverter(t: Trace, name):
    """Output net of buffer and inverting stage; the pot is on the control board."""
    buffer = t.follower(_input(t, f'{name}_IN', name), f'{name} buffer')
    t.need(buffer == f'{name}_BUF', f'{name} buffer drives {buffer}')
    out, minus = t.amp(f'{name}_W', f'{name} attenuverter')
    t.need(sorted(map(str, t.beyond(minus, '10k').values())) == sorted(map(str, (out, buffer))), f'{name} attenuverter: wrong 10 k pair')
    t.chain(out, ('22p',), minus, f'{name} attenuverter stability')
    return out


def _core(t: Trace) -> None:
    g, vcc, vee, rtn, ref5 = spec.GND, spec.VCC, spec.VEE, spec.REF_RTN, spec.REF5
    u = t.one('vco')
    pin = {name: t.at.get((u, p)) for name, p in VCO.items()}
    vee5, total = pin['vee'], pin['freq']
    t.need(pin['vcc'] == vcc and pin['gnd'] == g, 'VCO: supply pins are wrong')
    t.need(vee5 == t.at.get((t.one('reg-5'), REG['out'])) and vee5 != vee, f'VCO pin 3 is on {vee5}, not on the -5 V regulator')
    _power(t, vee5)
    # Faults of the original draft, against the data sheet (printed pages 2 and 5).
    t.chain(pin['scale1'], ('24k', 'trim10k'), vee5, 'RZ at pin 1')
    t.chain(pin['scale2'], ('5.76k0.1',), vee5, 'RT at pin 2')
    t.only(pin['scale1'], ['vco', '24k'], 'pin 1')
    t.only(pin['scale2'], ['vco', '5.76k0.1'], 'pin 2')
    t.only(pin['hf'], ['vco', 'trim20k'], 'pin 7')
    trimmer = t.one('trim20k')
    t.need({t.at.get((trimmer, CCW)), t.at.get((trimmer, CW))} == {g, pin['hf']}, 'HF trimmer: ends are not on pin 7 and GND')
    t.chain(t.at.get((trimmer, WIPER)), ('1M',), total, 'HF trimmer wiper to pin 15')
    t.only(t.at.get((trimmer, WIPER)), ['trim20k', '1M'], 'HF trimmer wiper')
    t.chain(total, ('470R', '10n'), g, 'pin 15 stability')
    t.chain(pin['linear'], ('470R', '10n'), g, 'pin 13 stability')
    t.chain(pin['linear'], ('1.2M',), pin['vcc'], 'pin 13 reference current from the supply of pin 16')
    t.only(pin['linear'], ['vco', '470R', '1.2M'], 'pin 13')
    t.only(pin['scale'], ['vco', '1.5k0.1'], 'pin 14')
    t.chain(pin['scale'], ('1.5k0.1', 'trim500'), g, 'RS at pin 14')
    t.only(total, ['vco', 'trim1k', '390R', '470R', '124k', '2.49M', '499k', '499k', '200k', '1M'], 'pin 15')
    low = [r for r, _ in t.nets.get(total, ()) if t.kinds[r][0] in '0123456789' and t.kinds[r] != '10n' and {vee, vee5, g} & set(t.ends(r))]
    t.need(not low, f'pin 15: {low} can draw current out of the pin')
    # Pitch currents.
    pitch = t.follower(_input(t, 'PITCH_IN', '1V/OCT'), '1V/OCT follower')
    t.chain(pitch, ('100k0.1', 'trim1k'), total, '1V/OCT to pin 15')
    held = next(iter(t.beyond('OCT_SEL', '1k').values()), None)
    t.only(held, ['1k', '100n', '22M', 'opamp'], 'octave filter')
    t.chain(t.follower(held, 'octave follower'), ('100k0.1', '390R'), total, 'octave to pin 15')
    t.chain('TUNE_W', ('124k',), total, 'TUNE to pin 15')
    t.chain('FINE_W', ('2.49M',), total, 'FINE to pin 15')
    bias = t.beyond(total, '499k')
    wiper = [far for far in bias.values() if far != ref5]
    t.need(list(bias.values()).count(ref5) == 1 and len(wiper) == 1, f'bias currents come from {sorted(bias.values())}')
    base = [r for r, p in t.nets.get(wiper[0] if wiper else None, ()) if t.kinds[r] == 'trim10k' and p == WIPER]
    t.need(len(base) == 1 and [t.at.get((base[0], p)) for p in (CCW, CW)] == [rtn, ref5], 'base frequency trimmer is not across the reference')
    t.chain(_attenuverter(t, 'FM'), ('200k',), total, 'FM to pin 15')
    # Timing and range.
    t.only(pin['cap'], ['vco', '1n', '100n-c0g'], 'timing capacitor')
    t.chain(pin['cap'], ('1n',), g, 'timing capacitor')
    mux, lfo = t.one('switch'), next(iter(t.beyond(pin['cap'], '100n-c0g').values()), None)
    t.need([t.at.get((mux, MUX[p])) for p in ('s1', 'sel1', 'd1')] == [g, 'RANGE_CTL', lfo], 'range switch: channel 1 is not between the LFO capacitor and GND')
    t.only(lfo, ['switch', '100n-c0g'], 'LFO capacitor')
    t.need([t.at.get((mux, MUX[p])) for p in ('vdd', 'vss', 'gnd')] == [vcc, vee, g], 'range switch: supply pins are wrong')
    t.need({t.at.get((mux, p)) for p in MUX_SPARE} == {g}, 'range switch: a spare channel is not on GND')
    t.need(g in t.beyond('RANGE_CTL', '100k').values(), 'range switch: RANGE_CTL has no pull-down')
    # Pulse width.
    pwm = _attenuverter(t, 'PWM')
    mixed = next(iter(t.beyond('PW_W', '100k').values()), None)
    t.need(list(t.beyond(mixed, '200k').values()) == [pwm] and list(t.beyond(mixed, '2.49M').values()) == [ref5], 'pulse width: wrong terms in the sum')
    drive, minus = t.amp(mixed, 'pulse width sum')
    t.chain(drive, ('10k',), minus, 'pulse width gain')
    t.chain(minus, ('124k',), g, 'pulse width gain')
    t.chain(drive, ('22p',), minus, 'pulse width stability')
    t.chain(drive, ('10k',), pin['pwm'], 'pulse width limit')
    limit = [r for r, p in t.nets.get(pin['pwm'], ()) if t.kinds[r] == 'clamp-schottky' and p == MID]
    third = t.follower(next(iter([far for far in t.beyond(vcc, '20k').values()]), None), 'VCC/3 follower')
    t.need(len(limit) == 1 and [t.at.get((limit[0], p)) for p in (LOW, HIGH)] == [g, third], 'pulse width: pin 5 is not limited to GND and VCC/3')
    # Comparators.
    lm = t.one('comparator')
    t.need(t.at.get((lm, '8')) == vcc and t.at.get((lm, '4')) == g, 'comparator: supply pins are wrong')
    (co, ci, cp), (so, si, sp) = LM393
    level = t.at.get((lm, ci))
    t.need(level == t.at.get((lm, si)) and ref5 in t.beyond(level, '20k').values() and g in t.beyond(level, '10k').values(), 'comparator threshold is wrong')
    raw = t.at.get((lm, cp))
    t.chain(pin['pulse'], ('27k',), raw, 'pulse load')
    t.chain(raw, ('24k',), g, 'pulse load')
    gate, sync = t.at.get((lm, so)), t.at.get((lm, sp))
    t.need(gate == 'SYNC_GATE' and t.beyond(sync, '1M').get(next(iter(t.beyond(sync, '1M')), '')) == gate, 'sync comparator: output or hysteresis is wrong')
    t.need('SYNC_IN' in t.beyond(sync, '100k').values() and g in t.beyond('SYNC_IN', '100k').values(), 'sync input: load or series resistor is wrong')
    clamp = [r for r, p in t.nets.get(sync, ()) if t.kinds[r] == 'clamp-schottky' and p == MID]
    t.need(len(clamp) == 1 and [t.at.get((clamp[0], p)) for p in (LOW, HIGH)] == [g, vcc], 'sync input: clamp is missing or not between GND and VCC')
    for name in ('soft', 'hard'):
        t.chain(f'{name.upper()}_DRV', ('15k', '1n'), pin[name], f'{name} sync coupling')
        t.need(g in t.beyond(f'{name.upper()}_DRV', '100k').values(), f'{name} sync: no pull-down')
    for net in (gate, t.at.get((lm, co))):
        t.need(vcc in t.beyond(net, '4.7k').values(), f'comparator output {net} has no pull-up')
    # Outputs: 1 k at the jack, 10 k feedback, 23.2 k to VCC.
    def output(name, plus):
        out, minus = t.amp(plus, f'{name} amplifier')
        t.chain(out, ('1k-out',), name, f'{name} output')
        t.chain(out, ('22p',), minus, f'{name} stability')
        if name != 'SIN':
            t.chain(out, ('10k0.1',), minus, f'{name} feedback')
            t.chain(minus, ('23.2k0.1',), vcc, f'{name} offset from VCC')
        return out, minus
    triangle, minus = output('TRI', pin['tri'])
    t.chain(minus, ('8.66k',), g, 'TRI gain')
    saw = [far for far in t.beyond(pin['saw'], '10k').values()]
    t.need(len(saw) == 1 and g in t.beyond(saw[0], '100k').values(), 'SAW: input divider is wrong')
    output('SAW', saw[0] if saw else None)
    pulse = [far for far in t.beyond(t.at.get((lm, co)), '61.9k').values()]
    t.need(len(pulse) == 1 and g in t.beyond(pulse[0], '100k0.1').values(), 'PUL: level divider is wrong')
    output('PUL', pulse[0] if pulse else None)
    q = t.one('pair')
    (e1, b1, c1), (e2, b2, c2) = ([t.at.get((q, side[k])) for k in 'ebc'] for side in PAIR)
    t.chain(triangle, ('27k',), b1, 'sine drive')
    tail = list(t.beyond(e1, '100R').values())
    t.need(tail and tail == list(t.beyond(e2, '100R').values()), 'sine pair: the emitters do not share one current')
    if tail:
        t.chain(tail[0], ('15k', 'trim10k'), vee, 'sine current')
    for net in (c1, c2):
        t.chain(net, ('10k0.1',), vcc, 'sine load')
    for net in (b1, b2):
        t.chain(net, ('1k',), g, 'sine base')
    plus = [far for far in t.beyond(c2, '100k0.1').values()]
    t.need(len(plus) == 1 and g in t.beyond(plus[0], '100k0.1').values(), 'sine difference amplifier: wrong non-inverting divider')
    out, minus = output('SIN', plus[0] if plus else None)
    t.need(sorted(map(str, t.beyond(minus, '100k0.1').values())) == sorted(map(str, (c1, out))), 'sine difference amplifier: wrong inverting pair')
    amps = [r for r, k in t.kinds.items() if k == 'opamp']
    for r in amps:
        t.need(t.at.get((r, '4')) == vcc and t.at.get((r, '11')) == vee, f'{r}: supply pins are wrong')
    for supply, count in ((vcc, len(amps) + 3), (vee, len(amps) + 1), (vee5, 1)):
        n = list(t.beyond(supply, '100n').values()).count(g)
        t.need(n == count, f'{supply} has {n} decoupling capacitors, expected {count}')


def check_nets(board: str, nets: dict[str, set], kinds: dict[str, str] | None = None) -> list[str]:
    """Findings of the circuit rules on {net name: {(ref, pin)}}, from a schematic or from board pads."""
    t = Trace(nets, kinds or {ref: KINDS[p['MPN']] for ref, p in spec.placed(board).items()})
    (_control if board == spec.CONTROL else _core)(t)
    names = {spec.plain(n) for n in nets if any(r in spec.CONNECTORS for r, _ in nets[n])}
    leaked = names & set(spec.CORE_ONLY)
    t.need(not leaked, f'core-only nets on a connector: {sorted(leaked)}')
    return [f'{board}: {e}' for e in t.errors]


def check_mating(control: dict[str, set], core: dict[str, set]) -> list[str]:
    """Pin n of a plug meets pin n of its socket: both must carry the net of the same name."""
    at = [{node: name for name, nodes in nets.items() for node in nodes if node[0] in spec.CONNECTORS} for nets in (control, core)]
    errors = [f'connector {ref} pin {pin}: {at[0].get((ref, pin))} on the control board, {at[1].get((ref, pin))} on the core board'
              for ref, pin in sorted(set(at[0]) | set(at[1])) if at[0].get((ref, pin)) != at[1].get((ref, pin))]
    for ref in spec.CONNECTORS:
        pins = {int(p): net for (r, p), net in at[1].items() if r == ref}
        for p, net in pins.items():
            other = p + 1 if p % 2 else p - 1
            if net in spec.SENSITIVE and spec.GND not in (pins.get(other), pins.get(p - 2), pins.get(p + 2)):
                errors.append(f'connector {ref}: {net} on pin {p} has no GND pin beside it')
    return errors


def inventory(board: str) -> dict[str, tuple]:
    out = {}
    for line in json.loads(INVENTORY.read_text())['lines']:
        out |= {p['refdes']: (line['mpn'], line['manufacturer'], line['lcsc']) for p in line['placements'] if p['board'] == board and not p['dnp']}
    return out


def check(root: Path, board: str, erc=True) -> tuple[list[str], dict[str, set]]:
    sch = root / spec.FOLDER[board] / 'cad' / f'{board}.kicad_sch'
    errors = []
    with tempfile.TemporaryDirectory() as d:
        if erc:
            kicad('sch', 'erc', '--severity-all', '--format', 'json', '-o', f'{d}/erc.json', sch)
            report = json.loads(Path(f'{d}/erc.json').read_text())
            errors += [f'{board}: ERC {v["type"]}: {v["description"]}' for s in report['sheets'] for v in s['violations']]
        kicad('sch', 'export', 'netlist', '--format', 'kicadxml', '-o', f'{d}/net.xml', sch)
        nets, parts = read_netlist(Path(f'{d}/net.xml'))
    unknown = {r: p[0] for r, p in parts.items() if p[0] not in KINDS}
    if unknown:
        return errors + [f'{board}: unknown parts {unknown}'], nets
    errors += check_nets(board, nets, {r: KINDS[p[0]] for r, p in parts.items()})
    at = {node: name for name, nodes in nets.items() for node in nodes}
    for pin, want in spec.nets(board).items():
        have = at.pop(pin, None)
        if have != want and not (want is None and (have or '').startswith('unconnected-')):
            errors.append(f'{board}: {pin} is on {have}, the specification says {want}')
    errors += [f'{board}: unexpected pin {pin}' for pin in at]
    if (want := {r: (p['MPN'], p['Manufacturer'], p['LCSC'], p['footprint']) for r, p in spec.placed(board).items()}) != parts:
        errors.append(f'{board}: parts differ from the specification: {sorted(set(parts.items()) ^ set(want.items()))}')
    if (listed := inventory(board)) != (have := {r: p[:3] for r, p in parts.items()}):
        errors.append(f'{board}: parts differ from the inventory: {sorted(set(have.items()) ^ set(listed.items()))}')
    return errors, nets


def netlist(board: str) -> dict[str, set]:
    out: dict[str, set] = {}
    for pin, net in spec.nets(board).items():
        out.setdefault(net or f'unconnected-({pin[0]}-{pin[1]})', set()).add(pin)
    return out


# --- mutations: every rule must reject its fault -----------------------------------------------------------------------------------

def move(node, target):
    """Put one pin on another net, given by its plain name."""
    def change(nets):
        for nodes in nets.values():
            nodes.discard(node)
        nets[next((k for k in nets if spec.plain(k) == target), target)].add(node)
    return change


def swap(a, b):
    """Exchange the nets of two pins."""
    def change(nets):
        x, y = (next(k for k, v in nets.items() if n in v) for n in (a, b))
        nets[x].remove(a), nets[y].remove(b), nets[x].add(b), nets[y].add(a)
    return change


def every(*changes):
    return lambda nets: [c(nets) for c in changes]


def ref(board: str, role: str, nth: int = 0) -> str:
    return [p.ref for _, p in spec.parts(board) if p.attributes['Role'] == role][nth]


def mutations() -> dict[str, tuple[str, str, object]]:
    """rule: (board, expected finding, change)."""
    k, c = spec.CONTROL, spec.CORE
    r = lambda role, nth=0: ref(c, role, nth)
    out = {
        'fault 1, RZ returned to GND': (c, 'RZ at pin 1', every(move((r('temperature compensation'), '1'), 'GND'), move((r('temperature compensation'), '2'), 'GND'))),
        'fault 1, RT returned to GND': (c, 'RT at pin 2', move((r('RT, returns to pin 3'), '2'), 'GND')),
        'fault 2, HF trimmer wiper on pin 13': (c, 'HF trimmer wiper', move((r('high-frequency tracking'), '2'), 'LIN_REF')),
        'fault 2, HF correction into pin 13': (c, 'HF trimmer wiper to pin 15', move((r('high-frequency correction into pin 15'), '2'), 'LIN_REF')),
        'fault 3, no RC at pin 15': (c, 'pin 15 stability', move((r('pin 15 stability'), '1'), 'VCC')),
        'fault 4, 100 nF at pin 14': (c, 'pin 14: .* holds', move((r('TUNE filter'), '1'), 'SCALE')),
        'fault 5, a bias resistor to -5 V': (c, 'can draw current out of the pin', move((r('fixed bias'), '1'), 'VEE5')),
        'fault 5, the LFO capacitor not switched': (c, 'range switch: channel 1', move(('U4', '2'), 'GND')),
        'reference current from REF5': (c, 'pin 13 reference current', move((r('reference current'), '1'), 'REF5')),
        'VCO pin 3 on VEE': (c, 'VCO pin 3 is on', move(('U1', '3'), 'VEE')),
        'swapped VCO supplies': (c, 'VCO: supply pins', swap(('U1', '16'), ('U1', '12'))),
        'swapped VCO outputs': (c, 'pulse load', swap(('U1', '4'), ('U1', '10'))),
        'swapped sync pins': (c, 'soft sync coupling', swap(('U1', '6'), ('U1', '9'))),
        'a second joint of REF_RTN': (c, 'joined by', lambda n: n[next(x for x in n if x == 'GND')].update(n.pop('REF_RTN'))),
        'swapped header rails': (c, 'V entry: the Schottky', every(swap(('P3', '1'), ('P3', '9')), swap(('P3', '2'), ('P3', '10')))),
        'a header ground pin on a rail': (c, 'header ground pins', move(('P3', '3'), 'NEG_RAW')),
        'a reversed Schottky diode': (c, r'\+12 V entry: the Schottky', swap(('D1', '1'), ('D1', '2'))),
        'a reversed regulator': (c, '-5 V regulator: input or ground', swap(('U3', '5'), ('U3', '2'))),
        'a reversed reference': (c, '5 V reference: supply', swap(('U2', '2'), ('U2', '4'))),
        'swapped op amp supplies': (c, 'U7: supply pins', swap(('U7', '4'), ('U7', '11'))),
        'swapped op amp inputs': (c, 'TRI (amplifier|feedback)', swap(('U8', '2'), ('U8', '3'))),
        'a reversed input clamp': (c, 'FM: the clamp', swap((r('FM input clamp'), '1'), (r('FM input clamp'), '2'))),
        'a 1V/OCT input without its load': (c, '1V/OCT: no 100 k', move((r('1V/OCT input load'), '1'), 'VCC')),
        'the octave path without its match resistor': (c, 'octave to pin 15', move((r('mid value of the match trimmer'), '1'), 'VCC')),
        'pin 5 limited to VCC': (c, 'pin 5 is not limited', move((r('pulse width limit, 0 V to VCC/3'), '2'), 'VCC')),
        'a floating spare switch': (c, 'spare channel', move(('U4', '14'), 'VCC')),
        'swapped comparator inputs': (c, 'comparator threshold', swap(('U5', '2'), ('U5', '3'))),
        'swapped transistor pins': (c, 'sine', swap(('Q1', '1'), ('Q1', '6'))),
        'an output offset from the reference': (c, 'SAW offset from VCC', move((r('saw offset'), '2'), 'REF5')),
        'an output without its 1 k': (c, 'PUL output', move((r('PUL output'), '2'), 'SAW')),
        'an amplifier without its stability capacitor': (c, 'SIN stability', move((r('sine stability'), '2'), 'GND')),
        'a missing decoupling capacitor': (c, 'VEE has 3 decoupling', move((r('U7 VEE decoupling'), '1'), 'GND')),
        'a timing net on a connector': (c, 'core-only nets', move(('P2', '3'), 'TIMING')),
        'octave taps in the wrong order': (k, 'no single ladder resistor', swap(('SW1', '3'), ('SW1', '4'))),
        'a reversed octave switch': (k, 'terminals 2 and 7', swap(('SW1', '2'), ('SW1', '7'))),
        'one common terminal open': (k, 'common terminal 10', move(('SW1', '10'), 'GND')),
        'a connected dummy terminal': (k, 'dummy terminal 8', move(('SW1', '8'), 'REF5')),
        'a reversed potentiometer': (k, 'pot TUNE_W', swap(('RV1', '1'), ('RV1', '3'))),
        'an FM pot across the reference': (k, 'pot FM_W', move(('RV3', '3'), 'REF5')),
        'the range toggle common on an end': (k, 'range toggle', swap(('SW2', '2'), ('SW2', '3'))),
        'soft and hard exchanged': (k, 'sync toggle', swap(('SW3', '1'), ('SW3', '3'))),
        'a sleeve off ground': (k, 'J5: sleeve', move(('J5', 'S'), 'SIN')),
        'an open input switch contact': (k, 'PITCH_IN: switch contact', move(('J1', 'TN'), 'PITCH_IN')),
        'a connected output switch contact': (k, 'SAW: switch contact', move(('J7', 'TN'), 'GND')),
    }
    return out


def mutate() -> int:
    clean = {b: netlist(b) for b in spec.BOARDS}
    for b, nets in clean.items():
        assert not check_nets(b, nets), check_nets(b, nets)
    assert not check_mating(clean[spec.CONTROL], clean[spec.CORE])
    copy = lambda b: {k: set(v) for k, v in clean[b].items()}

    def report(label, pattern, errors):
        found = [e for e in errors if re.search(pattern, e)]
        print(f'PASS rejects {label}: {found[0][:170]}' if found else f'FAIL accepts {label}: {errors}')
        return not found
    failed = 0
    for label, (board, pattern, change) in mutations().items():
        nets = copy(board)
        change(nets)
        failed += report(label, pattern, check_nets(board, nets))
    for label, pattern, change in (('two connector pins exchanged on one board', 'connector P2 pin 5: ', swap(('P2', '5'), ('P2', '7'))),
                                   ('a sensitive signal without a ground pin', 'PITCH_IN on pin 6 has no GND', swap(('P2', '1'), ('P2', '6')))):
        nets = copy(spec.CORE)
        change(nets)
        failed += report(label, pattern, check_mating(clean[spec.CONTROL], nets))
    # The same rules on edited schematic files, to prove that the KiCad export path reaches them.
    pitch, panel = (f'{spec.FOLDER[b]}/cad/{s}.kicad_sch' for b, s in ((spec.CORE, 'pitch'), (spec.CONTROL, 'panel')))
    for label, pattern, board, path, old, new in (
            ('a schematic with an open TUNE resistor', r'TUNE to pin 15', spec.CORE, pitch, '(global_label "TUNE_W"', '(label "OPEN"'),
            ('a schematic with another resistor', r'differ from the inventory', spec.CONTROL, panel, '"RT0603BRD071KL"', '"RC0603FR-071KL"')):
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(REPO / 'hardware', Path(d) / 'hardware', ignore=shutil.ignore_patterns('fab', 'assembly', 'drawings', '*.glb', 'sim'))
            file = Path(d) / path
            file.write_text(file.read_text().replace(old, new, 1))
            failed += report(label, pattern, check(Path(d), board, erc=False)[0])
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    a = ap.parse_args()
    if (v := kicad('version')) != KICAD:
        raise SystemExit(f'requires KiCad {KICAD}, found {v}')
    with ThreadPoolExecutor() as pool:
        results = dict(zip(spec.BOARDS, pool.map(lambda b: check(REPO, b), spec.BOARDS)))
    errors = [e for found, _ in results.values() for e in found] + check_mating(*(results[b][1] for b in (spec.CONTROL, spec.CORE)))
    for e in errors:
        print('FAIL', e)
    if errors:
        return 1
    print('PASS schematics: both boards, ERC empty, circuit rules, matching connector pins, specification and inventory agree')
    return mutate() if a.mutate else 0


if __name__ == '__main__':
    raise SystemExit(main())
