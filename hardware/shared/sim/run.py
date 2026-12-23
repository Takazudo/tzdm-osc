#!/usr/bin/env python3
"""Work out the pitch budget, simulate the analog circuits and write results.json.

    python3 hardware/shared/sim/run.py            # fetch the TI model if needed, run every gate, write results.json
    python3 hardware/shared/sim/run.py --check    # offline: the recorded results belong to the current circuit

Decks are built from gen/spec.py. No maker model of the AS3340 exists: ideal sources with the levels and equations of its data
sheet stand in for it, and every result that rests on them says so. TI's licence does not allow redistribution, so the op amp
model stays in the git-ignored cache and only its URL and hashes are recorded here. Needs ngspice 42.
"""
from __future__ import annotations

import argparse
import cmath
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import itertools
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / 'gen'))
import spec  # noqa: E402
from verify import LM393, OPA, PAIR, ref  # noqa: E402

RESULTS = HERE / 'results.json'
CACHE = ROOT / '.circuit-cache/models/SBOMA34'
MODEL = {'part': 'OPA4197IPWR (the model covers OPAx197)', 'title': 'TI OPAx197 PSpice Model (Rev. D), Final 1.3',
         'url': 'https://www.ti.com/lit/zip/SBOMA34',
         'zip_sha256': '9e55fcaa23d54cee025dda3fa9872b11c41c531f82e0802c2b93d51e943666e5',
         'file': 'OPAx197.LIB', 'file_sha256': 'fc5b020e63346e511bd808bf41c856b0150b000bcf8a41fe00eeececb1f422a5'}
# The model's noise generators have zero DC, AC and transient output but stall ngspice's operating point search.
NOISE = re.compile(r'(?s)\.SUBCKT VNSE_OPAx197 1 2 PARAMS: FLW=0\.1 GLF=0\.1352 RNV=35\.8\n.*?\.ENDS  VNSE_OPAx197')
NOISELESS = '.SUBCKT VNSE_OPAx197 1 2 PARAMS: FLW=0.1 GLF=0.1352 RNV=35.8\nVNOISELESS 1 2 0\n.ENDS  VNSE_OPAx197'

VT = 25.69e-3                     # kT/q at 25 C
VCC_NOM = 11.65                   # rail inside the module: 12 V less Schottky diode and fuse
VCCS = (11.0, VCC_NOM, 12.3)
VOS_MAX = 100e-6                  # OPA4197 offset limit at 25 C (SBOS737)
R_1206_W, CLAMP_A, OPA_IN_A = 0.25, 0.160, 0.010
C2 = 65.406
CABLE = 1e-9
LOAD = 100e3                      # input of the next module
VBE_MISMATCH = 2e-3               # BCM847BS maximum base-emitter difference


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def value(text: str) -> float:
    number, unit = re.match(r'([\d.]+)([pnukM]?)', text).groups()
    return float(number) * {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'k': 1e3, 'M': 1e6, '': 1}[unit]


def val(role: str, nth: int = 0, board: str = spec.CORE) -> float:
    return value(spec.placed(board)[ref(board, role, nth)]['value'])


def circuit_digest() -> str:
    """Hash of everything the results rest on: values, nets, models and this file."""
    parts = {b: {r: p['value'] for r, p in spec.placed(b).items()} for b in spec.BOARDS}
    nets = {b: sorted((r, p, n or '') for (r, p), n in spec.nets(b).items()) for b in spec.BOARDS}
    return sha(json.dumps([parts, nets, sha((HERE / 'diodes.lib').read_bytes()), sha(Path(__file__).read_bytes())]).encode())


# --- equations of the AS3340 data sheet -------------------------------------------------------------------------------------------

RR, CF, CLFO = val('reference current'), val('timing, VCO'), val('timing, added for LFO')
RT = val('RT, returns to pin 3')
RIN, RTUNE, RFINE, RFM, RBIAS = (val(n) for n in ('1V/OCT to summing node', 'TUNE, 4 octaves', 'FINE, 240 cents', 'FM, 0.5 octave per volt', 'fixed bias'))
PER_OCTAVE = 1 / RIN              # amperes per octave after calibration
F_TOP = 3 / (2 * RR * CF)         # F = 3 Ieg / (2 VCC CF) with Ieg = Iref = VCC / RR at zero base voltage: VCC cancels
I_TOP = 22 * VT / RT              # current of the multiplier: the total at pin 15 that gives zero base voltage


