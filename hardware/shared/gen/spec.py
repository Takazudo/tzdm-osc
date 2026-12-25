"""The circuit of both boards: the only maintained electrical source.

Every pin of every part is listed; None is a deliberate no-connect. The two boards meet at CONNECTORS, one pin list
that both sides use, so that a signal cannot differ between them. Orderable identities live here once; the evidence for
them is in the component owner bundles, and the worked values are on the circuit review page of the docs.
"""
from __future__ import annotations

from core import Part, Sheet

LIB = 'tzdm-osc'
CONTROL, CORE = 'tzdm-osc-control', 'tzdm-osc-core'
FOLDER = {CONTROL: 'hardware/control', CORE: 'hardware/core'}
GND, VCC, VEE, VEE5 = 'GND', 'VCC', 'VEE', 'VEE5'
REF5, REF_RTN = 'REF5', 'REF_RTN'      # the 5 V reference and its own return, joined to GND once, beside the reference

R0603, R1206, C0603, C1206 = 'R_0603_1608Metric', 'R_1206_3216Metric', 'C_0603_1608Metric', 'C_1206_3216Metric'
JACK_FP, POT_FP, SWITCH_FP = 'Jack_3.5mm_HOAUC_PJ301CM', 'PTV09A-4020F', 'SRBV160803'
SMALL_FP = 'Potentiometer_Alpha_RV09AF-40'                  # the small potentiometer: its knurled shaft is the knob
POT_FPS = (POT_FP, SMALL_FP)
TOGGLE_FP, TRIM_FP = 'Toggle_Dailywell_2MS_T1B1M2', 'Potentiometer_Bourns_TC33X_Vertical'
POWER_FP = 'IDC-Header_2x05_XUNPU_Vertical'
PLUG_FP = {8: 'PinHeader_2x08_P2.54mm_RearMate', 10: 'PinHeader_2x10_P2.54mm_RearMate'}
HOLE_FP = 'SpacerHole_M3_D3.2mm'
SOCKET_FP = {8: 'PinSocket_2x08_P2.54mm_H8.5mm', 10: 'PinSocket_2x10_P2.54mm_H8.5mm'}


# Parts that stand on the front of their board. Everything else stands on the rear.
FRONT_FP = {JACK_FP, *POT_FPS, SWITCH_FP, TOGGLE_FP, *SOCKET_FP.values()}
THROUGH_FP = FRONT_FP | {POWER_FP, *PLUG_FP.values()}


def _r(value, mpn, lcsc, fp=R0603):
    return ('R', value, fp, mpn, 'YAGEO', lcsc)


def _trim(value, code, lcsc):
    return ('TC33X', value, TRIM_FP, f'TC33X-2-{code}', 'Bourns', lcsc)


