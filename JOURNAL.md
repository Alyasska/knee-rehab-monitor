# Journal

## 2026-12-12, night. Step 0: starting point
- Re-ran `python -m monitor.tune_onset`: sensitivity 87.5% (35/40), PPV 68.6% (35/51), same as stored. Re-run check: pass.
- Looked at plots of 7N, 9N, 6A, 5N, 7A (all test subjects; noted here because it weakens the test set as "unseen").
- Found two faults in the **reference**, not in the detector:
  1. `abs(angle)` is used to make the sign uniform. In 7N the angle runs from -53 to +11 deg, so
     `abs` turns around at zero and the reference ends the extension too early. 4 misses + 4 false
     alarms in 7N come from this.
  2. The reference window ends when the leg stops moving. Vastus medialis works hardest at the end
     of the extension and while the leg is held up, so a detection during the hold was counted as
     a false alarm.
- Decision: rebuild the reference (v2) as the whole active phase: start of extension to start of
  the return. Rule is fixed on physiological grounds and on dev records before any method is scored on test.
  All earlier test numbers (87.5 / 68.6) are void under rule 2.

## Step 1 plan (written before running)
- Question: which standard onset method works best for vastus medialis in seated knee extension?
- Data: UCI lower-limb EMG, exercise "sen", VM channel; dev = subjects 1-4, test = 5-11; 2Nsen dropped (duplicate of 1Nsen).
- Metric: per repetition, sensitivity and PPV of onsets; onsets outside any active phase or second onsets inside one are false alarms. Timing: latency of the first onset after the start of movement.
- Failure: a method that does not beat the random detector by a wide margin on dev is dropped; a method whose synthetic-data onset error exceeds 150 ms at 10 dB SNR is reported as unfit for feedback (requirement R3).

## Step 1 result (results/comparison.json)
Reference v2. Dev 7 records / 18 repetitions, test 14 records / 45 repetitions. Parameters chosen on dev by F1.

| Method | Test sensitivity | Test PPV | F1 | Median latency after start of movement |
|---|---|---|---|---|
| Hodges & Bui (k=12) | 93.3% | 76.4% | 0.840 | 500 ms |
| TKEO (k=20) | 95.6% | 87.8% | 0.915 | 499 ms |
| Bonato (zeta=20, r0=3) | 93.3% | 84.0% | 0.884 | 542 ms |
| Repository detector (moving floor) | 93.3% | 75.0% | 0.832 | 702 ms |

Checks:
- Re-run: identical numbers. Pass.
- Chance test: a random detector with the same number of onsets scores sensitivity 0.51-0.55 and PPV 0.44-0.47,
  because the active phases cover a large share of each record. **The event score is lenient; chance PPV is 0.45, not 0.**
  With the reference shifted by half a period the methods fall to sensitivity 0.19-0.35. Pass, but the chance level must be
  reported next to every score.
- Known-answer test (synthetic, parameters not re-tuned): **fail for the three literature methods at low SNR.**
  With the thresholds that are best on real data (12-20 SD) they detect nothing at 3 and 6 dB and are 270-620 ms late at 10 dB.
  The repository detector, whose threshold is a fraction of the calibration contraction, detects 89% at 3 dB and is 13 ms late at 10 dB.
- Real SNR of the records: median 17 dB (dev) and 22 dB (test), lowest 2.5 dB (2Asen) and 10 dB (9Asen), both pathology.
  9Asen is where TKEO misses 2 of 3 repetitions.

Corrections and consequences:
- The earlier headline (87.5% / 68.6%) is replaced. Under the corrected reference the same detector scores 93.3% / 75.0%.
- TKEO is the best literature method on real data and becomes the default for repetition counting.
- Its weakness is a weak muscle (SNR below about 10 dB), which is the patient this device is for. This goes into
  "where the algorithm fails" and into the pilot plan: measure SNR after surgery before fixing the threshold rule.
- Grid edges: Bonato chose the largest zeta, three methods chose the shortest hold and off times. A wider grid would be a
  new experiment on a test set that has now been looked at, so it is not run; it is listed as a limitation.
- Latency is about 0.5 s for every method. The detector is used to count repetitions, not to drive the on-screen bar
  (the bar shows the envelope continuously), so 0.5 s is acceptable for its job. It would not be acceptable for driving a motor.

