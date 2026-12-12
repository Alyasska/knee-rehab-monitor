"""
AK80-64 / ODrive v3.6 driver for the knee rehabilitation orthosis.

One control loop (100 Hz) runs every motion mode, on hardware and in simulation.
In simulation the ODrive is replaced by SimODrive, which exposes the same
attributes, so the control and safety code below is the code that is tested.

Safety rules enforced in every mode:
  * the reference never leaves [angle_min_deg, angle_max_deg];
  * speed towards a limit is capped in proportion to the distance left,
    so the joint arrives at a limit with zero speed;
  * leaving the range by more than LIMIT_MARGIN_DEG, or any ODrive error
    while moving, stops the motor and latches a fault;
  * the ODrive watchdog is fed from the loop, so a hung PC stops the motor.
"""

import csv
import threading
import time
from typing import Callable, Optional

import numpy as np

try:
    import odrive
    ODRIVE_AVAILABLE = True
except ImportError:
    odrive = None
    ODRIVE_AVAILABLE = False

# ODrive enums (values from odrive.enums, firmware 0.5.x)
AXIS_STATE_IDLE = 1
AXIS_STATE_FULL_CALIBRATION_SEQUENCE = 3
AXIS_STATE_CLOSED_LOOP_CONTROL = 8
CONTROL_MODE_VELOCITY_CONTROL = 2
INPUT_MODE_PASSTHROUGH = 1

MODE_IDLE = "idle"
MODE_VELOCITY = "velocity"
MODE_POSITION = "position"
MODE_SINUSOIDAL = "sinusoidal"
MODE_CONST_VEL = "const_vel"
MODE_FAULT = "fault"

ANGLE_MIN_DEG = 0.0
ANGLE_MAX_DEG = 115.0
LIMIT_MARGIN_DEG = 5.0     # overshoot beyond a limit that latches a fault
LIMIT_BRAKE_GAIN = 8.0     # 1/s: allowed speed towards a limit per degree of distance
LOOP_HZ = 100.0
STATE_HZ = 20.0


class MotorState:
    __slots__ = (
        "t", "angle_deg", "velocity_deg_s", "target_deg",
        "axis_error", "motor_error", "encoder_error",
        "axis_state", "is_connected",
        "bus_voltage", "motor_current_q", "fault",
    )

    def __init__(self):
        self.t = 0.0
        self.angle_deg = 0.0
        self.velocity_deg_s = 0.0
        self.target_deg = 0.0
        self.axis_error = 0
        self.motor_error = 0
        self.encoder_error = 0
        self.axis_state = 0
        self.is_connected = False
        self.bus_voltage = 0.0
        self.motor_current_q = 0.0
        self.fault = ""

    def copy(self) -> "MotorState":
        s = MotorState()
        for k in self.__slots__:
            setattr(s, k, getattr(self, k))
        return s


# ---------------------------------------------------------------------------
# Simulated ODrive: same attribute names as the real one
# ---------------------------------------------------------------------------

class _NS:
    """Plain attribute bag."""
    def __init__(self, **kw):
        self.__dict__.update(kw)


