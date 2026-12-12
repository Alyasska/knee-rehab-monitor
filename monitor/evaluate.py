"""
Compare burst-onset detectors on equal terms (see VERIFICATION.md).

    python -m monitor.evaluate

Writes results/comparison.json.
"""
import itertools
import json
import os
import sys

import numpy as np

from . import uci, synth
from .angle import flexion
from .detectors import METHODS, GRIDS, PUBLISHED, bandpass, events, tkeo_two_level
from .emg import EmgEnvelope, OnsetDetector, quietest_window
from .reference import repetitions
from .stream import calibration_end

FS = uci.FS
PRE_S = 0.60
TIMING = (-0.30, 0.15)                       # s around the start of knee movement
DUPLICATES = {"2Nsen.txt"}                   # same data as 1Nsen.txt
DEV, TEST = {1, 2, 3, 4}, {5, 6, 7, 8, 9, 10, 11}
OUT = os.path.join(os.path.dirname(__file__), "..", "results", "comparison.json")


# ---------- data ----------
def records(subjects, exercise="sen"):
    out = []
    for path in uci.files(exercise):
        name = os.path.basename(path)
        subj, group = int(name[:-8]), name[-8]
        if name in DUPLICATES or subj not in subjects:
            continue
        d = uci.load(path)
        cal_end = calibration_end(flexion(d[:, uci.COLS["ANGLE"]]), FS)      # what a live session would do
        all_reps = repetitions(d[:, uci.COLS["ANGLE"]])
        reps = [r for r in all_reps if cal_end is not None and r[0] >= cal_end]
        # a repetition already under way when calibration ends is not scored, and onsets inside it are not charged
        ignore = [(r[0], r[2]) for r in all_reps if cal_end is not None and r[0] < cal_end < r[2]]
        if not reps:
            print("skipped (no repetition after calibration):", name)
            continue
        out.append(prepare(d[:, uci.COLS["VM"]], cal_end, name=name, group=group, reps=reps,
                           all_reps=all_reps, ignore=ignore, n=len(d)))
    return out


def prepare(raw, cal_end, **extra):
    """Everything a detector may use: the signal, and the rest window inside the calibration part."""
    x = bandpass(raw)
    _, env = EmgEnvelope(FS).process(raw)
    skip = int(0.2 * FS)
    s, n = quietest_window(env[skip:cal_end], FS)
    return dict(raw=np.asarray(raw, float), x=x, env=env, cal_end=cal_end,
                rest=slice(skip + s, skip + s + n), **extra)


# ---------- detectors behind one interface ----------
def run_method(name, rec, **p):
    """Onset sample indices after the calibration part."""
    if name == "floor":                                  # the detector this repository started with
        det = OnsetDetector(FS, frac_on=p["frac_on"], hold_ms=p["hold_ms"], off_ms=p["off_ms"])
        det.calibrate(rec["env"][rec["rest"]], rec["env"][int(0.2 * FS):rec["cal_end"]])
        det.process(rec["env"][rec["cal_end"]:])
        return np.array(det.onsets, int) + rec["cal_end"]
    if name == "tkeo2":
        return tkeo_two_level(rec["x"], rec["rest"], start=rec["cal_end"], **p)[0]
    above = METHODS[name](rec["x"], rec["rest"], **p)
    on, _, _ = events(above, p["hold_ms"], p["off_ms"], FS, start=rec["cal_end"])
    return on


GRIDS_ALL = dict(GRIDS, floor=dict(frac_on=(0.05, 0.08, 0.12, 0.16, 0.20, 0.25),
                                   hold_ms=(30, 50, 100), off_ms=(100, 150, 300)))


# ---------- scoring ----------
def match(onsets, reps, ignore=()):
    """Per repetition: the first onset inside [start - PRE, release] is the hit.
    Further onsets inside the same repetition and onsets outside are false alarms.
    Onsets inside an `ignore` interval are dropped before scoring."""
    onsets = np.asarray(onsets, int)
    for a, b in ignore:
        onsets = onsets[(onsets < a) | (onsets > b)]
    tp, lat, dup, used = 0, [], 0, np.zeros(len(onsets), bool)
    for start, top, release in reps:
        inside = np.where((onsets >= start - PRE_S * FS) & (onsets <= release))[0]
        if len(inside):
            tp += 1
            lat.append((onsets[inside[0]] - start) / FS * 1000.0)
            dup += len(inside) - 1
            used[inside] = True
    outside = int((~used).sum())
    return dict(tp=tp, fn=len(reps) - tp, fp=outside + dup, fp_outside=outside, fp_duplicate=dup, lat=lat)


def _q(v):
    return dict(median=round(float(np.median(v))), p25=round(float(np.percentile(v, 25))),
                p75=round(float(np.percentile(v, 75)))) if len(v) else None