## Step 2 plan (written before running): more complex models
- Question: do learned classifiers beat TKEO on the same split and the same score?
- Models, all standard in myoelectric control: Hudgins time-domain features (MAV, WL, ZC, SSC; 200 ms window, 50 ms step)
  with LDA, RBF-SVM and random forest; and a small 1-D CNN on the raw 200 ms window.
- Labels for training: window end inside an active phase of the goniometer reference (dev records only).
- Hold/off times chosen on dev with leave-one-record-out predictions, then one run on test.
- Failure: a model that does not exceed TKEO's test F1 (0.915) by more than the spread between records is not worth its cost.

## Step 2 result (results/comparison_ml.json)
| Model | Test sensitivity | Test PPV | F1 | Events different from TKEO (of 45 reps) |
|---|---|---|---|---|
| TKEO threshold (reference point) | 95.6% | 87.8% | 0.915 | - |
| Hudgins features + LDA | 95.6% | 93.5% | 0.945 | 3 fewer false alarms |
| Hudgins features + SVM | 97.8% | 91.7% | 0.946 | 1 more hit, 2 fewer false alarms |
| Hudgins features + random forest | 95.6% | 76.8% | 0.851 | 7 more false alarms |
| 1-D CNN (about 3 thousand weights) | 95.6% | 95.6% | 0.956 | 4 fewer false alarms |

Checks:
- Known-answer test, first run: LDA and SVM detected nothing at any SNR. Cause was in the **test**, not in the models:
  the synthetic signal was flat-spectrum noise, real EMG is not, and zero-crossing features saw a different signal class.
  Correction: synthetic EMG now has the Shwedyk 1977 spectrum over white background noise (the form used by Bonato and Staude).
  Both comparisons re-run; real-data scores are identical before and after (checked by script).
- After the correction: LDA, SVM and forest still detect nothing at 10 dB and below; CNN detects 82% at 6 dB, 100% at 10 dB,
  150 ms late. The repository detector: 91% at 3 dB, 16 ms late at 10 dB. The literature thresholds: nothing at 6 dB, 57-78% at 10 dB.
- Size of the difference: the best model beats TKEO by 4 false alarms on 45 repetitions from 14 records. One record (6Asen)
  holds 4 of TKEO's 6 false alarms. This is inside the spread between records, so the failure rule of the plan applies:
  **no learned model is shown to be worth its cost on this data.**
- Training data: 7 records from 4 subjects. Far too little to trust a learned model on patients.

Decision:
- Repetition counting: TKEO threshold. Standard, 20 lines, explainable to a regulator, no training data needed.
- Open risk carried forward: every method tuned on these records needs a strong signal (about 10 dB or more). The only one that
  works at 3-6 dB is the calibration-relative threshold. Combining TKEO conditioning with a calibration-relative threshold is
  the obvious next experiment, but the test subjects have been used, so it has to be validated on other data
  (KneE-PAD: 31 knee patients, sEMG + IMU) or on the pilot. Not done here on purpose.

## Independent review (2026-12-12, night) and what it changes
A second reader got the code and the data, not the conclusions. He recounted the TKEO test score with his own code
(identical, 43 / 2 / 6), then found the following. Each point was re-checked here before it was accepted.

| # | Finding | Re-checked | Action |
|---|---|---|---|
| 1 | Reference upside down for 2Asen (dev) and 9Asen (test): they do not start with the leg down | yes: raw angle ranges; found independently in the replay plots | reference v3, orientation from the angle range |
| 2 | The score measures "noticed the repetition", not onset timing; tuned thresholds fire 0.5 s after the knee moves | yes | two separate scores: repetition and timing |
| 3 | "Literature methods fail at low SNR" is a property of the tuned thresholds (12-20 SD), not of the methods; the floor detector's advantage is built into the test | yes | synthetic test run with published and tuned values, burst amplitude varied, SNR redefined as signal / noise |
| 4 | "TKEO is best" and "models are not worth it" used a double standard | yes | bootstrap intervals over records; ties are called ties |
| 5 | Model training labels: calibration repetition labelled as rest | yes (`all_reps` never set) | fixed |
| 6 | "Standard, without additions" overstated: causal filters, own baseline rule, own OFF timer, thresholds far from published | yes | renamed "-type", deviations listed, published values reported next to tuned |
| 7 | Calibration length was taken from the reference of the future | yes | calibration ends by a rule a device can apply (angle only) |
| 8 | Onsets are back-dated by the hold time; Bonato decision one sample early | yes | decision delay reported; shift fixed |
| 9 | Mains notch at 50 Hz, data recorded in a 60 Hz country | partly: a 60 Hz line (19x) in 1Nsen only, none at 50 Hz anywhere | notch is a parameter, 60 Hz for this dataset |
| 10 | Stale numbers in the Step 1 text after the synthetic correction; SNR numbers without a script | yes | Step 1 and 2 are superseded as a whole; SNR script added |