# kind: (symbol, value, footprint, MPN, manufacturer, LCSC code; empty = none adopted)
LINES = {
    'jack': ('PJ301CM', 'PJ301CM', JACK_FP, 'HYCW-PJ301CM-146B', 'HOAUC', 'C56407603'),
    # Click: zero in the middle, so with a centre click: https://tzdm.zudolab.dev/docs/architecture/rules/
    'pot click': ('PTV09A', '10k linear', POT_FP, 'PTV09A-4225F-B103', 'Bourns', 'C5440403'),
    'small click': ('RV09AF', '10k linear', SMALL_FP, 'RV09AF-40-25K-B10K-0C99', 'Alpha', ''),
    'small': ('RV09AF', '10k linear', SMALL_FP, 'RV09AF-40-25K-B10K-0085', 'Alpha', ''),
    'octave': ('SRBV160803', 'SRBV160803', SWITCH_FP, 'SRBV160803', 'Alps Alpine', 'C470374'),
    'toggle2': ('Toggle_SPDT', 'ON-ON', TOGGLE_FP, '2MS1T1B1M2QES-5', 'Dailywell', 'C908280'),
    'toggle3': ('Toggle_SPDT', 'ON-OFF-ON', TOGGLE_FP, '2MS3T1B1M2QES', 'Dailywell', ''),
    'plug16': ('Conn_02x08_Odd_Even', 'PZ254V-12-16P', PLUG_FP[8], 'PZ254V-12-16P', 'XFCN', 'C492425'),
    'plug20': ('Conn_02x10_Odd_Even', 'PZ254V-12-20P', PLUG_FP[10], 'PZ254V-12-20P', 'XFCN', 'C492427'),
    'socket16': ('Conn_02x08_Odd_Even', 'PM254V-12-16-H85', SOCKET_FP[8], 'PM254V-12-16-H85', 'XFCN', 'C46595985'),
    'socket20': ('Conn_02x10_Odd_Even', 'PM254V-12-20-H85', SOCKET_FP[10], 'PM254V-12-20-H85', 'XFCN', 'C46595987'),
    'power': ('Conn_02x05_Odd_Even', 'IDC2.54-01-05PZS', POWER_FP, 'IDC2.54-01-05PZS', 'XUNPU', 'C7501626'),
    'vco': ('AS3340AD', 'AS3340AD', 'SOIC-16_3.9x9.9mm_P1.27mm', 'AS3340AD', 'ALFA RPAR', 'C9900110722'),
    'reference': ('REF5050AIDGKR', 'REF5050AIDGKR', 'MSOP-8_3x3mm_P0.65mm', 'REF5050AIDGKR', 'Texas Instruments', 'C194571'),
    'reg-5': ('MC79L05ACDR', 'MC79L05ACDR', 'SOIC-8_3.9x4.9mm_P1.27mm', 'MC79L05ACDR', 'Texas Instruments', 'C7374'),
    'switch': ('TMUX6112PWR', 'TMUX6112PWR', 'TSSOP-16_4.4x5mm_P0.65mm', 'TMUX6112PWR', 'Texas Instruments', 'C2673384'),
    'comparator': ('LM393BIPWR', 'LM393BIPWR', 'TSSOP-8_4.4x3mm_P0.65mm', 'LM393BIPWR', 'Texas Instruments', 'C2869777'),
    'opamp': ('OPA4197IPWR', 'OPA4197IPWR', 'TSSOP-14_4.4x5mm_P0.65mm', 'OPA4197IPWR', 'Texas Instruments', 'C2057327'),
    'pair': ('BCM847BS', 'BCM847BS,115', 'SOT-363_SC-70-6', 'BCM847BS,115', 'Nexperia', 'C396099'),
    'clamp': ('BAV199-7-F', 'BAV199-7-F', 'SOT-23', 'BAV199-7-F', 'Diodes Incorporated', 'C155248'),
    'clamp-schottky': ('BAT54S', 'BAT54S,215', 'SOT-23', 'BAT54S,215', 'Nexperia', 'C47546'),
    'schottky': ('D_Schottky', 'SS14', 'D_SMA', 'SS14-E3/61T', 'Vishay', 'C47460'),
    'fuse': ('Polyfuse', '160mA 30V PTC', R1206, '1206L016WR', 'Littelfuse', 'C151161'),
    # Bourns TC33X, single turn, adjusted from the rear of the finished module
    'trim500': _trim('500', '501E', 'C720649'), 'trim1k': _trim('1k', '102E', 'C719174'), 'trim10k': _trim('10k', '103E', 'C719176'),
    'trim20k': _trim('20k', '203E', 'C720648'), 'trim50k': _trim('50k', '503E', 'C913246'),
    # 0.1 %, 25 ppm/K
    '1k0.1': _r('1k 0.1%', 'RT0603BRD071KL', 'C110776'), '1.5k0.1': _r('1.5k 0.1%', 'RT0603BRD071K5L', 'C705741'),
    '5.76k0.1': _r('5.76k 0.1%', 'RT0603BRD075K76L', 'C861489'), '10k0.1': _r('10k 0.1%', 'RT0603BRD0710KL', 'C95204'),
    '23.2k0.1': _r('23.2k 0.1%', 'RT0603BRD0723K2L', 'C861244'), '100k0.1': _r('100k 0.1%', 'RT0603BRD07100KL', 'C122538'),
    # 1 %, 100 ppm/K
    '0R': _r('0', 'RC0603JR-070RL', 'C95177'), '1.2R': _r('1.2 1%', 'RC0603FR-071R2L', 'C137771'),
    '100R': _r('100 1%', 'RC0603FR-07100RL', 'C105588'), '390R': _r('390 1%', 'RC0603FR-07390RL', 'C114620'), '470R': _r('470 1%', 'RC0603FR-07470RL', 'C114669'),
    '1k': _r('1k 1%', 'RC0603FR-071KL', 'C22548'), '4.7k': _r('4.7k 1%', 'RC0603FR-074K7L', 'C99782'),
    '8.66k': _r('8.66k 1%', 'RC0603FR-078K66L', 'C141682'), '10k': _r('10k 1%', 'RC0603FR-0710KL', 'C98220'),
    '15k': _r('15k 1%', 'RC0603FR-0715KL', 'C114661'), '20k': _r('20k 1%', 'RC0603FR-0720KL', 'C105575'),
    '24k': _r('24k 1%', 'RC0603FR-0724KL', 'C137760'), '27k': _r('27k 1%', 'RC0603FR-0727KL', 'C114614'),
    '61.9k': _r('61.9k 1%', 'RC0603FR-0761K9L', 'C137696'), '100k': _r('100k 1%', 'RC0603FR-07100KL', 'C14675'),
    '124k': _r('124k 1%', 'RC0603FR-07124KL', 'C137800'), '200k': _r('200k 1%', 'RC0603FR-07200KL', 'C105574'),
    '499k': _r('499k 1%', 'RC0603FR-07499KL', 'C131054'), '1M': _r('1M 1%', 'RC0603FR-071ML', 'C105578'),
    '1.2M': _r('1.2M 1%', 'RC0603FR-071M2L', 'C137774'), '2.49M': _r('2.49M 1%', 'RC0603FR-072M49L', 'C482797'),
    '22M': _r('22M 5%', 'RC0603JR-0722ML', 'C165216'),
    '1k-out': _r('1k 1% 0.25W', 'RC1206FR-071KL', 'C131398', R1206),
    '22p': ('C', '22p 50V C0G', C0603, 'CC0603JRNPO9BN220', 'YAGEO', 'C105620'),
    '1n': ('C', '1n 50V C0G', C0603, 'CL10C102JB8NNNC', 'Samsung Electro-Mechanics', 'C163508'),
    '10n': ('C', '10n 50V C0G', C0603, 'GRM1885C1H103JA01D', 'Murata', 'C85973'),
    '100n': ('C', '100n 50V X7R', C0603, 'CC0603KRX7R9BB104', 'YAGEO', 'C14663'),
    '100n-c0g': ('C', '100n 50V C0G', C1206, 'CGA5L2C0G1H104JT0Y0N', 'TDK', 'C338082'),
    '1u': ('C', '1u 50V X5R', C0603, 'CL10A105KB8NNNC', 'Samsung Electro-Mechanics', 'C15849'),
    '10u': ('C', '10u 50V X5R', C1206, 'CL31A106KBHNNNE', 'Samsung Electro-Mechanics', 'C13585'),
}