def frequency(current: float, lfo: bool = False) -> float:
    return F_TOP * 2 ** ((current - I_TOP) / PER_OCTAVE) / (1 + (CLFO / CF if lfo else 0))


def pitch_currents() -> dict:
    """Terms at pin 15 in amperes: name -> (smallest, centre, largest) over the control travel, nothing patched."""
    target = I_TOP - math.log2(F_TOP / C2) * PER_OCTAVE
    terms = {'octave switch': (0.0, 2 / RIN, 5 / RIN), 'TUNE': (0.0, 2.5 / RTUNE, 5 / RTUNE), 'FINE': (0.0, 2.5 / RFINE, 5 / RFINE)}
    bias = target - sum(t[1] for t in terms.values())
    terms['bias, set by the base frequency trimmer'] = (bias, bias, bias)
    return terms


def ladder(resistors, top=5.0, load=22e6) -> list[float]:
    """Voltage at each tap when only that tap carries the 22 M load."""
    total, out, below = sum(resistors), [], 0.0
    for r in [*resistors, None]:
        above = total - below
        out.append(top * below / total if not below or not above else top * below / total * load / (load + below * above / total))
        below += r or 0
    return out


def pitch_error() -> dict:
    """Worst step of the octave switch and of the 1V/OCT path against the trimmed scale, in volts."""
    tol, gain = 1e-3, 1e-5           # 0.1 % ladder; follower common-mode error of 100 dB, two followers
    worst = (0.0, None)
    for corner in itertools.product((-tol, tol), repeat=5):
        v = ladder([1000 * (1 + c) for c in corner])
        # The match trimmer sets the whole span of five octaves equal to the 1V/OCT path.
        scale = 5 / (v[5] - v[0])
        step = max(abs((b - a) * scale - 1) for a, b in zip(v, v[1:]))
        worst = max(worst, (step, corner))
    setting = 0.1e-3                 # a match error of 0.5 mV over five octaves
    trimmer = val('octave switch match')
    fixed = val('mid value of the match trimmer')
    # Spread that the match trimmer has to take up: both 100 k, reference (0.1 % class with drift) and ladder end drops.
    need, room = 5e-3 / 5 + 2 * 1e-3, min(fixed, trimmer * 0.75 - fixed) / RIN
    return {'octave step from resistor mismatch (mV)': round(worst[0] * 1e3, 3), 'match trimmer setting (mV)': setting * 1e3,
            'followers (mV)': gain * 1e3 * 2, 'total (mV)': round((worst[0] + setting + 2 * gain) * 1e3, 3),
            'without the match trimmer (mV)': round((worst[0] + 2 * tol + 1e-3 + 2 * gain) * 1e3, 3),
            'match trimmer range (%)': round(room * 100, 3), 'match range needed (%)': round(need * 100, 3)}


# --- decks --------------------------------------------------------------------------------------------------------------------------

