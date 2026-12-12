"""
Synthetic surface EMG with a known onset, as used in the onset-detection literature
(Bonato et al. 1998; Staude et al. 2001): Gaussian noise shaped to the surface-EMG power spectrum
of Shwedyk et al. 1977,  P(f) ~ fh^4 f^2 / ((f^2 + fl^2) (f^2 + fh^2)^2),  fl = 60 Hz, fh = 120 Hz,
on top of white background noise. The burst amplitude steps (or ramps) up at a known sample.

A trial has two bursts, like a session on the device: the first is the calibration contraction,
the second is the one that is scored.
"""
import numpy as np

FS = 1000.0


def _shaped(rng, n, fs, fl=60.0, fh=120.0):
    f = np.fft.rfftfreq(n, 1.0 / fs)
    p = fh ** 4 * f ** 2 / ((f ** 2 + fl ** 2) * (f ** 2 + fh ** 2) ** 2)
    x = np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) * np.sqrt(p), n)
    return x / np.std(x)


def trial(rng, snr_db=10.0, ramp_ms=0.0, rel=1.0, fs=FS):
    """Returns (signal, info). SNR = power of the muscle signal / power of the background noise
    in the scored burst (the definition of Bonato and Staude). rel = amplitude of the scored
    burst relative to the calibration burst: a patient rarely repeats the calibration effort.
    info: cal_end, on, off (samples) of the scored burst."""
    seg = [2.0, 2.0, 3.0, 2.0, 2.0]                     # rest, burst 1, rest, burst 2, rest (s)
    edges = (np.cumsum([0.0] + seg) * fs).astype(int)
    n = edges[-1]
    noise = rng.standard_normal(n)                      # background: white, SD 1
    emg = _shaped(rng, n, fs)                           # muscle signal: EMG spectrum, SD 1
    g = 10 ** (snr_db / 20.0)
    gain = np.zeros(n)
    r = int(ramp_ms * fs / 1000)
    for (a, b), amp in (((edges[1], edges[2]), g / rel), ((edges[3], edges[4]), g)):
        gain[a:b] = amp
        if r > 0:
            gain[a:a + r] = np.linspace(0.0, amp, r)
    return 0.01 * (noise + emg * gain), dict(cal_end=int(edges[2] + 1.0 * fs), on=int(edges[3]), off=int(edges[4]))