# The board-to-board pin list. Pin n of the plug on the control board meets pin n of the socket on the core board: the plug
# footprint is numbered for its mounting on the rear. Seen from the front, odd pins are the upper row, columns run left to right.
CONNECTORS = {
    'P1': [REF5, REF_RTN, GND, 'OCT_SEL', 'TUNE_W', GND, GND, 'FINE_W', REF_RTN, GND, 'FM_BUF', GND, 'FM_W', GND, 'RANGE_CTL', GND],
    'P2': ['PITCH_IN', GND, GND, 'FM_IN', 'PWM_IN', 'PW_W', 'PWM_BUF', 'PWM_W', GND, 'SYNC_IN',
           'SYNC_GATE', 'SOFT_DRV', 'HARD_DRV', GND, 'SIN', 'TRI', GND, GND, 'SAW', 'PUL'],
}
# These carry pitch or a pitch control: each needs a GND pin beside it on its connector.
SENSITIVE = ('OCT_SEL', 'TUNE_W', 'FINE_W', 'PITCH_IN', 'FM_IN', 'FM_W')
# These set the frequency directly and must stay on the core board.
CORE_ONLY = ('SUM', 'TIMING', 'LFO_CAP', 'SCALE', 'LIN_REF', 'HF_TRACK', 'SCALE1', 'SCALE2')

# Pins of each amplifier section: (output, inverting, non-inverting). Section 5 of the quad and 3 of the dual are the supply pins.
QUAD = {1: ('1', '2', '3'), 2: ('7', '6', '5'), 3: ('8', '9', '10'), 4: ('14', '13', '12')}
DUAL = {1: ('1', '2', '3'), 2: ('7', '6', '5')}


