"""
Learned detectors on the same split and score as monitor.evaluate.

    python -m monitor.ml

Hudgins time-domain features (Hudgins et al. 1993) per 200 ms window, 50 ms step, one channel:
MAV, waveform length, zero crossings, slope sign changes. MAV and WL are taken relative to the
rest window of the same record, so a model sees "how much above rest", like the threshold methods.
Classifiers: LDA, RBF-SVM, random forest. Plus a small 1-D CNN on the raw window.
"""
import json
import os
import sys

import numpy as np

from .detectors import events
from .evaluate import DEV, TEST, FS, records, score, synthetic, bootstrap_f1_diff, sign_test

WIN, HOP = 200, 50
OUT = os.path.join(os.path.dirname(__file__), "..", "results", "comparison_ml.json")
EVENT_GRID = [(h, o) for h in (50, 100, 200) for o in (150, 300, 600)]


def windows(x):
    idx = np.arange(WIN, len(x) + 1, HOP)                    # window ends (exclusive)
    return np.stack([x[e - WIN:e] for e in idx]), idx


def hudgins(w, rest_w):
    """w: (n, WIN). rest_w: windows of the rest part of the same record."""
    def raw(a):
        mav = np.mean(np.abs(a), axis=1)
        wl = np.sum(np.abs(np.diff(a, axis=1)), axis=1)
        return mav, wl
    mav, wl = raw(w)
    rmav, rwl = (np.median(v) + 1e-15 for v in raw(rest_w))
    thr = 0.5 * np.std(rest_w)                               # dead band for ZC and SSC
    zc = np.sum((w[:, :-1] * w[:, 1:] < 0) & (np.abs(w[:, :-1] - w[:, 1:]) > thr), axis=1)
    d = np.diff(w, axis=1)
    ssc = np.sum((d[:, :-1] * d[:, 1:] < 0) & ((np.abs(d[:, :-1]) > thr) | (np.abs(d[:, 1:]) > thr)), axis=1)
    return np.column_stack([np.log(mav / rmav), np.log(wl / rwl), zc / WIN, ssc / WIN])


def featurise(rec):
    w, idx = windows(rec["x"])
    rest_w, _ = windows(rec["x"][rec["rest"]])
    sd = np.std(rec["x"][rec["rest"]]) + 1e-15
    lab = np.zeros(len(idx), int)
    for start, top, release in rec.get("all_reps", []):      # every repetition, the calibration one too
        lab[(idx >= start) & (idx <= release)] = 1
    return dict(F=hudgins(w, rest_w), W=(w / sd).astype(np.float32), idx=idx, y=lab)


def to_onsets(pred, idx, n, cal_end, hold_ms, off_ms):
    above = np.zeros(n, bool)
    for p, e in zip(pred, idx):                              # decision at the window end holds for one step
        above[e - 1:min(n, e - 1 + HOP)] = bool(p)
    on, _, _ = events(above, hold_ms, off_ms, FS, start=cal_end)
    return on


# ---------- models ----------
def make(name):
    from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC
    if name == "lda":
        return LinearDiscriminantAnalysis()
    if name == "svm":
        return make_pipeline(StandardScaler(), SVC(kernel="rbf", C=1.0, gamma="scale"))
    if name == "forest":
        return RandomForestClassifier(n_estimators=200, min_samples_leaf=5, random_state=0, n_jobs=2)
    raise ValueError(name)


class Cnn:
    """3 conv layers, 2609 weights. Input: 200 samples scaled by the rest SD."""

    def __init__(self, epochs=30, seed=0):
        self.epochs, self.seed = epochs, seed

    def _net(self):
        import torch.nn as nn
        return nn.Sequential(nn.Conv1d(1, 8, 15, stride=2), nn.ReLU(), nn.Conv1d(8, 16, 9, stride=2), nn.ReLU(),
                             nn.Conv1d(16, 16, 5, stride=2), nn.ReLU(), nn.AdaptiveAvgPool1d(1), nn.Flatten(),
                             nn.Linear(16, 1))

    def fit(self, W, y):
        import torch
        torch.manual_seed(self.seed); torch.set_num_threads(2)
        self.net = self._net()
        X = torch.tensor(np.clip(W, -50, 50)).unsqueeze(1); t = torch.tensor(y, dtype=torch.float32).unsqueeze(1)
        opt = torch.optim.Adam(self.net.parameters(), 2e-3, weight_decay=1e-4)
        lossf = torch.nn.BCEWithLogitsLoss()
        g = torch.Generator().manual_seed(self.seed)
        for _ in range(self.epochs):
            for b in torch.randperm(len(X), generator=g).split(128):
                opt.zero_grad(); lossf(self.net(X[b]), t[b]).backward(); opt.step()
        return self

    def predict(self, W):
        import torch
        with torch.no_grad():
            return (self.net(torch.tensor(np.clip(W, -50, 50)).unsqueeze(1)).squeeze(1) > 0).numpy().astype(int)


