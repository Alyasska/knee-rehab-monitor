"""
Replay a recording through the live pipeline, as if it came from the device.

    python -m monitor.replay                      # all seated-extension records -> results/sessions.json
    python -m monitor.replay 6Asen                # one record -> sim/replay_6Asen.html (signals) and sim/clinic_6Asen.html (clinician screen)
"""
import base64
import json
import os
import sys

import numpy as np

from . import uci
from .angle import flexion
from .imu import flexion_from_modules
from .reference import repetitions
from .stream import Session

HERE = os.path.dirname(__file__)
CHUNK = 50                                             # samples per packet = 50 ms, like a BLE notification


def run(path, chunk=CHUNK, imu=True):
    d = uci.load(path)
    # The device gets flexion from the tilt sensors of its two modules. Here the goniometer angle of the file is turned
    # into what those two modules would send (own clocks, radio delays, lost packets) and put back together the way the
    # tablet would do it, see monitor/imu.py. imu=False feeds the goniometer angle directly.
    gonio = flexion(d[:, uci.COLS["ANGLE"]])
    flex = flexion_from_modules(gonio, uci.FS) if imu else gonio
    s = Session(uci.FS)
    for i in range(0, len(d), chunk):
        s.push(d[i:i + chunk, uci.COLS["VM"]], flex[i:i + chunk])
    s.finish()
    # second channel of the device, rectus femoris: shown on the clinician screen only, the detector stays on vastus medialis
    s2 = Session(uci.FS)
    for i in range(0, len(d), chunk):
        s2.push(d[i:i + chunk, uci.COLS["RF"]], flex[i:i + chunk])
    s2.finish()
    if len(s2.frames) == len(s.frames):
        for a, b in zip(s.frames, s2.frames):
            a["effort_rf"] = b["effort"]
    # absolute scale of the two envelopes, in the unit of the file (mV): rest level and calibration contraction above it
    s.emg_cal = dict(vm=dict(base=s.base, span=s.span), rf=dict(base=s2.base, span=s2.span))
    return s, d


def html(name, s, kind="replay"):
    """kind: "replay" = engineering view with the signals, "clinic" = the clinician screen with the anatomy model."""
    sim = os.path.join(HERE, "..", "sim")
    tpl = open(os.path.join(sim, f"{kind}_template.html"), encoding="utf-8").read()
    payload = json.dumps(dict(name=name, frames=s.frames, report=s.report(), emg_cal=getattr(s, "emg_cal", None)), separators=(",", ":"))
    page = tpl.replace("/*DATA*/null", payload)
    if "/*THREE*/" in page:                            # the 3D library and the leg model go into the page itself
        three = open(os.path.join(HERE, "..", "cad", "viewer", "lib", "three.module.js"), "rb").read()
        page = page.replace("/*THREE*/", "data:text/javascript;base64," + base64.b64encode(three).decode())
        page = page.replace("/*LEG*/null", open(os.path.join(sim, "anatomy", "leg.json"), encoding="utf-8").read())
    out = os.path.join(sim, f"{kind}_{name}.html")
    open(out, "w", encoding="utf-8").write(page)
    return out


if __name__ == "__main__":
    if len(sys.argv) > 1:
        name = sys.argv[1]
        path = [p for p in uci.files("sen") if os.path.basename(p).startswith(name)][0]
        s, _ = run(path)
        print(json.dumps(s.report(), indent=1))
        print("wrote", html(name, s), html(name, s, "clinic"))
    else:
        rows = []
        for path in uci.files("sen"):
            name = os.path.basename(path)[:-4]
            if name == "2Nsen":
                continue                               # duplicate of 1Nsen
            s, d = run(path)
            ref = repetitions(d[:, uci.COLS["ANGLE"]])
            rep = s.report()
            ref_after = [r for r in ref if s.cal_end_s is not None and r[1] / uci.FS > s.cal_end_s]   # top after calibration
            rows.append(dict(record=name, calibrated=s.cal_end_s is not None, reference_reps=len(ref_after),
                             counted=rep["repetitions"], full=rep["full_repetitions"],
                             muscle_not_detected=rep["muscle_not_detected"],
                             rom_deg_mean=rep["rom_deg_mean"], effort_peak_pct=rep["effort_peak_pct"]))
            print(rows[-1])
        ok = sum(r["counted"] == r["reference_reps"] for r in rows if r["calibrated"])
        print(f"count equal to the goniometer reference: {ok} of {sum(r['calibrated'] for r in rows)} records;"
              f" not calibrated: {sum(not r['calibrated'] for r in rows)}")
        json.dump(rows, open(os.path.join(HERE, "..", "results", "sessions.json"), "w"), indent=1)