class SimAxis:
    """
    Velocity-controlled motor with a first-order response.
    Positions and velocities are in motor turns, as on the ODrive.
    The shank is modelled as a pendulum, so Iq follows the gravity torque.
    """
    TAU_S = 0.04           # velocity response time constant
    KT_NM_PER_A = 0.136    # AK80-64 torque constant at the motor [datasheet value to verify]

    def __init__(self, gear_ratio: float, start_deg: float = 0.0):
        self._gear = gear_ratio
        self._lock = threading.Lock()
        self._pos = start_deg * gear_ratio / 360.0
        self._vel = 0.0
        self._t = time.monotonic()
        self._last_feed = time.monotonic()
        self.error = 0
        self.current_state = AXIS_STATE_IDLE
        self._requested = AXIS_STATE_IDLE
        self.config = _NS(enable_watchdog=False, watchdog_timeout=0.5)
        self.controller = _NS(
            input_vel=0.0,
            config=_NS(vel_limit=12.0, vel_gain=1.0, vel_integrator_gain=0.1,
                       control_mode=CONTROL_MODE_VELOCITY_CONTROL,
                       input_mode=INPUT_MODE_PASSTHROUGH),
        )
        self.motor = _NS(error=0, config=_NS(current_lim=20.0),
                         current_control=_NS(Iq_measured=0.0))
        self.encoder = _SimEncoder(self)

    @property
    def requested_state(self):
        return self._requested

    @requested_state.setter
    def requested_state(self, value):
        self._advance()
        self._requested = value
        if value == AXIS_STATE_FULL_CALIBRATION_SEQUENCE:
            self.current_state = value
            threading.Timer(1.0, self._end_calibration).start()
        else:
            self.current_state = value
            self._last_feed = time.monotonic()

    def _end_calibration(self):
        self.current_state = AXIS_STATE_IDLE

    def watchdog_feed(self):
        self._last_feed = time.monotonic()

    def _advance(self):
        with self._lock:
            now = time.monotonic()
            dt = now - self._t
            self._t = now
            closed = self.current_state == AXIS_STATE_CLOSED_LOOP_CONTROL
            if closed and self.config.enable_watchdog and \
                    now - self._last_feed > self.config.watchdog_timeout:
                self.error |= 0x800                  # AXIS_ERROR_WATCHDOG_TIMER_EXPIRED
                self.current_state = AXIS_STATE_IDLE
                closed = False
            lim = self.controller.config.vel_limit
            cmd = float(np.clip(self.controller.input_vel, -lim, lim)) if closed else 0.0
            # integrate in small steps so a late call stays stable
            n = max(1, int(dt / 0.002))
            h = dt / n
            for _ in range(n):
                self._vel += (cmd - self._vel) * min(1.0, h / self.TAU_S)
                self._pos += self._vel * h
            # gravity torque of shank + foot, 75 kg subject (slide 4 of the project deck)
            angle = np.radians(self._pos * 360.0 / self._gear)
            torque_out = 0.06 * 75.0 * 9.81 * 0.25 * np.cos(angle) if closed else 0.0
            self.motor.current_control.Iq_measured = torque_out / self._gear / self.KT_NM_PER_A


class _SimEncoder:
    def __init__(self, axis: SimAxis):
        self._axis = axis
        self.error = 0

    @property
    def pos_estimate(self):
        self._axis._advance()
        return self._axis._pos

    @property
    def vel_estimate(self):
        self._axis._advance()
        return self._axis._vel


class SimODrive:
    def __init__(self, gear_ratio: float, start_deg: float = 0.0):
        self.axis0 = SimAxis(gear_ratio, start_deg)
        self.axis1 = SimAxis(gear_ratio, start_deg)
        self.vbus_voltage = 24.0

    def clear_errors(self):
        for ax in (self.axis0, self.axis1):
            ax.error = 0
            ax.motor.error = 0
            ax.encoder.error = 0


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

