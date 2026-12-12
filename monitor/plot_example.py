"""Figure for the report: one test record, knee extension and vastus medialis EMG with detections.
Run:  python -m monitor.plot_example [record, e.g. 6Asen] [out.png]"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from . import uci
from .angle import flexion
from .evaluate import FS, PRE_S, records, run_method, match, TEST

HERE = os.path.dirname(__file__)


def main(name="6Asen", out=None):
    res = json.load(open(os.path.join(HERE, "..", "results", "comparison.json")))["methods"]
    rec = [r for r in records(TEST) if r["name"].startswith(name)][0]
    d = uci.load(os.path.join(uci.DATA_DIR, f"{rec['group']}_TXT", rec["name"]))
    flex = flexion(d[:, uci.COLS["ANGLE"]])
    ext = flex.max() - flex
    t = np.arange(rec["n"]) / FS
    ink, mute, ang, emg, ok, bad = "#1d2227", "#8a8a80", "#1f4e79", "#c2410c", "#2e7d4f", "#b3261e"
    plt.rcParams.update({"font.size": 13, "axes.edgecolor": mute, "axes.labelcolor": ink, "xtick.color": mute,
                         "ytick.color": mute, "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(3, 1, figsize=(12, 7.2), sharex=True, height_ratios=[1, 1, 0.55])
    ax[0].plot(t, ext, color=ang, lw=1.8)
    ax[0].set_ylabel("Knee extension, deg")
    ax[1].plot(t, rec["env"] * 1000, color=emg, lw=1.0)
    ax[1].set_ylabel("EMG envelope, µV")
    for a in ax[:2]:
        a.axvspan(0, rec["cal_end"] / FS, color=mute, alpha=0.12, lw=0)
        for s, _, e in rec["reps"]:
            a.axvspan(s / FS - PRE_S, e / FS, color=ok, alpha=0.10, lw=0)
    ax[0].text(rec["cal_end"] / FS / 2, ext.max() * 0.5, "calibration", ha="center", color=mute)
    rows = [("TKEO, tuned", "tkeo_tuned", "tkeo"), ("TKEO, published", "tkeo_published", "tkeo")]
    for y, (label, key, method) in enumerate(rows):
        on = run_method(method, rec, **res[key]["params"])
        m = match(on, rec["reps"])
        hit = set()
        for s, _, e in rec["reps"]:
            inside = on[(on >= s - PRE_S * FS) & (on <= e)]
            if len(inside):
                hit.add(int(inside[0]))
        for o in on:
            ax[2].plot([o / FS] * 2, [y - 0.3, y + 0.3], color=ok if int(o) in hit else bad, lw=2.5)
        ax[2].text(t[-1] * 1.005, y, f"{m['tp']} hits, {m['fp']} extra", va="center", color=ink, fontsize=11)
    ax[2].set_yticks(range(len(rows)), [r[0] for r in rows])
    ax[2].set_ylim(-0.6, len(rows) - 0.4)
    ax[2].set_xlabel("Time, s")
    ax[2].spines["left"].set_visible(False)
    ax[2].tick_params(axis="y", length=0, labelcolor=ink)
    ax[0].set_title(f"{name}: green band = repetition by the goniometer; ticks = detected onsets (red = extra)",
                    loc="left", fontsize=12, color=ink)
    fig.tight_layout()
    out = out or os.path.join(HERE, "..", "results", "example_detection.png")
    fig.savefig(out, dpi=130)
    print("wrote", out)


if __name__ == "__main__":
    main(*sys.argv[1:3])