**Steps 1 and 2 above are superseded. Their numbers must not be quoted.**
Status of the test set: subjects 5-11 have now been scored twice and looked at in plots. The third scoring below is a
correction of the reference and of the protocol, not a new idea tried on the test set, but the test set is no longer unseen.
The first line of VERIFICATION.md ("could not be bent") was too strong and is corrected.

## Step 3 plan (written before running)
- Reference v3; calibration end by the live rule; 60 Hz notch.
- Two parameter sets per threshold method: published values, and values searched on dev (F1 of the repetition score;
  ties go to the lower threshold).
- Scores on test: (a) repetition: onset between 0.6 s before the start of extension and the release;
  (b) timing: onset time minus start of knee movement, and the share inside [-300, +150] ms. EMG must lead the movement,
  so a good onset detector gives a small negative number.
- Models: Hudgins + LDA / SVM / forest, CNN; labels from all repetitions of dev records.
- Comparison between methods: bootstrap over test records, 95 % interval of the F1 difference. An interval that contains 0 is a tie.
- The choice for the device is made by: not worse than the others within the interval, then the simplest.
- Synthetic test: SNR = signal / noise power, at 0, 3, 6, 10, 20 dB, and with the scored burst at 100 %, 50 %, 30 % of the calibration burst.
  Correct = onset within 150 ms of the true one.

## Step 4 plan (written before running): one detector for both jobs
Step 3 shows two jobs that pull the threshold in opposite directions: counting repetitions wants a high threshold,
timing the onset wants the published low one. The plain way to get both is two levels on the same TKEO signal:
a burst is confirmed by the high level, and its onset is dated at the start of the run above the low level that leads into it.
- No search: low level = published 3 SD, high level and timers = the TKEO values already chosen on dev in step 3.
- This method was defined after the test subjects had been scored. It is reported as exploratory and needs other data to confirm.
- Check order: dev first; if on dev it does not move the onset earlier than the high threshold alone, stop.
- Cost: the onset time is known only when the burst is confirmed, so it serves the session report, not a real-time trigger.

## Step 3 and 4 results
All numbers: `results/RESULTS.md`, built by `python -m monitor.report`. Not repeated here, so they cannot go stale.

What the numbers say:
1. **Counting repetitions.** TKEO, Bonato-type, LDA and CNN cannot be told apart on 14 records (intervals contain 0).
   TKEO is better than Hodges-type, than the envelope detector the repository started with, and than SVM and random forest.
   No learned model is better than TKEO. Choice for the device: TKEO threshold, because it is the simplest of the tied group
   and needs no training data.
2. **Timing the onset.** The thresholds that count best fire about 0.4-0.6 s after the knee starts to move. With the published
   3 SD thresholds the onset comes 40-110 ms before the movement, which is the physiological order, but only about half of
   the repetitions fall inside the window, and as repetition counters these settings are the worst in the table.
   No method here does both jobs.
3. **Two-level TKEO (step 4): negative.** Median moved from +487 to +430 ms. The low-level run is broken up by noise, so the
   back-search stops early. Dropped.
4. **Synthetic test.** Published thresholds: correct in 97-100 % of trials from 6 dB up. Tuned thresholds need about 20 dB.
   The models trained on 7 records do not transfer to synthetic EMG at all, except the CNN.
   The envelope detector fails when the burst is 30 % of the calibration burst: a patient who does the calibration
   contraction strongly and then tires would stop being detected.
5. **Where the chosen detector fails on real data.** Development: both misses are in 2Asen, the record with the lowest SNR
   (4.4 dB). Test: 3 extra detections, no misses: a second onset inside a long hold (6Asen) and bursts while the leg is down
   (6Nsen, 8Asen). The high threshold is the reason it needs a strong signal.
6. **Live pipeline.** Count equals the reference in 20 of 21 records; the one difference (6Nsen) is a repetition that begins
   in the same 0.8 s in which calibration ends.

