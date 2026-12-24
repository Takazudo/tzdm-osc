"""Names and signal path printed on the panel. The positions come from the frozen interface and layout.py; panel_art.py draws the rest."""
from __future__ import annotations

import interface as I
import layout as L
import panel_art as A

NAMES = {'RV1': 'TUNE', 'RV2': 'FINE', 'RV3': 'FM', 'RV4': 'PW', 'RV5': 'PWM',
         'J1': '1V/OCT', 'J2': 'FM', 'J3': 'PWM', 'J4': 'SYNC', 'J5': 'SIN', 'J6': 'TRI', 'J7': 'SAW', 'J8': 'PUL'}
SWITCHES = {'SW1': dict(kind='octave', name='OCT', dy=11.2), 'SW2': dict(kind='toggle', name='RANGE', ends=('VCO', 'LFO')),
            'SW3': dict(kind='toggle', name='SYNC', ends=('HARD', 'SOFT'), middle=('OFF', 5.65, 0))}
OUTPUTS = ('J5', 'J6', 'J7', 'J8')
LANE_Y, (X1, X2, X3, X4) = 82.0, I.JACK_X       # OCT down the left side, across, and into the input jacks


def _part(ref: str) -> A.Part:
    x, y, bore = L.bores()[ref]
    if ref in SWITCHES:
        return A.Part(ref, x=x, y=y, bore=bore, **SWITCHES[ref])
    if ref in L.I.spec.JACKS:
        return A.Part(ref, 'out' if ref in OUTPUTS else 'in', x, y, NAMES[ref], bore, size=2.1)
    return A.Part(ref, 'trimmer' if ref in L.I.spec.SMALL_POTS else 'knob', x, y, NAMES[ref], bore, bipolar=ref in L.I.spec.CENTRED)


PANEL = A.Panel(
    'osc', I.PANEL_W, I.PANEL_H, [_part(ref) for ref in L.bores()],
    [['SW1', 'RV1'], ['SW1', (1.2, 30.0), (1.2, LANE_Y), (X4, LANE_Y), 'J4'], [(X1, LANE_Y), 'J1'], [(X2, LANE_Y), 'J2'], [(X3, LANE_Y), 'J3'],
     ['J5', 'J6'], ['J6', 'J7'], ['J7', 'J8']],
    holes=[L.KEY_SLOT])
