# Enclosure: plan for the Fusion model

Status (2026-12-12): this plan was written before any geometry existed. Since then the case has been built in code
(`cad/module.py`, outputs in `cad/out/`) around the routed board (`hw/`). Where this plan and `parameters.csv` or
`module.py` disagree, the code is right: board 42 x 24 mm, one screw and a hook instead of two screws, one exit notch
for the electrode leads instead of five holes. The tables below are kept as written and are out of date in these places:
the radio module is a Seeed XIAO nRF52840 Sense with an LSM6DS3TR-C on it (not Raytac MDBT50Q + BMI270), the shell is
46 x 28 x 14.2 mm (58 x 29 with lugs) and 7.4 g, the lugs take a 25 mm strap, the gap above the cell is 0.5 mm.
Cell and XIAO sizes are from the manufacturers' documents; no real part has been measured.

## What is modelled
| Body | Material | Count per kit |
|---|---|---|
| Module shell, base | PA12 (MJF) | 2 |
| Module shell, lid | PA12 (MJF) | 2 |
| Gasket | 1 mm silicone cord | 2 |
| Dock, 2 nests | PA12 or FDM for the first samples | 1 |
| Dummy parts: PCB, battery, BLE module | not printed, for the fit check | - |

Module A (thigh) and module B (shank) use the same shell. A has five lead exits, B has none:
one model, one suppressed feature.

## Sizes that drive the model (`parameters.csv`)
| Part | Size, mm | Source |
|---|---|---|
| BLE module Raytac MDBT50Q-1MV2 | 15.5 x 10.5 x 2.05-2.2 | DigiKey and TME 2.05; Raytac sheet 2.2 |
| EMG front end ADS1292 | 5 x 5 body | TI package, check the chosen variant |
| Motion sensor BMI270 | 2.5 x 3.0 x 0.83 | Bosch datasheet, from memory: check |
| Battery Jauch LP402025JU, 140 mAh min | at most 27.0 x 20.5 x 4.2 (4.5 after cycling) | Jauch data sheet rev. 1.1, 10/2022 |
| PCB | 36 x 26 x 1.0 | estimate |
| Electrode stud | 3.9 | standard snap, check with a caliper |
| Electrode pair spacing | 20 | common practice under SENIAM |
| **Shell, derived** | **40 x 30 x 11.9**, 52 long with strap lugs | computed from the table |
| Shell mass, derived | about 6 g; module about 15 g with board and battery | estimate |

## Requirements the model has to meet
| Requirement | Consequence for the model |
|---|---|
| R6 charging only in the dock | no USB port on the module; two flush pads and two magnets on the base |
| R7 skin touches only electrodes and strap | shell sits on the strap, electrode leads exit on the skin side |
| R8 wipeable, IP54 | one seam with a gasket groove, outer fillets 3 mm, no open screw heads, no texture |
| R4 put on by a 60-75 year old | orientation mark on the lid; strap lugs wide enough for a 38 mm strap |

## Build order
1. Import parameters (`make_parameters.py`, or by hand from the CSV).
2. Dummy bodies: PCB, battery under it, BLE module with a 5 mm keep-out past the board edge for the antenna.
3. Base: sketch `body_l x body_w`, extrude, shell `wall`, PCB ledge and two locating pins.
4. Lid: same outline, tongue into the base, gasket groove `seal_w x seal_d`.
5. No strap lugs: two pockets in the long walls for the snap arms of the cradle (see `cad/module.py`).
6. Charging pads and magnet pockets in the base.
7. Lead exits (module A only), on the side facing the skin.
8. Fillets last. Section analysis: check every gap in the stack against the table.
9. Dock: two nests as an offset of the base, pogo pins, magnets of opposite polarity.

## Checks before sending to print
| Check | Pass when |
|---|---|
| Stack height | sum of parts and gaps equals `body_h` in the section view |
| Antenna | no magnet, battery or metal within 5 mm of the antenna end of the BLE module |
| Battery | 0.6 mm free above the cell, no pin or rib pressing on it |
| Walls | nothing thinner than the print shop's minimum |
| Seam | gasket compressed 20-30% |
| Assembly | lid closes with the dummy parts in place (interference check = 0) |

## Open before modelling
- Routed board outline and connector positions (from the schematic of the module).
- Shell closing: snap fit, two screws under a label, or glue. Screws are the easiest to service.
- Electrode leads fixed to the module or detachable.
- Print shop in Kazakhstan with MJF, or SLA for the first samples.
