"""
AK80-64 / ODrive motor driver for knee rehabilitation orthosis.
Falls back to simulation mode if the odrive library is not installed.
"""

import time
import threading
import numpy as np
from typing import Optional, Callable

try:
    import odrive
    from odrive.enums import (
        AXIS_STATE_IDLE,
        AXIS_STATE_FULL_CALIBRATION_SEQUENCE,
        AXIS_STATE_CLOSED_LOOP_CONTROL,
        CONTROL_MODE_VELOCITY_CONTROL,
        INPUT_MODE_PASSTHROUGH,
    )
    ODRIVE_AVAILABLE = True
except ImportError:
    ODRIVE_AVAILABLE = False
    AXIS_STATE_IDLE = 1
    AXIS_STATE_FULL_CALIBRATION_SEQUENCE = 3
    AXIS_STATE_CLOSED_LOOP_CONTROL = 8
    CONTROL_MODE_VELOCITY_CONTROL = 2
    INPUT_MODE_PASSTHROUGH = 1


class MotorState:
    __slots__ = (
        "angle_deg", "velocity_deg_s",
        "axis_error", "motor_error", "encoder_error",
        "axis_state", "is_connected",
        "bus_voltage", "motor_current_q",
    )

    def __init__(self):
        self.angle_deg: float = 0.0
        self.velocity_deg_s: float = 0.0
        self.axis_error: int = 0
        self.motor_error: int = 0
        self.encoder_error: int = 0
        self.axis_state: int = AXIS_STATE_IDLE
        self.is_connected: bool = False
        self.bus_voltage: float = 0.0
        self.motor_current_q: float = 0.0

    def copy(self) -> "MotorState":
        s = MotorState()
        for f in self.__slots__:
            setattr(s, f, getattr(self, f))
        return s


# Named constants for control mode strings used by the driver and UI.
MODE_IDLE = "idle"
MODE_VELOCITY = "velocity"
MODE_POSITION = "position"
MODE_SINUSOIDAL = "sinusoidal"

# Safe ROM for knee orthosis (degrees, output shaft)
ANGLE_MIN_DEG = 0.0
ANGLE_MAX_DEG = 115.0


