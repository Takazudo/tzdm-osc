# Shared hardware

| Path | Purpose |
| --- | --- |
| `gen/spec.py` | Parts, sheets, nets and connector pins of both boards: the only circuit source |
| `gen/generate.py` | Writes the schematics and project files of both boards (`--check` compares) |
| `gen/library.py` | Symbols, footprints and package models (`--check` compares with the receipt; `--sources DIR` rebuilds from checkouts of tzdm-ao, zudo-osc-hole-field, tzdm-central and tzdm-scopes in one folder) |
| `gen/verify.py` | ERC and circuit rules for both boards (`--mutate` proves that faults are rejected) |
| `gen/interface.py` | Writes `interface.json`, the frozen interface of panel, control board and core board (`--check` compares) |
| `gen/model_geometry.py` | Part shapes from their drawings, clearance and conflict helpers, assembly GLB, CAD receipts |
| `gen/board_tools.py` | Board building: part placement on both sides, tracks, vias, ground pour, silk, panel holes, stable save, DRC |
| `panel/` | Panel generator, an unchanged copy from [tzdm-central](https://github.com/Takazudo/tzdm-central/tree/main/panels). `python3 hardware/shared/panel/sync.py --check` compares it. Change it in central, not here |
| `gen/exports.py` | Review Gerbers, parts list, placement file, assembly drawing, layer SVG, render |
| `sim/run.py` | Pitch budget from the data sheet equations and ngspice runs; writes `sim/results.json` |
| `test/test_tools.py` | End-to-end trial of the tools on throwaway boards; also the shortest usage example |

Run with KiCad 10.0.9, `/usr/bin/python3` (for `pcbnew`), numpy 2.5.3 and trimesh 5.2.6. The simulation needs ngspice 42.

## Do not change the interface from one board

`interface.json` revision i3 fixes the outlines, all 16 panel parts, both connectors with their pins, the spacers and the
depth. A change needs `gen/interface.py`, a new revision, and `hardware/assembly/trial.py` passing for both boards.

## Frame and sides

Front view, millimetres, X right, Y down, origin at the top left corner of the panel. Board files are shifted by
`board_tools.ORIGIN` (100, 100). Z is the distance behind the rear face of the panel. A rear part mirrors its local Y
before it turns, as KiCad stores it: `model_geometry.xform()`.

## Simulation

`sim/run.py --check` runs offline and fails when the circuit has changed after the recorded run. The full run downloads
the TI OPAx197 model and checks its hash. TI does not allow the model to be redistributed, so never commit it. No maker
model of the AS3340 exists: tracking, drift, sync and start-up are not simulated. The diodes are data-sheet fits, the
transistor pair is generic, and noise is not simulated.

## Holds

The jack holes come from the maker's drawing; no real jack has been tried in them. The footprint is a copy of the
central one: change it in [tzdm-central](https://github.com/Takazudo/tzdm-central/tree/main/catalog), not here. Nut, washer, knob, plug and screw head sizes without a drawing are trial values.