def model() -> Path:
    zipped = CACHE / 'SBOMA34.zip'
    if zipped.exists():
        data = zipped.read_bytes()
    else:
        request = urllib.request.Request(MODEL['url'], headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(request, timeout=60).read()
    if sha(data) != MODEL['zip_sha256']:
        raise SystemExit('NOT RUN: the TI model archive differs from the recorded hash; review the new revision')
    CACHE.mkdir(parents=True, exist_ok=True)
    zipped.write_bytes(data)
    text = zipfile.ZipFile(io.BytesIO(data)).read(MODEL['file'])
    if sha(text) != MODEL['file_sha256']:
        raise SystemExit('NOT RUN: the TI model file differs from the recorded hash')
    patched, count = NOISE.subn(NOISELESS, text.decode('latin-1').replace('\r\n', '\n'))
    if count != 1:
        raise SystemExit('NOT RUN: the noise generator patch does not apply')
    out = CACHE / 'patched.lib'
    out.write_text(patched, encoding='latin-1')
    return out


def node(net: str | None) -> str:
    name = spec.plain(net or 'nc').lower()
    return '0' if name in ('gnd', 'ref_rtn') else name.replace('/', '_')


THRESHOLD = {ref(spec.CORE, 'comparator threshold', n) for n in range(3)}


def deck(sheet: str, sources: dict[str, str], control: str, library: Path | None, vcc=VCC_NOM, trims=None, loop=None, skip=(), mismatch=0.0) -> str:
    """One sheet of the core board, plus the comparator threshold. sources: {net: SPICE source}; library None uses ideal op amps.

    trims: {trimmer or pot: position, 0 counter-clockwise to 1}; loop: (op amp, section) whose output gets the injection sources."""
    trims = trims or {}
    lines = [f'* {sheet}', f'.include "{HERE / "diodes.lib"}"',
             # Gear: trapezoidal integration collapses on the TI model's 1 F internal nodes (found in tzdm-ao).
             '.options method=gear abstol=1e-10']
    if library:
        lines.append(f'.include "{library}"')
    rails = {'vcc': vcc, 'vee': -vcc, 'ref5': 5.0}
    lines += [f'V{n} {n} 0 DC {v}' for n, v in rails.items() if n not in {node(k) for k in sources}]
    lines += [f'VS{n} {node(net)} 0 {text}' for n, (net, text) in enumerate(sources.items())]
    for where, p in spec.parts(spec.CORE):
        if (where != sheet and p.ref not in THRESHOLD and p.ref != 'U5') or p.ref in skip:
            continue
        at = lambda pin: node(p.pins[pin])
        kind = p.attributes['MPN']
        if p.ref[0] == 'R' and p.symbol == 'TC33X':
            total, x = value(p.value), min(max(trims.get(p.ref, 0.5), 1e-4), 1 - 1e-4)
            lines += [f'{p.ref}A {at("1")} {at("2")} {total * x:g}' if at('1') != at('2') else '*',
                      f'{p.ref}B {at("2")} {at("3")} {total * (1 - x):g}' if at('2') != at('3') else '*']
        elif p.ref[0] == 'R':
            lines.append(f'{p.ref} {at("1")} {at("2")} {value(p.value):g}')
        elif p.ref[0] == 'C':
            lines.append(f'{p.ref} {at("1")} {at("2")} {value(p.value):g}')
        elif kind == 'OPA4197IPWR' and p.unit < 5:
            o, i, q = OPA[p.unit - 1]
            own = f'{at(o)}_amp' if loop == (p.ref, p.unit) else at(o)
            name = f'{p.ref}_{p.unit}'
            lines.append(f'X{name} {at(q)} {at(i)} vcc vee {own} OPAx197' if library else f'E{name} {own} 0 {at(q)} {at(i)} 1e7')
            if own != at(o):
                lines += [f'VINJ {own} {at(o)} DC 0 AC 1', f'IINJ 0 {at(o)} DC 0 AC 0']
        elif kind == 'LM393BIPWR' and p.unit < 3 and where == sheet:
            o, i, q = LM393[p.unit - 1]
            lines.append(f'S{p.ref}{p.unit} {at(o)} 0 {at(i)} {at(q)} S_LM393')
        elif kind == 'BCM847BS,115':
            side = PAIR[p.unit - 1]
            lines += [f'VBE{p.unit} {at(side["b"])} qb{p.unit} DC {mismatch if p.unit == 1 else 0}', f'Q{p.unit} {at(side["c"])} qb{p.unit} {at(side["e"])} Q_GENERIC']
        elif kind == 'BAV199-7-F':
            lines += [f'X{p.ref}L {at("1")} {at("3")} BAV199_LEAK', f'X{p.ref}H {at("3")} {at("2")} BAV199_LEAK']
        elif kind == 'BAT54S,215':
            lines += [f'D{p.ref}L {at("1")} {at("3")} D_BAT54', f'D{p.ref}H {at("3")} {at("2")} D_BAT54']
    return '\n'.join([*lines, '.control', 'set numdgt=12', control, '.endc', '.end']) + '\n'


def spice(text: str) -> list[list[list[float]]]:
    """Rows of numbers in each file that the deck wrote with wrdata."""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / '.spiceinit').write_text('set ngbehavior=psa\nset num_threads=1\nset noaskquit\n')
        (Path(d) / 'deck.cir').write_text(text)
        r = subprocess.run(['ngspice', '-b', 'deck.cir'], cwd=d, capture_output=True, text=True, timeout=300, env=dict(os.environ, HOME=d))
        files = sorted(Path(d).glob('out*'))
        if not files or re.search(r'(?m)^Error|Timestep too small|aborted|singular matrix', r.stdout + r.stderr):
            raise RuntimeError('ngspice failed:\n' + (r.stdout + r.stderr)[-2500:])
        return [[[float(v) for v in line.split()] for line in f.read_text().splitlines() if line.strip()] for f in files]


