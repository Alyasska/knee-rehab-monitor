# Knee rehab monitor

Русская версия: [README.ru.md](README.ru.md).

Design study for a test assignment: a wearable monitor for rehabilitation after knee surgery. Two body-worn modules (thigh
and shank) and a tablet application for the physiotherapist. The system counts exercise repetitions, measures knee range of
motion and shows quadriceps activation (surface EMG). No actuator. Everything runs on open recordings and in simulation; no
hardware has been manufactured.

| Subsystem | Content | Location | Entry point |
|---|---|---|---|
| EMG onset detection | 12 detectors compared on open data; sensitivity and PPV against a goniometer-derived reference | `monitor/`, `results/` | [`results/RESULTS.md`](results/RESULTS.md) |
| Real-time pipeline | the chosen detector in streaming (packet-by-packet) form, repetition counter, session report | `monitor/stream.py`, `monitor/replay.py` | `sim/replay_6Asen.html` |
| Two-module synchronisation | knee angle from two IMUs with independent clocks and radio links | `monitor/imu.py` | [`results/imu_sync.json`](results/imu_sync.json) |
| Clinician user interface | tablet screen: 3D figure, live values, session chart, repetition table; EN / RU / KZ | `sim/` | `sim/clinic_6Asen.html`, `sim/clinic_2Asen.html` |
| PCBs | routed boards of both modules generated from one netlist; 43 automated checks | `hw/` | `hw/out/render_top.png`, `hw/out/carrier.kicad_pcb` |
| Enclosure | parametric CAD model sized to the routed board, interference check | `cad/` | `cad/out/module_viewer.html` |
| Motor driver | from a knee exoskeleton course project (ELCE 468, Nazarbayev University, 2026); reserved for later motorised versions | `exo/` | `tests/test_driver.py` |
| Demo video | 30 s walk-through rendered from the pages above | `video/` | `video/demo.mp4` |

The HTML pages are self-contained files and open from disk.

## System description
| | Thigh module | Shank module |
|---|---|---|
| Measured quantities | surface EMG of vastus medialis and rectus femoris (2 differential channels), thigh tilt | shank tilt |
| Main components | Seeed XIAO nRF52840 Sense (nRF52840 MCU with Bluetooth LE, LSM6DS3TR-C 6-axis IMU, charger), TI ADS1292 analog front end (24-bit, 2 channels, right-leg-drive amplifier) | XIAO nRF52840 Sense only |
| PCB | `hw/out/carrier.kicad_pcb`, 42 x 24 mm, 2 layers, 35 components | `hw/out/shank.kicad_pcb`, same outline, 6 components |
| Patient interface | wrap-around thigh cuff with hook-and-loop closure and five snap sockets at fixed sites; five disposable gel electrodes with a standard snap stud are snapped in before donning (two bipolar pairs with 20 mm inter-electrode distance and one reference electrode driven by the RLD amplifier); leads on the outside of the cuff, joined in one harness that plugs into the module; the module snaps into a cradle sewn to the cuff; module, harness and electrodes come off | strap below the knee, 38 mm, same sewn-on cradle |
| Enclosure | 46 x 28 x 14.2 mm, no strap lugs, PA12 (MJF), shell mass 6.6 g; snaps into a cradle sewn to the cuff or strap (59.8 x 41.8 mm with its flange), 15.7 mm high on the fabric; opening for the plug of the electrode lead harness | same, without the plug opening |
| Cell | Jauch LP402025JU Li-polymer, 140 mAh minimum, maximum 27.0 x 20.5 x 4.5 mm [Jauch data sheet rev. 1.1] | same |

Knee flexion is computed on the tablet as thigh tilt minus shank tilt after both streams have been brought to a common time
base (next section).

## Clock synchronisation of the two modules
The modules are not wired together; each has its own oscillator and its own Bluetooth LE link. Clock drift, connection-interval
latency, retransmissions and packet loss are simulated in `monitor/imu.py`.

