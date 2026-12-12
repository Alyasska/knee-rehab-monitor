"""Signal-to-noise ratio of every record: VM power inside the reference repetitions / power in the
rest window, minus 1 (so it is signal / noise).   Run:  python -m monitor.snr"""
import json
import os

import numpy as np

from .evaluate import DEV, TEST, records

if __name__ == "__main__":
    out = {}
    for part, subjects in (("dev", DEV), ("test", TEST)):
        for r in records(subjects):
            noise = np.mean(r["x"][r["rest"]] ** 2)
            sig = np.mean(np.concatenate([r["x"][s:e] for s, _, e in r["reps"]]) ** 2)
            out[r["name"][:-4]] = dict(part=part, snr_db=round(float(10 * np.log10(max(sig / noise - 1, 1e-6))), 1),
                                       rest_sd_uV=round(float(np.sqrt(noise) * 1000), 2))
    for k, v in sorted(out.items(), key=lambda kv: kv[1]["snr_db"]):
        print(f"{k:8s} {v['part']:5s} {v['snr_db']:6.1f} dB   rest SD {v['rest_sd_uV']} uV")
    v = [x["snr_db"] for x in out.values()]
    print("median", np.median(v), "min", min(v), "max", max(v))
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "results", "snr.json"), "w"), indent=1)
