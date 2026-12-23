"""Geometry of the core board: the only maintained source. Standard library only.

Front-view panel millimetres, X right, Y down, origin at the top left corner of the panel. Rear parts are therefore given
as seen through the board. The outline, sockets and spacers come from the frozen interface. The tracks are in routes.json,
which route.py makes from this file.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'shared/gen'))
import interface as I  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402

VARIANT = spec.CORE
REVISION = 'r1'
BOARD_T, BOARD_X, BOARD_Y, SPACERS = I.BOARD_T, I.BOARD_X, I.BOARD_Y, I.SPACERS

# (x, y, KiCad rotation). P3 has pins 1-2 (-12 V, red stripe) at the bottom.
PARTS = {
    # Power entry and -5 V
    'P3': (4.53, 106.6, 0), 'D1': (15.35, 94.85, 270), 'F1': (12.05, 96.7, 270), 'C1': (12.05, 101.7, 270), 'D2': (12.65, 109.0, 270),
    'F2': (11.15, 115.95, 180), 'C2': (6.15, 115.95, 0), 'U3': (12.05, 86.9, 90), 'C3': (12.45, 92.5, 90), 'C4': (16.25, 88.6, 270),
    # 5 V reference
    'U2': (36.15, 21.15, 90), 'C5': (35.0, 25.9, 180), 'C6': (33.25, 19.8, 270), 'R1': (35.0, 16.8, 180), 'C7': (30.95, 19.85, 270),
    'R2': (32.5, 23.3, 180),
    # Pitch
    'U6': (25.45, 29.35, 0), 'C101': (22.55, 24.6, 90), 'C102': (12.6, 31.7, 90), 'C103': (16.2, 28.05, 180), 'C104': (34.25, 29.95, 270),
    'C105': (20.45, 30.1, 270), 'C106': (30.45, 28.3, 90), 'D101': (17.5, 31.15, 90), 'D102': (27.55, 22.25, 270), 'R101': (10.5, 31.25, 90),
    'R102': (14.55, 31.15, 90), 'R103': (4.55, 45.1, 270), 'R104': (19.7, 27.4, 0), 'R105': (20.65, 24.6, 90), 'R106': (11.85, 40.15, 180),
    'R107': (11.0, 42.8, 270), 'R108': (14.95, 41.6, 270), 'R109': (16.9, 41.6, 270), 'R110': (11.5, 46.05, 180), 'R111': (12.95, 42.8, 270),
    'R112': (16.55, 25.15, 90), 'R113': (26.8, 25.35, 0), 'R114': (30.45, 31.7, 90), 'R115': (32.35, 30.0, 270), 'R116': (18.8, 41.6, 270),
    'RV101': (7.55, 43.9, 90), 'RV102': (12.45, 25.4, 270),
    # Oscillator, range and sync
    'U5': (31.9, 72.15, 0), 'U4': (10.1, 57.7, 180), 'U1': (21.5, 51.0, 180), 'C201': (14.9, 46.5, 180), 'C202': (27.35, 49.85, 270),
    'C203': (20.7, 41.6, 90), 'C204': (10.35, 49.6, 90), 'C205': (15.65, 52.55, 90), 'C206': (12.2, 53.15, 180), 'C207': (5.1, 58.15, 270),
    'C208': (15.7, 58.2, 270), 'C209': (20.45, 64.85, 180), 'C210': (23.95, 70.2, 90), 'C211': (33.8, 64.55, 90), 'C212': (34.75, 75.8, 270),
    'D201': (36.95, 68.05, 270), 'R201': (27.35, 45.75, 90), 'R202': (23.25, 44.25, 180), 'R203': (15.65, 49.15, 270), 'R204': (16.45, 44.25, 180),
    'R205': (19.85, 44.25, 0), 'R206': (13.0, 48.5, 0), 'R207': (13.0, 50.4, 180), 'R208': (29.8, 53.6, 0), 'R209': (25.9, 72.75, 90),
    'R210': (33.25, 69.25, 0), 'R211': (36.9, 72.0, 90), 'R212': (28.0, 75.8, 90), 'R213': (21.4, 75.3, 90), 'R214': (21.4, 69.65, 90),
    'R215': (24.75, 76.3, 0), 'R216': (23.9, 73.65, 90), 'R217': (32.1, 67.3, 180), 'R218': (31.6, 64.6, 90), 'RV201': (31.35, 45.95, 0),
    'RV202': (6.35, 50.55, 180), 'RV203': (22.95, 59.6, 270),
    # Pulse width
    'U7': (13.0, 68.9, 180), 'C301': (18.75, 70.85, 180), 'C302': (7.25, 70.8, 180), 'C303': (7.25, 67.0, 180), 'C304': (18.75, 68.9, 0),
    'C305': (7.25, 68.9, 180), 'D301': (16.1, 63.4, 270), 'D302': (26.1, 66.35, 90), 'R301': (18.75, 75.75, 270), 'R302': (18.75, 67.0, 180),
    'R303': (16.05, 73.65, 90), 'R304': (18.75, 72.75, 180), 'R305': (12.9, 74.8, 180), 'R306': (10.15, 73.65, 270), 'R307': (12.8, 72.9, 180),
    'R308': (4.6, 68.75, 270), 'R309': (4.6, 72.15, 270), 'R310': (25.7, 63.25, 0), 'R311': (7.25, 64.8, 0), 'R312': (9.9, 63.85, 90),
    # Waveforms
    'Q1': (29.1, 107.25, 0), 'U8': (29.25, 97.35, 0), 'C401': (24.25, 101.55, 90), 'C402': (26.35, 91.6, 270), 'C403': (29.65, 93.35, 0),
    'C404': (31.9, 104.3, 90), 'C405': (24.25, 98.15, 270), 'C406': (34.25, 98.15, 270), 'R401': (26.35, 102.4, 90), 'R402': (21.5, 98.9, 180),
    'R403': (22.3, 101.85, 270), 'R404': (24.9, 86.8, 90), 'R405': (22.35, 95.85, 270), 'R406': (19.7, 96.7, 180), 'R407': (24.4, 91.35, 270),
    'R408': (24.25, 94.75, 90), 'R409': (27.65, 86.0, 90), 'R410': (29.05, 66.5, 270), 'R411': (29.8, 69.2, 0), 'R412': (31.35, 75.45, 0),
    'R413': (34.3, 92.85, 270), 'R414': (35.05, 95.5, 0), 'R415': (30.4, 90.7, 270), 'R416': (32.3, 92.45, 270), 'R417': (30.35, 85.85, 90),
    'R418': (24.45, 104.95, 270), 'R419': (26.35, 107.7, 270), 'R420': (24.4, 108.35, 90), 'R421': (29.95, 112.6, 270), 'R422': (29.2, 109.95, 0),
    'R423': (31.85, 107.85, 270), 'R424': (32.65, 110.5, 0), 'R425': (34.6, 107.55, 180), 'R426': (36.15, 104.5, 90), 'R427': (36.15, 100.6, 90),
    'R428': (36.9, 97.95, 0), 'R429': (33.8, 104.3, 90), 'R430': (32.9, 101.65, 0), 'R431': (29.6, 103.2, 90), 'RV401': (24.35, 112.7, 90),
    'RV402': (35.25, 113.5, 0),
}
PROBES = {
    'VCC': ('VCC', 16.5, 110.75),
    'VEE': ('VEE', 17.45, 105.3),
    '-5V': ('VEE5', 32.25, 56.7),
    '+5V': ('REF5', 11.75, 19.9),
    'GND': ('GND', 3.25, 41.05),
    'PITCH': ('/pitch/PITCH_BUF', 5.9, 30.25),
    'TRI': ('TRI_RAW', 19.0, 58.85),
    'SAW': ('SAW_RAW', 21.95, 86.8),
    'PULSE': ('PULSE_RAW', 27.65, 59.4),
}
PROBE_D = 1.5

# Function of each trimmer as printed on the rear, under the part.
TRIMMERS = {'RV101': 'OCT', 'RV102': 'BASE', 'RV201': 'TEMP', 'RV202': 'V/OCT', 'RV203': 'HF', 'RV401': 'SYM', 'RV402': 'LEVEL'}

F, IN1, IN2, B = 'F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu'
LAYERS = (F, IN1, IN2, B)                   # In1 is the VCC plane, In2 the unbroken ground plane next to the parts
ROUTED = (F, IN1, B)                        # routes.json counts these; In2 carries no track
WIDTHS = (0.25, 0.4, 0.5, 1.0)
CLEARANCE, POUR_INSET = 0.2, 0.4

# These set the frequency. They stay on the rear layer, without a via, and are routed first.
SENSITIVE = ('/vco/TIMING', 'SUM', '/vco/SCALE', '/vco/LIN_REF', '/vco/LFO_CAP', '/vco/SCALE1', '/vco/SCALE2', '/vco/HF_TRACK',
             '/vco/RZ_MID', '/vco/RS_MID', '/vco/SUM_RC', '/vco/LIN_RC')
# Fast edges, kept away from them.
NOISY = ('PULSE_RAW', 'SAW_RAW', 'SYNC_IN', '/vco/SYNC_P', 'SYNC_GATE', 'SOFT_DRV', 'HARD_DRV', '/vco/SOFT_RC', '/vco/HARD_RC',
         '/vco/SOFT_PIN', '/vco/HARD_PIN', '/shape/PULSE_P', '/shape/PULSE_C', '/shape/PUL_P', '/shape/PUL_A', 'PUL', '/shape/SAW_A', 'SAW')
QUIET_AREA = (4.0, 40.0, 20.5, 54.8)        # the oscillator parts that carry SENSITIVE nets
POWER_NETS = {'/power/POS_RAW': 1.0, '/power/NEG_RAW': 1.0, '/power/POS_D': 1.0, '/power/NEG_D': 1.0}
RAIL_NETS = {'VEE': 0.4, 'VEE5': 0.4, 'REF5': 0.4, 'REF_RTN': 0.5, '/power/REF_ESR': 0.4}
PLANES = {'GND': 0.4, 'VCC': 0.4}           # every surface-mount pad of these nets gets its own via


def positions() -> dict[str, tuple[float, float, float]]:
    return {**I.CONNECTORS, **PARTS}


def label_spot(ref: str) -> tuple[float, float]:
    """Middle of a trimmer label: under the part, seen from the rear."""
    x, y, rot = PARTS[ref]
    body = G.place(G.courtyard(spec.TRIM_FP), x, y, rot, True)
    return round((body[1] + body[3]) / 2, 3), round(body[4] + 0.75, 3)


# Other rear marks: text, x, y, size, angle.
MARKS = [
    ('TZDM-OSC CORE', 20.15, 11.6, 1.5, 0), (REVISION, 20.15, 13.8, 1.2, 0),
    ('+12 V', 5.4, 90.35, 1.0, 0), ('PIN 1 -12 V', 5.9, 112.65, 1.0, 0), ('RED STRIPE', 5.8, 114.05, 1.0, 0),
]
VCO_PIN1 = (25.6, 46.55)
DRAWING_NOTES = [
    'Rear parts are drawn as seen from the rear. Trimmers from the top: see the core board page.',
    'P3: pins 1-2 are -12 V, at the bottom. The red stripe of the cable goes there.',
]
