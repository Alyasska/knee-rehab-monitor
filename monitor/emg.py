"""
Surface EMG processing for the knee monitor. Everything is causal and works
on chunks, so the same code runs on a file and on a live stream.

Chain:  raw mV -> band-pass 20-450 Hz -> mains notch -> |x| -> RMS envelope
        -> onset detector (double threshold with hold time).
"""
from collections import deque

import numpy as np
from scipy.signal import butter, iirnotch, sosfilt, sosfilt_zi, tf2sos


class EmgEnvelope:
    """Streaming filter + moving RMS."""

    def __init__(self, fs=1000.0, band=(20.0, 450.0), mains_hz=60.0, rms_ms=100.0):
        self.fs = fs
        hi = min(band[1], 0.45 * fs)
        sos_bp = butter(4, [band[0], hi], btype="band", fs=fs, output="sos")
        sos_notch = tf2sos(*iirnotch(mains_hz, Q=30.0, fs=fs))
        self.sos = np.vstack([sos_bp, sos_notch])
        self._zi = sosfilt_zi(self.sos) * 0.0
        self._n = max(1, int(round(rms_ms * fs / 1000.0)))
        self._buf = np.zeros(self._n)          # last n squared samples
        self._i = 0
        self._sum = 0.0

    def process(self, x):
        """x: 1-D array of raw samples. Returns (filtered, envelope), same length."""
        y, self._zi = sosfilt(self.sos, np.asarray(x, float), zi=self._zi)
        env = np.empty_like(y)
        for k, v in enumerate(y * y):          # running sum = moving average of power
            self._sum += v - self._buf[self._i]
            self._buf[self._i] = v
            self._i = (self._i + 1) % self._n
            env[k] = np.sqrt(max(self._sum, 0.0) / self._n)
        return y, env


class OnsetDetector:
    """
    Double threshold with hold time and a moving floor.

    Calibration gives the resting level (base, sd) and the level of a strong
    contraction (peak);  span = peak - base.

    ON  when the envelope stays for hold_ms above
            max(base + k_sd * sd,  floor + frac_on * span)
        where floor is the lowest envelope value of the last floor_s seconds.
    OFF when it stays for off_ms below half of the peak of the current burst.

    Why not a fixed threshold: (1) on a very quiet channel "base + k * sd" sits
    next to zero and the detector never switches off; (2) patients often do not
    relax fully between repetitions, so the level between bursts stays above a
    fixed threshold and the following bursts are missed.
    """

    def __init__(self, fs=1000.0, frac_on=0.15, k_sd=4.0, hold_ms=50.0,
                 off_ms=150.0, floor_s=1.5):
        self.fs = fs
        self.frac_on, self.k_sd = frac_on, k_sd
        self.hold = max(1, int(hold_ms * fs / 1000.0))
        self.off = max(1, int(off_ms * fs / 1000.0))
        self._step = max(1, int(0.05 * fs))                 # floor is updated every 50 ms
        self._mins = deque(maxlen=max(1, int(floor_s / 0.05)))
        self._block_min = np.inf
        self.base, self.sd, self.peak, self.span = 0.0, 1.0, 1.0, 1.0
        self.floor = 0.0
        self.active = False
        self._burst_peak = 0.0
        self._run = 0
        self._n = 0
        self.onsets, self.offsets = [], []     # sample indices

    def calibrate(self, rest_envelope, effort_envelope):
        """rest_envelope: muscle relaxed. effort_envelope: one strong contraction."""
        r = np.asarray(rest_envelope, float)
        self.base = float(np.median(r))
        self.sd = float(1.4826 * np.median(np.abs(r - self.base)))        # robust sd
        self.peak = float(np.percentile(effort_envelope, 95))
        self.span = max(self.peak - self.base, 1e-12)
        self.floor = self.base

    @property
    def thr_on(self):
        return max(self.base + self.k_sd * self.sd, self.floor + self.frac_on * self.span)

    def percent(self, env):
        """Envelope as % of the calibration contraction (what the patient sees)."""
        return 100.0 * (np.asarray(env, float) - self.base) / self.span

    def process(self, env):
        """Feed envelope samples. Returns a boolean array: muscle active or not."""
        out = np.empty(len(env), bool)
        for k, v in enumerate(env):
            self._block_min = min(self._block_min, v)
            if (self._n + 1) % self._step == 0:
                self._mins.append(self._block_min)
                self._block_min = np.inf
                if not self.active:                       # floor is frozen during a burst
                    self.floor = min(self._mins)
            if not self.active:
                self._run = self._run + 1 if v > self.thr_on else 0
                if self._run >= self.hold:
                    self.active = True
                    self._burst_peak = v
                    self.onsets.append(self._n - self._run + 1)   # first sample above threshold
                    self._run = 0
            else:
                self._burst_peak = max(self._burst_peak, v)
                below = v < self.floor + 0.5 * (self._burst_peak - self.floor)
                self._run = self._run + 1 if below else 0
                if self._run >= self.off:
                    self.active = False
                    self.offsets.append(self._n - self._run + 1)
                    self._run = 0
                    self._mins.clear()
            out[k] = self.active
            self._n += 1
        return out


def quietest_window(env, fs=1000.0, win_s=0.5):
    """Start index of the window with the lowest mean envelope (used as 'rest')."""
    n = int(win_s * fs)
    c = np.cumsum(np.insert(np.asarray(env, float), 0, 0.0))
    means = (c[n:] - c[:-n]) / n
    return int(np.argmin(means)), n