class _Builder:
    """Collects the parts of one sheet on a grid and numbers resistors, capacitors, diodes and trimmers from a base."""

    def __init__(self, base: int):
        self.base, self.count, self.parts, self.spot = base, {}, [], 0

    def add(self, kind, pins, role, ref=None, unit=1, wide=False):
        symbol, value, fp, mpn, maker, lcsc = LINES[kind]
        if ref is None:
            prefix = {'R': 'R', 'C': 'C', 'TC33X': 'RV', 'Polyfuse': 'F'}.get(symbol, 'D')
            self.count[prefix] = self.count.get(prefix, 0) + 1
            ref = f'{prefix}{self.base + self.count[prefix]}'
        if not isinstance(pins, dict):
            pins = {str(n): net for n, net in enumerate(pins, 1)}
        column, row = self.spot % 10, self.spot // 10
        self.spot += 1
        self.parts.append(Part(symbol, ref, round(38.1 + 55.88 * column, 4), round(43.18 + 50.8 * row, 4), pins, value, f'{LIB}:{fp}',
                               {'MPN': mpn, 'Manufacturer': maker, 'LCSC': lcsc, 'Role': role}, unit))
        return ref

    def amp(self, ref, section, out, minus, plus, role):
        o, i, p = QUAD[section]
        self.add('opamp', {o: out, i: minus, p: plus}, role, ref, section)

    def compare(self, ref, section, out, minus, plus, role):
        o, i, p = DUAL[section]
        self.add('comparator', {o: out, i: minus, p: plus}, role, ref, section)

    def supply(self, kind, ref, unit, plus, minus, role):
        self.add(kind, {'4': VCC, '11': VEE} if kind == 'opamp' else {'8': VCC, '4': GND}, role, ref, unit)
        for net in (plus, minus):
            if net:
                self.add('100n', (net, GND), f'{ref} {net} decoupling')

    def flags(self, *nets):
        for net in nets:
            column, row = self.spot % 10, self.spot // 10
            self.spot += 1
            self.parts.append(Part('PWR_FLAG', f'#FLG{len(self.parts)}', round(38.1 + 55.88 * column, 4), round(43.18 + 50.8 * row, 4),
                                   {'1': net}, 'PWR_FLAG', flag=True))

    def sheet(self, name, title):
        return Sheet(name, title, tuple(self.parts))


def _connectors(plug: bool) -> Sheet:
    b = _Builder(0)
    for ref, nets in CONNECTORS.items():
        b.add(f'{"plug" if plug else "socket"}{len(nets)}', nets, 'to the core board' if plug else 'to the control board', ref)
    if plug:
        b.flags(GND)
    return b.sheet('connectors', 'Board-to-board connectors')


# --- control board --------------------------------------------------------------------------------------------------------------

JACKS = {'J1': ('1V/OCT', 'PITCH_IN'), 'J2': ('FM', 'FM_IN'), 'J3': ('PWM', 'PWM_IN'), 'J4': ('SYNC', 'SYNC_IN'),
         'J5': ('SIN', 'SIN'), 'J6': ('TRI', 'TRI'), 'J7': ('SAW', 'SAW'), 'J8': ('PUL', 'PUL')}
INPUTS = ('J1', 'J2', 'J3', 'J4')
# Potentiometer pins: 1 counter-clockwise end, 2 wiper, 3 clockwise end, 4 and 5 mounting tabs.
POTS = {'RV1': ('TUNE', REF_RTN, 'TUNE_W', REF5), 'RV2': ('FINE', REF_RTN, 'FINE_W', REF5), 'RV3': ('FM', GND, 'FM_W', 'FM_BUF'),
        'RV4': ('PW', REF_RTN, 'PW_W', REF5), 'RV5': ('PWM', GND, 'PWM_W', 'PWM_BUF')}
SMALL_POTS = ('RV2', 'RV3', 'RV4', 'RV5')
CENTRED = ('RV1', 'RV2', 'RV3', 'RV5')                      # zero in the middle: centre click, and - and + on the panel
TAPS = (REF_RTN, 'TAP1', 'TAP2', 'TAP3', 'TAP4', REF5)      # 0 to 5 V, one volt per octave, 2 V is octave 0


def _panel() -> Sheet:
    b = _Builder(0)
    b.add('octave', {'1': 'OCT_SEL', **{str(n + 2): net for n, net in enumerate(TAPS)}, '8': None, '9': None, '10': 'OCT_SEL', 'MP1': GND, 'MP2': GND},
          'OCT, clockwise -2 to +3 octaves', 'SW1')
    for n in range(5):
        b.add('1k0.1', (TAPS[n + 1], TAPS[n]), f'octave ladder, {n} V to {n + 1} V')
    # Terminal 2 is common. Which lever position closes 2-3 is a check on the real part.
    b.add('toggle2', {'1': None, '2': 'RANGE_CTL', '3': REF5}, 'RANGE, LFO when 2-3 is closed', 'SW2')
    b.add('toggle3', {'1': 'HARD_DRV', '2': 'SYNC_GATE', '3': 'SOFT_DRV'}, 'SYNC, soft / off / hard', 'SW3')
    for ref, (name, low, wiper, high) in POTS.items():
        b.add(('small' if ref in SMALL_POTS else 'pot') + ' click' * (ref in CENTRED), {'1': low, '2': wiper, '3': high, '4': GND, '5': GND}, name, ref)
    for ref, (name, net) in JACKS.items():
        b.add('jack', {'T': net, 'S': GND, 'TN': GND if ref in INPUTS else None}, name, ref)
    return b.sheet('panel', 'Panel controls and jacks')