| Where | Processing |
|---|---|
| Module | segment tilt from a complementary filter (gyroscope + accelerometer, time constant 0.5 s), gyroscope bias (zero-rate offset) estimated at rest; one tilt value per sample is transmitted with its sample index |
| Tablet | clock offset and drift of each module from the minimum-delay envelope of packet arrival times (2 s windows; drift fitted once 60 s of data are available); minimum link delay from a two-way (NTP-style) request-response exchange every 2 s; knee flexion = thigh tilt - shank tilt on the common time base |

Test: the goniometer angle of the 21 seated-extension recordings drives two simulated IMUs, once as recorded (thigh at rest, shank
moving) and once with both segments moving (thigh at 60 % of the knee angle, lagging by 0.15 s). The modules have been connected for
30 minutes before each recording. Error is taken against the reference angle at the time each method assigns to its samples; no time
shift is fitted.

| Time-stamping method | Timing jitter, ms (SD) | Inter-module skew, ms | Knee-angle RMSE, seated, deg (median / worst record) | Knee-angle RMSE, both segments moving, deg | Peak error, deg (median record: seated / both) |
|---|---|---|---|---|---|
| Free-running clocks, one time stamp at connection | 0.2 | 117.6 | 2.65 / 5.31 | 1.84 / 4.02 | 7.6 / 5.6 |
| Arrival-time stamping | 13.0 | 7.2 | 1.36 / 2.55 | 1.03 / 2.25 | 5.6 / 4.6 |
| Sample-index mapping (minimum-delay envelope, linear drift fit) | 0.2 | 7.0 | 0.82 / 2.69 | 0.72 / 1.66 | 2.0 / 1.6 |
| + gyroscope bias estimation at rest | 0.2 | 7.0 | 0.63 / 2.49 | 0.72 / 1.67 | 1.8 / 1.6 |
| **+ two-way link-delay measurement (used)** | **0.3** | **0.8** | **0.63 / 2.89** | **0.87 / 1.52** | **1.6 / 1.9** |

The first three rows are without gyroscope bias estimation. Jitter is the larger of the two modules; skew and jitter are against the
simulation's true sample times.

Findings:
- Free-running clocks diverge by 118 ms in 30 minutes (set drift: +35 and -30 ppm), which gives several degrees of angle error
  during movement. Arrival-time stamping has no drift but carries the full link jitter. Sample-index mapping removes both; the drift
  estimates are -35.1 and 29.7 ppm of the tablet-time correction (true values -35 and +30).
- Bias estimation at rest reduces the mean angle error from 0.66 to 0.39 deg in the seated exercise, where the leg rests between
  repetitions. With both segments moving continuously there are few rest intervals and the gain is small (0.52 to 0.52 deg). The bias
  itself (0.6 deg/s) is a simulation assumption.
- The two-way exchange reduces the inter-module skew from 7 to 0.8 ms and the absolute timing error from 9.6 / 16.6 ms
  to 2.4 / 3.0 ms (thigh / shank). The residual is half the uplink-downlink asymmetry (assumed 4 and 6 ms).
- Correct timing does not reduce the angle error in this model (0.72 to 0.87 deg RMSE with both segments moving). Cause: the
  accelerometer also measures the tangential acceleration of the module on its lever arm (0.14 m from the joint axis), which makes the
  complementary-filter output lead the true tilt; the uncorrected link delay happened to cancel part of that lead. With the lever-arm
  term switched off, the same timing correction reduces the SD of the angle error from 0.49 to 0.12 deg (both segments) and from
  0.63 to 0.13 deg (seated). The remaining error is therefore an orientation-filter error, to be addressed by lever-arm compensation
  or a longer filter time constant, not a synchronisation error. The measured delay is kept because EMG and motion must share a true
  time base.
- Peak error in any record: 11.5 deg, at a fast reversal (angular acceleration above 1600 deg/s2).
- Replacing the goniometer by this angle leaves the repetition count unchanged on 21 of 21 records; the measured range of motion is
  about 1 deg smaller (the filter rounds the peaks). `check_all.py` repeats this check.