def loads(farad=0.0, short=None) -> str:
    return '\n'.join(f'RL{n} {n} 0 {1e-3 if n == short else LOAD:g}' + (f'\nCL{n} {n} 0 {farad:g}' if farad else '') for n in ('tri', 'saw', 'pul', 'sin'))


def shape(library, vcc, trims, mismatch=0.0, short=None) -> list[tuple]:
    """(phase, tri, saw, pul, sin, amplifier outputs...) while the raw waves of the data sheet ramp slowly up, 0 to 1.

    The ramp is quasi-static, so it gives the transfer curve of every output at once. Levels at the chip: triangle 0 to VCC/3,
    saw 0 to 2/3 VCC, pulse 0 or VCC - 1.5 V."""
    start, length = 5e-3, 40e-3
    ramp = lambda top: f'PWL(0 0 {start:g} 0 {start + length:g} {top:.6f})'
    sources = {'TRI_RAW': ramp(vcc / 3), 'SAW_RAW': ramp(2 * vcc / 3),
               'PULSE_RAW': f'PWL(0 0 {start + length / 2:g} 0 {start + length / 2 + 1e-5:g} {vcc - 1.5:.4f})'}
    names = ['tri', 'saw', 'pul', 'sin', 'tri_a', 'saw_a', 'pul_a', 'sin_a']
    failure = None
    for step in ('40u', '25u', '15u'):
        text = deck('shape', sources, f'tran {step} {start + length:g}\nwrdata out ' + ' '.join(f'v({n})' for n in names), library, vcc, trims, mismatch=mismatch)
        text = text.replace('.control', loads(short=short) + '\n.control', 1)
        try:
            rows = spice(text)[0]
        except RuntimeError as problem:
            failure = problem
            continue
        return [((r[0] - start) / length, *r[1::2]) for r in rows if r[0] >= start]
    raise failure


def fourier(curve: list[tuple[float, float]]) -> tuple[float, float, float]:
    """(offset, amplitude, distortion) of the periodic wave that a triangle drives through a transfer curve on 0..1."""
    def at(x, i=[0]):
        while i[0] and curve[i[0]][0] > x:
            i[0] -= 1
        while i[0] < len(curve) - 2 and curve[i[0] + 1][0] < x:
            i[0] += 1
        (x0, y0), (x1, y1) = curve[i[0]], curve[i[0] + 1]
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0 or 1)
    n = 2000                                                             # half a period; the falling half mirrors it
    y = [at((k + 0.5) / n) for k in range(n)]
    h = [2 / n * sum(v * math.cos(m * math.pi * (k + 0.5) / n) for k, v in enumerate(y)) for m in range(40)]
    return h[0] / 2, abs(h[1]), math.sqrt(sum(a * a for a in h[2:])) / abs(h[1])


SYM, LEVEL = ref(spec.CORE, 'sine symmetry'), ref(spec.CORE, 'sine level')


def trim_sine(mismatch=0.0) -> dict[str, float]:
    """Positions of the two sine trimmers as a user sets them: centred on 0 V, then 5 V peak. Ideal op amps, nominal rail."""
    pos = {SYM: 0.5, LEVEL: 0.5}

    def measure(p):
        curve = shape(None, VCC_NOM, p, mismatch)
        return fourier([(r[0], r[4]) for r in curve])[0], (curve[-1][4] - curve[0][4]) / 2
    for _ in range(3):
        for name, index, target in ((SYM, 0, 0.0), (LEVEL, 1, 5.0)):
            a, b = pos[name], pos[name] + 0.02
            ya, yb = measure(pos)[index], measure(pos | {name: b})[index]
            pos[name] = min(max(a + (target - ya) * (b - a) / (yb - ya), 0.02), 0.98)
    return pos


