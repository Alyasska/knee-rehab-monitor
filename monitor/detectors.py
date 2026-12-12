"""
Standard surface-EMG onset detectors, all causal, on one channel sampled at 1 kHz.

Each detector turns the band-passed signal into a boolean "above threshold" sequence.
The same event logic is then applied to all of them:
    ON  after `hold_ms` of continuous True, OFF after `off_ms` of continuous False.

These are "-type" implementations, not copies of the papers. Deviations, the same for all three:
filters are causal (the papers filter offline, zero-phase); the baseline is the quietest 0.5 s of
the calibration part, not a marked pre-movement interval; the OFF timer is ours.
PUBLISHED holds the parameter values of the papers as far as they could be confirmed
(3 SD for 25 consecutive samples: Solnik et al. 2008; Bonato: false-alarm probability 5 % with
r0 = 1 of m = 5, which gives zeta = 9.2). The grids are searched on the development subjects.

  hodges : Hodges & Bui 1996. |x| -> low-pass -> baseline mean + k * SD.
  tkeo   : Li, Zhou & Aruin 2007; Solnik et al. 2010. Teager-Kaiser energy
           psi[n] = x[n]^2 - x[n-1] * x[n+1], then the Hodges chain.
  bonato : Bonato, D'Alessio & Knaflitz 1998. Whitened signal, z = x1^2 + x2^2 over pairs of
           samples (chi-square, 2 dof), first threshold zeta on z / sigma^2, second threshold:
           at least r0 of m successive z above. Whitening here is an AR(4) fit on the rest window.
"""
import numpy as np
from scipy.signal import butter, iirnotch, lfilter, sosfilt, tf2sos

FS = 1000.0


def bandpass(raw, fs=FS, band=(20.0, 450.0), mains=60.0):
    """mains: 60 Hz for the UCI records (Colombia); 50 Hz for a device used in Kazakhstan."""
    sos = np.vstack([butter(4, [band[0], min(band[1], 0.45 * fs)], btype="band", fs=fs, output="sos"),
                     tf2sos(*iirnotch(mains, 30.0, fs=fs))])
    return sosfilt(sos, np.asarray(raw, float))


def _lowpass(x, fc, fs=FS):
    return sosfilt(butter(2, fc, btype="low", fs=fs, output="sos"), x)


def _mean_sd(x):
    return float(np.mean(x)), float(np.std(x)) + 1e-15


def hodges(x, rest, k=3.0, lpf=50.0, fs=FS, **_):
    """rest: slice of the rest window. Returns boolean array."""
    e = _lowpass(np.abs(x), lpf, fs)
    m, s = _mean_sd(e[rest])
    return e > m + k * s


def tkeo(x, rest, k=8.0, lpf=50.0, fs=FS, **_):
    psi = np.zeros_like(x)
    psi[1:-1] = x[1:-1] ** 2 - x[:-2] * x[2:]
    psi = np.roll(psi, 1)                       # psi[n] needs x[n+1]: one sample of delay keeps it causal
    e = _lowpass(np.abs(psi), lpf, fs)
    m, s = _mean_sd(e[rest])
    return e > m + k * s


def _ar_whitener(x_rest, order=4):
    r = np.correlate(x_rest, x_rest, "full")[len(x_rest) - 1:][: order + 1]
    R = np.array([[r[abs(i - j)] for j in range(order)] for i in range(order)])
    a = np.linalg.solve(R + 1e-12 * np.eye(order), r[1: order + 1])
    return np.concatenate([[1.0], -a])          # FIR prediction-error filter


def bonato(x, rest, zeta=9.2, r0=1, m=5, fs=FS, **_):
    w = lfilter(_ar_whitener(x[rest]), [1.0], x)
    var = float(np.var(w[rest])) + 1e-30
    n2 = len(w) // 2
    z = (w[0:2 * n2:2] ** 2 + w[1:2 * n2:2] ** 2) / var
    over = (z > zeta).astype(int)
    c = np.cumsum(np.insert(over, 0, 0))
    cnt = np.zeros(n2, int)
    cnt[m - 1:] = c[m:] - c[:-m]                # over-threshold count in the last m values (causal)
    act = np.repeat(cnt >= r0, 2)                # decision of pair i covers samples 2i, 2i+1 ...
    act = np.concatenate([[False], act])[:len(x)]    # ... and exists only at 2i+1: shift by one sample
    return np.concatenate([act, np.zeros(len(x) - len(act), bool)])


def events(above, hold_ms=50.0, off_ms=150.0, fs=FS, start=0):
    """Boolean sequence -> (onsets, offsets, active mask). Scanning starts at `start`.
    An onset is dated at the first sample of the run; the decision itself exists hold_ms later."""
    hold, off = max(1, int(hold_ms * fs / 1000)), max(1, int(off_ms * fs / 1000))
    on, offs, active = [], [], np.zeros(len(above), bool)
    state, run = False, 0
    for n in range(start, len(above)):
        if not state:
            run = run + 1 if above[n] else 0
            if run >= hold:
                state, run = True, 0
                on.append(n - hold + 1)
        else:
            run = run + 1 if not above[n] else 0
            if run >= off:
                state, run = False, 0
                offs.append(n - off + 1)
        active[n] = state
    return np.array(on, int), np.array(offs, int), active


def tkeo_two_level(x, rest, k_low=3.0, k_high=20.0, lpf=50.0, hold_ms=25.0, off_ms=150.0, fs=FS, start=0, **_):
    """
    Bursts are confirmed by the high threshold (as in `tkeo` + `events`); each onset is then moved
    back to the start of the continuous run above the low threshold that contains it.
    Returns (onsets, confirmation samples).
    """
    psi = np.zeros_like(x)
    psi[1:-1] = x[1:-1] ** 2 - x[:-2] * x[2:]
    e = _lowpass(np.abs(np.roll(psi, 1)), lpf, fs)
    m, s = _mean_sd(e[rest])
    low = e > m + k_low * s
    on, _, _ = events(e > m + k_high * s, hold_ms, off_ms, fs, start=start)
    out = []
    for n in on:
        j = n
        while j > start and low[j - 1]:
            j -= 1
        out.append(j)
    return np.array(out, int), on + int(hold_ms * fs / 1000)


METHODS = {"hodges": hodges, "tkeo": tkeo, "bonato": bonato}
PUBLISHED = {
    "hodges": dict(k=3, lpf=50.0, hold_ms=25, off_ms=150),
    "tkeo":   dict(k=3, lpf=50.0, hold_ms=25, off_ms=150),
    "bonato": dict(zeta=9.2, r0=1, hold_ms=30, off_ms=150),
}
GRIDS = {
    "hodges": dict(k=(3, 5, 8, 12, 20), lpf=(10.0, 50.0), hold_ms=(25, 50, 100), off_ms=(150, 300, 600)),
    "tkeo":   dict(k=(3, 5, 8, 12, 20, 40), lpf=(10.0, 50.0), hold_ms=(25, 50, 100), off_ms=(150, 300, 600)),
    "bonato": dict(zeta=(6.0, 9.2, 13.8, 20.0), r0=(1, 2, 3), hold_ms=(10, 30, 60), off_ms=(150, 300, 600)),
}