- Start-up and faults: until 60 s of data are available only the offset is estimated (a few ms of error); the link-delay estimate
  needs 10 exchanges (20 s) and is slew-limited to 0.5 ms per update, so the time base does not step. A sample index that goes
  backwards (module restart, counter wrap) re-initialises the estimator; link stalls and duplicated packets are rejected.
  These cases are covered by `tests/test_imu.py`.

Limits of the model:
- IMU signals are synthesised from the goniometer with a planar model; link delays, loss, sensor noise and bias are assumptions.
  Soft-tissue artefact, sensor-to-segment misalignment and out-of-plane motion are not modelled.
- The sample index is assumed to be paced by the controller's crystal timer (tens of ppm). The drift estimate is limited to 200 ppm;
  the firmware must not let the IMU's own output-data-rate oscillator pace the index.
- The "free-running" row uses an ideal time stamp at connection, which favours it.
- The 0.15 s playout delay that lets late packets fit is applied to the end of each record, not simulated packet by packet.
- No firmware exists.

## Detector result
Open data: UCI "EMG dataset in Lower Limb", seated knee extension, vastus medialis. 21 usable
records (11 healthy, 10 with a knee abnormality; one file is a duplicate). Parameters from the 7
records of subjects 1-4, scores on the 14 records of subjects 5-11 (43 repetitions).

| Question | Answer |
|---|---|
| Does the detector (TKEO threshold, tuned) notice the repetition? | 43 of 43 repetitions, 2 extra detections (PPV 95.6 %). Hit = an onset from 0.6 s before the knee moves until it starts to return; a random detector scores about 50 % / 47 % on this window |
| Do more complex models do better? | no. LDA gives the same counts; CNN, SVM and random forest give the same or worse. On 14 records TKEO, Bonato-type, LDA and CNN cannot be told apart |
| Is the onset timed right? | not by the settings that count best: median 0.49 s after the knee starts to move. The published 3 SD settings give a median of 41 ms before movement, but only 21 of 43 fall within -300..+150 ms, and they count worse (37 of 43, 11 extra) |
| Where does it fail? | weak signal: in the development record at 4.4 dB both repetitions are missed. On test: a second onset inside a long hold, one burst with the leg down. On synthetic EMG at 10 dB it notices 72 % of bursts |

Full tables: [`results/RESULTS.md`](results/RESULTS.md). How the checks were done and what they
overturned: [`VERIFICATION.md`](VERIFICATION.md), [`JOURNAL.md`](JOURNAL.md).

![example](results/example_detection.png)

## Why this detector
| Step | What was done | What it showed |
|---|---|---|
| 1 | Three threshold detectors from the EMG literature (Hodges, TKEO, Bonato), each with published and with tuned settings | tuned TKEO and Bonato-type count best; the data do not separate them |
| 2 | Four learned models on the same split (LDA, SVM, random forest, CNN) | none is better; LDA gives the same counts as TKEO |
| 3 | Choice | TKEO threshold: as good as anything tried, no training data, about ten lines of code, runs on a microcontroller, and it is the common choice in the literature |

### Everything that was tried
Test subjects 5-11: 14 records, 43 repetitions. "Onset" = median of onset time minus the start of
knee movement; "in time" = onsets between -300 and +150 ms. Chosen method in bold.

