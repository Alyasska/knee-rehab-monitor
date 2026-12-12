"""Loader for the UCI 'EMG dataset in Lower Limb' (DOI 10.24432/C5ZW3P), 1000 Hz."""
import glob
import os
import numpy as np

FS = 1000.0
COLS = {"RF": 0, "BF": 1, "VM": 2, "ST": 3, "ANGLE": 4}
DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "uci-lowerlimb")


def load(path):
    """Returns an array (n, 5): RF, BF, VM, ST in mV and knee flexion in degrees."""
    rows = []
    with open(path, encoding="latin-1") as f:
        for line in f:
            p = line.split()
            if len(p) >= 5:
                try:
                    rows.append([float(v) for v in p[:5]])
                except ValueError:
                    pass                      # header lines
    return np.array(rows)


def files(exercise="sen", group=None):
    """exercise: sen (seated extension), pie (standing flexion), mar (gait).
    group: 'A' (knee pathology), 'N' (healthy) or None for both."""
    out = []
    for g in ([group] if group else ["N", "A"]):
        out += sorted(glob.glob(os.path.join(DATA_DIR, f"{g}_TXT", f"*{g}{exercise}.txt")))
    return out