Limits that stay open:
- 21 records, 7 of them used for parameters; seated extension only; "knee abnormality" is not specified, none is after surgery.
- No reference for the true EMG onset on real data: timing is judged against knee movement, and against truth only on synthetic data.
- The test subjects have been scored three times (reference corrected twice). The comparison between methods is not affected
  by that in an obvious direction, but it is not a clean hold-out any more.
- Thresholds are multiples of a baseline SD that is close to the quantisation step of the recorder (0.7 µV); on other hardware the
  multiples will differ. The threshold rule has to be re-derived on the device's own front end.
- Grids are small and some chosen values sit on a grid edge.

## Second independent review and corrections
A second reader re-ran everything in a copy: all JSON files and RESULTS.md came out byte-identical, his own TKEO recount
matched, the orientation rule is right for all 22 files, no leakage, the live detector is sample-identical to the offline one.
What he overturned, all accepted:

| # | Finding | Action |
|---|---|---|
| 1 | TKEO was in effect chosen on the test set: on dev the three tuned threshold methods have the same score; against Hodges-type the test difference is 4 records, sign test p = 0.125 | wording changed: dev does not choose; TKEO is kept as the prior choice from the literature (Solnik 2008, 2010); only "tuned beats published" is significant. Sign tests added to RESULTS.md |
| 2 | In 6Nsen a real repetition under way at the end of calibration was dropped and its correct detection charged as a false alarm to every method | such repetitions are neither scored nor charged; the live count is compared with repetitions that peak after calibration (now 21 of 21) |
| 3 | The synthetic test scored timing only, and was read as "tuned thresholds need 20 dB"; no ramped onsets; model rows meaningless | two scores per cell (noticed / timed), a ramped case added, model rows removed from the table with the reason |
| 4 | README wording (22 vs 21, window not stated next to 100 %, timing claim too strong, dev failure listed as if test) | rewritten |
| 5 | "+0.000 .. +0.000" for LDA is identical counts, not zero uncertainty; "tie" is absence of evidence | printed as such; "cannot be told apart" |
| 6 | VERIFICATION named a shifted-reference test the code no longer ran | test restored in `evaluate.py` |
| 7 | "Effort %" was scaled by a percentile that included rest (peaks up to 391 %); one detector sample made a repetition "full"; "no muscle signal" was a detector miss | effort scaled by the calibration contraction only; muscle must be detected for 25 % of the repetition (a design choice, not validated); renamed "muscle not detected" |
| 8 | Model delay printed as 400 ms next to 25 ms was unfair; labels start at movement, so models are trained to be late; 9 event settings against 108 grid points | delay column split into hold and window; the other two are stated here as limits of the model comparison |

Step 3 item 1 is replaced by: **on this data TKEO-type, Bonato-type, Hodges-type (dev), LDA and CNN cannot be told apart as repetition
counters; tuned thresholds are clearly better than published ones for counting and clearly worse for timing.** Item 4 is replaced by
the two-score table: at 10 dB the tuned TKEO notices 72 % of bursts but times 9 %; with a 300 ms ramp no tuned method and at most 63 %
of published ones time the onset within 150 ms. Item 5: the extra detection in 6Nsen was the artefact of finding 2; what remains on
test is a second onset inside a long hold (6Asen) and one burst with the leg down (8Asen).

The corrections after the second review were checked by the tests and a full re-run, not by a third reader.


## 2026-12-12, evening. Hardware model and the two-module problem
Not planned in advance in this journal; written after the fact.

| What | Result | Check |
|---|---|---|
| Boards for both modules, generated from `hw/design.py`, autorouted | thigh 42 x 24 mm with 32 parts, shank same outline with 6 | `hw/test_board.py`: 41 of 41, KiCad rule check without errors |
| Case rebuilt around the routed board | 58 x 29 x 14.1 mm, no overlapping parts | `cad/out/checks.json` |
| Board and case made to agree | XIAO turned so the antenna is at the board edge with no copper under it; charging contacts and cell pads moved to where the case has them; one screw instead of two, because the second one met the cell | rule check, fit check |
| Knee angle from two modules with separate clocks (`monitor/imu.py`) | radio jitter 12.6 -> 1.1 ms, clock offset after 30 min 118 -> 7 ms; angle error about 0.84 deg RMS | `tests/test_imu.py`, `results/imu_sync.json` |
| The live pipeline now takes the angle from the two simulated modules | repetition counts unchanged on all 21 records; range about 1 deg smaller | `python -m monitor.replay`, compared record by record with the goniometer run |