class MotorDriver:
    """
    Thread-safe ODrive wrapper for the AK80-64 knee actuator.

    Usage example:
        drv = MotorDriver(axis_index=0, gear_ratio=64.0)
        drv.on_log = print
        drv.connect()
        drv.calibrate()
        drv.run_sinusoidal(amp_deg=45, freq_hz=0.3, duration_s=20)
        drv.stop()
        drv.disconnect()
    """

    def __init__(self, axis_index: int = 0, gear_ratio: float = 64.0,
                 simulate: bool = False):
        self.axis_index = axis_index
        self.gear_ratio = gear_ratio
        self.simulate = simulate  # force simulation even when ODrive is available

        # ODrive handles
        self._odrv = None
        self._ax = None

        # Thread-safety
        self._lock = threading.Lock()
        self._state = MotorState()
        self._mode = MODE_IDLE

        # Control loop management
        self._control_thread: Optional[threading.Thread] = None
        self._control_running = False

        # PID / limits (configurable before calling run_*)
        self.vel_limit_motor: float = 12.0   # turns/s on motor shaft
        self.vel_kp: float = 1.0
        self.vel_ki: float = 0.1
        self.pos_kp: float = 1.0             # output-deg error -> motor turns/s

        # Position hold target
        self._target_angle_deg: float = 0.0

        # State polling thread (20 Hz)
        self._poll_thread: Optional[threading.Thread] = None
        self._poll_running = False

        # Callbacks — set by the UI
        self.on_state_update: Optional[Callable[[MotorState], None]] = None
        self.on_log: Optional[Callable[[str], None]] = None

    # ------------------------------------------------------------------
    # Public read-only properties
    # ------------------------------------------------------------------

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_connected(self) -> bool:
        return self._state.is_connected

    def get_state(self) -> MotorState:
        with self._lock:
            return self._state.copy()

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    def connect(self, timeout: float = 10.0) -> bool:
        if self._sim:
            self._log("Running in SIMULATION mode (no hardware).")
            with self._lock:
                self._state.is_connected = True
                self._state.bus_voltage = 24.0
            self._start_poll()
            return True

        try:
            self._log("Searching for ODrive (USB/serial)...")
            self._odrv = odrive.find_any(timeout=timeout)
            self._ax = self._odrv.axis0 if self.axis_index == 0 else self._odrv.axis1
            self._odrv.clear_errors()
            with self._lock:
                self._state.is_connected = True
            self._start_poll()
            self._log("ODrive connected.")
            return True
        except Exception as exc:
            self._log(f"Connection failed: {exc}")
            return False

    def disconnect(self):
        self.stop()
        self._stop_poll()
        with self._lock:
            self._state.is_connected = False
        self._odrv = None
        self._ax = None
        self._log("Disconnected from ODrive.")

    # ------------------------------------------------------------------
    # Calibration
    # ------------------------------------------------------------------

    def calibrate(self, done_callback: Optional[Callable[[bool], None]] = None):
        """Full calibration sequence — runs in a background thread."""

        if self._sim:
            def _sim():
                self._log("[SIM] Calibrating motor (2 s) ...")
                time.sleep(2.0)
                self._log("[SIM] Calibration SUCCESS")
                if done_callback:
                    done_callback(True)
            threading.Thread(target=_sim, daemon=True).start()
            return

        def _run():
            try:
                ax = self._ax
                ax.requested_state = AXIS_STATE_IDLE
                time.sleep(0.1)
                ax.requested_state = AXIS_STATE_FULL_CALIBRATION_SEQUENCE

                t0 = time.time()
                while ax.current_state == AXIS_STATE_IDLE and (time.time() - t0) < 5.0:
                    time.sleep(0.05)

                if ax.current_state == AXIS_STATE_IDLE:
                    self._log("Calibration did not start — check motor/encoder wiring.")
                    if done_callback:
                        done_callback(False)
                    return

                self._log("Calibrating — do not touch the motor...")

                t1 = time.time()
                while ax.current_state != AXIS_STATE_IDLE and (time.time() - t1) < 60.0:
                    time.sleep(0.1)

                if ax.current_state != AXIS_STATE_IDLE:
                    self._log("Calibration timed out (> 60 s).")
                    if done_callback:
                        done_callback(False)
                    return

                ok = (ax.error == 0 and ax.motor.error == 0 and ax.encoder.error == 0)
                self._log(
                    f"Calibration {'SUCCESS' if ok else 'FAILED'} — "
                    f"axis={ax.error:#010x}  motor={ax.motor.error:#010x}  "
                    f"enc={ax.encoder.error:#010x}"
                )
                if done_callback:
                    done_callback(ok)
            except Exception as exc:
                self._log(f"Calibration exception: {exc}")
                if done_callback:
                    done_callback(False)

        threading.Thread(target=_run, daemon=True).start()

    # ------------------------------------------------------------------
    # Motion commands
    # ------------------------------------------------------------------

    def stop(self):
        """Immediate stop and idle — safe to call from any thread."""
        self._control_running = False
        if self._control_thread and self._control_thread.is_alive():
            self._control_thread.join(timeout=1.5)
        self._set_idle_hw()
        self._mode = MODE_IDLE

    def run_velocity(self, vel_deg_s: float):
        """Constant velocity (degrees/s at the output shaft)."""
        self.stop()

        if self._sim:
            with self._lock:
                self._state.velocity_deg_s = vel_deg_s
            self._mode = MODE_VELOCITY
            self._log(f"[SIM] Velocity = {vel_deg_s:+.1f} deg/s")
            return

        if not self._enter_closed_loop_vel():
            return
        vel_motor = self._deg_s_to_motor(vel_deg_s)
        self._ax.controller.input_vel = vel_motor
        self._mode = MODE_VELOCITY
        self._log(f"Velocity = {vel_deg_s:+.1f} deg/s  ({vel_motor:+.3f} turns/s motor)")

    def move_to_angle(self, target_deg: float):
        """
        Move to a target angle and hold it using a P position servo.
        Safe range is clamped to ANGLE_MIN_DEG … ANGLE_MAX_DEG.
        """
        target_deg = float(np.clip(target_deg, ANGLE_MIN_DEG, ANGLE_MAX_DEG))
        self.stop()
        self._target_angle_deg = target_deg

        if self._sim:
            with self._lock:
                self._state.angle_deg = target_deg
                self._state.velocity_deg_s = 0.0
            self._mode = MODE_POSITION
            self._log(f"[SIM] Position = {target_deg:.1f} deg")
            return

        if not self._enter_closed_loop_vel():
            return

        self._mode = MODE_POSITION
        self._control_running = True

        def _loop():
            ax = self._ax
            try:
                while self._control_running:
                    q = ax.encoder.pos_estimate * 360.0 / self.gear_ratio
                    err = self._target_angle_deg - q
                    vel = self.pos_kp * err * 10.0  # deg/s
                    ax.controller.input_vel = self._deg_s_to_motor(vel)
                    if abs(err) < 0.3:
                        ax.controller.input_vel = 0.0
                        self._log(f"Position reached: {q:.1f} deg")
                        break
                    time.sleep(0.01)
            except Exception as exc:
                self._log(f"Position loop error: {exc}")
            finally:
                try:
                    ax.controller.input_vel = 0.0
                except Exception:
                    pass
                self._control_running = False

        self._control_thread = threading.Thread(target=_loop, daemon=True)
        self._control_thread.start()
        self._log(f"Moving to {target_deg:.1f} deg")

    def run_sinusoidal(
        self,
        amp_deg: float = 50.0,
        freq_hz: float = 0.3,
        duration_s: float = 30.0,
        dt: float = 0.01,
        done_callback: Optional[Callable[[], None]] = None,
    ):
        """
        Sinusoidal knee flexion/extension profile.
        Center is the current output position when the command starts.
        """
        amp_deg = min(amp_deg, (ANGLE_MAX_DEG - ANGLE_MIN_DEG) / 2.0)
        self.stop()

        omega = 2.0 * np.pi * freq_hz

        if self._sim:
            self._mode = MODE_SINUSOIDAL
            self._control_running = True
            self._log(
                f"[SIM] Sinusoidal  amp={amp_deg:.1f}°  f={freq_hz:.2f} Hz  "
                f"T={duration_s:.0f} s"
            )

            def _sim():
                center = 0.0
                t0 = time.time()
                while self._control_running:
                    t = time.time() - t0
                    if t >= duration_s:
                        break
                    angle = center + amp_deg * np.sin(omega * t)
                    vel = amp_deg * omega * np.cos(omega * t)
                    with self._lock:
                        self._state.angle_deg = angle
                        self._state.velocity_deg_s = vel
                    time.sleep(dt)
                self._control_running = False
                self._mode = MODE_IDLE
                self._log("[SIM] Sinusoidal done.")
                if done_callback:
                    done_callback()

            self._control_thread = threading.Thread(target=_sim, daemon=True)
            self._control_thread.start()
            return

        if not self._enter_closed_loop_vel():
            return

        ax = self._ax
        center_deg = ax.encoder.pos_estimate * 360.0 / self.gear_ratio
        self._mode = MODE_SINUSOIDAL
        self._control_running = True
        self._log(
            f"Sinusoidal  center={center_deg:.1f}°  amp={amp_deg:.1f}°  "
            f"f={freq_hz:.2f} Hz  T={duration_s:.0f} s"
        )

        def _loop():
            t0 = time.time()
            try:
                while self._control_running:
                    t = time.time() - t0
                    if t >= duration_s:
                        break
                    q_ref = center_deg + amp_deg * np.sin(omega * t)
                    dq_ref = amp_deg * omega * np.cos(omega * t)
                    q_now = ax.encoder.pos_estimate * 360.0 / self.gear_ratio
                    err = q_ref - q_now
                    vel_ff = self._deg_s_to_motor(dq_ref)
                    vel_fb = self._deg_s_to_motor(self.pos_kp * err * 360.0 / 1.0)
                    ax.controller.input_vel = float(
                        np.clip(vel_ff + vel_fb, -self.vel_limit_motor, self.vel_limit_motor)
                    )
                    time.sleep(dt)
            except Exception as exc:
                self._log(f"Sinusoidal error: {exc}")
            finally:
                try:
                    ax.controller.input_vel = 0.0
                    time.sleep(0.05)
                    ax.requested_state = AXIS_STATE_IDLE
                except Exception:
                    pass
                self._control_running = False
                self._mode = MODE_IDLE
                self._log("Sinusoidal motion finished.")
                if done_callback:
                    done_callback()

        self._control_thread = threading.Thread(target=_loop, daemon=True)
        self._control_thread.start()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @property
    def _sim(self) -> bool:
        """True when running without real hardware."""
        return self.simulate or not ODRIVE_AVAILABLE

    def _log(self, msg: str):
        if self.on_log:
            self.on_log(msg)
        else:
            print(msg)

    def _deg_s_to_motor(self, vel_deg_s: float) -> float:
        return float(np.clip(
            vel_deg_s * self.gear_ratio / 360.0,
            -self.vel_limit_motor,
            self.vel_limit_motor,
        ))

    def _enter_closed_loop_vel(self) -> bool:
        ax = self._ax
        try:
            ax.controller.config.vel_limit = self.vel_limit_motor
            ax.controller.config.vel_gain = self.vel_kp
            ax.controller.config.vel_integrator_gain = self.vel_ki
            ax.controller.config.control_mode = CONTROL_MODE_VELOCITY_CONTROL
            ax.controller.config.input_mode = INPUT_MODE_PASSTHROUGH
            ax.requested_state = AXIS_STATE_CLOSED_LOOP_CONTROL
            time.sleep(0.3)
            if ax.current_state != AXIS_STATE_CLOSED_LOOP_CONTROL:
                self._log(
                    f"Failed to enter CLOSED_LOOP. "
                    f"axis={ax.error:#010x}  motor={ax.motor.error:#010x}  "
                    f"enc={ax.encoder.error:#010x}"
                )
                return False
            return True
        except Exception as exc:
            self._log(f"enter_closed_loop error: {exc}")
            return False

    def _set_idle_hw(self):
        try:
            if self._ax:
                self._ax.controller.input_vel = 0.0
                time.sleep(0.05)
                self._ax.requested_state = AXIS_STATE_IDLE
        except Exception:
            pass

    # ------------------------------------------------------------------
    # State polling
    # ------------------------------------------------------------------

    def _start_poll(self):
        self._poll_running = True
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()

    def _stop_poll(self):
        self._poll_running = False
        if self._poll_thread:
            self._poll_thread.join(timeout=1.0)

    def _poll_loop(self):
        while self._poll_running:
            self._refresh_state()
            time.sleep(0.05)  # 20 Hz

    def _refresh_state(self):
        if self._sim:
            with self._lock:
                s = self._state.copy()
            if self.on_state_update:
                self.on_state_update(s)
            return

        try:
            ax = self._ax
            if ax is None:
                return
            angle = ax.encoder.pos_estimate * 360.0 / self.gear_ratio
            vel = ax.encoder.vel_estimate * 360.0 / self.gear_ratio
            with self._lock:
                self._state.angle_deg = angle
                self._state.velocity_deg_s = vel
                self._state.axis_error = int(ax.error)
                self._state.motor_error = int(ax.motor.error)
                self._state.encoder_error = int(ax.encoder.error)
                self._state.axis_state = int(ax.current_state)
                try:
                    self._state.bus_voltage = float(self._odrv.vbus_voltage)
                    self._state.motor_current_q = float(
                        ax.motor.current_control.Iq_measured
                    )
                except Exception:
                    pass
                s = self._state.copy()

            if self.on_state_update:
                self.on_state_update(s)
        except Exception:
            pass
