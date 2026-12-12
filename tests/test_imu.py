"""Tests of the two-module time alignment and knee angle (monitor/imu.py). No data files needed.
    python tests/test_imu.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from monitor import imu

FS = 1000.0


def exercise(seconds=60.0):
    """Known knee angle: leg hanging at 85 degrees, a slow extension to 15 degrees every 8 s."""
    t = np.arange(0, seconds, 1 / FS)
    return 85 - 70 * np.clip(np.sin(2 * np.pi * t / 8.0) * 1.6, 0, 1) ** 2


def stream(seconds, ppm, base=0.012, seed=1, k0=0, t0=40.0):
    """(k_last, arrival, true time) of every packet of one module with a known clock."""
    rng = np.random.default_rng(seed)
    rate = imu.FS_IMU * (1 + ppm * 1e-6)
    for k in range(k0, k0 + int(seconds * rate), imu.PACKET):
        true_t = t0 + (k - k0) / rate
        yield k, true_t + base + rng.uniform(0, 0.03) + (0.03 if rng.random() < 0.1 else 0), true_t


def test_clock_map_recovers_offset_and_drift():
    """Ten minutes of packets with a known clock: drift within 8 ppm, jitter gone, offset = the link's shortest delay."""
    cm, err = imu.ClockMap(), []
    for k, arrival, true_t in stream(600, ppm=60):
        cm.update(k, arrival)
        if true_t > 40 + 300:
            err.append(cm.time(k) - true_t)
    err = np.array(err) * 1e3
    ppm = cm.a * imu.FS_IMU * 1e6
    assert abs(ppm + 60) < 8, f"drift estimate {ppm:.1f} ppm, true -60"
    assert err.std() < 0.5 and np.ptp(err) < 3.0, f"jitter left: sd {err.std():.2f} ms, range {np.ptp(err):.1f} ms"
    assert 12 - 0.5 < err.mean() < 12 + 2.5, f"offset {err.mean():.1f} ms, link minimum 12"


def test_clock_map_is_usable_from_the_first_seconds():
    """Before there is enough data for the drift, the offset alone must already hold the error within a few ms,
    and the mapped time must not jump when a new window opens."""
    cm, err = imu.ClockMap(), []
    for k, arrival, true_t in stream(50, ppm=-40, seed=4):
        cm.update(k, arrival)
        if true_t > 40 + 3:
            err.append(cm.time(k) - true_t)
    err = np.array(err) * 1e3
    assert cm.a == 0.0, "no slope may be fitted on 50 s of data"
    assert np.ptp(err) < 6.0, f"mapped time wanders by {np.ptp(err):.1f} ms"
    assert np.abs(np.diff(err)).max() < 4.0, f"step of {np.abs(np.diff(err)).max():.1f} ms between packets"


def test_clock_map_survives_a_counter_restart():
    """Module reboots: the counter starts again from a small number. The map must relearn, not stay wrong."""
    cm, err = imu.ClockMap(), []
    for k, arrival, true_t in stream(200, ppm=20, seed=2):
        cm.update(k, arrival)
    for k, arrival, true_t in stream(60, ppm=20, seed=3, k0=17, t0=40.0 + 205.0):
        cm.update(k, arrival)
        if true_t > 40 + 205 + 5:
            err.append(cm.time(k) - true_t)
    err = np.array(err) * 1e3
    assert np.abs(err).max() < 25, f"after restart the time is off by {np.abs(err).max():.0f} ms"


def test_synced_removes_what_arrival_times_cannot():
    """Same packets, two ways of timing them. Only the map removes the radio jitter; a 'synced' that quietly fell
    back to arrival times would fail here."""
    pk = imu.simulate(exercise(), FS, "both", minutes_on=30, seed=5)
    _, _, a = imu.knee_angle(pk, "arrival")
    _, _, s = imu.knee_angle(pk, "synced")
    for m in ("thigh", "shank"):
        assert a[m]["time_error_ms_sd"] > 8 and s[m]["time_error_ms_sd"] < 1.0, (m, a[m], s[m])
        true_ppm = imu.LINKS[m]["drift_ppm"]
        assert abs(s[m]["drift_ppm_est"] + true_ppm) < 8, (m, s[m]["drift_ppm_est"], true_ppm)