class MotorDriver:
    """
    Usage:
        drv = MotorDriver(simulate=True)
        drv.connect(); drv.calibrate()
        drv.run_sinusoidal(amp_deg=40, freq_hz=0.2, duration_s=20, center_deg=45)
        drv.stop(); drv.disconnect()
    """

    def __init__(self, axis_index: int = 0, gear_ratio: float = 64.0,
                 simulate: bool = False, sim_start_deg: float = 0.0):
        self.axis_index = axis_index
        self.gear_ratio = gear_ratio
        self.simulate = simulate
        self.sim_start_deg = sim_start_deg

        # limits, changeable before a motion command
        self.angle_min_deg = ANGLE_MIN_DEG
        self.angle_max_deg = ANGLE_MAX_DEG
        self.speed_deg_s = 45.0        # speed cap for position and constant-speed moves
        self.current_lim = 20.0        # A, sets the torque ceiling on the ODrive
        self.vel_limit_motor = 12.0    # motor turns/s, hard cap (67.5 deg/s at 64:1)
        self.vel_kp = 1.0
        self.vel_ki = 0.1
        self.pos_kp = 5.0              # 1/s: deg/s of correction per degree of error
        self.watchdog_s: Optional[float] = 0.5

        self.on_state_update: Optional[Callable[[MotorState], None]] = None
        self.on_log: Optional[Callable[[str], None]] = None

        self._odrv = None
        self._ax = None
        self._lock = threading.Lock()
        self._state = MotorState()
        self._mode = MODE_IDLE
        self._traj: Optional[Callable[[float], tuple]] = None   # t -> (q_ref, dq_ref, finished)
        self._traj_t0 = 0.0
        self._done_cb: Optional[Callable[[], None]] = None
        self._q_ref = 0.0
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._csv = None
        self._csv_file = None

    # -- read-only ----------------------------------------------------------

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_connected(self) -> bool:
        return self._state.is_connected

    @property
    def _sim(self) -> bool:
        return self.simulate or not ODRIVE_AVAILABLE

    def get_state(self) -> MotorState:
        with self._lock:
            return self._state.copy()

    # -- connection ---------------------------------------------------------

    def connect(self, timeout: float = 10.0) -> bool:
        try:
            if self._sim:
                self._log("Running in SIMULATION mode (no hardware).")
                self._odrv = SimODrive(self.gear_ratio, self.sim_start_deg)
            else:
                self._log("Searching for ODrive (USB/serial)...")
                self._odrv = odrive.find_any(timeout=timeout)
            self._ax = self._odrv.axis0 if self.axis_index == 0 else self._odrv.axis1
            self._odrv.clear_errors()
        except Exception as exc:
            self._log(f"Connection failed: {exc}")
            self._odrv = self._ax = None
            return False
        with self._lock:
            self._state = MotorState()
            self._state.is_connected = True
        self._mode = MODE_IDLE
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._log("Connected.")
        return True

    def disconnect(self):
        self.stop()
        self._running = False
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.0)
        self.stop_recording()
        with self._lock:
            self._state.is_connected = False
        self._odrv = self._ax = None
        self._log("Disconnected.")

    # -- calibration --------------------------------------------------------

    def calibrate(self, done_callback: Optional[Callable[[bool], None]] = None):
        """Full ODrive calibration in a background thread."""
        def _run():
            ok = False
            try:
                self.stop()
                ax = self._ax
                ax.requested_state = AXIS_STATE_FULL_CALIBRATION_SEQUENCE
                t0 = time.monotonic()
                while ax.current_state == AXIS_STATE_IDLE and time.monotonic() - t0 < 5.0:
                    time.sleep(0.05)
                if ax.current_state == AXIS_STATE_IDLE:
                    self._log("Calibration did not start: check motor and encoder wiring.")
                else:
                    self._log("Calibrating: do not touch the motor...")
                    t1 = time.monotonic()
                    while ax.current_state != AXIS_STATE_IDLE and time.monotonic() - t1 < 60.0:
                        time.sleep(0.1)
                    if ax.current_state != AXIS_STATE_IDLE:
                        self._log("Calibration timed out (> 60 s).")
                    else:
                        ok = ax.error == 0 and ax.motor.error == 0 and ax.encoder.error == 0
                        self._log(f"Calibration {'SUCCESS' if ok else 'FAILED'}: "
                                  f"axis={ax.error:#x} motor={ax.motor.error:#x} "
                                  f"enc={ax.encoder.error:#x}")
            except Exception as exc:
                self._log(f"Calibration exception: {exc}")
            if done_callback:
                done_callback(ok)
        threading.Thread(target=_run, daemon=True).start()

    # -- motion commands ----------------------------------------------------

    def stop(self):
        """Stop and idle. Safe from any thread. Also clears a latched fault."""
        with self._lock:
            self._traj = None
            self._done_cb = None
            self._mode = MODE_IDLE
            self._state.fault = ""
        self._idle_hw()

    def run_velocity(self, vel_deg_s: float):
        """Constant velocity until a range limit, then hold there."""
        q0 = self._angle_now()
        lo, hi = self.angle_min_deg, self.angle_max_deg
        v = float(np.clip(vel_deg_s, -self._max_speed(), self._max_speed()))

        def traj(t):
            q = float(np.clip(q0 + v * t, lo, hi))
            moving = lo < q < hi
            return q, (v if moving else 0.0), False
        self._start(MODE_VELOCITY, traj, None)
        self._log(f"Velocity = {v:+.1f} deg/s")

    def move_to_angle(self, target_deg: float):
        """Ramp to the target at speed_deg_s and hold it."""
        lo, hi = self.angle_min_deg, self.angle_max_deg
        target = float(np.clip(target_deg, lo, hi))
        q0 = float(np.clip(self._angle_now(), lo, hi))
        speed = max(1.0, min(self.speed_deg_s, self._max_speed()))
        t_move = abs(target - q0) / speed
        sign = np.sign(target - q0)

        def traj(t):
            if t >= t_move:
                return target, 0.0, False          # hold
            return q0 + sign * speed * t, sign * speed, False
        self._start(MODE_POSITION, traj, None)
        self._log(f"Moving to {target:.1f} deg at {speed:.0f} deg/s")

    def run_sinusoidal(self, amp_deg: float = 50.0, freq_hz: float = 0.3,
                       duration_s: float = 30.0, dt: float = 0.01,
                       center_deg: Optional[float] = None,
                       done_callback: Optional[Callable[[], None]] = None):
        """
        Sinusoidal flexion/extension around center_deg (default: current angle).
        Amplitude ramps up over the first second and down over the last one,
        and the duration is rounded up to whole periods: the motor starts and
        ends at rest in the center.
        Center and amplitude are reduced, if needed, to stay inside the range.
        `dt` is kept for compatibility; the loop rate is fixed at LOOP_HZ.
        """
        lo, hi = self.angle_min_deg, self.angle_max_deg
        center = self._angle_now() if center_deg is None else center_deg
        center = float(np.clip(center, lo, hi))
        amp = float(min(abs(amp_deg), center - lo, hi - center))
        w = 2.0 * np.pi * freq_hz
        peak = amp * w
        if peak > self._max_speed():
            amp *= self._max_speed() / peak
            self._log(f"Amplitude reduced to {amp:.1f} deg to respect the speed cap.")
        # whole number of periods, so the motion ends at the center
        t_end = max(1, int(np.ceil(duration_s * freq_hz - 1e-9))) / freq_hz
        ramp = min(1.0, t_end / 2.0)

        def traj(t):
            if t >= t_end:
                return center, 0.0, True
            g_in, g_out = t / ramp, (t_end - t) / ramp
            g = min(1.0, g_in, g_out)
            dg = 1.0 / ramp if g_in < 1.0 else (-1.0 / ramp if g_out < 1.0 else 0.0)
            q = center + g * amp * np.sin(w * t)
            dq = g * amp * w * np.cos(w * t) + dg * amp * np.sin(w * t)
            return q, dq, False
        self._start(MODE_SINUSOIDAL, traj, done_callback)
        self._log(f"Sinusoidal center={center:.1f} amp={amp:.1f} deg "
                  f"f={freq_hz:.2f} Hz T={duration_s:.0f} s")

    def run_const_velocity_cycle(self, min_deg: float, max_deg: float,
                                 speed_deg_s: float, duration_s: float,
                                 done_callback: Optional[Callable[[], None]] = None):
        """Triangle wave between min_deg and max_deg at constant speed."""
        lo = float(np.clip(min_deg, self.angle_min_deg, self.angle_max_deg))
        hi = float(np.clip(max_deg, self.angle_min_deg, self.angle_max_deg))
        speed = max(1.0, min(abs(speed_deg_s), self._max_speed()))
        span = hi - lo
        if span <= 0:
            self._log("Cycle range is empty.")
            return
        q0 = float(np.clip(self._angle_now(), lo, hi))
        t_in = (q0 - lo) / speed                 # first go to lo, then cycle
        half = span / speed

        def traj(t):
            finished = t >= duration_s
            t = min(t, duration_s)
            if t < t_in:
                q, dq = q0 - speed * t, -speed
            else:
                k, r = divmod(t - t_in, half)
                q, dq = (lo + speed * r, speed) if int(k) % 2 == 0 else (hi - speed * r, -speed)
            return q, (0.0 if finished else dq), finished
        self._start(MODE_CONST_VEL, traj, done_callback)
        self._log(f"Constant-speed cycle {lo:.0f}-{hi:.0f} deg at {speed:.0f} deg/s "
                  f"T={duration_s:.0f} s")

    # -- recording ----------------------------------------------------------

    def start_recording(self, path: str):
        """Write t, mode, reference, angle, velocity, Iq to a CSV file at LOOP_HZ."""
        self.stop_recording()
        self._csv_file = open(path, "w", newline="")
        self._csv = csv.writer(self._csv_file)
        self._csv.writerow(["t_s", "mode", "q_ref_deg", "q_deg", "vel_deg_s", "iq_a"])

    def stop_recording(self):
        f, self._csv, self._csv_file = self._csv_file, None, None
        if f:
            f.close()

    # -- internals ----------------------------------------------------------

    def _log(self, msg: str):
        (self.on_log or print)(msg)

    def _max_speed(self) -> float:
        return self.vel_limit_motor * 360.0 / self.gear_ratio

    def _angle_now(self) -> float:
        return self._ax.encoder.pos_estimate * 360.0 / self.gear_ratio

    def _start(self, mode: str, traj, done_cb):
        if self._ax is None:
            self._log("Not connected.")
            return
        if not self._enter_closed_loop():
            return
        with self._lock:
            self._state.fault = ""
            self._traj = traj
            self._traj_t0 = time.monotonic()
            self._done_cb = done_cb
            self._mode = mode

    def _enter_closed_loop(self) -> bool:
        ax = self._ax
        try:
            if ax.current_state == AXIS_STATE_CLOSED_LOOP_CONTROL:
                return True
            ax.controller.input_vel = 0.0
            ax.controller.config.vel_limit = self.vel_limit_motor
            ax.controller.config.vel_gain = self.vel_kp
            ax.controller.config.vel_integrator_gain = self.vel_ki
            ax.controller.config.control_mode = CONTROL_MODE_VELOCITY_CONTROL
            ax.controller.config.input_mode = INPUT_MODE_PASSTHROUGH
            ax.motor.config.current_lim = self.current_lim
            if self.watchdog_s:
                try:
                    ax.config.watchdog_timeout = self.watchdog_s
                    ax.watchdog_feed()
                    ax.config.enable_watchdog = True
                except Exception as exc:
                    self._log(f"Watchdog not available: {exc}")
            ax.requested_state = AXIS_STATE_CLOSED_LOOP_CONTROL
            t0 = time.monotonic()
            while ax.current_state != AXIS_STATE_CLOSED_LOOP_CONTROL and \
                    time.monotonic() - t0 < 0.5:
                self._feed()
                time.sleep(0.02)
            if ax.current_state != AXIS_STATE_CLOSED_LOOP_CONTROL:
                self._log(f"Failed to enter closed loop: axis={ax.error:#x} "
                          f"motor={ax.motor.error:#x} enc={ax.encoder.error:#x}")
                return False
            return True
        except Exception as exc:
            self._log(f"enter_closed_loop error: {exc}")
            return False

    def _idle_hw(self):
        ax = self._ax
        if ax is None:
            return
        try:
            ax.controller.input_vel = 0.0
            ax.requested_state = AXIS_STATE_IDLE
            try:
                ax.config.enable_watchdog = False
            except Exception:
                pass
        except Exception as exc:
            self._log(f"Idle command failed: {exc}")

    def _feed(self):
        try:
            self._ax.watchdog_feed()
        except Exception:
            pass

    def _fault(self, reason: str):
        with self._lock:
            self._traj = None
            self._done_cb = None
            self._mode = MODE_FAULT
            self._state.fault = reason
        self._idle_hw()
        self._log(f"FAULT: {reason}. Motor idled. Press STOP to clear.")

    def _loop(self):
        period = 1.0 / LOOP_HZ
        state_every = max(1, int(LOOP_HZ / STATE_HZ))
        t_start = time.monotonic()
        next_t = t_start
        n = 0
        while self._running:
            ax = self._ax
            if ax is None:
                break
            try:
                q = ax.encoder.pos_estimate * 360.0 / self.gear_ratio
                dq = ax.encoder.vel_estimate * 360.0 / self.gear_ratio
                with self._lock:
                    traj, t0, mode = self._traj, self._traj_t0, self._mode
                active = traj is not None
                done_cb = None
                if active:
                    errs = (int(ax.error), int(ax.motor.error), int(ax.encoder.error))
                    if any(errs):
                        self._fault("ODrive error axis={:#x} motor={:#x} enc={:#x}".format(*errs))
                    elif not (self.angle_min_deg - LIMIT_MARGIN_DEG <= q
                              <= self.angle_max_deg + LIMIT_MARGIN_DEG):
                        self._fault(f"angle {q:.1f} deg outside the allowed range")
                    else:
                        q_ref, dq_ref, finished = traj(time.monotonic() - t0)
                        q_ref = float(np.clip(q_ref, self.angle_min_deg, self.angle_max_deg))
                        cmd = dq_ref + self.pos_kp * (q_ref - q)
                        # braking envelope: the closer to a limit, the slower
                        # the joint may move towards it; zero at the limit
                        cmd = min(cmd, LIMIT_BRAKE_GAIN * max(0.0, self.angle_max_deg - q))
                        cmd = max(cmd, -LIMIT_BRAKE_GAIN * max(0.0, q - self.angle_min_deg))
                        cmd = float(np.clip(cmd, -self._max_speed(), self._max_speed()))
                        ax.controller.input_vel = cmd * self.gear_ratio / 360.0
                        self._q_ref = q_ref
                        self._feed()
                        if finished:
                            with self._lock:
                                done_cb, self._done_cb = self._done_cb, None
                                self._traj = None
                                self._mode = MODE_IDLE
                            self._idle_hw()
                else:
                    self._q_ref = q
                now = time.monotonic() - t_start
                with self._lock:
                    s = self._state
                    s.t, s.angle_deg, s.velocity_deg_s, s.target_deg = now, q, dq, self._q_ref
                    if n % state_every == 0:
                        s.axis_error = int(ax.error)
                        s.motor_error = int(ax.motor.error)
                        s.encoder_error = int(ax.encoder.error)
                        s.axis_state = int(ax.current_state)
                        s.bus_voltage = float(self._odrv.vbus_voltage)
                        s.motor_current_q = float(ax.motor.current_control.Iq_measured)
                    snap = s.copy() if n % state_every == 0 else None
                    if self._csv:
                        self._csv.writerow([f"{now:.3f}", self._mode, f"{self._q_ref:.2f}",
                                            f"{q:.2f}", f"{dq:.2f}",
                                            f"{s.motor_current_q:.3f}"])
                if snap is not None and self.on_state_update:
                    self.on_state_update(snap)
                if done_cb:
                    done_cb()
            except Exception as exc:
                self._fault(f"control loop exception: {exc}")
            n += 1
            next_t += period
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.monotonic()      # fell behind: do not try to catch up