def fit_predict(name, train, test):
    key = "W" if name == "cnn" else "F"
    X = np.concatenate([f[key] for f in train]); y = np.concatenate([f["y"] for f in train])
    model = Cnn().fit(X, y) if name == "cnn" else make(name).fit(X, y)
    return [model.predict(f[key]) for f in test], model


def main():
    dev, test = records(DEV), records(TEST)
    fd, ft = [featurise(r) for r in dev], [featurise(r) for r in test]
    base = json.load(open(os.path.join(os.path.dirname(OUT), "comparison.json")))["methods"]["tkeo_tuned"]
    base_rows = base["test_records"]
    result = {}
    for name in ("lda", "svm", "forest", "cnn"):
        # hold/off chosen on dev from leave-one-record-out predictions
        loo = [fit_predict(name, fd[:i] + fd[i + 1:], [fd[i]])[0][0] for i in range(len(fd))]
        best = None
        for h, o in EVENT_GRID:
            s, _ = score(dev, [to_onsets(p, f["idx"], r["n"], r["cal_end"], h, o) for p, f, r in zip(loo, fd, dev)])
            if best is None or s["f1"] > best[0]:
                best = (s["f1"], h, o, s)
        _, h, o, dev_s = best
        preds, model = fit_predict(name, fd, ft)
        on = [to_onsets(p, f["idx"], r["n"], r["cal_end"], h, o) for p, f, r in zip(preds, ft, test)]
        test_s, rows = score(test, on)
        keep = [f["idx"] > r["cal_end"] for f, r in zip(ft, test)]           # accuracy on the scored part only
        y = np.concatenate([f["y"][k] for f, k in zip(ft, keep)])
        acc = float(np.mean(np.concatenate([p[k] for p, k in zip(preds, keep)]) == y))

        def detect(rec, model=model, h=h, o=o, name=name):
            f = featurise(rec)
            return to_onsets(model.predict(f["W"] if name == "cnn" else f["F"]), f["idx"], rec["n"], rec["cal_end"], h, o)

        result[name] = dict(hold_ms=h, off_ms=o, decision_delay_ms=h, dev_loo=dev_s, test=test_s,
                            window_accuracy_test=round(acc, 3), majority_class_rate=round(float(max(y.mean(), 1 - y.mean())), 3),
                            f1_minus_tkeo_tuned_ci95=bootstrap_f1_diff(rows, base_rows, np.random.default_rng(0)),
                            sign_test_vs_tkeo_tuned=sign_test(rows, base_rows),
                            test_records=[dict(file=r["name"], tp=w["tp"], fn=w["fn"], fp_outside=w["fp_outside"],
                                               fp_duplicate=w["fp_duplicate"]) for r, w in zip(test, rows)],
                            synthetic=synthetic(detect, np.random.default_rng(1)))
        t = test_s
        print(f"{name:7s} hold {h} off {o} | dev(LOO) F1 {dev_s['f1']} | test sens {t['sensitivity']} ppv {t['ppv']} F1 {t['f1']}"
              f" fp {t['fp_outside']}+{t['fp_duplicate']} | onset-movement {t['onset_minus_movement_ms']} timed {t['timed']}/{t['reps']}"
              f" | window acc {acc:.3f} (majority {result[name]['majority_class_rate']}) | F1 - TKEO CI {result[name]['f1_minus_tkeo_tuned_ci95']}")
        print("   synthetic (noticed, timed, extra):", {k: (v["noticed"], v["timed"], v["extra_per_trial"]) for k, v in result[name]["synthetic"].items()})
        sys.stdout.flush()
    json.dump(result, open(OUT, "w"), indent=1)


if __name__ == "__main__":
    main()