def test_knee_angle_matches_known_angle():
    """Both scenarios, lost packets, clocks 30 minutes apart, no time shift allowed in the scoring:
    the mapped angle is within 1.5 degrees RMS, and clearly better than clocks set once or arrival times."""
    flex = exercise()
    for scenario in ("seated", "both"):
        r = {m: imu.score(flex, FS, scenario, m, minutes_on=30) for m in ("synced", "arrival", "once")}
        assert r["synced"]["rmse_deg"] < 1.5, (scenario, r["synced"])
        assert r["synced"]["sd_deg"] < 0.8 * r["arrival"]["sd_deg"], (scenario, r["synced"]["sd_deg"], r["arrival"]["sd_deg"])
        assert r["synced"]["sd_deg"] < 0.5 * r["once"]["sd_deg"], (scenario, r["synced"]["sd_deg"], r["once"]["sd_deg"])


def test_survives_a_gap():
    """Half a second of packets lost on the shank link, in the middle of a movement: scored over the gap itself.
    The module kept computing its tilt, so the angle is right again with the first packet after the gap."""
    flex = exercise(40.0)
    pk = imu.simulate(flex, FS, "seated", seed=3)
    pk["shank"] = [p for p in pk["shank"] if not 17.0 < p["true_t"][0] < 17.5]
    t, k, _ = imu.knee_angle(pk)
    truth = np.interp(t, np.arange(len(flex)) / FS, flex)
    after = (t > 17.6) & (t < 19.0)
    assert np.abs(k - truth)[after].max() < 3.0, np.abs(k - truth)[after].max()
    inside = (t > 17.0) & (t < 17.5)
    assert np.abs(k - truth)[inside].max() < 12.0, np.abs(k - truth)[inside].max()   # straight line across the hole


def test_gyro_bias_is_learned_at_rest_and_applied():
    """Six seconds without movement, gyro bias 0.8 deg/s: found to within 0.15, and the tilt no longer carries the
    0.4 deg offset an uncorrected bias gives. Then two kinds of movement must leave the estimate alone: fast
    (40 deg/s) and slow (1 deg/s, which a gyro-based test of 'still' would take for bias)."""
    rng = np.random.default_rng(0)
    f, g, fs = imu.Tilt(), 9.81, imu.FS_IMU
    meas = lambda a, w: (w + 0.8 + rng.normal(0, 0.07), g * np.sin(a) + rng.normal(0, 0.02), g * np.cos(a) + rng.normal(0, 0.02))
    for k in range(int(6 * fs)):
        out = f.step(k, *meas(0.3, 0.0))
    assert abs(f.bias - 0.8) < 0.15, f.bias
    assert abs(out - np.degrees(0.3)) < 0.15, out - np.degrees(0.3)
    b0 = f.bias
    for k in range(int(6 * fs), int(8 * fs)):
        f.step(k, *meas(0.3 + np.radians(40) * (k / fs - 6), 40.0))
    assert f.bias == b0, (b0, f.bias)
    f, k0 = imu.Tilt(), 0
    for k in range(int(4 * fs)):
        f.step(k, *meas(0.3, 0.0))
    b0 = f.bias
    for k in range(int(4 * fs), int(12 * fs)):
        f.step(k, *meas(0.3 + np.radians(1.0) * (k / fs - 4), 1.0))
    assert abs(f.bias - b0) < 0.25, (b0, f.bias)


def pings_for(t1, rate, t0, k0, rng, up=0.012, down=0.004):
    t2 = t1 + down + rng.uniform(0, 0.03, len(t1)); t3 = t2 + 0.002; t4 = t3 + up + rng.uniform(0, 0.03, len(t1))
    return np.c_[t1, k0 + (t2 - t0) * rate, k0 + (t3 - t0) * rate, t4]