def score(recs, onsets_per_rec):
    rows = [match(o, r["reps"], r.get("ignore", ())) for o, r in zip(onsets_per_rec, recs)]
    tp, fn, fp = (sum(r[k] for r in rows) for k in ("tp", "fn", "fp"))
    lat = np.array([v for r in rows for v in r["lat"]])
    in_time = int(((lat >= TIMING[0] * 1000) & (lat <= TIMING[1] * 1000)).sum()) if len(lat) else 0
    return dict(reps=tp + fn, tp=tp, fn=fn, fp=fp,
                fp_outside=sum(r["fp_outside"] for r in rows), fp_duplicate=sum(r["fp_duplicate"] for r in rows),
                sensitivity=round(tp / max(1, tp + fn), 3), ppv=round(tp / max(1, tp + fp), 3),
                f1=round(2 * tp / max(1, 2 * tp + fp + fn), 3),
                onset_minus_movement_ms=_q(lat),
                timed=in_time, timed_share=round(in_time / max(1, tp + fn), 3)), rows


def tune(name, dev):
    """Best F1 of the repetition score on dev. Grids ascend, so a tie goes to the lower threshold."""
    best = None
    keys = list(GRIDS_ALL[name])
    for vals in itertools.product(*(GRIDS_ALL[name][k] for k in keys)):
        p = dict(zip(keys, vals))
        s, _ = score(dev, [run_method(name, r, **p) for r in dev])
        if best is None or s["f1"] > best[0]:
            best = (s["f1"], p, s)
    return best[1], best[2]


def bootstrap_f1_diff(rows_a, rows_b, rng, n=5000):
    """95 % interval of F1(a) - F1(b), resampling records."""
    def f1(rows, idx):
        tp, fp, fn = (sum(rows[i][k] for i in idx) for k in ("tp", "fp", "fn"))
        return 2 * tp / max(1, 2 * tp + fp + fn)
    m = len(rows_a)
    d = [f1(rows_a, i) - f1(rows_b, i) for i in (rng.integers(0, m, m) for _ in range(n))]
    return [round(float(np.percentile(d, 2.5)), 3), round(float(np.percentile(d, 97.5)), 3)]


def sign_test(rows_a, rows_b):
    """Exact two-sided sign test on per-record F1. Returns (records where a is better, b is better, p)."""
    from math import comb
    f1 = lambda r: 2 * r["tp"] / max(1, 2 * r["tp"] + r["fp"] + r["fn"])
    a = sum(f1(x) > f1(y) for x, y in zip(rows_a, rows_b))
    b = sum(f1(x) < f1(y) for x, y in zip(rows_a, rows_b))
    n = a + b
    p = 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, k) for k in range(0, min(a, b) + 1)) / 2 ** n)
    return [a, b, round(p, 3)]


# ---------- chance tests ----------
def shifted_reference(recs, onsets):
    """Move every repetition by half of the repetition period. The score must fall."""
    moved = []
    for r in recs:
        starts = [a for a, _, _ in r["reps"]]
        sh = int((np.median(np.diff(starts)) if len(starts) > 1 else 6 * FS) / 2)
        moved.append(dict(r, ignore=(), reps=[(a + sh, b + sh, c + sh) for a, b, c in r["reps"] if c + sh < r["n"]]))
    s, _ = score(moved, onsets)
    return dict(sensitivity=s["sensitivity"], ppv=s["ppv"])



def random_detector(recs, counts, rng, n_rep=200):
    """Same number of onsets per record as the method, at uniformly random times."""
    sens, ppv = [], []
    for _ in range(n_rep):
        on = [np.sort(rng.integers(r["cal_end"], r["n"], c)) for r, c in zip(recs, counts)]
        s, _ = score(recs, on)
        sens.append(s["sensitivity"]); ppv.append(s["ppv"])
    return dict(sensitivity=round(float(np.mean(sens)), 3), ppv=round(float(np.mean(ppv)), 3))


def window_coverage(recs):
    """Share of the scored time that lies inside an acceptance window."""
    cov = tot = 0
    for r in recs:
        m = np.zeros(r["n"], bool)
        for s, _, e in r["reps"]:
            m[max(r["cal_end"], int(s - PRE_S * FS)):e + 1] = True
        cov += m[r["cal_end"]:].sum(); tot += r["n"] - r["cal_end"]
    return round(float(cov / tot), 3)


# ---------- known-answer test ----------
SYNTH_CASES = [("0dB", dict(snr_db=0)), ("3dB", dict(snr_db=3)), ("6dB", dict(snr_db=6)), ("10dB", dict(snr_db=10)),
               ("20dB", dict(snr_db=20)), ("10dB_ramp300ms", dict(snr_db=10, ramp_ms=300)),
               ("10dB_burst30pct", dict(snr_db=10, rel=0.3))]