Mistake found on the way: the first version of the two-module angle started one second late and held the first value, so
two records lost the repetition used for calibration (5Asen, 7Asen). Fixed by starting from the first packet of both modules.

Weak points: the tilt sensors are simulated from the goniometer, so the angle error is the error of the arithmetic and the
time alignment only; the link delays are assumptions; for slow movements the alignment changes the angle by about 0.1 deg,
its real use is timing EMG against movement.

Later the same evening the tilt filter was moved from the tablet side of the simulation into the module side (one angle per
sample goes over the radio instead of six raw numbers). Counts unchanged on all 21 records; table in the README re-run.

## Independent review of the evening's work, and corrections
A fresh reader got the code, the datasheet text and no conclusions. He confirmed the ADS1292 pin assignment pin by pin, the
support parts against figure 73, no leak of the simulation's truth into the estimator, and the unchanged repetition counts.
What he overturned, all accepted:

| # | Finding | Action |
|---|---|---|
| 1 | The board rule check passed on a stale report when KiCad failed to run | the old report is deleted first; a missing report fails the check |
| 2 | The sync table did not exercise drift: the map started fresh at every record (13-69 s), its drift estimates were -331..+516 ppm against a true 35 | the 30 minutes before each record are now simulated and fed to the map; no slope is fitted on less than 60 s; estimates are now -34.9 and +30.0 |
| 3 | Scoring searched for the best time shift, which removed the very error of the baselines; "all three within 1 degree" was an artefact | no shift; clocks set once now score 2.75 deg, arrival times 1.29, the map 0.84 |
| 4 | The second scenario made both tilts proportional, so the two clock errors merged into one common delay | the thigh now lags by 0.15 s |
| 5 | Most of the remaining error is the assumed gyroscope bias | stated in the README with mean and SD apart |
| 6 | The map broke for good after a counter restart; mapped time stepped by up to 13 ms when a window opened | restart detection; only finished windows enter the fit; tests for both |
| 7 | Three of four tests could not tell the map from arrival times | tests rewritten: drift within 8 ppm, no steps, restart, jitter of both methods side by side, gap scored over the gap |
| 8 | Netlist checks compared net names, so swapped pins passed; several checks were constants | pin functions typed in from the datasheet separately and compared pin by pin; XIAO pads likewise; constants removed; the battery estimate is printed, not counted. Six swaps tried by hand: all caught |
| 9 | Pin 29 on AVDD is right only while RLDREF_INT = 1; control inputs floated at power-up | firmware conditions written in `hw/design.py`; pull-down on RESET and START, pull-up on CS added, board re-routed |

## Second independent review (of the corrections above) and what followed
Before it: gyroscope bias estimation at rest and a two-way link-delay measurement were added; XIAO dimensions were taken from
Seeed's 3D model and the cell dimensions from the Jauch data sheet (the distributor listings had the width 2 mm too large).

The reviewer confirmed the README numbers against the results file, the NTP arithmetic, the absence of ground-truth leakage,
all 32 ADS1292 pins of the independent table and the dimension chain. Findings, all accepted:

| # | Finding | Action |
|---|---|---|
| 1 | After a module restart the measured link delay and the old exchanges were kept: time error of 205 s | restart clears the delay and voids older exchanges; test added |
| 2 | A link stall over 1 s triggered the restart rule and late points then bent the drift fit for minutes | restart = index going backwards or far ahead of the line only; windows whose best packet is 0.1 s late are not used; the offset is refitted when the drift limit is active; test with a 3 s stall |
| 3 | In the first minute the delay estimate stepped the time base by 10-20 ms | at least 10 exchanges, mean over the quickest quarter, slew limit 0.5 ms per update; test |
| 4 | My explanation of why the timing correction does not improve the angle was a guess | the reviewer's experiment is now part of `monitor.imu`: with the lever-arm term off, the correction cuts the SD of the angle error about four times; README states the cause (lever-arm acceleration in the complementary filter) |
| 5 | `check_all.py`: page freshness skipped pages and had a 10 minute tolerance; counts were not pinned | every page against its own sources, no tolerance; 21 records, test counts and 43 board checks pinned |
| 6 | Viewer header mixed length with lugs and width without | 58 x 29 x 14.2 mm with lugs; the unsourced "about 15 g" removed |
| 7 | The tilt filter learned slow real rotation as gyroscope bias | rest is now decided on the accelerometer (range and net change over 1 s); test with a 1 deg/s ramp |
| 8 | Power-up note contradicted the datasheet flow chart | rewritten: RESET high, 1 s, reset pulse, 18 tCLK; resistor values now checked |
| 9 | Ten mutations passed all tests | tests added or tightened for: use of the exchanges, quickest-exchange selection, restart, repeats, stall, bias applied, slow rotation |
| 10-13 | `update_many` not identical to packet-by-packet; drift limit assumes crystal pacing; duplicate packet reset the map | fixed; the pacing assumption is stated in the code and README |
| 14 | Stale statements in `cad/FUSION-PLAN.md`, `parameters.csv`, `module.py` | corrected or marked as out of date |

