"""
Knee angle from the two modules, each with its own clock and its own radio link.

The two modules are not wired to each other. Each one stamps its samples with its own sample counter and sends them
to the tablet in packets over Bluetooth LE. The tablet has to put the two streams on one time axis before it can
subtract the shank tilt from the thigh tilt. This file has three parts:

    simulate()   the module side: tilt sensors built from a known knee angle, the tilt worked out in the module (Tilt),
                 packets with a sample counter, two clocks, two links
    ClockMap     the tablet side: local sample counter -> tablet time, from packet arrival times only
    knee_angle() the tablet side: both tilt streams on one time axis, their difference

The module works out its own tilt and sends one angle per sample. It sees every sample, so a lost packet costs a gap in
the stream and nothing more, and the radio carries one number per sample, not six.

    python -m monitor.imu            # error table on the open recordings -> results/imu_sync.json

What is real and what is not: the knee angle is the goniometer channel of the open recordings; the sensor signals are
computed from it with a planar model, sensor noise from the LSM6DS3TR-C datasheet figures [from memory] and link delays
that are assumptions. So this checks the time alignment and the angle arithmetic, not real sensors on a real leg
(soft-tissue wobble, a module mounted askew and out-of-plane movement are not in the model).
"""
import json
import os

import numpy as np
from scipy.signal import savgol_filter

G = 9.81
FS_IMU = 104.0                 # LSM6DS3TR-C output rate used here
PACKET = 5                     # samples per packet, about 48 ms
PLAYOUT_S = 0.15               # the tablet shows the angle this much behind real time, so late packets still fit


# ---------------------------------------------------------------- what the modules send

LINKS = dict(                  # [assumed] delay from sampling to arrival at the tablet (base_ms) and back (down_ms)
    thigh=dict(base_ms=9.0, down_ms=5.0, interval_ms=30.0, retry=0.08, loss=0.01, drift_ppm=+35.0, boot_s=11.3),
    shank=dict(base_ms=16.0, down_ms=10.0, interval_ms=30.0, retry=0.08, loss=0.01, drift_ppm=-30.0, boot_s=4.7),
)
PING_S = 2.0                   # the tablet asks each module for its clock this often


def segments(flex_deg, fs, scenario="seated"):
    """Tilt of thigh and shank in the sagittal plane, degrees from the standing posture; flexion = thigh - shank.
    seated: the thigh lies on the couch and only the shank swings.
    both:   both segments turn, the thigh by 60 % of the knee angle and 0.15 s behind it. The lag is there on purpose:
            if the two tilts were proportional, a clock error on each would merge into one harmless common delay."""
    f = savgol_filter(np.asarray(flex_deg, float), 101, 3)
    if scenario == "seated":
        thigh = np.full_like(f, 90.0)
    elif scenario == "both":
        t = np.arange(len(f)) / fs
        thigh = 0.6 * np.interp(t - 0.15, t, f)
    else:
        raise ValueError(scenario)
    return thigh, thigh - f


class Tilt:
    """Module firmware, in outline. Tilt of one segment from a complementary filter: the integrated gyroscope rate
    gives the fast part, the direction of gravity in the accelerometer pulls the slow part back.
    The gyroscope zero-rate offset (bias) is estimated while the segment is at rest. "At rest" is decided from the
    accelerometer, so a slow real rotation is not mistaken for bias: over the last second the accelerometer
    angle must stay inside STILL_DEG, its mean must not move by more than DRIFT_DEG between the two halves of that
    second (0.2 deg/s), and the measured acceleration must be 1 g."""

    STILL_S, STILL_DEG, DRIFT_DEG, STILL_G, STILL_DPS = 1.0, 1.0, 0.1, 0.03, 2.0

    def __init__(self, fs=FS_IMU, tau_s=0.5, bias_tau_s=1.5, learn_bias=True):
        self.fs, self.tau, self.g, self.k, self.w = fs, tau_s, None, None, 0.0
        self.bias, self.bias_tau, self.learn = 0.0, bias_tau_s, learn_bias
        self.n, self.recent = int(self.STILL_S * fs), []    # accelerometer angle over the last STILL_S

    def step(self, k, gyro, ax, az):
        acc = np.degrees(np.arctan2(ax, az))
        if self.g is None:
            self.g = acc
        else:
            dt = (k - self.k) / self.fs
            self.recent = (self.recent + [acc])[-self.n:]
            h = self.n // 2
            still = (len(self.recent) == self.n and max(self.recent) - min(self.recent) < self.STILL_DEG
                     and abs(sum(self.recent[h:]) - sum(self.recent[:h])) / h < self.DRIFT_DEG
                     and abs(np.hypot(ax, az) / G - 1) < self.STILL_G
                     and abs(gyro - self.bias) < self.STILL_DPS)       # the first samples of a fast movement, before the accelerometer shows it
            if still and self.learn:
                self.bias += dt / (self.bias_tau + dt) * (gyro - self.bias)
            alpha = self.tau / (self.tau + dt)
            self.g = alpha * (self.g + ((gyro + self.w) / 2 - self.bias) * dt) + (1 - alpha) * acc   # trapezoidal integration
        self.k, self.w = k, gyro
        return self.g