# --- core board -----------------------------------------------------------------------------------------------------------------

def _power() -> Sheet:
    b = _Builder(0)
    b.add('power', ('NEG_RAW',) * 2 + (GND,) * 6 + ('POS_RAW',) * 2, 'Eurorack 10-pin: 1-2 -12 V (red stripe), 3-8 GND, 9-10 +12 V', 'P3')
    b.add('schottky', ('POS_D', 'POS_RAW'), '+12 V reverse polarity')
    b.add('fuse', ('POS_D', VCC), '+12 V resettable fuse')
    b.add('10u', (VCC, GND), 'VCC bulk')
    b.add('schottky', ('NEG_RAW', 'NEG_D'), '-12 V reverse polarity')
    b.add('fuse', ('NEG_D', VEE), '-12 V resettable fuse')
    b.add('10u', (GND, VEE), 'VEE bulk')
    b.add('reg-5', {'1': VEE5, '2': VEE, '3': VEE, '4': None, '5': GND, '6': VEE, '7': VEE, '8': None}, 'VCO -5 V supply', 'U3')
    b.add('1u', (GND, VEE), '-5 V regulator input')
    b.add('1u', (GND, VEE5), '-5 V regulator output')
    b.add('reference', {'1': None, '2': VCC, '3': None, '4': REF_RTN, '5': 'REF_NR', '6': REF5, '7': None, '8': None}, '5 V reference', 'U2')
    b.add('10u', (VCC, REF_RTN), 'reference input')
    b.add('1u', ('REF_NR', REF_RTN), 'reference noise filter')
    b.add('1.2R', (REF5, 'REF_ESR'), 'series resistance of the reference output capacitor')
    b.add('10u', ('REF_ESR', REF_RTN), 'reference output')
    b.add('0R', (REF_RTN, GND), 'the only joint of REF_RTN and GND')
    b.flags(VCC, VEE, GND, REF_RTN)
    return b.sheet('power', 'Power entry, -5 V and 5 V reference')


def _input(b: _Builder, net: str, node: str, name: str) -> None:
    """100 k input load, series resistor and clamp to the rails."""
    b.add('100k', (net, GND), f'{name} input load')
    b.add('4.7k', (net, node), f'{name} input series')
    b.add('clamp', (VEE, VCC, node), f'{name} input clamp')


def _attenuverter(b: _Builder, name: str, sections, u='U6') -> None:
    buffer, amp = sections
    b.amp(u, buffer, f'{name}_BUF', f'{name}_BUF', f'{name}_P', f'{name} input buffer')
    b.amp(u, amp, f'{name}_CV', f'{name}_INV', f'{name}_W', f'{name} attenuverter')
    b.add('10k', (f'{name}_BUF', f'{name}_INV'), f'{name} attenuverter input')
    b.add('10k', (f'{name}_CV', f'{name}_INV'), f'{name} attenuverter feedback')
    b.add('22p', (f'{name}_CV', f'{name}_INV'), f'{name} attenuverter stability')