Also changed after the review, to agree with the concept document: strap instead of a sleeve, five gel electrodes on leads
(two bipolar pairs and a reference driven by the RLD amplifier) instead of four snaps and a dry contact.

Not done: a review of these last corrections; the one-off early-packet case (finding 13: about 10 s of 10 ms error in the
first minute) is left as it is.


## 2026-12-13: thigh cuff, electrode sites, lead exit

- The thigh strap and five separate leads were replaced by a wrap-around cuff with snap sockets (decision of the author):
  staff who are not EMG specialists then place the electrodes at the same sites every session. Cost: sites are set by the
  cuff and a mark over the patella, not by palpation; the rectus femoris pair is at 185 mm above the knee axis, below the
  SENIAM point (251 mm in this atlas).
- Electrode sites are computed in `sim/anatomy/build.py`: level from the SENIAM lines, position around the thigh from the
  muscle belly of the atlas, both limited by the cuff. A first version put the pairs on the bare landmark lines and they
  missed the muscle patches, because the atlas bones and the skin of the figure are two different bodies.
- Only the belly of rectus femoris is tinted now; before, the tint ran down the tendon to the patella.
- Reference electrode: tried over the patella, rejected (skin folds there when the knee bends); now lateral distal thigh.
- What is worn (cuff, strap, modules, electrodes, cable) follows the skin vertex by vertex when the knee bends; before, the
  rigid strap cut into the skin, which moves up to 12 mm at that level.
- The lead exit (grommet and 12 mm of cable) is a part of the enclosure model and is drawn from the same mesh on the
  clinician screen. The worn module is turned so that the exit faces the knee.
- Kazakh interface strings rewritten in technical register; the word for "extension" no longer doubles as "recording".
- Video: no title card, captions as a data strip (name, labelled values), frames taken several per browser start
  (build time about 3.5 minutes instead of about 25).
- Not reviewed by a second reader. seniam.org could not be opened; the rules come from papers that quote them.
- Later the same day, after the author looked at the screen: cuff black, closure visible (overlapping end, two hook straps
  on loop patches), leads on the outside in guides with colour-coded snap connectors so that a lead can be replaced,
  reference electrode moved to 53 mm above the knee axis on the outer side (below the lower strap), couch front moved clear
  of the calf (the calf entered the cushion by 5 mm at rest). Blender (.tools/blender) was not used for this: what is worn
  has to bend with the skin in the page, so it is built by the same script as the leg.

Later the same day: the strap lugs were removed from the enclosure (46 x 28 x 14.2 mm, shell 6.6 g). The module snaps into a
printed cradle with a hook pad underneath; the cradle holds on the loop face of the cuff and of the shank strap (now 38 mm).
The five leads are one harness with a plug into the side of the module. Nothing is sewn to the cuff except the grommets, so
module, cradle, harness and electrodes come off. Not tested: snap force, hold of the hook pad during exercise, contact
quality of a plug that is mated daily (the model still uses the JST SH socket). The cuff is a contoured strip cut to a size
class (416 to 603 mm for the body of the figure), 40 to 275 mm above the knee axis; rectus femoris pair at 243 mm.

Then the hook pad under the cradle was dropped: the cradle is riveted to the cuff and to the shank strap (two 3 mm rivets,
26 mm apart), so the module always sits in the same place. Module, harness and electrodes still come off.

Rivets dropped as well (washers on the skin side, soft neoprene): the cradle has a flange with stitch holes and is sewn on,
as the stitched-in sensor cradle of Noraxon Ultium Motion straps. One printed part, no hardware.