def simulate(flex_deg, fs=1000.0, scenario="seated", minutes_on=0.0, seed=0, links=LINKS, learn_bias=True, lever_m=0.14):
    """Packets of both modules as the tablet receives them.
    Returns {"thigh": [...], "shank": [...]}, each a list of packets sorted by arrival:
        dict(k=counter of the first sample, arrival=tablet time in s, tilt=deg, true_t=for scoring only)
    minutes_on: how long the modules had been connected before the recording starts. The clocks drift apart in that
                time; "_warmup" holds the counter and arrival time of the packets the tablet received meanwhile.
    "_pings": clock questions of the tablet, per module rows of (sent, module clock at receipt, module clock at reply,
              reply received); the module clock is in sample counts with a fraction (its timer is finer than a sample)."""
    rng = np.random.default_rng(seed)
    t_true = np.arange(len(flex_deg)) / fs
    out = {"_anchor": {}, "_warmup": {}, "_pings": {}}
    for name, tilt in zip(("thigh", "shank"), segments(flex_deg, fs, scenario)):
        L = links[name]
        rate = FS_IMU * (1 + L["drift_ppm"] * 1e-6)                    # the module's real sample rate
        k0 = int((L["boot_s"] + minutes_on * 60) * rate)              # counter value when the recording starts
        ts = np.arange(0, t_true[-1], 1 / rate)                       # true time of every sample
        g = np.radians(np.interp(ts, t_true, tilt))
        w = np.gradient(g, ts); a = np.gradient(w, ts)
        r = 0.0 if (scenario == "seated" and name == "thigh") else lever_m   # sensor to joint axis, m (lever arm)
        gyro = np.degrees(w) + 0.6 * (1 if name == "thigh" else -1) + rng.normal(0, 0.07, len(ts))   # bias + noise, deg/s
        ax = G * np.sin(g) + r * a + rng.normal(0, 0.02, len(ts))
        az = G * np.cos(g) + r * w ** 2 + rng.normal(0, 0.02, len(ts))
        # one time stamp exchanged when the module connected, minutes_on ago: what "set the clock once" would know
        out["_anchor"][name] = (k0 - int(minutes_on * 60 * rate), -int(minutes_on * 60 * rate) / rate)
        n_pre = int(minutes_on * 60 * rate) // PACKET                 # packets before the recording, same link model
        if n_pre:
            kp = k0 - (n_pre - np.arange(n_pre)) * PACKET + PACKET - 1
            dl = L["base_ms"] + rng.uniform(0, L["interval_ms"], n_pre) + L["interval_ms"] * (rng.geometric(1 - L["retry"], n_pre) - 1)
            keep = rng.random(n_pre) >= L["loss"]
            out["_warmup"][name] = (kp[keep], (kp[keep] - k0) / rate + dl[keep] / 1e3)
        t1 = np.arange(-min(minutes_on * 60, 300.0) + 0.37, t_true[-1], PING_S)
        wait = lambda n: rng.uniform(0, L["interval_ms"], n) + L["interval_ms"] * (rng.geometric(1 - L["retry"], n) - 1)
        t2 = t1 + (L["down_ms"] + wait(len(t1))) / 1e3; t3 = t2 + rng.uniform(0.001, 0.003, len(t1))
        t4 = t3 + (L["base_ms"] + wait(len(t1))) / 1e3
        out["_pings"][name] = np.c_[t1, k0 + t2 * rate, k0 + t3 * rate, t4][np.argsort(t4)]
        f = Tilt(learn_bias=learn_bias)                               # runs in the module, on every sample
        ang = np.array([f.step(k0 + i, gyro[i], ax[i], az[i]) for i in range(len(ts))])
        pk, last = [], 0.0
        for i in range(0, len(ts) - PACKET + 1, PACKET):
            if rng.random() < L["loss"]:
                continue
            delay = L["base_ms"] + rng.uniform(0, L["interval_ms"])   # wait for the next connection event
            while rng.random() < L["retry"]:
                delay += L["interval_ms"]                             # retransmission
            arrival = max(ts[i + PACKET - 1] + delay / 1e3, last + 1e-4)   # packets stay in order on one link
            last = arrival
            sl = slice(i, i + PACKET)
            pk.append(dict(k=k0 + i, arrival=arrival, tilt=ang[sl], true_t=ts[sl]))
        out[name] = pk
    return out