def _pitch() -> Sheet:
    b = _Builder(100)
    _input(b, 'PITCH_IN', 'PITCH_P', '1V/OCT')
    b.amp('U6', 1, 'PITCH_BUF', 'PITCH_BUF', 'PITCH_P', '1V/OCT follower')
    b.add('100k0.1', ('PITCH_BUF', 'PITCH_ADJ'), '1V/OCT to summing node')
    b.add('trim1k', ('SUM', 'SUM', 'PITCH_ADJ'), 'octave switch match')
    b.add('1k', ('OCT_SEL', 'OCT_P'), 'octave filter')
    b.add('100n', ('OCT_P', REF_RTN), 'octave filter')
    b.add('22M', ('OCT_P', REF_RTN), 'holds the follower while the switch moves')
    b.amp('U6', 2, 'OCT_BUF', 'OCT_BUF', 'OCT_P', 'octave follower')
    b.add('100k0.1', ('OCT_BUF', 'OCT_ADJ'), 'octave to summing node')
    b.add('390R', ('OCT_ADJ', 'SUM'), 'mid value of the match trimmer')
    b.add('124k', ('TUNE_W', 'SUM'), 'TUNE, 4 octaves')
    b.add('100n', ('TUNE_W', REF_RTN), 'TUNE filter')
    b.add('2.49M', ('FINE_W', 'SUM'), 'FINE, 240 cents')
    b.add('100n', ('FINE_W', REF_RTN), 'FINE filter')
    b.add('499k', (REF5, 'SUM'), 'fixed bias')
    b.add('trim10k', (REF_RTN, 'BASE_W', REF5), 'base frequency')
    b.add('499k', ('BASE_W', 'SUM'), 'adjustable bias')
    _input(b, 'FM_IN', 'FM_P', 'FM')
    _attenuverter(b, 'FM', (3, 4))
    b.add('200k', ('FM_CV', 'SUM'), 'FM, 0.5 octave per volt')
    b.supply('opamp', 'U6', 5, VCC, VEE, 'pitch op amp supply')
    return b.sheet('pitch', 'Pitch voltages to one summing current')


def _vco() -> Sheet:
    b = _Builder(200)
    b.add('vco', {'1': 'SCALE1', '2': 'SCALE2', '3': VEE5, '4': 'PULSE_RAW', '5': 'PW_PIN', '6': 'HARD_PIN', '7': 'HF_TRACK', '8': 'SAW_RAW',
                  '9': 'SOFT_PIN', '10': 'TRI_RAW', '11': 'TIMING', '12': GND, '13': 'LIN_REF', '14': 'SCALE', '15': 'SUM', '16': VCC}, 'oscillator', 'U1')
    b.add('100n', (VCC, GND), 'U1 VCC decoupling')
    b.add('100n', (VEE5, GND), 'U1 VEE5 decoupling')
    b.add('24k', ('SCALE1', 'RZ_MID'), 'RZ, returns to pin 3')
    b.add('trim10k', (VEE5, VEE5, 'RZ_MID'), 'temperature compensation')
    b.add('5.76k0.1', ('SCALE2', VEE5), 'RT, returns to pin 3')
    b.add('1.5k0.1', ('SCALE', 'RS_MID'), 'RS, the only path from pin 14')
    b.add('trim500', (GND, GND, 'RS_MID'), 'V/oct scale')
    b.add('trim20k', (GND, 'HF_W', 'HF_TRACK'), 'high-frequency tracking')
    b.add('1M', ('HF_W', 'SUM'), 'high-frequency correction into pin 15')
    b.add('470R', ('SUM', 'SUM_RC'), 'pin 15 stability')
    b.add('10n', ('SUM_RC', GND), 'pin 15 stability')
    b.add('1.2M', (VCC, 'LIN_REF'), 'reference current')
    b.add('470R', ('LIN_REF', 'LIN_RC'), 'pin 13 stability')
    b.add('10n', ('LIN_RC', GND), 'pin 13 stability')
    b.add('1n', ('TIMING', GND), 'timing, VCO')
    b.add('100n-c0g', ('TIMING', 'LFO_CAP'), 'timing, added for LFO')
    # TMUX6112: unit n holds S, SEL, D of channel n. The spare channels are tied off.
    b.add('switch', {'3': GND, '1': 'RANGE_CTL', '2': 'LFO_CAP'}, 'LFO range switch', 'U4', 1)
    for unit, (s, sel, d) in {2: ('14', '16', '15'), 3: ('11', '9', '10'), 4: ('6', '8', '7')}.items():
        b.add('switch', {s: GND, sel: GND, d: GND}, 'LFO range switch', 'U4', unit)
    b.add('switch', {'13': VCC, '4': VEE, '5': GND, '12': None}, 'LFO range switch', 'U4', 5)
    b.add('100n', (VCC, GND), 'U4 VCC decoupling')
    b.add('100n', (VEE, GND), 'U4 VEE decoupling')
    b.add('100k', ('RANGE_CTL', GND), 'VCO range when the toggle is open')
    # Sync: protected input, comparator with hysteresis, then the panel toggle and AC coupling.
    b.add('100k', ('SYNC_IN', GND), 'SYNC input load')
    b.add('100k', ('SYNC_IN', 'SYNC_P'), 'SYNC input series')
    b.add('clamp-schottky', (GND, VCC, 'SYNC_P'), 'SYNC input clamp')
    b.compare('U5', 2, 'SYNC_GATE', 'CMP_REF', 'SYNC_P', 'sync comparator')
    b.add('1M', ('SYNC_GATE', 'SYNC_P'), 'sync hysteresis')
    b.add('4.7k', (VCC, 'SYNC_GATE'), 'sync comparator pull-up')
    for name in ('SOFT', 'HARD'):
        b.add('100k', (f'{name}_DRV', GND), f'{name.lower()} sync idle level')
        b.add('15k', (f'{name}_DRV', f'{name}_RC'), f'{name.lower()} sync series, bench value')
        b.add('1n', (f'{name}_RC', f'{name}_PIN'), f'{name.lower()} sync coupling, bench value')
    b.add('20k', (REF5, 'CMP_REF'), 'comparator threshold')
    b.add('10k', ('CMP_REF', GND), 'comparator threshold')
    b.add('100n', ('CMP_REF', GND), 'comparator threshold')
    b.supply('comparator', 'U5', 3, VCC, None, 'comparator supply')
    return b.sheet('vco', 'Oscillator, range and sync')