def test_link_delay_is_measured():
    """Uplink never faster than 12 ms, downlink never faster than 4 ms: arrival times alone leave the map 12 ms late.
    With the clock exchanges what is left must be half the difference of the two directions, 4 ms, within 1.5."""
    rng = np.random.default_rng(7)
    cm, last = imu.ClockMap(), None
    for k, arrival, true_t in stream(120, ppm=25, seed=6):
        cm.update(k, arrival); last = (k, true_t)
    before = (cm.time(last[0]) - last[1]) * 1e3
    cm.measure_link(pings_for(np.arange(41.0, 158.0, 2.0), imu.FS_IMU * (1 + 25e-6), 40.0, 0, rng), jump=True)
    after = (cm.time(last[0]) - last[1]) * 1e3
    assert 11 < before < 15, before
    assert abs(after - 4.0) < 1.5, after


def test_link_delay_does_not_step_the_time_axis():
    """Live from the first packet: the delay estimate comes in gradually. Between two packets the mapped time may
    not move by more than 1.5 ms beyond the packet spacing, and a restart of the module must void the old exchanges."""
    rng = np.random.default_rng(8)
    rate = imu.FS_IMU * (1 + 25e-6)
    P = pings_for(np.arange(40.5, 150.0, 2.0), rate, 40.0, 0, rng)
    cm, err = imu.ClockMap(), []
    for k, arrival, true_t in stream(110, ppm=25, seed=9):
        cm.update(k, arrival); cm.measure_link(P[P[:, 3] <= arrival])
        if true_t > 40 + 3:                             # after the first windows of the map itself
            err.append((cm.time(k) - true_t) * 1e3)
    err = np.array(err)
    assert np.abs(np.diff(err)).max() < 1.5, np.abs(np.diff(err)).max()
    assert abs(err[-200:].mean() - 4.0) < 2.0, err[-200:].mean()
    # the module restarts at tablet time 155 s: counter from 17 again
    P2 = np.vstack([P, pings_for(np.arange(156.0, 216.0, 2.0), rate, 155.0, 17, rng)])
    err = []
    for k, arrival, true_t in stream(60, ppm=25, seed=10, k0=17, t0=155.0):
        cm.update(k, arrival); cm.measure_link(P2[P2[:, 3] <= arrival])
        if true_t > 160:
            err.append((cm.time(k) - true_t) * 1e3)
    assert np.abs(err).max() < 25, np.abs(err).max()
    assert abs(np.mean(err[-100:]) - 4.0) < 4.0, np.mean(err[-100:])   # under the 12 ms of the uncorrected map; the drift is not fitted yet


def test_clock_map_ignores_stalls_and_repeats():
    """A 3 s stall of the link (packets queued, then delivered late) and a packet delivered twice must not restart
    the map or bend the line."""
    cm, err, n = imu.ClockMap(), [], 0
    for k, arrival, true_t in stream(400, ppm=35, seed=11):
        if 200 < true_t - 40 < 203:
            arrival = max(arrival, 40 + 203.05 + n * 1e-4); n += 1
        cm.update(k, arrival)
        if k % 500 == 0:
            cm.update(k, arrival + 0.001)               # the same packet once more
        if true_t - 40 > 205:
            err.append((cm.time(k) - true_t) * 1e3)
    ppm = cm.a * imu.FS_IMU * 1e6
    assert abs(ppm + 35) < 8, ppm
    assert 11 < np.mean(err) < 15 and np.ptp(err) < 3, (np.mean(err), np.ptp(err))


def test_synced_uses_the_measured_link_delay():
    """Through knee_angle: after 30 minutes of connection the delay found for each link lies between the mean of its
    shortest up and down delays and the uplink delay plus 1 ms, and the absolute time error is under 5 ms (against
    9 and 16 without)."""
    pk = imu.simulate(exercise(), FS, "both", minutes_on=30, seed=5)
    _, _, s = imu.knee_angle(pk, "synced")
    _, _, m = imu.knee_angle(pk, "map")
    for name, L in imu.LINKS.items():
        assert (L["base_ms"] + L["down_ms"]) / 2 - 1 < s[name]["link_delay_ms_est"] < L["base_ms"] + 1.5, (name, s[name])
        assert abs(s[name]["time_error_ms_mean"]) < 5 < m[name]["time_error_ms_mean"], (name, s[name], m[name])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok  ", name)
