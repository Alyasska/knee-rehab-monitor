"""
Checks of the live pipeline. Run:  python tests/test_stream.py

1. Packet size must not change the result (a stream is a stream).
2. Synthetic session with a known answer: 1 calibration + 6 repetitions, of which 1 has a short
   range and 1 has no muscle signal.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from monitor import uci                                  # noqa: E402
from monitor.angle import flexion                        # noqa: E402
from monitor.stream import Session                       # noqa: E402
from monitor.synth import _shaped                        # noqa: E402

FS = 1000


def play(emg, flex, chunk):
    s = Session(FS)
    for i in range(0, len(emg), chunk):
        s.push(emg[i:i + chunk], flex[i:i + chunk])
    s.finish()
    return s


def test_packet_size():
    path = [p for p in uci.files("sen") if p.endswith("6Asen.txt")][0]
    d = uci.load(path)
    emg, flex = d[:, uci.COLS["VM"]], flexion(d[:, uci.COLS["ANGLE"]])
    ref = play(emg, flex, 50).report()
    for chunk in (1, 7, 50, 333, len(emg)):
        r = play(emg, flex, chunk).report()
        same = [(a["t_start"], a["t_end"], a["rom_deg"], a["full"]) for a in r["repetition_list"]] == \
               [(a["t_start"], a["t_end"], a["rom_deg"], a["full"]) for a in ref["repetition_list"]]
        assert same and r["calibration_s"] == ref["calibration_s"], f"chunk {chunk} changes the result"


def synthetic_session(rng, snr_db=20.0):
    """Leg down 2 s, up 2 s, seven times. Rep 0 = calibration. Rep 3: half range. Rep 5: muscle silent."""
    rom = [70, 70, 70, 35, 70, 70, 70]
    muscle = [1, 1, 1, 1, 1, 0, 1]
    n = int((2 + 4 * len(rom)) * FS)
    flex, gain = np.full(n, 80.0), np.zeros(n)
    g = 10 ** (snr_db / 20.0)
    for k, (r, m) in enumerate(zip(rom, muscle)):
        a = int((2 + 4 * k) * FS)
        up = 0.5 * (1 - np.cos(np.linspace(0, np.pi, 400)))        # 0.4 s smooth rise
        prof = np.concatenate([up, np.ones(1200), up[::-1]])
        flex[a:a + 2000] -= r * prof
        gain[a - 100:a + 1800] = g * m                               # muscle leads the movement by 100 ms
    emg = 0.01 * (rng.standard_normal(n) + _shaped(rng, n, FS) * gain)
    return emg, flex


def test_known_session():
    emg, flex = synthetic_session(np.random.default_rng(3))
    r = play(emg, flex, 50).report()
    assert r["repetitions"] == 6, r["repetitions"]
    assert r["short_range"] == 1, r["short_range"]
    assert r["muscle_not_detected"] == 1, r["muscle_not_detected"]
    assert r["full_repetitions"] == 4, r["full_repetitions"]
    assert abs(r["calibration_rom_deg"] - 70) < 2, r["calibration_rom_deg"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok  ", name)