def _pwm() -> Sheet:
    b = _Builder(300)
    _input(b, 'PWM_IN', 'PWM_P', 'PWM')
    _attenuverter(b, 'PWM', (1, 2), 'U7')
    b.add('100k', ('PW_W', 'PW_SUM'), 'PW')
    b.add('200k', ('PWM_CV', 'PW_SUM'), 'PWM')
    b.add('2.49M', (REF5, 'PW_SUM'), 'lowest pulse width')
    b.amp('U7', 3, 'PW_DRV', 'PW_FB', 'PW_SUM', 'pulse width sum')
    b.add('10k', ('PW_DRV', 'PW_FB'), 'pulse width gain')
    b.add('124k', ('PW_FB', GND), 'pulse width gain')
    b.add('22p', ('PW_DRV', 'PW_FB'), 'pulse width stability')
    b.add('10k', ('PW_DRV', 'PW_PIN'), 'pulse width limit')
    b.add('clamp-schottky', (GND, 'VTRI', 'PW_PIN'), 'pulse width limit, 0 V to VCC/3')
    b.add('20k', (VCC, 'VTRI_P'), 'VCC/3')
    b.add('10k', ('VTRI_P', GND), 'VCC/3')
    b.add('100n', ('VTRI_P', GND), 'VCC/3')
    b.amp('U7', 4, 'VTRI', 'VTRI', 'VTRI_P', 'VCC/3 follower')
    b.supply('opamp', 'U7', 5, VCC, VEE, 'pulse width op amp supply')
    return b.sheet('pwm', 'Pulse width')


