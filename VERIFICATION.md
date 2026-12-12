# Verification protocol

How every result in this repository is checked before it is reported. The rules were written
before the method comparison was run (2026-12-12). They did not prevent mistakes: the reference
was corrected twice and the scoring once, each time after a check below failed. `JOURNAL.md`
keeps the superseded steps so the corrections can be followed.

## Rules
1. **Write the plan first.** Before a step is run, `JOURNAL.md` gets: the question, the metric,
   the data split, and what result would count as a failure.
2. **One split, by subject.** Parameters are chosen on subjects 1-4 (dev). Subjects 5-11 (test)
   are scored once per method with the frozen parameters. Any later change to a method or to the
   reference voids its test score and is written in the journal. The choice between methods is
   not made by test rank. With 14 test records most methods cannot be told apart (paired bootstrap
   interval and exact sign test are both reported); among those the one with the simplest
   implementation and the best support in the literature is kept. In practice the test subjects
   were scored three times because the reference was corrected twice; the journal says when and why.
3. **The reference never uses EMG.** On real data it comes from the goniometer only. On synthetic
   data the onset is known by construction.
4. **Three independent checks after every step:**
   - *known-answer test*: the same code on synthetic EMG with a known onset;
   - *chance test*: a detector that fires at random times, and the reference shifted in time;
     a real method must beat both clearly;
   - *re-run*: the script is run twice, numbers must be identical.
5. **A second reader.** After a block of work an independent reviewer (a fresh agent that gets the
   code and the data, not the conclusions) tries to find leakage, bugs and wrong claims.
   Every finding is fixed or answered in the journal.
6. **Correction.** A failed check stops the step. The cause is fixed, the journal records what
   changed, and everything downstream is re-run.
7. **Report what was run.** Numbers in the README come from `results/*.json`, which the scripts
   write. Nothing is typed in by hand.

## What counts as standard here
Methods are taken from the surface-EMG onset literature and from myoelectric control and compared
on equal terms. They are "-type" implementations: all filters are causal, the baseline is the
quietest 0.5 s of the calibration part, and the OFF timer is ours (listed in `monitor/detectors.py`).
Each threshold method is reported with the published parameter values and with values searched on dev.
- Hodges & Bui 1996: rectified, low-pass filtered EMG above baseline mean + k SD (3 SD for 25 samples, as used in Solnik 2008).
- Teager-Kaiser energy operator before the same threshold (Li, Zhou & Aruin 2007; Solnik et al. 2010).
- Bonato, D'Alessio & Knaflitz 1998: statistical double threshold on the whitened signal (false-alarm probability 5 %, r0 = 1 of m = 5).
- Hudgins time-domain features + LDA (Hudgins 1993; Englehart & Hudgins 2003), then SVM, random
  forest and a small 1-D CNN as the "more complex models".
- The detector that was in this repository before the comparison (RMS envelope, moving floor) is
  kept as one more candidate, not as the default.