def loop_gain(library, sheet, amp) -> tuple[float, float]:
    """(phase margin, crossover) by Middlebrook's double injection at the amplifier output, with 1 nF on every jack."""
    u, section = amp
    out = node(next(p.pins[OPA[section - 1][0]] for _, p in spec.parts(spec.CORE) if p.ref == u and p.unit == section))
    control = (f'ac dec 200 1k 100meg\nlet tv=-v({out}_amp)/v({out})\nwrdata out1 tv\n'
               'alter vinj ac=0\nalter iinj ac=1\nac dec 200 1k 100meg\nlet ti=-i(vinj)/(i(vinj)+1)\nwrdata out2 ti')
    sources = {'shape': {'TRI_RAW': f'DC {VCC_NOM / 6}', 'SAW_RAW': f'DC {VCC_NOM / 3}', 'PULSE_RAW': 'DC 0'},
               'pitch': {'PITCH_IN': 'DC 0', 'FM_IN': 'DC 0', 'OCT_SEL': 'DC 2', 'TUNE_W': 'DC 2.5', 'FINE_W': 'DC 2.5', 'SUM': 'DC 0'},
               'pwm': {'PWM_IN': 'DC 0', 'PW_W': 'DC 2.5'}}[sheet]
    # A pot of the control board loads each buffer; 100 pF stands for its connector and tracks.
    name = {'pitch': 'fm', 'pwm': 'pwm'}.get(sheet)
    extra = loads(CABLE) if sheet == 'shape' else f'RPA 0 {name}_w 5k\nRPB {name}_w {name}_buf 5k\nCP {name}_buf 0 100p'
    v, i = spice(deck(sheet, sources, control, library, loop=amp).replace('.control', extra + '\n.control', 1))
    phase, last = 0.0, None
    for (f, a, b), (_, c, d) in zip(v, i):
        tv, ti = complex(a, b), complex(c, d)
        t = (tv * ti - 1) / (tv + ti + 2)
        phase = cmath.phase(t) if last is None else phase + cmath.phase(t / last)
        last = t
        if abs(t) < 1:
            return math.degrees(phase) + 180, f
    raise RuntimeError('no crossover')


def inputs_off(volts: float) -> dict[str, tuple[float, float]]:
    """{input: (source current, clamp node voltage)} with the module off: its rails are taken as shorted to ground."""
    out = {}
    for sheet, net, inner in (('pitch', 'PITCH_IN', 'pitch_p'), ('pitch', 'FM_IN', 'fm_p'), ('pwm', 'PWM_IN', 'pwm_p'), ('vco', 'SYNC_IN', 'sync_p')):
        role = {'PITCH_IN': '1V/OCT', 'FM_IN': 'FM', 'PWM_IN': 'PWM', 'SYNC_IN': 'SYNC'}[net]
        roles = {f'{role} input load', f'{role} input series', f'{role} input clamp'}
        skip = {p.ref for _, p in spec.parts(spec.CORE) if p.attributes['Role'] not in roles}
        text = deck(sheet, {net: f'DC {volts}', 'REF5': 'DC 0'}, f'op\nwrdata out i(VS0) v({inner})', None, vcc=0.0, skip=skip)
        row = spice(text)[0][0]
        out[net] = (abs(row[1]), row[3])
    return out


def pulse_width() -> dict:
    """Voltage at pin 5 over the PW pot, and its limits under full modulation. Ideal op amps; the pot drives through 2.5 k at most."""
    def pin5(pw, cv):
        skip = {ref(spec.CORE, r) for r in ('PWM attenuverter input', 'PWM attenuverter feedback', 'PWM attenuverter stability')}
        sources = {'PWM_IN': 'DC 0', 'pot_top': 'DC 5'}
        text = deck('pwm', sources, 'op\nwrdata out v(pw_pin) v(vtri)', None, skip=skip)
        # The attenuverter is replaced by its output voltage.
        text = re.sub(r'(?m)^EU7_2 .*$', f'VCV pwm_cv 0 DC {cv}', text)
        a, b = max(1e4 * pw, 1), max(1e4 * (1 - pw), 1)
        row = spice(text.replace('.control', f'RPWA 0 pw_w {a:g}\nRPWB pw_w pot_top {b:g}\n.control', 1))[0][0]
        return row[1], row[3]
    top = pin5(0.5, 0)[1]
    lo, mid, hi = (pin5(x, 0)[0] / top for x in (0, 0.5, 1))
    limits = [pin5(x, cv)[0] for x, cv in ((0, -5), (1, 5))]
    return {'pulse width over the PW travel (%)': [round(100 * v, 1) for v in (lo, mid, hi)], 'triangle peak VCC/3 (V)': round(top, 3),
            'pin 5 under full modulation (V)': [round(v, 3) for v in limits]}


