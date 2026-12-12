"""
Reference for seated knee extension, from the goniometer only (no EMG).

v3. One repetition = the active phase of the quadriceps:
    start  : the knee starts to extend,
    top    : the knee first stops extending (can be early if the leg pauses on the way up; not used in scoring),
    release: the knee starts to flex back (end of the hold).
Orientation comes from monitor.angle.flexion (the extreme with the larger magnitude is the
flexed position). v2 assumed that every record starts with the leg down; 2Asen and 9Asen do not,
and their reference was upside down.
"""
import numpy as np
from scipy.signal import savgol_filter

from .angle import flexion

FS = 1000.0


def repetitions(angle, fs=FS, min_drop_deg=15.0, vel_thr=8.0, back_deg=5.0):
    """[(start, top, release), ...] in samples. Offline: uses a zero-phase smoother."""
    a = savgol_filter(flexion(angle), 201, 3)
    v = np.gradient(a) * fs
    reps, i, n = [], 0, len(a)
    while i < n:
        if v[i] < -vel_thr:
            j = i
            while j < n - 1 and v[j] < 0:
                j += 1
            if a[i] - a[j] >= min_drop_deg:
                k = j
                while k < n - 1 and a[k] < a[j] + back_deg:     # hold: until the leg is 5 deg back
                    k += 1
                reps.append((i, j, k))
                i = k + 1
                continue
            i = j + 1
        else:
            i += 1
    return reps
