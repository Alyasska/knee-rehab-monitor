"""Simulation tests of the motor driver. Run: python tests/test_driver.py"""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exo"))
from motor_driver import MotorDriver, MODE_FAULT, MODE_IDLE


def make(start=0.0):
    d = MotorDriver(simulate=True, sim_start_deg=start)
    d.on_log = lambda m: None
    log = []
    d.on_state_update = log.append
    assert d.connect()
    return d, log


def test_position_reaches_and_holds():
    d, log = make()
    d.speed_deg_s = 60
    d.move_to_angle(60)
    time.sleep(1.8)
    s = d.get_state()
    assert abs(s.angle_deg - 60) < 1.0, s.angle_deg
    assert d.mode == "position"
    d.disconnect()


def test_target_is_clamped_to_range():
    d, log = make(start=100)
    d.speed_deg_s = 60
    d.move_to_angle(400)
    time.sleep(1.2)
    assert max(s.angle_deg for s in log) <= 115.5
    d.disconnect()


def test_velocity_stops_at_limit():
    d, log = make(start=100)
    d.run_velocity(60)
    time.sleep(1.5)
    assert max(s.angle_deg for s in log) <= 116.0
    assert abs(d.get_state().velocity_deg_s) < 2.0
    d.disconnect()


def test_sinusoid_tracks_and_stays_in_range():
    d, log = make(start=45)
    done = []
    d.run_sinusoidal(amp_deg=80, freq_hz=0.2, duration_s=4.0, center_deg=45,
                     done_callback=lambda: done.append(1))
    time.sleep(5.6)
    ang = [s.angle_deg for s in log]
    err = max(abs(s.angle_deg - s.target_deg) for s in log)
    assert min(ang) >= -0.5 and max(ang) <= 115.5, (min(ang), max(ang))
    assert max(ang) - min(ang) > 60, "amplitude was not reached"
    assert err < 4.0, err
    assert done and d.mode == MODE_IDLE
    d.disconnect()


def test_const_velocity_cycle():
    d, log = make(start=30)
    d.run_const_velocity_cycle(10, 60, 50, 3.0)
    time.sleep(3.5)
    ang = [s.angle_deg for s in log]
    assert min(ang) > 7 and max(ang) < 63, (min(ang), max(ang))
    assert min(ang) < 14 and max(ang) > 55
    d.disconnect()


def test_out_of_range_latches_fault():
    d, log = make(start=140)          # joint starts beyond the limit
    d.move_to_angle(50)
    time.sleep(0.3)
    assert d.mode == MODE_FAULT and d.get_state().fault
    d.stop()
    assert d.mode == MODE_IDLE
    d.disconnect()


def test_watchdog_stops_motor_when_loop_dies():
    d, log = make()
    d.run_velocity(30)
    time.sleep(0.3)
    d._running = False                # the control loop dies, nothing feeds the watchdog
    time.sleep(1.0)
    ax = d._ax
    a1 = ax.encoder.pos_estimate
    time.sleep(0.3)
    assert ax.error & 0x800
    assert abs(ax.encoder.pos_estimate - a1) < 0.02
    d.disconnect()


if __name__ == "__main__":
    ok = True
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn(); print("PASS", name)
            except AssertionError as e:
                ok = False; print("FAIL", name, e)
    sys.exit(0 if ok else 1)