# ---------------------------------------------------------------- the tablet side

class ClockMap:
    """Local sample counter -> tablet time, learned from packet arrival times.

    A packet can only arrive after it was sampled, and the extra delay is never negative. So the earliest arrivals
    trace the module's clock (lower envelope of arrival - counter / rate). In every finished 2 s window the packet with
    the smallest value is kept. The offset is taken from those points at once; the drift, a straight line through
    them, only after SLOPE_S seconds, because over a shorter span one millisecond of leftover jitter looks like tens
    of ppm.
      - A packet earlier than the line allows pulls the line down at once.
      - A window whose best packet is still LATE_S above the line (link stalled, queue delivered late) is not used.
      - A repeated packet is ignored.
      - A counter that goes backwards, or lands a second ahead of the line, means the module restarted or the counter
        wrapped: the map, the measured link delay and the stored clock exchanges are dropped.
    What arrival times cannot show is the shortest possible delay of the link itself, a constant few milliseconds per
    module. measure_link() gets it from request-response exchanges with the module.

    Assumption: the sample counter is paced by the controller's crystal timer (tens of ppm). If the firmware let the
    sensor's own output-rate oscillator pace it, the drift could be far outside MAX_PPM and the limit must go."""

    SLOPE_S, MAX_PPM, LATE_S = 60.0, 200.0, 0.1
    MIN_PINGS, SLEW_S = 10, 0.0005                      # exchanges before the delay is trusted; largest change per exchange

    def __init__(self, fs=FS_IMU, window_s=2.0, keep=150):
        self.fs, self.win, self.keep = fs, int(window_s * fs), keep
        self.epoch = -np.inf                            # tablet time of the last restart; older exchanges are void
        self.reset()

    def reset(self, now=None):
        self.pts, self.cur, self.last_k = {}, None, None   # finished windows: index -> (k, arrival - k / fs)
        self.cur_pt, self.a, self.b = None, 0.0, None
        self.delay = 0.0                                # shortest delay of the link, s; 0 until measured
        if now is not None:
            self.epoch = now

    def _fit(self):
        if not self.pts:
            return
        for old in sorted(self.pts)[:-self.keep]:
            del self.pts[old]
        k, d = np.array([self.pts[w] for w in sorted(self.pts)]).T
        if (k[-1] - k[0]) / self.fs >= self.SLOPE_S:
            a, b = np.polyfit(k - k[-1], d, 1)
            lim = self.MAX_PPM * 1e-6 / self.fs
            if abs(a) > lim:                            # outside what a crystal can do: keep the limit, refit the offset
                a = float(np.clip(a, -lim, lim)); b = float(np.mean(d - a * (k - k[-1])))
            self.a, self.b = float(a), float(b - a * k[-1])
        else:
            self.a, self.b = 0.0, float(d[-5:].min())

    def update(self, k_last, arrival):
        d = arrival - k_last / self.fs
        if self.last_k is not None:
            if k_last == self.last_k:
                return                                  # the same packet again
            if k_last < self.last_k or d < self.a * k_last + self.b - 1.0:
                self.reset(arrival)                     # the counter is not the one this map was learned on
        self.last_k, w = k_last, k_last // self.win
        if w != self.cur:                               # a window has just finished: it may enter the fit
            if self.cur_pt is not None and (self.b is None or self.cur_pt[1] < self.a * self.cur_pt[0] + self.b + self.LATE_S):
                self.pts[self.cur] = self.cur_pt; self._fit()
            self.cur, self.cur_pt = w, (k_last, d)
        elif d < self.cur_pt[1]:
            self.cur_pt = (k_last, d)
        if self.b is None or d < self.a * k_last + self.b:
            self.b = d - self.a * k_last                # nothing arrives before it is sampled

    def update_many(self, k_last, arrival):
        """A long stretch at once (the time before a recording), on a fresh map. Gives the same window points and
        line as update() packet by packet."""
        k_last = np.asarray(k_last)
        if not len(k_last):
            return
        d = np.asarray(arrival) - k_last / self.fs
        w = k_last // self.win
        for wi in np.unique(w)[:-1]:
            m = np.flatnonzero(w == wi); j = m[np.argmin(d[m])]
            self.pts[int(wi)] = (k_last[j], d[j])
        m = np.flatnonzero(w == w[-1]); j = m[np.argmin(d[m])]
        self.cur, self.cur_pt, self.last_k = int(w[-1]), (k_last[j], d[j]), int(k_last[-1])
        self._fit()
        if self.b is None:
            self.b = float(d.min())
        self.b = min(self.b, float((d[m] - self.a * k_last[m]).min()))   # packets of the unfinished window pull down too

    def measure_link(self, pings, span_s=300.0, jump=False):
        """pings: rows of (request sent, module clock at receipt, module clock at reply, reply received).
        Same arithmetic as NTP. The exchanges with the shortest round trip waited least in both directions; for them
        the middle of the module's two clock readings belongs to the middle of the tablet's two times, give or take
        half the difference of the two waits. How far the map is ahead of that, averaged over the quickest quarter of
        the exchanges, is the shortest delay of the uplink. Half of any difference between the two directions stays in
        as an error. Exchanges older than span_s or from before a restart are not used; the estimate is not used
        before MIN_PINGS exchanges, and it moves by at most SLEW_S per call, so the time axis does not jump
        (jump=True sets it at once: for use before any sample has been shown)."""
        p = np.asarray(pings)
        if len(p):
            p = p[(p[:, 0] > self.epoch) & (p[:, 3] > p[-1, 3] - span_s)]
        if len(p) < self.MIN_PINGS or self.b is None:
            return
        rtt = (p[:, 3] - p[:, 0]) - (p[:, 2] - p[:, 1]) / self.fs
        q = p[np.argsort(rtt)[:max(3, len(p) // 4)]]
        km = (q[:, 1] + q[:, 2]) / 2
        target = max(0.0, float(np.mean(km / self.fs + self.a * km + self.b - (q[:, 0] + q[:, 3]) / 2)))
        self.delay = target if jump else self.delay + float(np.clip(target - self.delay, -self.SLEW_S, self.SLEW_S))

    def time(self, k):
        return np.asarray(k) / self.fs + self.a * np.asarray(k) + self.b - self.delay


def knee_angle(packets, method="synced", frame_hz=50.0):
    """Knee flexion on the tablet time axis.  Returns (t, flexion_deg, info).
    The read-out here is done after the fact over all packets; the PLAYOUT_S delay that makes the same thing possible
    live is taken off the end but not simulated packet by packet.
    method: "synced"  counters mapped to tablet time with ClockMap, link delay measured with the clock questions
            "map"     the same without the clock questions
            "arrival" no time stamps: every sample is taken to be as old as its packet's arrival says
            "once"    clocks compared once at connection, nominal sample rate assumed afterwards (drift not tracked)"""
    tracks, info = {}, {}
    for name, pk in packets.items():
        if name.startswith("_"):
            continue
        cm, tt, gg, err = ClockMap(), [], [], []
        if method in ("synced", "map") and name in packets.get("_warmup", {}):
            cm.update_many(*packets["_warmup"][name])   # what the tablet heard before the recording started
        pings, seen = (packets.get("_pings", {}).get(name) if method == "synced" else None), 0
        if pings is not None and pk and cm.b is not None:   # exchanges made while the modules were connected before the recording
            seen = int(np.searchsorted(pings[:, 3], pk[0]["arrival"])); cm.measure_link(pings[:seen], jump=True)
        for p in pk:
            ks = p["k"] + np.arange(len(p["tilt"]))
            cm.update(ks[-1], p["arrival"])
            if pings is not None:
                n = int(np.searchsorted(pings[:, 3], p["arrival"]))   # answers that have arrived by now
                if n != seen:
                    seen = n; cm.measure_link(pings[:n])
            if method in ("synced", "map"):
                t_est = cm.time(ks)
            elif method == "once":
                ka, ta = packets["_anchor"][name]; t_est = ta + (ks - ka) / FS_IMU
            else:
                t_est = p["arrival"] - (len(ks) - 1 - np.arange(len(ks))) / FS_IMU
            tt.extend(t_est); gg.extend(p["tilt"]); err.extend(t_est - p["true_t"])
        tracks[name] = (np.array(tt), np.array(gg))
        e = np.array(err) * 1e3
        info[name] = dict(time_error_ms_mean=round(float(e.mean()), 1), time_error_ms_sd=round(float(e.std()), 1),
                          time_error_ms_range=round(float(np.ptp(e)), 1),
                          drift_ppm_est=round(cm.a * FS_IMU * 1e6, 1) if method in ("synced", "map") else None,
                          link_delay_ms_est=round(cm.delay * 1e3, 1) if method == "synced" else None)
    t_end = min(tr[0][-1] for tr in tracks.values())
    t = np.arange(max(tr[0][:PACKET].max() for tr in tracks.values()), t_end - PLAYOUT_S, 1 / frame_hz)   # from the first packet of both
    order = {n: np.argsort(tr[0], kind="stable") for n, tr in tracks.items()}
    g = {n: np.interp(t, tracks[n][0][order[n]], tracks[n][1][order[n]]) for n in tracks}
    info["skew_ms"] = round(info["thigh"]["time_error_ms_mean"] - info["shank"]["time_error_ms_mean"], 1)
    return t, g["thigh"] - g["shank"], info


def flexion_from_modules(flex_deg, fs=1000.0, scenario="seated", seed=0):
    """The goniometer angle sent through the two simulated modules and back: what the device would hand to the
    repetition counter. Same length and time axis as the input."""
    t, k, _ = knee_angle(simulate(flex_deg, fs, scenario, seed=seed))
    return np.interp(np.arange(len(flex_deg)) / fs, t, k)


# ---------------------------------------------------------------- scoring

def score(flex_deg, fs=1000.0, scenario="seated", method="synced", minutes_on=0.0, seed=0, learn_bias=True, lever_m=0.14):
    """Error of the knee angle against the known angle at the time the method says the value belongs to. No shift is
    searched: a method that puts the samples at the wrong time is charged for it."""
    truth_t = np.arange(len(flex_deg)) / fs
    truth = savgol_filter(np.asarray(flex_deg, float), 101, 3)
    t, k, info = knee_angle(simulate(flex_deg, fs, scenario, minutes_on, seed, learn_bias=learn_bias, lever_m=lever_m), method)
    e = (k - np.interp(t, truth_t, truth))[t > 2.0]     # the tilt filter starts from one accelerometer reading
    return dict(rmse_deg=round(float(np.sqrt(np.mean(e ** 2))), 2), mean_deg=round(float(e.mean()), 2),
                sd_deg=round(float(e.std()), 2), max_deg=round(float(np.abs(e).max()), 1),
                skew_ms=info["skew_ms"], thigh=info["thigh"], shank=info["shank"])


def main():
    from . import uci
    from .angle import flexion
    names = [p for p in uci.files("sen") if not os.path.basename(p).startswith("2Nsen")]
    rows = []
    for scenario in ("seated", "both"):
        for method, minutes, bias, lever in (("once", 30, False, 0.14), ("arrival", 30, False, 0.14), ("map", 30, False, 0.14), ("map", 30, True, 0.14),
                                             ("synced", 30, True, 0.14), ("synced", 0, True, 0.14), ("map", 30, True, 0.0), ("synced", 30, True, 0.0)):
            r = [score(flexion(uci.load(p)[:, uci.COLS["ANGLE"]]), uci.FS, scenario, method, minutes, seed=i, learn_bias=bias, lever_m=lever) for i, p in enumerate(names)]
            rows.append(dict(scenario=scenario, method=method, gyro_bias_learned=bias, lever_m=lever, minutes_on=minutes, records=len(r),
                             rmse_deg_median=round(float(np.median([x["rmse_deg"] for x in r])), 2),
                             rmse_deg_worst=max(x["rmse_deg"] for x in r),
                             mean_deg_median=round(float(np.median([x["mean_deg"] for x in r])), 2),
                             sd_deg_median=round(float(np.median([x["sd_deg"] for x in r])), 2),
                             max_deg_median=round(float(np.median([x["max_deg"] for x in r])), 1),
                             max_deg_worst=max(x["max_deg"] for x in r),
                             skew_ms_median=round(float(np.median([abs(x["skew_ms"]) for x in r])), 1),
                             jitter_ms_sd=round(float(np.median([max(x["shank"]["time_error_ms_sd"], x["thigh"]["time_error_ms_sd"]) for x in r])), 1),
                             jitter_ms_range_worst=max(max(x["shank"]["time_error_ms_range"], x["thigh"]["time_error_ms_range"]) for x in r),
                             drift_ppm_est=[round(float(np.median([x[m]["drift_ppm_est"] for x in r])), 1) for m in ("thigh", "shank")] if method in ("synced", "map") else None,
                             time_error_ms=[round(float(np.median([x[m]["time_error_ms_mean"] for x in r])), 1) for m in ("thigh", "shank")]))
            print(rows[-1])
    out = os.path.join(os.path.dirname(__file__), "..", "results", "imu_sync.json")
    json.dump(dict(links=LINKS, playout_s=PLAYOUT_S, rows=rows), open(out, "w"), indent=1)
    print("wrote", os.path.normpath(out))


if __name__ == "__main__":
    main()