def level_corners() -> dict:
    """Worst peak error and centre of TRI, SAW and PUL over the resistor tolerances, in volts, with the chip at its typical levels."""
    out = {}
    t1, t01 = 0.01, 0.001
    vcc = VCC_NOM
    amp = lambda v, rf, r1, r2: v * (1 + rf / r1 + (rf / r2 if r2 else 0)) - vcc * rf / r1
    k = lambda role, nth=0: val(role, nth)
    for name in ('TRI', 'SAW', 'PUL'):
        peaks, centres = [], []
        for c in itertools.product((-1, 1), repeat=5):
            if name == 'TRI':
                rf, r1, r2 = k('triangle gain') * (1 + t01 * c[0]), k('triangle offset') * (1 + t01 * c[1]), k('triangle gain', 1) * (1 + t1 * c[2])
                lo, hi = (amp(v, rf, r1, r2) for v in (0, vcc / 3))
            elif name == 'SAW':
                rf, r1 = k('saw gain') * (1 + t01 * c[0]), k('saw offset') * (1 + t01 * c[1])
                a, b = k('saw level') * (1 + t1 * c[2]), k('saw level', 1) * (1 + t1 * c[3])
                lo, hi = (amp(v * b / (a + b), rf, r1, None) for v in (0, 2 * vcc / 3))
            else:
                rf, r1 = k('pulse gain') * (1 + t01 * c[0]), k('pulse offset') * (1 + t01 * c[1])
                a, b, up = k('pulse level') * (1 + t1 * c[2]), k('pulse level', 1) * (1 + t01 * c[3]), k('pulse comparator pull-up')
                lo, hi = amp((0.2 if c[4] > 0 else 0.05) * b / (a + b), rf, r1, None), amp(vcc * b / (a + b + up), rf, r1, None)
            peaks += [lo, hi]
            centres.append((lo + hi) / 2)
        out[name] = {'peaks (V)': [round(min(peaks), 3), round(max(peaks), 3)], 'centre (mV)': [round(min(centres) * 1e3), round(max(centres) * 1e3)]}
    return out