| # | Method | Settings | Found | Missed | Extra | Sensitivity | PPV | Onset, ms | In time |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Hodges-type, published | 3 SD | 36 | 7 | 10 | 83.7 % | 78.3 % | -70 | 19 of 43 |
| 2 | Hodges-type, tuned | 8 SD | 42 | 1 | 10 | 97.7 % | 80.8 % | +382 | 8 of 43 |
| 3 | TKEO, published | 3 SD | 37 | 6 | 11 | 86.0 % | 77.1 % | -41 | 21 of 43 |
| **4** | **TKEO, tuned** | **20 SD** | **43** | **0** | **2** | **100 %** | **95.6 %** | **+487** | **9 of 43** |
| 5 | TKEO, two levels (exploratory) | 3 SD and 20 SD | 43 | 0 | 2 | 100 % | 95.6 % | +430 | 10 of 43 |
| 6 | Bonato-type, published | zeta 9.2, 1 of 5 | 35 | 8 | 10 | 81.4 % | 77.8 % | -107 | 21 of 43 |
| 7 | Bonato-type, tuned | zeta 9.2, 3 of 5 | 42 | 1 | 0 | 97.7 % | 100 % | +590 | 5 of 43 |
| 8 | RMS envelope, share of calibration (the starting detector) | 25 % | 43 | 0 | 10 | 100 % | 81.1 % | +650 | 3 of 43 |
| 9 | Hudgins features + LDA | 200 ms window | 43 | 0 | 2 | 100 % | 95.6 % | +364 | 13 of 43 |
| 10 | Hudgins features + SVM (RBF) | 200 ms window | 40 | 3 | 8 | 93.0 % | 83.3 % | +360 | 12 of 43 |
| 11 | Hudgins features + random forest | 200 ms window | 40 | 3 | 7 | 93.0 % | 85.1 % | +417 | 10 of 43 |
| 12 | 1-D CNN, 2609 weights | 200 ms window | 42 | 1 | 4 | 97.7 % | 91.3 % | +448 | 11 of 43 |
| - | Random detector (chance level) | - | - | - | - | 49.5 % | 46.7 % | - | - |

Row 5 uses the same detections as row 4 and only moves the onset time back, so its counts are the
same. Significance of the differences, the synthetic test and the per-record numbers are in
[`results/RESULTS.md`](results/RESULTS.md).

## Limits of the chosen detector
| Limit | Cause | Number |
|---|---|---|
| Marks the onset late | EMG rises gradually; a high threshold (20 SD) is crossed only when the contraction is already strong | median 0.49 s after the knee starts to move |
| Counting and timing need different thresholds | a low threshold (3 SD) is crossed early, but noise crosses it too | 3 SD: 41 ms before movement, but 11 extra detections instead of 2 |
| Two thresholds at once did not fix it | the signal flickers around the low threshold at the start, so the search back from the high one stops early | 0.49 s became 0.43 s |
| Misses a weak muscle | a weak burst never reaches the high threshold | both repetitions missed at 4.4 dB; 72 % noticed at 10 dB on synthetic EMG |
| Threshold tied to this recorder | "20 SD of rest" depends on the amplifier's noise floor | must be re-tuned on the device's own electronics |

What this means for the product: version 1 only counts repetitions and shows whether the muscle
worked, so the high threshold is the right one and the late onset does not matter. Exact onset
timing is needed only when the sensor starts a motor (version 3), and that needs a different
method and data with a true EMG-onset reference.

## Thigh cuff

The cuff is a bought neoprene thigh wrap with five holes and a sewn-on cradle for the module added. Module, lead harness and electrodes come off; the cuff with its bare plastic cradle is cleaned on its own. Pattern: `cad/out/cuff_flat.svg`
(`python cad/cuff.py`); the same geometry is drawn on the figure of the clinician screen.

| Item | What | Source, status |
|---|---|---|
| Wrap | adjustable neoprene thigh wrap, 3 mm, loop-faced outside, bound edges, two hook straps; about 235 mm high | reference product: Mueller Adjustable Thigh Support, item 4491, one size for 38 to 88 cm round the thigh, 25.99 USD on the maker's site (read 2026-12-13); that item contains natural rubber latex, so the product needs a latex-free equivalent |
| Cut to size | the inner end is cut so that the ends lie double over 80 degrees at the back; for the body of the figure the strip is 416 mm at the lower edge and 603 mm at the upper edge | own pattern; one-size strips (listed at about 660 mm) are too long for a lean thigh: the inner end comes round under the sensors |
| Grommets, 5 | hole for the snap connector of a lead, 14 mm, at least 22 mm from any edge | size to be set from the connector that is bought |
| Lead harness | five snap lead wires for 4 mm electrode studs joined in one 5-pin plug that goes into the side of the module; on the outside of the cuff, in hook-backed clips | not selected; the model uses the JST SH socket of the board, which is not made for daily mating |
| Cradle | one printed part: tray with two snap arms that catch pockets in the module and a 5 mm flange with 32 stitch holes (1.5 mm, every 5 mm); sewn on with polyester thread; the same part on the shank strap | modelled in `cad/module.py`, printed with the enclosure (MJF PA12; walls 1.0 mm or more, the least JLC3DP recommends, read 2026-12-13); commercial precedent: the stitched-in sensor cradle of Noraxon Ultium Motion straps; snap force not tested |
| Electrodes | disposable gel electrodes with a 4 mm snap stud, small enough for 20 mm centre distance; snapped on from the inside before donning | not selected |

