"""
The device pipeline as it would run on a live stream: samples come in chunks, nothing looks ahead.

    emg  -> band-pass, notch -> RMS envelope ------------------> effort bar (% of calibration contraction)
                             -> TKEO -> low-pass -> threshold --> "muscle active"
    knee flexion angle -> low-pass -> extension from the resting position -> repetition state machine

Session = calibration (relax, then straighten the knee once) + exercise.
"""
import numpy as np
from scipy.signal import butter, iirnotch, sosfilt, sosfilt_zi, tf2sos

from .emg import EmgEnvelope


BLOCK = 50                                             # samples; the pipeline works in 50 ms steps


def calibration_done(f, fs, rest_n):
    """
    Calibration rule on the low-passed flexion angle seen so far: the leg was down, went up by
    at least 15 degrees, and has now stayed down (within 30 % of the range) for rest_n samples.
    Returns the index where the leg was first down, or None.
    """
    if len(f) < int(0.2 * fs) + rest_n:
        return None
    ext = float(f.max()) - f                           # extension from the deepest flexion so far
    if ext.max() < 15.0:
        return None
    down = ext < 0.3 * ext.max()
    if not down[-rest_n:].all():
        return None
    first_down = int(np.argmax(down))
    if not (~down[first_down:]).any():                 # no extension since the leg was first down
        return None
    return first_down


def calibration_end(flex, fs=1000.0, rest_s=0.8):
    """Sample at which a live session would finish calibration, or None. Uses the angle only."""
    f = sosfilt(butter(2, 5.0, btype="low", fs=fs, output="sos"), np.asarray(flex, float) - flex[0]) + flex[0]
    for end in range(BLOCK, len(f) + 1, BLOCK):
        if calibration_done(f[:end], fs, int(rest_s * fs)) is not None:
            return end
    return None


class _Sos:
    def __init__(self, sos, x0=0.0):
        self.sos, self.zi = sos, sosfilt_zi(sos) * x0

    def __call__(self, x):
        y, self.zi = sosfilt(self.sos, x, zi=self.zi)
        return y


class TkeoStream:
    """Causal TKEO onset detector (parameters from results/comparison.json)."""

    def __init__(self, fs=1000.0, k=20.0, lpf=50.0, hold_ms=25.0, off_ms=150.0, mains=60.0):
        self.fs, self.k = fs, k
        self.bp = _Sos(np.vstack([butter(4, [20.0, 450.0], btype="band", fs=fs, output="sos"),
                                  tf2sos(*iirnotch(mains, 30.0, fs=fs))]))
        self.lp = _Sos(butter(2, lpf, btype="low", fs=fs, output="sos"))
        self.prev = np.zeros(2)                       # x[n-2], x[n-1]
        self.hold, self.off = int(hold_ms * fs / 1000), int(off_ms * fs / 1000)
        self.thr = np.inf
        self.active, self.run = False, 0

    def energy(self, raw):
        x = self.bp(np.asarray(raw, float))
        z = np.concatenate([self.prev, x])
        psi = z[1:-1] ** 2 - z[:-2] * z[2:]           # psi for sample n-1, available at sample n
        self.prev = z[-2:]
        return self.lp(np.abs(psi))

    def set_rest(self, rest_energy):
        self.thr = float(np.mean(rest_energy) + self.k * np.std(rest_energy))

    def detect(self, e):
        out = np.empty(len(e), bool)
        for i, v in enumerate(e):
            if not self.active:
                self.run = self.run + 1 if v > self.thr else 0
                if self.run >= self.hold:
                    self.active, self.run = True, 0
            else:
                self.run = self.run + 1 if v <= self.thr else 0
                if self.run >= self.off:
                    self.active, self.run = False, 0
            out[i] = self.active
        return out


class RepCounter:
    """
    Repetitions from the knee angle. e = extension from the resting position, degrees.
    A repetition starts when e has risen start_deg above the lowest point since the previous
    repetition (patients often do not lower the leg completely), and ends when e has fallen
    to half of its peak.
    """

    def __init__(self, start_deg=15.0, end_frac=0.5, min_share=0.25):
        self.start_deg, self.end_frac, self.min_share = start_deg, end_frac, min_share   # min_share: a design choice, not validated
        self.in_rep, self.peak, self.t0 = False, 0.0, 0.0
        self.n_all = self.n_act = 0
        self.valley = 0.0
        self.reps = []                                 # dicts: t_start, t_end, rom_deg, muscle

    def step(self, t, e, muscle_active):
        if not self.in_rep:
            self.valley = min(self.valley, e)
            if e >= self.valley + self.start_deg:
                self.in_rep, self.peak, self.t0 = True, e, t
                self.n_all, self.n_act = 1, int(muscle_active)
        else:
            self.peak = max(self.peak, e)
            self.n_all += 1
            self.n_act += int(muscle_active)
            if e < self.end_frac * self.peak:
                return self._close(t, True)
        return None

    def _close(self, t, finished):
        self.in_rep, self.valley = False, np.inf
        share = self.n_act / max(1, self.n_all)        # part of the repetition with the muscle detected
        self.reps.append(dict(t_start=round(self.t0, 2), t_end=round(t, 2), rom_deg=round(float(self.peak), 1),
                              muscle_share=round(share, 2), muscle=share >= self.min_share, finished=finished))
        return self.reps[-1]

    def finish(self, t):
        """End of the session: a repetition that is still held is kept and marked unfinished."""
        return self._close(t, False) if self.in_rep else None