def gates(library: Path) -> dict:
    pool = ThreadPoolExecutor(os.cpu_count())
    amps = [(s, (p.ref, p.unit)) for s, p in spec.parts(spec.CORE) if p.attributes['MPN'] == 'OPA4197IPWR' and p.unit < 5]
    outputs = {p.ref + str(p.unit) for _, p in spec.parts(spec.CORE) if p.attributes['Role'] in ('triangle amplifier', 'saw amplifier', 'pulse amplifier', 'sine amplifier')}
    margins = {a: pool.submit(loop_gain, library, s, a) for s, a in amps}
    trims = {m: pool.submit(trim_sine, m) for m in (0.0, VBE_MISMATCH, -VBE_MISMATCH)}
    off = {v: pool.submit(inputs_off, v) for v in (-12, 12)}
    width = pool.submit(pulse_width)
    trims = {m: j.result() for m, j in trims.items()}
    waves = {(v, m): pool.submit(shape, library, v, trims[m], m) for v, m in [(v, 0.0) for v in VCCS] + [(VCC_NOM, VBE_MISMATCH), (VCC_NOM, -VBE_MISMATCH)]}
    shorts = {n: pool.submit(shape, library, 12.3, trims[0.0], 0.0, n) for n in ('tri', 'saw', 'pul', 'sin')}
    margins, off, waves, shorts = ({k: j.result() for k, j in group.items()} for group in (margins, off, waves, shorts))

    table = {}

    def gate(name, limit, result, passed, basis, **detail):
        table[name] = {'limit': limit, 'result': result, 'status': 'PASS' if passed else 'FAIL', 'basis': basis, **detail}
    cents = 1200 * 1e-3
    duty = width.result()
    travel, pins = duty['pulse width over the PW travel (%)'], duty['pin 5 under full modulation (V)']
    gate('Pulse width over the PW travel, and pin 5 under full modulation', '3 to 6 %, 45 to 55 %, 90 to 97 %; pin 5 from -0.5 V to VCC/3 + 0.5 V',
         f'{travel[0]} / {travel[1]} / {travel[2]} %; pin 5 {pins[0]} to {pins[1]} V',
         all(a <= v <= b for v, (a, b) in zip(travel, ((3, 6), (45, 55), (90, 97)))) and -0.5 <= pins[0] and pins[1] <= duty['triangle peak VCC/3 (V)'] + 0.5,
         'ideal op amps, fitted diode model; triangle peak at the typical VCC/3 of the AS3340 data sheet', detail=duty)
    pitch = pitch_error()
    total = pitch['total (mV)']
    gate('Pitch voltage path, worst octave step after calibration', '2 mV or less', f'{total:.2f} mV = {total * cents:.2f} cents',
         total <= 2 and pitch['match trimmer range (%)'] >= pitch['match range needed (%)'], 'calculation, worst case of all tolerances', budget=pitch)
    terms = pitch_currents()
    low, mid, high = (sum(t[n] for t in terms.values()) for n in range(3))
    f_low, f_mid, f_high = map(frequency, (low, mid, high))
    gate('Control range, nothing patched, VCO', '3.8 Hz to 2.2 kHz within 10 %', f'{f_low:.2f} Hz to {f_high:.0f} Hz, centre {f_mid:.2f} Hz',
         abs(f_low / 3.8 - 1) < 0.1 and abs(f_high / 2200 - 1) < 0.1, 'AS3340 data sheet equations, no chip model')
    ratio = f_mid / frequency(mid, True)
    gate('Control range, nothing patched, LFO', 'about 100 times lower', f'{frequency(low, True):.4f} Hz to {frequency(high, True):.1f} Hz, {ratio:.0f} times lower',
         90 <= ratio <= 110, 'AS3340 data sheet equations, no chip model')
    gate('Smallest current into pin 15, nothing patched', 'above 0', f'{low * 1e6:.1f} uA', low > 0, 'calculation',
         centre=f'{mid * 1e6:.1f} uA', largest=f'{high * 1e6:.1f} uA')
    columns = {'TRI': 1, 'SAW': 2, 'PUL': 3, 'SIN': 4}
    levels, ok = {}, True
    for name, c in columns.items():
        for (vcc, m), rows in waves.items():
            lo, hi = min(r[c] for r in rows), max(r[c] for r in rows)
            centre = fourier([(r[0], r[c]) for r in rows])[0] if name in ('SIN', 'TRI') else (lo + hi) / 2
            levels[f'{name}, VCC {vcc} V' + (f', pair mismatch {m * 1e3:+.0f} mV' if m else '')] = dict(low=round(lo, 3), high=round(hi, 3), centre_mV=round(centre * 1e3, 1))
            ok &= 4.5 <= hi <= 5.5 and 4.5 <= -lo <= 5.5 and abs(centre) <= 0.1
    corners = level_corners()
    ok &= all(max(map(abs, v['peaks (V)'])) <= 5.5 and max(map(abs, v['centre (mV)'])) <= 100 for v in corners.values())
    worst = max(levels.values(), key=lambda v: max(abs(v['high'] - 5), abs(-v['low'] - 5)))
    centre = max(abs(v['centre_mV']) for v in levels.values())
    gate('Output levels into 100 k, VCC 11.0 to 12.3 V', '+/-5 V within 10 %, centred within 100 mV',
         f'{worst["low"]:+.2f} / {worst["high"]:+.2f} V at worst, centre within {centre:.0f} mV', ok,
         'TI op amp model; ideal sources at the typical levels of the AS3340 data sheet', levels=levels, resistor_tolerance=corners)
    thd = {f'VCC {v} V' + (f', pair mismatch {m * 1e3:+.0f} mV' if m else ''): round(100 * fourier([(r[0], r[4]) for r in rows])[2], 2) for (v, m), rows in waves.items()}
    gate('Sine distortion', '3 % or less', f'{max(thd.values()):.2f} % at worst, {thd[f"VCC {VCC_NOM} V"]:.2f} % nominal', max(thd.values()) <= 3,
         'model only: generic transistor pair, ideal triangle', cases=thd)
    names = {f'{u} section {s}': round(pm, 1) for (u, s), (pm, _) in margins.items()}
    least = min(margins, key=lambda a: margins[a][0])
    gate('Phase margin of every amplifier, 1 nF on every output jack', '45 degrees or more', f'{margins[least][0]:.1f} degrees', margins[least][0] >= 45,
         'TI op amp model', worst=f'{least[0]} section {least[1]}, crossover {margins[least][1] / 1e6:.2f} MHz', all=names)
    watts = amp = 0.0
    for n, rows in shorts.items():
        c = columns[n.upper()]
        volts = max(abs(r[c + 4] - r[c]) for r in rows)
        watts, amp = max(watts, volts ** 2 / 1e3), max(amp, volts / 1e3)
    gate('One output shorted to GND, VCC 12.3 V', f'1 k below {R_1206_W} W', f'{watts:.3f} W, {amp * 1e3:.1f} mA', watts <= R_1206_W, 'TI op amp model')
    source = max(a for v in off.values() for a, _ in v.values())
    gate('+/-12 V into any input with the module off', f'clamp {CLAMP_A * 1e3:.0f} mA; op amp inputs {OPA_IN_A * 1e3:.0f} mA or less',
         f'{source * 1e3:.2f} mA from the source', source <= OPA_IN_A, 'fitted diode models',
         note='Unpowered chips have no model. The source current flows through the series resistor and bounds every input current.',
         by_input={k: f'{a * 1e3:.2f} mA, node {n:+.2f} V' for v in off.values() for k, (a, n) in v.items() if n > 0})
    not_run = {'V/oct tracking of the real chip': 'no maker model exists; bench item', 'Temperature drift': 'bench item',
               'Soft and hard sync behaviour': 'no maker model exists; bench item', 'Start-up of the oscillator': 'bench item',
               'Noise and jitter': 'bench item'}
    report = {'pitch currents at pin 15 (uA): lowest, centre, highest': {k: [round(x * 1e6, 2) for x in v] for k, v in terms.items()},
              'frequency at zero base voltage (Hz)': round(F_TOP, 1), 'multiplier current It (uA)': round(I_TOP * 1e6, 2),
              'base frequency trimmer range (octaves around the setting)': [round(((5 / RBIAS) - terms['bias, set by the base frequency trimmer'][1]) / PER_OCTAVE, 2),
                                                                         round(((10 / RBIAS) - terms['bias, set by the base frequency trimmer'][1]) / PER_OCTAVE, 2)],
              'sine trimmer positions (0 to 1)': {f'pair mismatch {m * 1e3:+.0f} mV': {'symmetry': round(p[SYM], 3), 'level': round(p[LEVEL], 3)} for m, p in trims.items()}}
    return {'gates': table, 'not run': not_run, 'report': report}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if a.check:
        data = json.loads(RESULTS.read_text())
        if data['circuit_sha256'] != circuit_digest():
            print('FAIL the circuit changed after the simulation: run hardware/shared/sim/run.py')
            return 1
        bad = {k: g['status'] for k, g in data['gates'].items() if g['status'] != 'PASS'}
        print(f'FAIL simulation gates {bad}' if bad else f'PASS {len(data["gates"])} recorded simulation gates belong to this circuit')
        return 1 if bad else 0
    version = re.search(r'ngspice-(\d+)', subprocess.run(['ngspice', '--version'], capture_output=True, text=True).stdout)[1]
    out = {'circuit_sha256': circuit_digest(), 'ngspice': version, 'model': MODEL,
           'model_note': 'Noise generators of the op amp model are removed for convergence: noise is not simulated. Diodes are data-sheet fits. Equations at 25 C, ngspice at 27 C.',
           **gates(model())}
    RESULTS.write_text(json.dumps(out, indent=2) + '\n')
    for name, g in out['gates'].items():
        print(g['status'], name + ':', g['result'], g.get('worst', ''))
    return 0 if all(g['status'] == 'PASS' for g in out['gates'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