Use: electrodes are snapped onto the connectors from the inside, the mark on the lower edge is put over the middle of the
patella, the cuff is wrapped round the thigh and the two straps are closed.

## Run
```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
python check_all.py                    # every check below in one table (about 1 min)

python tests/test_stream.py            # live pipeline: packet size, known-answer session
python tests/test_imu.py               # synchronisation: offset, drift, start-up, restart, stall, link delay, gyro bias, packet loss
python tests/test_driver.py            # 7 driver tests in simulation
python hw/test_board.py                # 43 checks of the two boards (needs KiCad for the rule check)
python -m monitor.evaluate             # threshold detectors: tune on dev, score on test, synthetic test (about 1 min)
python -m monitor.ml                   # LDA, SVM, random forest, CNN on the same split (about 1.5 min)
python -m monitor.imu && python docs/sync_section.py   # results/imu_sync.json and the README section built from it
python -m monitor.replay               # every record through the live pipeline -> results/sessions.json
python -m monitor.snr && python -m monitor.report     # results/RESULTS.md
python -m monitor.replay 6Asen         # sim/replay_6Asen.html and sim/clinic_6Asen.html
python video/make_video.py             # video/demo.mp4 (about 20 min)
```
Data: UCI "EMG dataset in Lower Limb", DOI 10.24432/C5ZW3P, CC BY 4.0. Unpack into `data/uci-lowerlimb/`.

### Rebuilding the hardware and the 3D model
Only needed after a change; the outputs are in the repository. Tools: KiCad 10 (flatpak `org.kicad.KiCad`), Freerouting
2.6 with Java 25, Blender 4.5 with the MPFB extension. `K` stands for `flatpak run --command=python3 org.kicad.KiCad`.

| Step | Command | Writes |
|---|---|---|
| Place the parts | `K hw/build_board.py place [shank]` | `hw/out/<board>.kicad_pcb`, `.dsn` |
| Route | `java -jar freerouting.jar -de hw/out/<board>.dsn -do hw/out/<board>.ses -mp 30` | `.ses` |
| Ground pour, save | `K hw/build_board.py finish [shank]` | routed `.kicad_pcb` |
| 3D export | `kicad-cli pcb export glb --subst-models --include-tracks --include-pads --include-zones --include-silkscreen --include-soldermask` | `hw/out/<board>.glb` |
| Case | `python cad/module.py && python cad/viewer.py` | `cad/out/module.step`, `module_shank.step`, `.glb`, `module_viewer.html` |
| Figure | `blender -b --python sim/figure/pose.py` | `sim/figure/figure.json` |
| Scene | `python sim/anatomy/build.py` | `sim/anatomy/leg.json` |

The netlist, the positions of the parts and the source of every value are in `hw/design.py`; there is no schematic sheet.

## Methods
| Method | Source |
|---|---|
| Rectify, low-pass, baseline mean + k SD | Hodges & Bui 1996 |
| Teager-Kaiser energy operator before the threshold | Li, Zhou & Aruin 2007; Solnik et al. 2008, 2010 |
| Statistical double threshold on the whitened signal | Bonato, D'Alessio & Knaflitz 1998 |
| Time-domain features (MAV, WL, ZC, SSC) + LDA / SVM / random forest | Hudgins et al. 1993; Englehart & Hudgins 2003 |
| Small 1-D CNN on the raw 200 ms window | - |

