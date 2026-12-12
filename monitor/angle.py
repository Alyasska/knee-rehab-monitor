"""Knee flexion angle from the goniometer channel of the UCI files."""
import numpy as np


def flexion(angle):
    """
    Degrees of knee flexion: about 60-90 with the leg hanging, about 0 with the knee straight.
    The files use both signs (rest is +70 in some and -80 in others) and the zero is the straight
    knee, so the extreme with the larger magnitude is the flexed position. This does not depend
    on how the record starts: in several files the leg is already straight at the first sample.
    """
    a = np.asarray(angle, float)
    lo, hi = np.percentile(a, [1, 99])
    return a if abs(hi) >= abs(lo) else -a