class Session:
    """
    Feed chunks with .push(emg, flexion_deg). Frames for the screen come back at `frame_hz`.

    Calibration, as the app would ask for it: leg down and relaxed -> straighten the knee once ->
    leg down and relaxed for rest_s. It gives the resting angle, the range of motion of a full
    repetition, the resting EMG level and the EMG level of a full contraction.
    """

    def __init__(self, fs=1000.0, frame_hz=20.0, full_frac=0.8, rest_s=0.8):
        self.fs, self.full_frac, self.rest_n = fs, full_frac, int(rest_s * fs)
        self.env = EmgEnvelope(fs)
        self.det = TkeoStream(fs)
        self.ang_lp = None
        self.counter = RepCounter()
        self.n, self.step = 0, int(fs / frame_hz)
        self.state = "calibration"                     # -> "exercise"
        self._cal_env, self._cal_en, self._cal_flex = [], [], []
        self.rest_flex, self.base, self.span, self.target_rom = None, 0.0, None, None
        self.cal_end_s = None
        self.frames = []
        self._pe, self._pf = np.zeros(0), np.zeros(0)

    def push(self, emg, flex):
        """Packets of any size; they are re-cut into 50 ms blocks so the result does not depend on it."""
        self._pe = np.concatenate([self._pe, np.asarray(emg, float)])
        self._pf = np.concatenate([self._pf, np.asarray(flex, float)])
        while len(self._pe) >= BLOCK:
            self._block(self._pe[:BLOCK], self._pf[:BLOCK])
            self._pe, self._pf = self._pe[BLOCK:], self._pf[BLOCK:]

    def _block(self, emg, flex):
        if self.ang_lp is None:
            self.ang_lp = _Sos(butter(2, 5.0, btype="low", fs=self.fs, output="sos"), x0=flex[0])
        _, env = self.env.process(emg)
        en = self.det.energy(emg)
        f = self.ang_lp(flex)
        if self.state == "calibration":
            self._cal_env.append(env); self._cal_en.append(en); self._cal_flex.append(f)
            self._try_finish_calibration()
            act = np.zeros(len(emg), bool)
            rest = self.rest_flex if self.rest_flex is not None else float(np.max(np.concatenate(self._cal_flex)))
        else:
            act, rest = self.det.detect(en), self.rest_flex
        ext = rest - f
        for i in range(len(emg)):
            t = (self.n + i) / self.fs
            if self.state == "exercise" and self.cal_end_s <= t:
                self._mark(self.counter.step(t, ext[i], act[i]))
            if (self.n + i) % self.step == 0:
                self.frames.append(dict(
                    t=round(t, 2), ext=round(float(ext[i]), 1),
                    effort=round(float(100.0 * (env[i] - self.base) / self.span), 1) if self.span else None,
                    active=bool(act[i]), state="exercise" if self.cal_end_s is not None and t >= self.cal_end_s else "calibration",
                    reps=len(self.counter.reps), full=sum(r["full"] for r in self.counter.reps)))
        self.n += len(emg)

    def finish(self):
        if len(self._pe):
            self._block(self._pe, self._pf)
            self._pe, self._pf = np.zeros(0), np.zeros(0)
        if self.state == "exercise":
            self._mark(self.counter.finish(self.n / self.fs))

    def _mark(self, rep):
        if rep is not None:
            rep["full"] = bool(rep["muscle"] and rep["rom_deg"] >= self.full_frac * self.target_rom)

    def _try_finish_calibration(self):
        f = np.concatenate(self._cal_flex)
        first_down = calibration_done(f, self.fs, self.rest_n)
        if first_down is None:
            return
        skip = int(0.2 * self.fs)
        env, en = np.concatenate(self._cal_env), np.concatenate(self._cal_en)
        n = int(0.5 * self.fs)                         # rest level = the quietest half second
        c = np.cumsum(np.insert(env[skip:], 0, 0.0))
        s = skip + int(np.argmin(c[n:] - c[:-n]))
        self.base = float(np.median(env[s:s + n]))
        up = np.where(f[first_down:] < f.max() - 0.3 * (f.max() - f[first_down:].min()))[0] + first_down
        self.span = max(float(np.percentile(env[up], 95)) - self.base, 1e-12)   # level of the calibration contraction
        self.det.set_rest(en[s:s + n])
        self.rest_flex = float(np.median(f[-self.rest_n:]))
        self.target_rom = float(self.rest_flex - f[first_down:].min())
        self.state, self.cal_end_s = "exercise", len(f) / self.fs

    def report(self):
        r = self.counter.reps
        ex = [f for f in self.frames if f["state"] == "exercise"]
        return dict(
            calibration_s=self.cal_end_s, calibration_rom_deg=round(self.target_rom, 1) if self.target_rom else None,
            repetitions=len(r), full_repetitions=sum(x["full"] for x in r),
            muscle_not_detected=sum(not x["muscle"] for x in r),
            short_range=int(sum(x["rom_deg"] < self.full_frac * self.target_rom for x in r)) if r else 0,
            rom_deg_mean=round(float(np.mean([x["rom_deg"] for x in r])), 1) if r else None,
            rom_deg_max=max((float(x["rom_deg"]) for x in r), default=None),
            effort_peak_pct=round(max((f["effort"] for f in ex), default=0.0)),
            repetition_list=r)