def _shape() -> Sheet:
    b = _Builder(400)
    # Every amplifier subtracts 0.431 VCC, so that a swing of 0 to 0.603 VCC at gain 1.431 is centred on 0 V at any VCC.
    b.amp('U8', 1, 'TRI_A', 'TRI_FB', 'TRI_RAW', 'triangle amplifier')
    b.add('10k0.1', ('TRI_A', 'TRI_FB'), 'triangle gain')
    b.add('23.2k0.1', ('TRI_FB', VCC), 'triangle offset')
    b.add('8.66k', ('TRI_FB', GND), 'triangle gain')
    b.add('22p', ('TRI_A', 'TRI_FB'), 'triangle stability')
    b.add('1k-out', ('TRI_A', 'TRI'), 'TRI output')
    b.add('10k', ('SAW_RAW', 'SAW_P'), 'saw level')
    b.add('100k', ('SAW_P', GND), 'saw level')
    b.amp('U8', 2, 'SAW_A', 'SAW_FB', 'SAW_P', 'saw amplifier')
    b.add('10k0.1', ('SAW_A', 'SAW_FB'), 'saw gain')
    b.add('23.2k0.1', ('SAW_FB', VCC), 'saw offset')
    b.add('22p', ('SAW_A', 'SAW_FB'), 'saw stability')
    b.add('1k-out', ('SAW_A', 'SAW'), 'SAW output')
    b.add('27k', ('PULSE_RAW', 'PULSE_P'), 'load of the pulse output, 51 k in all')
    b.add('24k', ('PULSE_P', GND), 'load of the pulse output')
    b.compare('U5', 1, 'PULSE_C', 'CMP_REF', 'PULSE_P', 'pulse comparator')
    b.add('4.7k', (VCC, 'PULSE_C'), 'pulse comparator pull-up')
    b.add('61.9k', ('PULSE_C', 'PUL_P'), 'pulse level')
    b.add('100k0.1', ('PUL_P', GND), 'pulse level')
    b.amp('U8', 3, 'PUL_A', 'PUL_FB', 'PUL_P', 'pulse amplifier')
    b.add('10k0.1', ('PUL_A', 'PUL_FB'), 'pulse gain')
    b.add('23.2k0.1', ('PUL_FB', VCC), 'pulse offset')
    b.add('22p', ('PUL_A', 'PUL_FB'), 'pulse stability')
    b.add('1k-out', ('PUL_A', 'PUL'), 'PUL output')
    # Sine: a matched pair rounds the triangle; a difference amplifier takes the collector voltages.
    b.add('27k', ('TRI_A', 'SINE_B1'), 'sine drive')
    b.add('1k', ('SINE_B1', GND), 'sine drive')
    b.add('trim50k', (VEE, 'SYM_W', VCC), 'sine symmetry')
    b.add('1M', ('SYM_W', 'SINE_B1'), 'sine symmetry')
    b.add('1k', ('SINE_B2', GND), 'sine reference side')
    b.add('pair', {'2': 'SINE_B1', '6': 'SINE_C1', '1': 'SINE_E1'}, 'sine shaper', 'Q1', 1)
    b.add('pair', {'5': 'SINE_B2', '3': 'SINE_C2', '4': 'SINE_E2'}, 'sine shaper', 'Q1', 2)
    b.add('100R', ('SINE_E1', 'SINE_T'), 'sine curve')
    b.add('100R', ('SINE_E2', 'SINE_T'), 'sine curve')
    b.add('15k', ('SINE_T', 'LEVEL_MID'), 'sine current')
    b.add('trim10k', (VEE, VEE, 'LEVEL_MID'), 'sine level')
    b.add('10k0.1', (VCC, 'SINE_C1'), 'sine load')
    b.add('10k0.1', (VCC, 'SINE_C2'), 'sine load')
    b.add('100k0.1', ('SINE_C2', 'SIN_P'), 'sine difference')
    b.add('100k0.1', ('SIN_P', GND), 'sine difference')
    b.add('100k0.1', ('SINE_C1', 'SIN_FB'), 'sine difference')
    b.add('100k0.1', ('SIN_A', 'SIN_FB'), 'sine difference')
    b.amp('U8', 4, 'SIN_A', 'SIN_FB', 'SIN_P', 'sine amplifier')
    b.add('22p', ('SIN_A', 'SIN_FB'), 'sine stability')
    b.add('1k-out', ('SIN_A', 'SIN'), 'SIN output')
    b.supply('opamp', 'U8', 5, VCC, VEE, 'output op amp supply')
    return b.sheet('shape', 'Waveforms and outputs')


BOARDS = {
    CONTROL: ('tzdm-osc control board', (_connectors(True), _panel())),
    CORE: ('tzdm-osc core board', (_connectors(False), _power(), _pitch(), _vco(), _pwm(), _shape())),
}


def parts(board: str) -> list[tuple[str, Part]]:
    """(sheet name, part) of every real part; a multi-unit part appears once per unit."""
    return [(s.name, p) for s in BOARDS[board][1] for p in s.parts if not p.flag]


def global_nets(board: str) -> set[str]:
    """Nets that more than one sheet uses, and every net of a connector."""
    where: dict[str, set[str]] = {}
    for sheet, p in parts(board):
        for net in p.pins.values():
            where.setdefault(net, set()).add(sheet)
    return {net for net, sheets in where.items() if net and len(sheets) > 1} | {n for nets in CONNECTORS.values() for n in nets}


def placed(board: str) -> dict[str, dict]:
    """{reference: {kind fields}} of every real part, for boards, parts lists and checks."""
    return {p.ref: dict(value=p.value, footprint=p.footprint.split(':')[1], **p.attributes) for _, p in parts(board)}


def nets(board: str) -> dict[tuple[str, str], str | None]:
    """(reference, pin) to KiCad net name; None is unconnected."""
    shared = global_nets(board)
    return {(p.ref, pin): net if net is None or net in shared else f'/{sheet}/{net}' for sheet, p in parts(board) for pin, net in p.pins.items()}


def plain(net: str) -> str:
    """Net name without its sheet path. The specification never uses one name for two nets."""
    return net.rsplit('/', 1)[-1]
