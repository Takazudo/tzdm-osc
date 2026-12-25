#!/usr/bin/env python3
"""Project symbol, footprint and 3D model library.

    python3 library.py --sources DIR           # rebuild from checkouts of the source repositories below DIR
    python3 library.py --check [--sources DIR]  # committed files match the receipt, and a rebuild when checkouts are given

Symbols and footprints are copies from tzdm-ao, zudo-osc-hole-field, tzdm-central and tzdm-scopes with the library name changed: pads and drills are
untouched. Connector footprints, their symbols, the fuse and the -5 V regulator symbol are drawn here from the drawings that the
owner bundles cite. The models of the panel parts and connectors come from model_geometry.py and four package meshes from package_meshes.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import package_meshes  # noqa: E402
import model_geometry  # noqa: E402
import spec  # noqa: E402
from core import block  # noqa: E402

LIBDIR = HERE.parent / 'lib'
SOURCES = {'ao': ('https://github.com/Takazudo/tzdm-ao', 'ba6106f16a77505a587bb8daa672a2745f8407d5'),
           'osc': ('https://github.com/Takazudo/zudo-osc-hole-field', 'f0d2a768dd39ee04a81b7d758b6b84bf25c6390f'),
           'central': ('https://github.com/Takazudo/tzdm-central', '70f7b1be24107650977f50a60f91b6d41b603843'),
           'scopes': ('https://github.com/Takazudo/tzdm-scopes', '726d8d6a9d676d1aa53a7fc83476d1d98c22b80e')}
NICKNAME = {'ao': 'tzdm-ao', 'osc': 'zudo-osc-hole-field', 'central': 'tzdm-central', 'scopes': 'tzdm-scopes'}
SYMBOL_FILE = {'central': 'catalog/symbols/PJ301CM.kicad_sym', 'ao': 'hardware/shared/lib/tzdm-ao.kicad_sym', 'osc': 'symbols/zudo-osc-hole-field.kicad_sym',
               'scopes': 'hardware/shared/lib/tzdm-scopes.kicad_sym'}
FOLDER = {'ao': 'hardware/shared/lib/tzdm-ao', 'osc': 'footprints/kicad/zudo-osc-hole-field',
          'scopes': 'hardware/shared/lib/tzdm-scopes'}
FROM_ELSEWHERE = {spec.JACK_FP: ('central', f'catalog/footprints/{spec.JACK_FP}.kicad_mod'),
                  spec.POT_FP: ('central', f'catalog/footprints/{spec.POT_FP}.kicad_mod'),
                  spec.SMALL_FP: ('scopes', f'hardware/shared/lib/tzdm-scopes.pretty/{spec.SMALL_FP}.kicad_mod')}
MESH_FOLDER = 'hardware/shared/models/kicad-packages'
SYM, RECEIPT = f'{spec.LIB}.kicad_sym', 'library-receipts.json'
MESH_LICENCE = 'KiCad libraries licence: https://www.kicad.org/libraries/license/'

# symbol here: (repository, name there)
COPIED = {'PJ301CM': ('central', 'PJ301CM'),
          **{n: ('ao', n) for n in ('OPA4197IPWR', 'LM393BIPWR', 'REF5050AIDGKR', 'BAV199-7-F', 'D_Schottky', 'Conn_02x05_Odd_Even',
                                    'R', 'C', 'PWR_FLAG')},
          'PTV09A': ('ao', 'PTV09A-4025F-B103'), 'RV09AF': ('scopes', 'RV09AF'), 'SRBV160803': ('osc', 'SRBV160803'), 'Toggle_SPDT': ('osc', '2MS3T1B1M2QES'),
          'TC33X': ('osc', 'TC33X-2-102E'), 'AS3340AD': ('osc', 'AS3340D'), 'TMUX6112PWR': ('osc', 'TMUX6112PWR'),
          'BCM847BS': ('osc', 'BCM847BS_115'), 'BAT54S': ('osc', 'BAT54S_215')}
OWN_FP = (*spec.PLUG_FP.values(), *spec.SOCKET_FP.values(), spec.POWER_FP, spec.HOLE_FP)
OSC_FP = (spec.SWITCH_FP, spec.TOGGLE_FP, spec.TRIM_FP, 'SOIC-16_3.9x9.9mm_P1.27mm', 'SOIC-8_3.9x4.9mm_P1.27mm', 'SOT-363_SC-70-6',
          'TSSOP-16_4.4x5mm_P0.65mm')
FOOTPRINTS = sorted({fp for _, _, fp, *_ in spec.LINES.values()} | {spec.HOLE_FP})
AO_MESHES = ('C_0603_1608Metric', 'C_1206_3216Metric', 'R_0603_1608Metric', 'R_1206_3216Metric', 'D_SMA', 'SOT-23', 'MSOP-8_3x3mm_P0.65mm',
             'TSSOP-8_4.4x3mm_P0.65mm', 'TSSOP-14_4.4x5mm_P0.65mm')

_FONT = '(effects (font (size 1.27 1.27)){})'


def _symbol(name: str, reference: str, description: str, graphics: str, pins: list[tuple]) -> str:
    """pins: (number, name, electrical type, x, y, angle)."""
    hide = _FONT.format(' (hide yes)')
    body = '\n      '.join(f'(pin {kind} line (at {x:g} {y:g} {angle}) (length 2.54) (name "{label}" {_FONT.format("")}) (number "{n}" {_FONT.format("")}))'
                           for n, label, kind, x, y, angle in pins)
    return f'''(symbol "{name}"
    (pin_names (offset 1.016))
    (exclude_from_sim no) (in_bom yes) (on_board yes)
    (property "Reference" "{reference}" (at 0 2.54 0) {_FONT.format('')})
    (property "Value" "{name}" (at 0 -2.54 0) {_FONT.format('')})
    (property "Footprint" "" (at 0 0 0) {hide})
    (property "Datasheet" "" (at 0 0 0) {hide})
    (property "Description" "{description}" (at 0 0 0) {hide})
    (symbol "{name}_0_1"
      {graphics}
    )
    (symbol "{name}_1_1"
      {body}
    )
  )'''


def _box(x, y):
    return f'(rectangle (start {-x:g} {y:g}) (end {x:g} {-y:g}) (stroke (width 0.254) (type default)) (fill (type background)))'


def own_symbols() -> list[str]:
    fuse = _symbol('Polyfuse', 'F', 'Resettable fuse, polymeric positive temperature coefficient',
                   '(rectangle (start -0.762 1.27) (end 0.762 -1.27) (stroke (width 0.254) (type default)) (fill (type none)))',
                   [('1', '', 'passive', 0, 3.81, 270), ('2', '', 'passive', 0, -3.81, 90)])
    regulator = _symbol('MC79L05ACDR', 'U', '-5 V 100 mA linear regulator, SOIC-8: 1 output, 5 ground, 2, 3, 6 and 7 input', _box(7.62, 7.62),
                        [('5', 'GND', 'power_in', 0, 10.16, 270), ('1', 'OUT', 'power_out', 10.16, 0, 180), ('2', 'IN', 'power_in', -10.16, 5.08, 0),
                         ('3', 'IN', 'power_in', -10.16, 2.54, 0), ('6', 'IN', 'power_in', -10.16, 0, 0), ('7', 'IN', 'power_in', -10.16, -2.54, 0),
                         ('4', 'NC', 'no_connect', 10.16, -2.54, 180), ('8', 'NC', 'no_connect', 10.16, -5.08, 180)])
    out = [fuse, regulator]
    for rows in spec.PLUG_FP:
        top = 1.27 * (rows - 1)
        pins = [(str(2 * r + side + 1), f'Pin_{2 * r + side + 1}', 'passive', (5.08, -5.08)[1 - side], round(top - 2.54 * r, 4), (0, 180)[side])
                for r in range(rows) for side in (0, 1)]
        out.append(_symbol(f'Conn_02x{rows:02}_Odd_Even', 'P', f'Two-row connector, 2 x {rows}, odd and even rows', _box(2.54, top + 1.27), pins))
    return out


def _footprint(name: str, description: str, pads: dict[str, tuple[float, float]], body, court: float = 0.25) -> str:
    """Through-hole connector: 1.02 holes from the drawing, 1.7 pads; body = (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = body
    text = lambda key, value, y, layer: (f'  (property "{key}" "{value}" (at {(x0 + x1) / 2:.3f} {y:.3f} 0) (layer "{layer}")'
                                         ' (effects (font (size 1 1) (thickness 0.15))))')

    def rect(layer, by, width):
        c = [(x0 - by, y0 - by), (x1 + by, y0 - by), (x1 + by, y1 + by), (x0 - by, y1 + by)]
        return [f'  (fp_line (start {a[0]:.3f} {a[1]:.3f}) (end {b[0]:.3f} {b[1]:.3f}) (stroke (width {width}) (type solid)) (layer "{layer}"))'
                for a, b in zip(c, c[1:] + c[:1])]
    px, py = pads['1']
    lines = [f'(footprint "{name}"', '  (version 20260206)', '  (generator "tzdm_osc_library")', '  (generator_version "10.0")', '  (layer "F.Cu")',
             f'  (descr "{description}")', text('Reference', 'REF**', y0 - 1.5, 'F.SilkS'), text('Value', name, y1 + 1.5, 'F.Fab'), '  (attr through_hole)',
             *rect('F.SilkS', 0.12, 0.12), *rect('F.Fab', 0, 0.1), *rect('F.CrtYd', court, 0.05),
             f'  (fp_circle (center {x0 - 0.7:.3f} {py:.3f}) (end {x0 - 0.5:.3f} {py:.3f}) (stroke (width 0.2) (type solid)) (fill none) (layer "F.SilkS"))']
    lines += [f'  (pad "{n}" thru_hole {"rect" if n == "1" else "circle"} (at {x:g} {y:g}) (size 1.7 1.7) (drill 1.02) (layers "*.Cu" "*.Mask"))'
              for n, (x, y) in pads.items()]
    return '\n'.join([*lines, '  (embedded_fonts no)', ')']) + '\n'


def _spacer_hole() -> str:
    """Unplated clearance hole. The courtyard keeps parts away from the spacer and the screw head, which have trial sizes."""
    return f"""(footprint "{spec.HOLE_FP}"
  (version 20260206)
  (generator "tzdm_osc_library")
  (generator_version "10.0")
  (layer "F.Cu")
  (descr "M3 clearance hole for a board spacer, 7.0 keep-out")
  (property "Reference" "REF**" (at 0 -4.5 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))
  (property "Value" "M3" (at 0 4.5 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))
  (attr exclude_from_pos_files exclude_from_bom board_only)
  (fp_circle (center 0 0) (end 3.5 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))
  (fp_circle (center 0 0) (end 3.5 0) (stroke (width 0.05) (type solid)) (fill none) (layer "B.CrtYd"))
  (pad "" np_thru_hole circle (at 0 0) (size 3.2 3.2) (drill 3.2) (layers "*.Cu" "*.Mask"))
  (embedded_fonts no)
)
"""


def own_footprints() -> dict[str, bytes]:
    """Rows run along X. On the front, pin 1 is the left pin of the upper row and pin 2 is below it.

    The plug sits on the rear of the control board, where KiCad mirrors local Y. Its even row is therefore drawn above the odd
    row, and pin n of the mounted plug lands on pin n of the socket at the same origin and rotation."""
    out = {}
    for n in spec.PLUG_FP:
        span, half = 2.54 * (n - 1), 2.5
        x0, x1 = -1.27, span + 1.27
        for names, sign, extra, what in ((spec.PLUG_FP, -1, 0.0, f'XFCN PZ254V-12-{2 * n:02}P pin header, numbered for the rear of the control board'),
                                         (spec.SOCKET_FP, 1, 0.25, f'XFCN PM254V-12-{2 * n:02}-H85 socket, 8.5 high')):
            pads = {str(2 * c + r + 1): (round(2.54 * c, 4), sign * 2.54 * r) for c in range(n) for r in (0, 1)}
            mid = sign * 1.27
            out[names[n]] = _footprint(names[n], what, pads, (x0 - extra, mid - half, x1 + extra, mid + half))
    # XUNPU box header: pins as KiCad's 2x05 vertical headers, pin 1 at the origin, rows down; the key slot is on the odd side.
    pads = {str(2 * r + c + 1): (2.54 * c, 2.54 * r) for r in range(5) for c in (0, 1)}
    out[spec.POWER_FP] = _footprint(spec.POWER_FP, 'XUNPU IDC2.54-01-NPZS, 10 pins, shrouded, 20.3 x 8.9 body', pads, (1.27 - 4.45, 5.08 - 10.15, 1.27 + 4.45, 5.08 + 10.15))
    out[spec.HOLE_FP] = _spacer_hole()
    out = {k: v.encode() for k, v in out.items()}
    return {k: v.rstrip()[:-1].rstrip() + model_line(shape_file(k)) if k in model_geometry.KIND else v for k, v in out.items()}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def shape_file(fp: str) -> str:
    return f'{spec.LIB}.3dshapes/{fp}.wrl'


def model_line(name: str) -> bytes:
    return (f'\n  (model "${{KIPRJMOD}}/../../shared/lib/{name}" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))\n)\n').encode()


MODEL = re.compile(rb'\n\s*\(model "([^"]*)".*(?=\n\s*\)\s*$)', re.S)


def build(paths: dict[str, Path]) -> dict[str, bytes]:
    def show(repo, path):
        return subprocess.run(['git', '-C', str(paths[repo]), 'show', f'{SOURCES[repo][1]}:{path}'], check=True, capture_output=True).stdout

    def listing(repo):
        return set(subprocess.run(['git', '-C', str(paths[repo]), 'ls-tree', '-r', '--name-only', SOURCES[repo][1], f'{FOLDER[repo]}.3dshapes'],
                                  check=True, capture_output=True, text=True).stdout.split())
    out, origin = {}, {}
    models = {r: listing(r) for r in FOLDER}
    texts = {r: show(r, SYMBOL_FILE[r]).decode() for r in SYMBOL_FILE}
    symbols = []
    for name, (repo, there) in COPIED.items():
        text = block(texts[repo], f'(symbol "{there}"').replace(NICKNAME[repo], spec.LIB)
        symbols.append(re.sub(r'\(symbol "' + re.escape(there), lambda m: f'(symbol "{name}', text))
    out[SYM] = ('(kicad_symbol_lib\n  (version 20241209)\n  (generator "tzdm_osc_library")\n  (generator_version "10.0")\n  '
                + '\n  '.join(symbols + own_symbols()) + '\n)\n').encode()
    origin[SYM] = {'from': 'symbols of the source repositories and symbols drawn by hardware/shared/gen/library.py',
                   'source_sha256': {SYMBOL_FILE[r]: sha(texts[r].encode()) for r in SYMBOL_FILE}}
    own, own_models = own_footprints(), set(model_geometry.KIND)
    for fp in FOOTPRINTS:
        key = f'{spec.LIB}.pretty/{fp}.kicad_mod'
        if fp in own:
            out[key], origin[key] = own[fp], {'generated_by': 'hardware/shared/gen/library.py'}
            continue
        repo = 'osc' if fp in OSC_FP else 'ao'
        repo, path = FROM_ELSEWHERE.get(fp) or (repo, f'{FOLDER[repo]}.pretty/{fp}.kicad_mod')
        raw = show(repo, path)
        text, change = raw.replace(NICKNAME[repo].encode(), spec.LIB.encode()), 'library name only'
        if found := MODEL.search(raw):
            model = f'{FOLDER.get(repo)}.3dshapes/{Path(found[1].decode()).name}'
            text = MODEL.sub(b'', text)
            if fp in own_models or model in models.get(repo, ()):
                here = shape_file(fp) if fp in own_models else f'{spec.LIB}.3dshapes/{Path(model).name}'
                text = text.rstrip()[:-1].rstrip() + model_line(here)
                change = 'library name and model'
                if fp not in own_models:
                    out[here] = show(repo, model)
                    origin[here] = {'repository': repo, 'from': model, 'source_sha256': sha(out[here]), 'change': 'none'}
            else:
                change = 'library name; model reference removed'
        out[key] = text
        origin[key] = {'repository': repo, 'from': path, 'source_sha256': sha(raw), 'change': change}
    for fp in sorted(own_models):
        out[shape_file(fp)] = model_geometry.wrl(fp).encode()
        origin[shape_file(fp)] = {'generated_by': 'hardware/shared/gen/model_geometry.py'}
    ao_meshes = json.loads(show('ao', f'{MESH_FOLDER}/manifest.json'))['packages']
    for fp in AO_MESHES:
        key, m = f'packages/{fp}.glb', ao_meshes[fp]
        out[key] = show('ao', f'{MESH_FOLDER}/{fp}.glb')
        origin[key] = {'repository': 'ao', 'from': f'{MESH_FOLDER}/{fp}.glb', 'source_sha256': sha(out[key]), 'change': 'none',
                       'fidelity': f'family: {m["note"]}; display only, not proven for the fitted part', 'licence': MESH_LICENCE,
                       'step': f'kicad-packages3D 10.0.9 {m["step"]}', 'step_sha256': m['step_sha256']}
    for fp, (step, digest, note) in package_meshes.PACKAGES.items():
        key = f'packages/{fp}.glb'
        if (LIBDIR / key).exists():      # converted with KiCad after the footprints exist
            out[key] = (LIBDIR / key).read_bytes()
            origin[key] = {'generated_by': 'hardware/shared/gen/package_meshes.py', 'step': f'kicad-packages3D {package_meshes.TAG} {step}',
                           'step_sha256': digest, 'fidelity': f'family: {note}; display only, not proven for the fitted part', 'licence': MESH_LICENCE}
    receipt = {'sources': {k: {'repository': url, 'commit': commit} for k, (url, commit) in SOURCES.items()},
               'files': {k: {'sha256': sha(v)} | origin[k] for k, v in sorted(out.items())}}
    return out | {RECEIPT: (json.dumps(receipt, indent=2) + '\n').encode()}


def check() -> list[str]:
    receipt = json.loads((LIBDIR / RECEIPT).read_text())
    problems = [f'{k}: differs from the receipt' for k, v in receipt['files'].items() if sha((LIBDIR / k).read_bytes()) != v['sha256']]
    present = {str(p.relative_to(LIBDIR)) for p in LIBDIR.rglob('*') if p.is_file()}
    problems += [f'{k}: not in the receipt' for k in sorted(present - set(receipt['files']) - {RECEIPT})]
    problems += [f'{shape_file(fp)}: differs from model_geometry.py' for fp in model_geometry.KIND
                 if (LIBDIR / shape_file(fp)).read_bytes() != model_geometry.wrl(fp).encode()]
    problems += [f'{n}: differs from library.py' for n, data in own_footprints().items() if (LIBDIR / f'{spec.LIB}.pretty/{n}.kicad_mod').read_bytes() != data]
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--sources', type=Path)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    paths = {r: a.sources / url.rsplit('/', 1)[1] for r, (url, _) in SOURCES.items()} if a.sources else {}
    if not a.check and not paths:
        ap.error('--sources DIR is required to rebuild')
    if not a.check:                 # the connector shapes read their footprints
        for k, v in own_footprints().items():
            (LIBDIR / f'{spec.LIB}.pretty/{k}.kicad_mod').write_bytes(v)
    files = build(paths) if paths else {}
    if a.check:
        problems = check() + [f'{k}: differs from a rebuild' for k, v in files.items() if (LIBDIR / k).read_bytes() != v]
        for p in problems:
            print('FAIL', p)
        if not problems:
            print('PASS library matches its receipt' + (' and a rebuild from its sources' if files else ''))
        return 1 if problems else 0
    for k, v in files.items():
        (LIBDIR / k).parent.mkdir(parents=True, exist_ok=True)
        (LIBDIR / k).write_bytes(v)
    print(f'{len(files)} files written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