def synthetic(detect, rng, n_trials=100, tol=150):
    """detect(rec) -> onsets. Two scores per case: an onset anywhere in the burst (noticed),
    and an onset within tol ms of the true one (timed). Extra = onsets outside the burst."""
    out = {}
    for label, kw in SYNTH_CASES:
        err, timed, noticed, extra = [], 0, 0, 0
        for _ in range(n_trials):
            sig, info = synth.trial(rng, **kw)
            on = detect(prepare(sig, info["cal_end"], n=len(sig)))
            inside = on[(on >= info["on"] - tol) & (on <= info["off"])]
            if len(inside):
                noticed += 1
                err.append(float(inside[0] - info["on"]))
                timed += abs(inside[0] - info["on"]) <= tol
            extra += int(((on < info["on"] - tol) | (on > info["off"])).sum())
        out[label] = dict(noticed=round(noticed / n_trials, 2), timed=round(timed / n_trials, 2),
                          extra_per_trial=round(extra / n_trials, 2),
                          error_ms_median=round(float(np.median(err))) if err else None)
    return out


def evaluate_set(name, p, dev, test):
    on = [run_method(name, r, **p) for r in test]
    test_s, rows = score(test, on)
    return dict(params=p, decision_delay_ms=p["hold_ms"], dev=score(dev, [run_method(name, r, **p) for r in dev])[0],
                test=test_s,
                test_by_group={g: score([r for r in test if r["group"] == g],
                                        [o for o, r in zip(on, test) if r["group"] == g])[0] for g in ("N", "A")},
                test_records=[dict(file=r["name"], **{k: v for k, v in row.items() if k != "lat"},
                                   onset_minus_movement_ms=[round(v) for v in row["lat"]]) for r, row in zip(test, rows)],
                chance=random_detector(test, [len(o) for o in on], np.random.default_rng(0)),
                shifted_reference=shifted_reference(test, on),
                synthetic=synthetic(lambda rec: run_method(name, rec, **p), np.random.default_rng(1)))


def main():
    dev, test = records(DEV), records(TEST)
    print(f"dev: {len(dev)} records, {sum(len(r['reps']) for r in dev)} repetitions;"
          f" test: {len(test)} records, {sum(len(r['reps']) for r in test)} repetitions")
    result = dict(split=dict(dev=sorted(DEV), test=sorted(TEST)),
                  reference="v3: start of extension .. start of return, orientation from the angle range",
                  window_coverage=dict(dev=window_coverage(dev), test=window_coverage(test)), methods={})
    for name in ("hodges", "tkeo", "bonato", "floor"):
        sets = {"tuned": tune(name, dev)[0]}
        if name in PUBLISHED:
            sets["published"] = PUBLISHED[name]
        for label, p in sets.items():
            r = evaluate_set(name, p, dev, test)
            result["methods"][f"{name}_{label}"] = r
            t = r["test"]
            print(f"{name:7s}{label:10s} {p}\n   dev F1 {r['dev']['f1']} | test sens {t['sensitivity']} ppv {t['ppv']} F1 {t['f1']}"
                  f" fp {t['fp_outside']}+{t['fp_duplicate']} | onset-movement {t['onset_minus_movement_ms']} timed {t['timed']}/{t['reps']}")
            print("   synthetic (noticed, timed, extra):", {k: (v["noticed"], v["timed"], v["extra_per_trial"]) for k, v in r["synthetic"].items()})
            sys.stdout.flush()
    # two-level TKEO: no search, low level = published, high level and timers = tkeo_tuned (exploratory)
    hi = result["methods"]["tkeo_tuned"]["params"]
    p2 = dict(k_low=PUBLISHED["tkeo"]["k"], k_high=hi["k"], lpf=hi["lpf"], hold_ms=hi["hold_ms"], off_ms=hi["off_ms"])
    r = evaluate_set("tkeo2", p2, dev, test)
    r["decision_delay_ms"] = "at confirmation by the high level"
    result["methods"]["tkeo_two_level"] = r
    for part in ("dev", "test"):
        t = r[part]
        print(f"tkeo two-level {part}: sens {t['sensitivity']} ppv {t['ppv']} F1 {t['f1']} | onset-movement"
              f" {t['onset_minus_movement_ms']} timed {t['timed']}/{t['reps']}")
    rng = np.random.default_rng(0)
    rows = {k: v["test_records"] for k, v in result["methods"].items()}
    result["f1_difference_ci95"] = {f"{a} - {b}": bootstrap_f1_diff(rows[a], rows[b], rng) for a, b in (
        ("tkeo_tuned", "hodges_tuned"), ("tkeo_tuned", "bonato_tuned"), ("tkeo_tuned", "floor_tuned"),
        ("tkeo_tuned", "tkeo_published"), ("bonato_tuned", "hodges_tuned"))}
    result["sign_test"] = {f"{a} vs {b}": sign_test(rows[a], rows[b]) for a, b in (
        ("tkeo_tuned", "hodges_tuned"), ("tkeo_tuned", "bonato_tuned"), ("tkeo_tuned", "floor_tuned"),
        ("tkeo_tuned", "tkeo_published"))}
    print(result["f1_difference_ci95"], result["sign_test"])
    json.dump(result, open(OUT, "w"), indent=1)


if __name__ == "__main__":
    main()
