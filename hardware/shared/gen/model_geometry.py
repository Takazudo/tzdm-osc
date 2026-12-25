#!/usr/bin/env python3
"""Part geometry: placed features for fit checks and the assembly GLB.

    python3 model_geometry.py --receipt [--check]   # circuit/cad-receipts/geom-*.receipt.json

Features live in the footprint frame (x right, y down; h = height above the face the part sits on, h < 0 goes
through the board). placed_features() moves them to board coordinates, where z is the height above the board's
front face: rear parts sit at z < -board thickness. stacked() moves them on to Z, the distance behind the rear face
of the panel. Fidelity labels:
  derived   parametric from a dimension on the manufacturer drawing
  envelope  a labelled bounding volume (surface-mount parts: courtyard x maximum height) or project trial size
  family    a KiCad library package model, for display only
Nothing here is vendor CAD or fit proof. Importable with plain python3; write_glb() needs KiCad's python + trimesh.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import spec  # noqa: E402
from core import child, children, parse  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
PACKAGES = ROOT / 'hardware/shared/lib/packages'
RECEIPTS = ROOT / 'circuit/cad-receipts'

D, S, T = 'dimensioned', 'scaled', 'trial'      # printed on a drawing; measured from its line work; no supplier source
SOURCES = {
    'src-hycw-pj301cm-146b-drawing': ('HOAUC drawing HYC-2610161150, PJ-301CM (LCSC mirror): front view, side view, PCB LAYOUT, TOLERANCE +/-0.15',
                             '11dd26fcf8772144fb2e8bfc59a616cdcbe0c14c4f26210f0fd56e4a5efd9532'),
    'src-ptv09a-4225f-b103-ds': ('Bourns PTV09 Series data sheet, rev 01/25: PTV09A-4 side and rear views, F-Type shaft table',
                                 '411cdb6a62e61f9c5bc2df76ed64ee21d7bcfbee035c1ba36beff08c43f28558'),
    'src-rv09af-40-25k-b10k-ds': ('Alpha specification SP26030017 of 2026-03-03, drawing SLH-214-101: side view, terminal view, P.C.B. mounting hole detail',
                                   '1b92abff3966e1eca59b74ca88a38f006287801496b7870d0437843666a529b3'),
    'src-srbv160803-catalogue': ('Alps Alpine SRBV Series catalogue, Update 2510, page 4: Drawing No.7 and mounting holes',
                                 '4389058192ce8e89188d5c1c0f23de85945916542cd477ba04f3c75ac9f69ec8'),
    'src-toggle-2ms3t1b1m2qes-dw2': ('Dailywell drawing 2MS3T1B1M2QES-5 rev A (Thonk mirror): dimensions, panel mounting, P.C. mounting; second sheet HARDWARE rev B',
                     '1fa575eb2679dd10fffd94c1bb3dbaf8ecff15b528c2a971e2caf32effa73448'),
    'src-pz254v-12-16p-xfcn-drawing': ('XFCN drawing PZ254V-12-XX rev A1 (LCSC mirror copy, which prints 6.0 for the pins; the copy of XFCN prints 6.1): SHEET 1/1',
                                  '8a5b782aa1755a51939628299713db080bf6c9376f2494aa8942d31ff3f71a01'),
    'src-pm254v-12-16-h85-drawing': ('XFCN drawing PM254V-12-XX-H85 (LCSC mirror): SHEET 1/1',
                                  '9ff585d01965b5eaaffe77da7b6d10c431b8818283e72dfcf7a7ccc8fb423863'),
    'src-idc2-54-01-05pzs-drawing': ('XUNPU drawing IDC2.54-01-NPZS rev A (LCSC mirror): SHEET 1F1',
                               '6f20837d258eca403f1293ee810dce4edfd65b1278723b3ccd79851bca26cc60'),
    'src-61201023021-ds': ('Wurth Elektronik 61201023021 rev 001.001, page 1/6: a fit reference, not a fitted part',
                           '261f22de9c40c0fbcee220d51adb132114c6bc2d45d9c75bbb358244b5105cde'),
}

# model: parameter: (mm, status, locator)
PARAMS = {
    'jack': {
        'body_w': (9.0, D, 'front view, 9.00 +/-0.15'), 'axis_to_tip_side': (5.7, D, 'front views, 10.50 +/-0.20 less 4.80'),
        'axis_to_sleeve_side': (4.8, D, 'front view with the step, 4.80 from the axis to the body edge on the sleeve side'),
        'body_depth': (9.0, D, 'side view, 9.00 +/-0.15'), 'collar_h': (1.0, D, 'bottom view, 10.00 +/-0.15 less 9.00: a step in front of the body; the panel lies on it'),
        'step_w': (7.9, D, 'front view with the step, 7.90 +/-0.15'), 'step_l': (6.2, D, 'front view with the step, 6.20 +/-0.15 along the terminals'),
        'bushing_h': (5.6, D, 'side view, 5.60 +/-0.15 from the body to the end of the thread'), 'thread_d': (6.0, D, 'side view, thread dia 6.00'),
        'terminal_len': (3.3, D, 'side view, 12.30 +/-0.20 less 9.00 behind the body'), 'sleeve_tab_w': (0.8, D, 'rear view, sleeve terminal 0.80 wide'),
        'sleeve_tab_out': (1.6, D, 'side view: middle of the sleeve terminal 8.00 + 2.75 - 4.50 from the axis, half of its 0.30, less 4.80'), 'tolerance': (0.15, D, 'side and front views, +/-0.15 on width and depth; +/-0.20 on 10.50'),
        'washer_d': (9.0, D, 'seller table: outer 8.91 to 8.96, inner 6.03 to 6.15; chosen by the owner, https://ja.aliexpress.com/item/32918722399.html, 6x9x0.5'),
        'washer_h': (0.5, D, 'seller table, 0.45 to 0.5'), 'nut_h': (1.9, D, 'nut figure, 1.90'), 'nut_d': (8.0, D, 'nut figure, dia 8.00'),
    },
    'pot': {
        'body_w': (10.0, D, 'rear view, 10.0 body width'), 'axis_to_top': (5.5, D, 'rear view, 5.5 shaft axis to body top'),
        'axis_to_bottom': (5.5, S, 'rear view line work, about 5.5 below the axis'), 'housing_depth': (6.8, D, 'side view, 6.8 from the seating face to the housing front'),
        'front_feature': (1.2, D, 'side view, 1.2 lugs ahead of the housing front'), 'front_feature_half': (4.25, S, 'side view line work, half height of the front plate'),
        'shaft_d': (6.0, D, 'F-Type shaft 6.0 +0.0/-0.1'), 'shaft_l': (25.0, D, 'F-Type table, L = 25 +/-0.5 from the seating face'),
        'terminal_len': (3.8, D, 'side view, 3.8 behind the seating face (tab tip; the terminals scale shorter)'),
        'knob_d': (12.0, T, 'UNSOURCED, project trial'),
    },
    'small': {
        'body_w': (9.8, D, 'terminal view, 9.8 body width'), 'axis_to_top': (5.5, D, 'terminal view, 5.5 shaft axis to body top'),
        'axis_to_bottom': (5.5, S, 'terminal view line work, 5.5 below the axis'), 'housing_depth': (6.8, D, 'side view, 6.8 from the seating face to the housing front'),
        'rivet_h': (0.8, D, 'side view, 0.8 rivets ahead of the housing front'),
        'block_w': (9.0, S, 'terminal view line work, width of the terminal block'), 'block_out': (6.4, S, 'terminal view line work, shaft axis to the outer face of the terminal block'),
        'block_from': (2.5, S, 'side view line work, height of the terminal block above the seating face'), 'block_to': (6.3, S, 'side view line work, upper end of the terminal block'),
        'collar_d': (7.0, D, 'top view, dia 7.0'), 'collar_h': (8.2, D, 'side view, 8.2 from the seating face to the front of the collar'),
        'shaft_d': (6.0, D, 'side view, dia 6.0 +0/-0.1'), 'shaft_l': (25.0, D, 'side view, L = 25 +/-0.5 from the seating face'),
        'terminal_len': (3.5, D, 'side view, 3.5 behind the seating face; the mounting tabs reach 3.8'),
        'knob_d': (6.0, D, 'the knurled shaft itself, no knob'),
    },
    'octave': {
        'body_w': (16.2, D, 'view A, 16.2'), 'support_w': (18.2, D, 'side view, 18.2 over the support legs'), 'axis_to_top': (10.5, D, 'view A, 10.5'),
        'axis_to_bottom': (8.0, D, 'view A, 8'), 'body_depth': (7.5, D, 'side view, 7.5 from the board to the body front'),
        'bushing_d': (9.0, D, 'side view, M9 x 0.75'), 'bushing_h': (7.0, D, 'side view, 7 from the body front'),
        'shaft_d': (6.0, D, 'shaft 6'), 'shaft_l': (15.0, D, 'table, L = 15 +/-0.5 from the body front'),
        'key_w': (3.0, D, 'view A, locating key 3 +0/-0.2'), 'key_t': (0.8, D, 'side view, key 0.8 thick'), 'key_h': (2.4, D, 'side view, key 2.4 from the body front'),
        'terminal_len': (3.5, D, 'side view, 3.5 behind the board mounting face'),
        'washer_d': (14.0, D, 'hardware table of the retained record, washer 14 x 9.1 x 0.5'), 'washer_h': (0.5, D, 'as above'),
        'nut_d': (12.7, D, 'hardware table of the retained record, nut 11 across flats, 12.7 across corners'), 'nut_h': (2.0, D, 'as above'),
        'knob_d': (15.0, T, 'Jtung QL15125ZW, seller table: diameter 15, height 12.5; chosen by the owner, https://www.alibaba.com/product-detail/OD-15mm-Solid-Aluminum-Guitar-Knob_1601574732842.html'), 'knob_h': (12.5, T, 'as above'),
    },
    'toggle': {
        'body_l': (8.13, D, 'front view, 8.13 along the terminal row'), 'body_w': (5.08, D, 'front view, 5.08'),
        'body_depth': (8.64, D, 'side view, 8.64'), 'bushing_d': (4.83, D, 'side view, 10-48 UNS-2A, 0.190 inch major diameter'),
        'bushing_h': (5.59, D, 'side view, 5.59'), 'lever_h': (9.40, D, 'side view, 9.40'), 'lever_d': (2.54, D, 'side view, 2.54'),
        'terminal_len': (3.30, D, 'side view, 3.30'), 'tolerance': (0.25, D, 'title block, 0.00 mm +/-0.25'),
        'washer_d': (7.87, D, 'sheet HARDWARE, locking washer MNU-2M03, dia 7.87'), 'washer_h': (0.46, D, 'sheet HARDWARE, MNU-2M03, 0.46 thick'),
        'nut_d': (8.00, D, 'sheet HARDWARE, nut MNU-2M01 10-48, 7.00 across flats, 8.00 across corners'), 'nut_h': (1.19, D, 'sheet HARDWARE, MNU-2M01, 1.19 thick'),
    },
    'plug': {
        'end': (1.27, D, 'table, B is one pitch longer than the pin span'), 'width': (5.0, D, 'top view, 5.0'), 'insulator': (2.5, D, 'front view, insulator 2.50'),
        'pin_above': (6.0, D, 'end view, 6.0 +/-0.20 above the insulator'), 'terminal_len': (3.0, D, 'end view, 3.0 +/-0.20 below the insulator'),
        'contact': (0.64, D, '0.64 x 0.64 contact'),
    },
    'socket': {
        'end': (1.52, D, 'table, body length 20.82 at 2x8 and 25.90 at 2x10'), 'width': (5.0, D, 'top view, 5.0'), 'body_depth': (8.5, D, 'side view, 8.50 +/-0.15'),
        'terminal_len': (3.2, D, 'side view, 3.2'), 'contact': (0.64, D, 'front view, tail 0.64 x 0.40'),
    },
    'power': {
        'length': (20.3, D, 'B + 7.6 = 20.30 +/-0.3'), 'width': (8.9, D, 'top view, 8.90 +/-0.15'), 'body_depth': (8.9, D, 'front view, 8.90 +/-0.15'),
        'cavity': (6.5, D, 'front view, 6.50 from the rim to the floor'), 'terminal_len': (3.2, D, 'front view, 3.20 +/-0.25'), 'contact': (0.64, D, '0.64 SQ'),
        'key_w': (4.5, D, 'front view, key slot 4.50 +/-0.2'),
        'socket_length': (17.38, D, 'Wurth Open view L +/-0.15'), 'socket_width': (6.0, D, 'Wurth bottom view 6.0 body width'),
        'socket_h': (15.7, S, 'Wurth Close view: body 6.9 plus strain relief 8.8 from the line work; hold +/-0.9'),
        'bend': (10.0, T, 'UNSOURCED, project trial cable bend above the strain relief (12 worst)'),
    },
    'spacer': {
        'length': (11.0, T, 'M3 x 11 female-female hex spacer, from the listing title only'), 'body_d': (6.35, T, 'hex 5.5 across flats, 6.35 across corners, from the listing title only'),
        'hole_d': (3.2, T, 'project clearance hole for M3'), 'head_d': (6.0, T, 'UNSOURCED, project trial M3 screw head'), 'head_h': (2.4, T, 'UNSOURCED, project trial M3 screw head'),
    },
}
P = {model: {k: v[0] for k, v in values.items()} for model, values in PARAMS.items()}
FRONT_Z = P['jack']['body_depth'] + P['jack']['collar_h']     # the panel lies on the step of the jacks, which is too wide for the panel hole
KIND = {spec.JACK_FP: 'jack', spec.POT_FP: 'pot', spec.SMALL_FP: 'small', spec.SWITCH_FP: 'octave', spec.TOGGLE_FP: 'toggle', spec.POWER_FP: 'power',
        **{fp: 'plug' for fp in spec.PLUG_FP.values()}, **{fp: 'socket' for fp in spec.SOCKET_FP.values()}}
# asset, record, maker, MPN, sources, open physical checks
MODELS = {
    'jack': ('geom-hycw-pj301cm-146b', 'rec-hycw-pj301cm-146b', 'HOAUC', 'HYCW-PJ301CM-146B', ['src-hycw-pj301cm-146b-drawing'],
             ['terminal fit in the drilled holes', 'panel stack, nut and washer', 'sleeve tab bend']),
    'pot': ('geom-ptv09a-4225f-b103', 'rec-ptv09a-4225f-b103', 'Bourns', 'PTV09A-4225F-B103', ['src-ptv09a-4225f-b103-ds'],
            ['front plate extent', 'knob fit on the 25 mm shaft']),
    'small': ('geom-rv09af-40-25k', 'rec-rv09af-40-25k-b10k', 'Alpha', 'RV09AF-40-25K-B10K-0085', ['src-rv09af-40-25k-b10k-ds'],
              ['fit of one real part in the drilled holes', 'shaft wobble in the panel hole']),
    'octave': ('geom-srbv160803', 'rec-srbv160803', 'Alps Alpine', 'SRBV160803', ['src-srbv160803-catalogue'],
               ['shim between the body front and the panel', 'locating key in its panel slot', 'nut on the panel']),
    'toggle': ('geom-2ms-t1b1m2', 'rec-toggle-2ms1t1b1m2qes-5', 'Dailywell', '2MS1T1B1M2QES-5 and 2MS3T1B1M2QES', ['src-toggle-2ms3t1b1m2qes-dw2'],
               ['equivalence of the drawn part and both ordered parts', 'lever direction against the closed contact', 'nut and washer']),
    'plug': ('geom-pz254v-12', 'rec-pz254v-12-16p', 'XFCN', 'PZ254V-12-16P and PZ254V-12-20P', ['src-pz254v-12-16p-xfcn-drawing'], ['mated height with the socket']),
    'socket': ('geom-pm254v-12-h85', 'rec-pm254v-12-16-h85', 'XFCN', 'PM254V-12-16-H85 and PM254V-12-20-H85', ['src-pm254v-12-16-h85-drawing'], ['mated height with the plug']),
    'power': ('geom-idc2-54-01-05pzs', 'rec-idc2-54-01-05pzs', 'XUNPU', 'IDC2.54-01-05PZS', ['src-idc2-54-01-05pzs-drawing', 'src-61201023021-ds'],
              ['side of the key slot against pin 1', 'height of a mated cable']),
}

# Maximum height above the board, mm. The thicker part decides where several share a footprint.
HEIGHTS = {'R_0603_1608Metric': 0.55, 'C_0603_1608Metric': 0.95, 'R_1206_3216Metric': 1.45, 'C_1206_3216Metric': 1.80, 'D_SMA': 2.44, 'SOT-23': 1.12,
           'SOT-363_SC-70-6': 1.10, 'TSSOP-8_4.4x3mm_P0.65mm': 1.20, 'TSSOP-14_4.4x5mm_P0.65mm': 1.20, 'TSSOP-16_4.4x5mm_P0.65mm': 1.20,
           'MSOP-8_3x3mm_P0.65mm': 1.10, 'SOIC-8_3.9x4.9mm_P1.27mm': 1.75, 'SOIC-16_3.9x9.9mm_P1.27mm': 1.75, 'Potentiometer_Bourns_TC33X_Vertical': 1.35}
JOINT_H = 1.0       # a solder joint stands at least this high on the side opposite the body


@functools.cache
def _footprint(name: str):
    return parse((ROOT / f'hardware/shared/lib/{spec.LIB}.pretty/{name}.kicad_mod').read_text())


def pads(footprint: str) -> dict[str, dict]:
    """Library pads in the footprint frame: {name: {shape, at, size, drill}}; drill is (w, h), (0, 0) for surface-mount pads."""
    out = {}
    for pad in children(_footprint(footprint), 'pad'):
        at, size, drill = (child(pad, k) for k in ('at', 'size', 'drill'))
        holes = [float(v) for v in (drill or [])[1:] if isinstance(v, str) and v != 'oval']
        out[pad[1]] = dict(shape=pad[3], at=(float(at[1]), float(at[2])), size=(float(size[1]), float(size[2])),
                           drill=(holes[0], holes[-1]) if holes else (0.0, 0.0))
    return out


def courtyard(footprint: str):
    """Bounding rectangle of the front courtyard."""
    points = []
    for item in _footprint(footprint):
        if isinstance(item, list) and item[0].startswith('fp_') and (child(item, 'layer') or ['', ''])[1] == 'F.CrtYd':
            corners = [child(item, 'start'), child(item, 'end'), *children(child(item, 'pts') or [], 'xy')]
            points += [(float(p[1]), float(p[2])) for p in corners if p]
    xs, ys = zip(*points)
    return ('rect', min(xs), min(ys), max(xs), max(ys))


def _f(name, shape, h0, h1, fid='derived', group=None):
    return dict(name=name, shape=shape, h=(h0, h1), fid=fid, **({'group': group} if group else {}))


def _round(d, x=0.0, y=0.0):
    return ('circle', x, y, d)


def _box(w, l, cx=0.0, cy=0.0):
    return ('rect', cx - w / 2, cy - l / 2, cx + w / 2, cy + l / 2)


def _middle(footprint):
    xs, ys = zip(*(p['at'] for p in pads(footprint).values()))
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)


def _jack(p, fp):
    d, w, top = p['body_depth'], p['sleeve_tab_w'] / 2, -p['axis_to_sleeve_side']
    return [_f('body', ('rect', -p['body_w'] / 2, top, p['body_w'] / 2, p['axis_to_tip_side']), 0, d),
            _f('collar', _box(p['step_w'], p['step_l']), d, d + p['collar_h']), _f('thread', _round(p['thread_d']), d + p['collar_h'], d + p['bushing_h']),
            # The drawing dimensions the tab at the body face only; its bend toward the board is not dimensioned.
            _f('sleeve-tab', ('rect', -w, top - p['sleeve_tab_out'], w, top), 0, p['sleeve_tab_out'])]


def _pot(p, fp):
    w, front = p['body_w'] / 2, p['housing_depth'] + p['front_feature']
    return [_f('body', ('rect', -w, -p['axis_to_top'], w, p['axis_to_bottom']), 0, p['housing_depth']),
            _f('plate', ('rect', -w, -p['front_feature_half'], w, p['front_feature_half']), p['housing_depth'], front),
            _f('shaft', _round(p['shaft_d']), front, p['shaft_l'])]


def _small(p, fp):
    w, d, block = p['body_w'] / 2, p['housing_depth'], p['block_w'] / 2
    housing = ('rect', -w, -p['axis_to_top'], w, p['axis_to_bottom'])
    return [_f('body', housing, 0, d), _f('rivets', housing, d, d + p['rivet_h']),
            _f('block', ('rect', -block, p['axis_to_bottom'], block, p['block_out']), p['block_from'], p['block_to']),
            _f('collar', _round(p['collar_d']), d, p['collar_h']), _f('shaft', _round(p['shaft_d']), p['collar_h'], p['shaft_l'])]


def _octave(p, fp):
    w, d, bottom = p['body_w'] / 2, p['body_depth'], p['axis_to_bottom']
    k = p['key_w'] / 2
    return [_f('body', ('rect', -w, -p['axis_to_top'], w, bottom), 0, d),
            _f('legs', _box(p['support_w'], 6.0, 0, -1.1), 0, 3.0, 'envelope'),
            _f('key', ('rect', -k, bottom - p['key_t'], k, bottom), d, d + p['key_h']),
            _f('thread', _round(p['bushing_d']), d, d + p['bushing_h']), _f('shaft', _round(p['shaft_d']), d + p['bushing_h'], d + p['shaft_l'])]


def _toggle(p, fp):
    d, b = p['body_depth'], p['bushing_h']
    return [_f('body', _box(p['body_l'], p['body_w']), 0, d), _f('thread', _round(p['bushing_d']), d, d + b),
            _f('lever', _round(p['lever_d']), d + b, d + b + p['lever_h'])]


def _plug(p, fp):
    cx, cy, w, _ = _middle(fp)
    seat, c = p['insulator'], p['contact']
    return [_f('insulator', _box(w + 2 * p['end'], p['width'], cx, cy), 0, seat),
            *(_f(f'pin-{n}', _box(c, c, *pad['at']), seat, seat + p['pin_above'], group='mate') for n, pad in pads(fp).items())]


def _socket(p, fp):
    cx, cy, w, _ = _middle(fp)
    return [_f('socket', _box(w + 2 * p['end'], p['width'], cx, cy), 0, p['body_depth'])]


def _power(p, fp):
    """Shrouded header with the mated cable socket and the room its cable needs."""
    cx, cy, *_ = _middle(fp)
    floor = p['body_depth'] - p['cavity']
    cable = _box(p['socket_width'], p['socket_length'], cx, cy)
    return [_f('insulator', _box(p['width'], p['length'], cx, cy), 0, p['body_depth']),
            _f('idc-socket', cable, floor, floor + p['socket_h'], 'envelope', 'harness'),
            _f('cable-bend', cable, floor + p['socket_h'], floor + p['socket_h'] + p['bend'], 'envelope', 'harness')]


SHAPES = {'jack': _jack, 'pot': _pot, 'small': _small, 'octave': _octave, 'toggle': _toggle, 'plug': _plug, 'socket': _socket, 'power': _power}


def features(footprint: str) -> list[dict]:
    """The part itself in its footprint frame, without panel hardware and solder joints."""
    kind = KIND[footprint]
    out = SHAPES[kind](P[kind], footprint)
    for name, pad in pads(footprint).items():
        # Terminal sections are partly unproven. A terminal that fits cannot be larger than its hole, so the envelope is the drill.
        w, h = pad['drill']
        out.append(_f(f'terminal-{name}', _round(w, *pad['at']) if w == h else _box(w, h, *pad['at']), -P[kind]['terminal_len'], 0, 'envelope'))
    return out


def panel_hardware(footprint: str, front_z: float, panel_t: float) -> list[dict]:
    """Washer and nut in front of the panel, and a trial knob, over a board whose front face is front_z behind the panel."""
    kind, h = KIND[footprint], front_z + panel_t
    p, out = P[kind], []
    if 'nut_d' in p:
        out = [_f('washer', _round(p.get('washer_d', p['nut_d'])), h, h + p['washer_h'], 'envelope'),
               _f('nut', _round(p['nut_d']), h + p['washer_h'], h + p['washer_h'] + p['nut_h'], 'envelope')]
        h += p['washer_h'] + p['nut_h']
    if kind == 'small':             # the shaft with its white line in the middle position
        out += [_f('knob', _round(p['knob_d']), h, p['shaft_l'], 'envelope'), _f('mark', ('rect', -0.4, -2.9, 0.4, -0.9), p['shaft_l'], p['shaft_l'] + 0.05, 'envelope')]
    elif 'knob_d' in p:
        top = p['shaft_l'] + (p['body_depth'] if kind == 'octave' else 0)
        out.append(_f('knob', _round(p['knob_d']), max(h, front_z + panel_t) + 1.0, max(h, front_z + panel_t) + 1.0 + p['knob_h'] if 'knob_h' in p else top + 1.0, 'envelope'))
    return [dict(f, group='hardware') for f in out]


def placed_features(part: dict, board_t: float, front_z: float | None = None, panel_t: float | None = None) -> list[dict]:
    """Features of one entry of exports.parts() in board coordinates: name, shape, z range, group, fid.

    Every body sits on its own face of the board; terminals go through it and end in a solder joint. A surface-mount part is
    its courtyard at the maximum height. panel_t with front_z adds the hardware in front of the panel."""
    fp, rear = part['footprint'], part['rear']
    if fp in KIND:
        local = features(fp) + (panel_hardware(fp, front_z, panel_t) if panel_t is not None and fp in spec.FRONT_FP else [])
        tail = max(P[KIND[fp]]['terminal_len'] - board_t, JOINT_H)
        local += [_f(f'joint-{name}', pad_shape(name, fp), -board_t - tail, -board_t, 'envelope') for name in pads(fp)]
    else:
        local = [_f('package', courtyard(fp), 0.0, HEIGHTS[fp], 'envelope')]
    out = []
    for f in local:
        a, b = f['h']
        out.append(dict(ref=part['ref'], name=f['name'], fid=f['fid'], group=f.get('group', 'rear' if rear else 'front'),
                        shape=place(f['shape'], part['x'], part['y'], part['rot'], rear), z=(-board_t - b, -board_t - a) if rear else (a, b)))
    return out


def stacked(placed: list[dict], front_z: float, prefix: str) -> list[dict]:
    """Board features moved into the module: z becomes the distance behind the panel, references get the board name."""
    return [dict(f, ref=f'{prefix}.{f["ref"]}', z=(front_z - f['z'][1], front_z - f['z'][0])) for f in placed]


def conflicts(features: list[dict], gap: float = 0.0, z_gap: float = 0.0, mated=frozenset()) -> list[str]:
    """Features of different parts closer than gap in the plane while they are closer than z_gap in height.

    mated holds pairs of references that are meant to touch."""
    out = []
    for i, a in enumerate(features):
        for b in features[i + 1:]:
            if a['ref'] != b['ref'] and min(a['z'][1], b['z'][1]) - max(a['z'][0], b['z'][0]) > 1e-6 - z_gap and frozenset((a['ref'], b['ref'])) not in mated:
                space = clearance(a['shape'], b['shape'])
                if space < gap - 1e-6:
                    out.append(f'{a["ref"]} {a["name"]} to {b["ref"]} {b["name"]}: {space:.3f} mm, needs {gap:.3f}')
    return out


def pad_shape(name: str, footprint: str):
    """Copper outline of a pad in the footprint frame, for clearance checks and drawings."""
    pad = pads(footprint)[name]
    (x, y), (sx, sy) = pad['at'], pad['size']
    if pad['shape'] == 'circle':
        return ('circle', x, y, sx)
    return ('rect', x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2)  # exact for rect pads, conservative for others


# --- placement and planar clearance ---------------------------------------------------------------------------

def xform(px, py, x: float, y: float, rot: float, rear: bool = False):
    """Footprint-frame point to board coordinates. A rear part mirrors its local y before it turns, as KiCad stores it."""
    if rear:
        py = -py
    a = math.radians(rot)
    c, s = round(math.cos(a)), round(math.sin(a))
    if abs(c) + abs(s) != 1 or abs(math.cos(a) - c) > 1e-9:
        raise ValueError(f'rotation {rot} is not a multiple of 90')
    return x + px * c + py * s, y - px * s + py * c


def place(shape, x: float, y: float, rot: float, rear: bool = False):
    """Footprint-frame shape to board coordinates (KiCad rotation, multiples of 90)."""
    point = lambda px, py: xform(px, py, x, y, rot, rear)
    if shape[0] == 'circle':
        return ('circle', *point(shape[1], shape[2]), shape[3])
    (ax, ay), (bx, by) = point(shape[1], shape[2]), point(shape[3], shape[4])
    return ('rect', min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))


def grow(shape, by: float):
    if shape[0] == 'circle':
        return (*shape[:3], shape[3] + 2 * by)
    return ('rect', shape[1] - by, shape[2] - by, shape[3] + by, shape[4] + by)


def clearance(a, b) -> float:
    """Signed planar gap of two shapes; negative means overlap."""
    if a[0] == b[0] == 'circle':
        return math.hypot(a[1] - b[1], a[2] - b[2]) - (a[3] + b[3]) / 2
    if a[0] == 'circle':
        a, b = b, a
    r = b[3] / 2 if b[0] == 'circle' else 0.0
    box = (b[1], b[2], b[1], b[2]) if b[0] == 'circle' else b[1:]
    dx, dy = max(a[1] - box[2], box[0] - a[3]), max(a[2] - box[3], box[1] - a[4])
    return (math.hypot(max(dx, 0.0), max(dy, 0.0)) if max(dx, dy) > 0 else max(dx, dy)) - r


# --- meshes ---------------------------------------------------------------------------------------------------

METAL, DARK = (188, 190, 194), (30, 30, 32)
COLOURS = {'body': (52, 52, 56), 'plate': (120, 122, 126), 'legs': METAL, 'key': METAL, 'collar': METAL, 'thread': METAL, 'shaft': (74, 78, 84),
           'lever': METAL, 'sleeve': METAL, 'spacer': METAL, 'screw': (150, 152, 156), 'washer': (150, 152, 156), 'nut': (150, 152, 156),
           'knob': (64, 68, 76), 'mark': (240, 240, 236), 'insulator': DARK, 'socket': DARK, 'idc': (96, 100, 108), 'cable': (150, 154, 160)}
TERMINAL = (214, 168, 96)


def polygon(shape, sections=48):
    if shape[0] == 'rect':
        _, x0, y0, x1, y1 = shape
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    _, x, y, d = shape
    return [(x + d / 2 * math.cos(2 * math.pi * i / sections), y + d / 2 * math.sin(2 * math.pi * i / sections)) for i in range(sections)]


def prism_faces(n: int):
    """Triangles of an n-gon prism whose vertices are the bottom ring then the top ring, for a ring that runs
    clockwise seen from above (+h) in an x-right, y-down frame."""
    out = []
    for i in range(n):
        j = (i + 1) % n
        out += [(i, n + j, j), (i, n + i, n + j)]
    for i in range(1, n - 1):
        out += [(0, i, i + 1), (n, n + i + 1, n + i)]
    return out


def wrl(footprint: str) -> str:
    """KiCad VRML model (0.1 inch units, x right, y up, z out of the board) of the part, without terminals, cable and hardware."""
    k, out = 1 / 2.54, ['#VRML V2.0 utf8', '# Generated by hardware/shared/gen/model_geometry.py from the manufacturer drawing; not vendor CAD']
    for f in SHAPES[KIND[footprint]](P[KIND[footprint]], footprint):
        if f.get('group') == 'harness':
            continue
        ring = polygon(f['shape'])
        points = [(x * k, -y * k, h * k) for h in f['h'] for x, y in ring]
        rgb = ' '.join(f'{c / 255:.3f}' for c in COLOURS.get(f['name'].split('-')[0], TERMINAL))
        faces = ', '.join(f'{a}, {b}, {c}, -1' for a, b, c in prism_faces(len(ring)))
        out.append(f'Shape {{ appearance Appearance {{ material Material {{ diffuseColor {rgb} }} }}\n geometry IndexedFaceSet {{ solid FALSE\n'
                   f'  coord Coordinate {{ point [ {", ".join(" ".join(f"{v:.5f}" for v in p) for p in points)} ] }}\n'
                   f'  coordIndex [ {faces} ] }} }}')
    return '\n'.join(out) + '\n'


def prism(shape, y0: float, y1: float, colour):
    """A feature as a mesh. y0 < y1: heights in the model frame."""
    import numpy as np
    import trimesh
    ring = polygon(shape)
    v = np.array([(px, y, pz) for y in (y0, y1) for px, pz in ring]) / 1000
    mesh = trimesh.Trimesh(vertices=v, faces=np.array(prism_faces(len(ring))), process=False)
    mesh.visual.vertex_colors = np.tile((*colour, 255), (len(v), 1))
    return mesh


def write_glb(out: Path, boards: list[dict], panel: list | Path | None = None, panel_t: float = 0.0, extra: list[dict] = (), limit=8_000_000, nuts: dict[str, tuple] | None = None) -> None:
    """Boards, panel, parts, trial hardware and power cable in one GLB.

    boards: dicts of name, pcb, parts (exports.parts), board_t and front_z. extra: features in module Z, such as spacers.
    All files share their coordinates. Frame: metres, x right, y toward the player with 0 at the rear face of the panel,
    z = KiCad y. Part nodes are named board.REF~feature~group~fidelity, plates board-NAME and panel.

    panel: meshes in this frame, or the file of a bare panel. nuts: colours of the dress nuts by reference."""
    import numpy as np
    import trimesh
    scene = trimesh.Scene()
    plates = [(f'board-{b["name"]}', b['pcb'], -b['front_z'] - b['board_t']) for b in boards]
    if panel:
        plates.append(('panel', panel, 0.0))
    with tempfile.TemporaryDirectory() as d:
        for name, pcb, lift in plates:
            if isinstance(pcb, list):        # metal and print of the finished panel, from hardware/shared/panel
                for mesh in pcb:
                    scene.add_geometry(mesh, geom_name=name)
                continue
            glb = Path(d) / f'{name}.glb'
            subprocess.run(['kicad-cli', 'pcb', 'export', 'glb', '-f', '--no-components', '--include-pads', '--include-soldermask',
                            '--include-silkscreen', '-o', str(glb), str(pcb)], check=True, capture_output=True)
            layers: dict = {}
            for mesh in trimesh.load(str(glb), force='scene').dump():
                mesh.apply_translation([0, lift / 1000, 0])
                material = mesh.visual.material
                layers.setdefault((material.alphaMode, *material.baseColorFactor), []).append(mesh)
            for meshes in layers.values():      # KiCad writes thousands of small meshes; one per layer loads and draws faster
                start = np.cumsum([0] + [len(m.vertices) for m in meshes])
                scene.add_geometry(trimesh.Trimesh(np.vstack([m.vertices for m in meshes]), np.vstack([m.faces + n for m, n in zip(meshes, start)]),
                                                   process=False, visual=meshes[0].visual.__class__(material=meshes[0].visual.material)), geom_name=name)
    solids = [f for b in boards for p in b['parts'].values()
              for f in stacked(placed_features(p, b['board_t'], b['front_z'], panel_t if panel else None), b['front_z'], b['name'])]
    for f in [*solids, *extra]:
        if f['name'] == 'package' or f['name'].startswith('joint'):
            continue
        name = f'{f["ref"]}~{f["name"]}~{f["group"]}~{f["fid"]}'
        mesh = prism(f['shape'], -f['z'][1], -f['z'][0], ((nuts or {}).get(f['ref']) if f['name'] == 'nut' else None) or COLOURS.get(f['name'].split('-')[0], TERMINAL))
        scene.add_geometry(mesh, geom_name=name, node_name=name)
    for b in boards:
        for ref, part in sorted(b['parts'].items()):
            model = PACKAGES / f'{part["footprint"]}.glb'
            if model.exists():
                mesh = trimesh.load(str(model), force='scene').dump(concatenate=True)
                v = np.array(mesh.vertices)          # mm: x, height, KiCad y
                px, pz = xform(v[:, 0], v[:, 2], part['x'], part['y'], part['rot'], part['rear'])
                mesh.vertices = np.column_stack([px, -b['front_z'] + (-b['board_t'] - v[:, 1] if part['rear'] else v[:, 1]), pz]) / 1000
            elif part['footprint'] not in KIND:
                f = placed_features(part, b['board_t'])[0]      # no package model: its envelope
                mesh = prism(f['shape'], f['z'][0] - b['front_z'], f['z'][1] - b['front_z'], COLOURS['insulator'])
            else:
                continue
            name = f'{b["name"]}.{ref}~package~{"rear" if part["rear"] else "front"}~{"family" if model.exists() else "envelope"}'
            scene.add_geometry(mesh, geom_name=name, node_name=name)
    data = scene.export(file_type='glb')
    data = re.sub(rb'"generated_at":"[^"]*"', lambda m: re.sub(rb'\d', b'0', m[0]), data)
    if len(data) >= limit:
        raise SystemExit(f'{out}: {len(data)} bytes, over the {limit} limit')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)


# --- receipts -------------------------------------------------------------------------------------------------

def receipt(kind: str) -> dict:
    asset, record, maker, mpn, sources, remaining = MODELS[kind]
    digest = lambda b: hashlib.sha256(b).hexdigest()
    names = [fp for fp, k in KIND.items() if k == kind]
    files = [f'hardware/shared/lib/{spec.LIB}.pretty/{fp}.kicad_mod' for fp in names]
    open_values = [k for k, v in PARAMS[kind].items() if v[1] != D]
    return {
        'receipt_version': 1,
        'identity': {'asset_id': asset, 'record_id': record, 'manufacturer': maker, 'mpn': mpn, 'package': names[0],
                     'variant_notes': 'Parametric geometry for fit checks and views; not vendor CAD'},
        'acquisition': {'provider': 'project-generated (hardware/shared/gen/model_geometry.py)', 'library_release_tag': None,
                        'source_url': None, 'acquired_on': None, 'original_filenames': [], 'sha256': {}},
        'representation': {'files': [f'hardware/shared/lib/{spec.LIB}.3dshapes/{fp}.wrl' for fp in names], 'formats': ['wrl', 'features written into the assembly GLBs'],
                           'units': 'mm (footprint frame: x right, y down; h above the mounting face); WRL in KiCad 0.1 inch units', 'original_paths': []},
        'fidelity': {'class': 'derived',
                     'reason': 'Primitives from the dimensions under derivation.parameters. Features marked envelope are labelled bounding '
                               f'volumes. Not printed on a drawing: {", ".join(open_values) or "none"}.',
                     'evidence': [SOURCES[s][0] for s in sources]},
        'derivation': {'derived': True, 'input_sha256': {**{s: SOURCES[s][1] for s in sources}, **{f: digest((ROOT / f).read_bytes()) for f in files}},
                       'tool': 'hardware/shared/gen/model_geometry.py', 'tool_version': 'committed with this receipt',
                       'parameters': {k: {'value': v[0], 'status': v[1], 'locator': v[2]} for k, v in PARAMS[kind].items()},
                       'output_sha256': {f'{fp} features (canonical JSON)': digest(json.dumps(features(fp), sort_keys=True).encode()) for fp in names}
                       | {f'hardware/shared/lib/{spec.LIB}.3dshapes/{fp}.wrl': digest(wrl(fp).encode()) for fp in names}},
        'cad_use': {'symbol': None, 'footprint': f'{spec.LIB}:{names[0]}', 'model_path': f'${{KIPRJMOD}}/../../shared/lib/{spec.LIB}.3dshapes/{names[0]}.wrl',
                    'transform': {'offset': ['0', '0', '0'], 'rotation': ['0', '0', '0'], 'scale': ['1', '1', '1']},
                    'seating_plane': 'h = 0 is the face of the board that the body sits on'},
        'checks': {'performed': ['drawing dimensions against the parameters', 'pad positions against the footprint'], 'remaining_physical_checks': remaining},
        'publication': {'preview_selected': False, 'download_published': False, 'permitted_scope': 'project-authored geometry; no vendor file copied'},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--receipt', action='store_true', required=True)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    want = {f'{MODELS[k][0]}.receipt.json': json.dumps(receipt(k), indent=2) + '\n' for k in MODELS}
    have = {f.name for f in RECEIPTS.glob('geom-*.receipt.json')}
    if a.check:
        stale = sorted(have - set(want)) + [n for n, text in want.items() if n not in have or (RECEIPTS / n).read_text() != text]
        for n in stale:
            print(f'FAIL {n} is stale')
        if not stale:
            print(f'PASS {len(want)} geometry receipts are current')
        return 1 if stale else 0
    for n in have - set(want):
        (RECEIPTS / n).unlink()
    for n, text in want.items():
        (RECEIPTS / n).write_text(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
