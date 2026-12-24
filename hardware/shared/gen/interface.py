#!/usr/bin/env python3
"""The frozen mechanical interface of the module: outlines, panel parts, connectors, spacers and depths.

    python3 interface.py [--check]      # writes ../interface.json, the file for the docs and for other tools

Both boards take these positions from here and may not move them. A change needs the module owner, a new trial placement
(hardware/assembly) and a note in the epic. Front-view panel millimetres: X right, Y down, origin at the top left corner
of the panel. Z is the distance behind the rear face of the panel. Standard library only.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model_geometry as G  # noqa: E402
import spec  # noqa: E402

OUT = HERE.parent / 'interface.json'
REVISION = 'i4'

# Panel: Doepfer A-100 construction details, https://doepfer.de/a100_man/a100m_e.htm
HP, HP_PITCH = 8, 5.08
PANEL_W, PANEL_H = 40.30, 128.50
PANEL_T = 2.0               # black anodised aluminium: https://tzdm.zudolab.dev/docs/architecture/panels/
FIX_L, FIX_D = 10.28, 3.2   # M3 slots, long side across the panel: https://tzdm.zudolab.dev/docs/architecture/panels/
FIX = {'H1': (round(PANEL_W - 6.045, 3), 3.0), 'H2': (6.045, 125.5)}     # top right and bottom left; logo and name use the other two corners

# Both boards share one outline.
BOARD_W, BOARD_H, BOARD_T = 40.0, 109.8, 1.6
BOARD_X = (round((PANEL_W - BOARD_W) / 2, 3), round((PANEL_W + BOARD_W) / 2, 3))
BOARD_Y = (round((PANEL_H - BOARD_H) / 2, 3), round((PANEL_H + BOARD_H) / 2, 3))

# Depths behind the panel. The jack body seats the control board; plug insulator plus socket body set the gap.
CONTROL_FRONT = G.P['jack']['body_depth']
GAP = G.P['socket']['body_depth'] + G.P['plug']['insulator']
CORE_FRONT = CONTROL_FRONT + BOARD_T + GAP
CORE_REAR = CORE_FRONT + BOARD_T
DEPTH_HEADER = CORE_REAR + G.P['power']['body_depth']
DEPTH_CABLE = CORE_REAR + G.P['power']['body_depth'] - G.P['power']['cavity'] + G.P['power']['socket_h']
FRONT_Z = {spec.CONTROL: CONTROL_FRONT, spec.CORE: CORE_FRONT}
SHORT = {spec.CONTROL: 'control', spec.CORE: 'core'}

JACK_X, JACK_Y = (5.0, 15.1, 25.2, 35.3), (97.4, 112.2)
LEFT, MIDDLE, RIGHT = 7.75, 20.15, 32.55
# reference: (x, y, KiCad rotation) on the control board
PANEL_PARTS = {
    'SW1': (11.5, 22.0, 0), 'RV1': (31.75, 22.0, 0),                                    # OCT, TUNE
    'RV2': (LEFT, 47.0, 0), 'SW2': (MIDDLE, 48.4, 90), 'RV3': (RIGHT, 47.0, 0),         # FINE, RANGE, FM
    'RV4': (LEFT, 67.0, 0), 'SW3': (MIDDLE, 68.4, 90), 'RV5': (RIGHT, 67.0, 0),         # PW, SYNC, PWM
    **{f'J{n + 1}': (JACK_X[n % 4], JACK_Y[n // 4], 0) for n in range(8)},              # inputs above, outputs below
}


def _pin1(ref: str, cx: float, cy: float) -> tuple[float, float, int]:
    """Pin 1 of a connector whose pin field is centred at (cx, cy)."""
    columns = len(spec.CONNECTORS[ref]) // 2
    return round(cx - 2.54 * (columns - 1) / 2, 3), round(cy - 1.27, 3), 0


# Same origin and rotation on both boards: the plug footprint is numbered for the rear of the control board.
CONNECTORS = {'P1': _pin1('P1', 20.15, 36.3), 'P2': _pin1('P2', 20.15, 80.2)}
SPACERS = {'M1': (4.9, 36.3), 'M2': (35.4, 36.3), 'M3': (4.9, 86.2), 'M4': (35.4, 86.2)}

SPACER_KEEP_OUT = 7.0       # courtyard of the library footprint


def spacer_features() -> list[dict]:
    """Spacers and their screws in module Z."""
    s, out = G.P['spacer'], []
    for ref, at in SPACERS.items():
        rear = CONTROL_FRONT + BOARD_T
        out += [dict(ref=ref, name='spacer', shape=('circle', *at, s['body_d']), z=(rear, CORE_FRONT), group='hardware', fid='envelope'),
                dict(ref=ref, name='screw-front', shape=('circle', *at, s['head_d']), z=(CONTROL_FRONT - s['head_h'], CONTROL_FRONT), group='hardware', fid='envelope'),
                dict(ref=ref, name='screw-rear', shape=('circle', *at, s['head_d']), z=(CORE_REAR, CORE_REAR + s['head_h']), group='hardware', fid='envelope')]
    return out


def document() -> dict:
    fields = lambda board, ref: {k: spec.placed(board)[ref][k] for k in ('MPN', 'Manufacturer', 'LCSC', 'footprint')}
    names = {ref: name for ref, (name, *_) in spec.POTS.items()} | {ref: name for ref, (name, _) in spec.JACKS.items()} | {'SW1': 'OCT', 'SW2': 'RANGE', 'SW3': 'SYNC'}
    r = lambda v: round(v, 3)
    return {
        'revision': REVISION, 'generated_by': 'hardware/shared/gen/interface.py', 'units': 'mm',
        'frame': 'front view, X right, Y down, origin at the top left corner of the panel; Z is the distance behind the rear face of the panel',
        'status': 'Draft for review. Physical hold: no part has been fitted.',
        'panel': {'hp': HP, 'width': PANEL_W, 'height': PANEL_H, 'thickness': PANEL_T, 'material': 'black anodised aluminium, white print',
                  'fixing_slots': {k: list(v) for k, v in FIX.items()}, 'fixing_slot_size': [FIX_L, FIX_D]},
        'boards': {'outline_x': list(BOARD_X), 'outline_y': list(BOARD_Y), 'thickness': BOARD_T},
        'depth': {'control_front': r(CONTROL_FRONT), 'gap_between_boards': r(GAP), 'core_front': r(CORE_FRONT), 'core_rear': r(CORE_REAR),
                  'power_header_top': r(DEPTH_HEADER), 'mated_cable_top': r(DEPTH_CABLE)},
        'panel_parts': {ref: {'function': names[ref], 'x': x, 'y': y, 'rotation': rot, **fields(spec.CONTROL, ref)} for ref, (x, y, rot) in PANEL_PARTS.items()},
        'connectors': {ref: {'pin1_x': x, 'pin1_y': y, 'rotation': rot, 'pitch': 2.54, 'rows': 'odd pins above, even pins below, pin 1 at the left, seen from the front on both boards',
                             'control_board_rear': fields(spec.CONTROL, ref), 'core_board_front': fields(spec.CORE, ref),
                             'pins': {str(n): net for n, net in enumerate(spec.CONNECTORS[ref], 1)}} for ref, (x, y, rot) in CONNECTORS.items()},
        'spacers': {'positions': {k: list(v) for k, v in SPACERS.items()}, 'length': G.P['spacer']['length'], 'hole_diameter': G.P['spacer']['hole_d'],
                    'keep_out_diameter': SPACER_KEEP_OUT, 'part': 'M3 x 11 mm female-female hex spacer, trial size'},
    }


def main() -> int:
    text = json.dumps(document(), indent=2) + '\n'
    if sys.argv[1:] == ['--check']:
        if not OUT.exists() or OUT.read_text() != text:
            print('FAIL interface.json differs from interface.py')
            return 1
        print(f'PASS interface {REVISION} matches its generator')
        return 0
    OUT.write_text(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