All implementations are causal, so they differ from the papers (which filter offline); the
differences are listed at the top of `monitor/detectors.py`.

## Status
- Everything runs on recordings and in simulation. No board has been made, no firmware is written, nothing was measured on a person.
- The recordings are not from patients after surgery, there are 21 of them, and there is no reference for the true EMG onset (timing is judged against knee movement).
- Boards: placed by script and routed by an autorouter, then checked against KiCad's default rules and the datasheet wiring. Not reviewed by hand for analog layout; the input filter, the reference-electrode resistor and the three resistors that hold RESET, START and CS are my own values; `hw/design.py` lists what the firmware must respect for the wiring to be right; noise, radio interference and electrical safety can only be shown on a soldered board.
- Enclosure: the lid is held by one screw and a hook at the antenna end, and the hook is not modelled; the lead exit needs a grommet to stay splash-proof; the charging dock is not modelled.
- Electrode sites start from the SENIAM recommendations (Hermens et al., 2000): rectus femoris at 50 % of the line from the anterior superior iliac spine to the superior edge of the patella, pair along that line; vastus medialis at 80 % of the line from the anterior superior iliac spine to the medial joint space, pair across that line; inter-electrode distance 20 mm. Three deviations, all in `sim/anatomy/build.py`: (1) around the thigh each pair is centred on the skin over the muscle belly of the atlas, because the atlas bones and the skin of the figure do not match well enough for the line alone; (2) the level is limited by the muscle belly and by the cuff (40 to 275 mm above the knee axis, every grommet at least 22 mm from an edge): the rectus femoris pair is at 243 mm (the line gives 251 mm), the vastus medialis pair at 65 mm (the line gives 96 mm, the middle of the belly in this atlas is 35 to 70 mm); (3) the reference electrode is on the outer side of the distal thigh, 63 mm above the knee axis, over the iliotibial tract, not at the SENIAM site (ankle or C7). With a cuff the sites are set by a mark placed over the middle of the patella, not by palpating landmarks on each patient. The SENIAM text was taken from the published summary and secondary sources, since seniam.org could not be opened. Sites have not been validated on a person.
- Thigh cuff: a pattern (`cad/cuff.py` -> `cad/out/cuff_flat.svg`) and a drawing on the figure, from one body model. Not made, not fitted on people. Not designed: size classes, the curvature of the flat piece, strain relief of the leads, seal of the plug opening. Requirements it has to meet, none verified: materials in skin contact to ISO 10993-1, wipe disinfection between patients, electrodes registered as medical devices, patient connections that cannot touch other conductive parts (IEC 60601-1).
- Battery life (about 28 h, an estimate printed by `hw/test_board.py`, not a check) rests on assumed currents for the radio and the tilt sensor; only the 0.28 mA of the ADS1292 is from a datasheet.
- The motor driver is tested in simulation only; the hardware path has not been run on the motor since the rewrite.
- The synchronisation code and the board checks were reviewed twice by an independent reader and corrected each time (see `JOURNAL.md`); the corrections after the second review have not been reviewed again.
- The detector comparison was reviewed twice by an independent reader and corrected each time; the test subjects have been scored three times, so they are not a clean hold-out.
- User interface: Kazakh strings are not checked by a native reader; no test with users has been done.

## Licences of what is included
| Item | Licence |
|---|---|
| UCI "EMG dataset in Lower Limb" (not in the repository) | CC BY 4.0 |
| Figure: MakeHuman base mesh, made with the MPFB extension | CC0 (mesh); MPFB itself is GPL-3, used as a tool only |
| Muscle positions: BodyParts3D, (c) The Database Center for Life Science | CC BY-SA 2.1 Japan; `sim/anatomy/leg.json` is a derived work under the same licence |
| XIAO footprint `hw/lib.pretty/`: Seeed OPL KiCad library | CC BY-SA 4.0 |
| Other footprints and 3D models: KiCad libraries | CC BY-SA 4.0 with the KiCad library exception |
