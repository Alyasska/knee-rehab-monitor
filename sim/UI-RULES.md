# Clinician screen: what it is built to

Screen: `clinic_template.html`, filled by `python -m monitor.replay <record>` into `clinic_<record>.html`.
Design size 1280 x 800 (10-inch tablet, landscape). User: physiotherapist running the session; the patient may look at it too.

## Layout: fixed zones, nothing moves while the session runs
| Zone | Content |
|---|---|
| Top line | patient, exercise and side, phase (calibration / recording / finished), session clock, language switch EN / RU / KZ (English by default) |
| Left panel | no text and no numbers: a seated figure on a treatment couch, grey, with the exercised leg in skin tone; on it the thigh cuff and the shank strap with the modules in their real cases, the five leads from the module's exit to their snap connectors on the cuff (vastus medialis red, rectus femoris grey-blue, reference green), the hook straps, and the mark that is set over the patella; the skin over vastus medialis and rectus femoris turn orange while that muscle works; the knee bends by the measured angle |
| Numbers | four live values: knee extension now with the target band, VM and RF activation now in % of calibration, full repetitions out of all |
| Chart | one time axis: knee extension in degrees with the target band and numbered repetitions; under it the EMG envelopes in microvolts (VM as an area, solid where the detector says "active"; RF as a line). The microvolt axis is set once after calibration, 0 to twice the calibration level |
| Table | all finished repetitions, three visible, the rest by swiping: range, peak VM, peak RF, verdict. A warning line appears only when the detector fails |

Definitions: peak = highest envelope value inside the repetition, in % of that channel's own calibration contraction.
RF is display only; repetitions are judged on VM. The knee angle comes from the two simulated modules (`monitor/imu.py`).
The envelope drawn on the chart is smoothed over 0.25 s for display; counting uses the unsmoothed one.

## Rules taken from standards
| Rule | Source | In the screen |
|---|---|---|
| Text contrast at least 4.5 : 1 | WCAG 2.2, 1.4.3 | body text 13.9 : 1, grey captions 5.3-5.9 : 1 |
| State never shown by colour alone | WCAG 2.2, 1.4.1 | verdicts are icon + word + colour; phase is a word |
| Touch target at least 24 x 24 px | WCAG 2.2, 2.5.8 | buttons 44 px high |
| Identify the main tasks and the use errors that can cause harm; test with real users | IEC 62366-1 | **no test with users has been done** |

Contrast numbers are computed from the colour tokens, not measured on a tablet. Chart line colours were not checked against 3 : 1.

## Anatomy model
BodyParts3D, (c) The Database Center for Life Science, licensed under CC Attribution-Share Alike 2.1 Japan; `sim/anatomy/leg.json` is a derived work under the same licence.
The atlas bones and muscles are loaded but not drawn. They are used only to find where vastus medialis and rectus femoris lie under the skin (see "Figure").
The resting position is assumed to be 90 degrees of flexion; the device measures extension from rest, not the absolute angle.

## What is simulated
The patient number is a fixed example. "PDF report" and "Finish" do nothing in the demo.

## Figure (since the Blender version)
- The figure is the MakeHuman base mesh (CC0) made and posed by `sim/figure/pose.py`, run with Blender 4.5 + the MPFB extension
  (`.tools/blender/blender -b --python sim/figure/pose.py`); it writes `sim/figure/figure.json`, then `sim/anatomy/build.py`.
- Its right thigh is matched to the atlas leg: same hip joint, same hip-to-knee length and direction. The page bends the knee per vertex.
- The atlas (BodyParts3D) is now used only for where vastus medialis and rectus femoris lie: skin within about 2 cm of the muscle is tinted.
  The two bodies have different proportions, so the tinted patches are approximate; electrodes are placed on those patches.
- The modules are the real case from `cad/module.py` with the board from KiCad inside (hidden under the lid). Couch, cuff, strap and electrodes are simple shapes; the cuff carries the tint of the working muscle under it , so the muscle stays visible; the charging dock is not drawn. The couch front is set 15 mm behind the calf at the resting knee angle.
