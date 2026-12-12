"""
Knee Orthosis Motor Control UI — AK80-64 / ODrive
Range-of-Motion focused interface for knee rehabilitation.

Run:
    python motor_control_ui.py
"""

import math
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

from motor_driver import (
    MotorDriver, MotorState,
    MODE_IDLE, MODE_VELOCITY, MODE_POSITION, MODE_SINUSOIDAL, MODE_CONST_VEL,
    ANGLE_MIN_DEG, ANGLE_MAX_DEG,
)

# ── Colour palette ─────────────────────────────────────────────────────────────
BG      = "#1a1a2e"
SURFACE = "#16213e"
CARD    = "#0f3460"
BORDER  = "#2d4a7a"
ACCENT  = "#4a90d9"
GREEN   = "#50fa7b"
YELLOW  = "#f1fa8c"
RED     = "#ff5555"
ORANGE  = "#ffb86c"
CYAN    = "#8be9fd"
WHITE   = "#f8f8f2"
MUTED   = "#6272a4"
PURPLE  = "#bd93f9"

PAD = 10


# ── Helper widgets ─────────────────────────────────────────────────────────────

class StatusCard(tk.Frame):
    def __init__(self, parent, label: str, unit: str = "", **kw):
        super().__init__(parent, bg=CARD, **kw)
        tk.Label(self, text=label, bg=CARD, fg=MUTED,
                 font=("Consolas", 8)).pack(anchor="w", padx=8, pady=(5, 0))
        self._var = tk.StringVar(value="—")
        self._val = tk.Label(self, textvariable=self._var, bg=CARD, fg=CYAN,
                             font=("Consolas", 16, "bold"))
        self._val.pack(anchor="w", padx=8, pady=(0, 5))
        self._unit = unit

    def set(self, value, color: str = CYAN):
        self._var.set(f"{value} {self._unit}".strip())
        self._val.configure(fg=color)


class FlatButton(tk.Button):
    def __init__(self, parent, text, command, color=ACCENT, fg=WHITE,
                 pady=8, **kw):
        super().__init__(
            parent, text=text, command=command,
            bg=color, fg=fg, activebackground=BORDER, activeforeground=WHITE,
            relief="flat", padx=14, pady=pady,
            font=("Consolas", 10, "bold"),
            cursor="hand2", **kw,
        )


def _sep(parent, vertical=False):
    if vertical:
        return tk.Frame(parent, bg=BORDER, width=1)
    return tk.Frame(parent, bg=BORDER, height=1)


def _label(parent, text, size=9, bold=False, color=WHITE, **kw):
    weight = "bold" if bold else "normal"
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                    font=("Consolas", size, weight), **kw)


def _slider_row(parent, label, var, mn, mx, res, width=14, scale_len=130):
    row = tk.Frame(parent, bg=parent["bg"])
    _label(row, label, width=width, anchor="w").pack(side="left")
    tk.Scale(row, variable=var, from_=mn, to=mx, resolution=res,
             orient="horizontal", length=scale_len,
             bg=parent["bg"], fg=WHITE, troughcolor=BORDER,
             highlightthickness=0, bd=0, showvalue=False,
             font=("Consolas", 8)).pack(side="left")
    tk.Entry(row, textvariable=var, width=7, bg=BORDER, fg=WHITE,
             insertbackground=WHITE, font=("Consolas", 9),
             relief="flat").pack(side="left", padx=4)
    return row


# ── Main application ───────────────────────────────────────────────────────────

class MotorControlApp(tk.Tk):

    def __init__(self):
        super().__init__()
        self.title("Knee Orthosis — Motor Control")
        self.configure(bg=BG)
        self.resizable(False, False)

        self._driver = MotorDriver()
        self._driver.on_log = self._enqueue_log
        self._driver.on_state_update = self._enqueue_state

        self._log_queue: queue.Queue = queue.Queue()
        self._state_queue: queue.Queue = queue.Queue()

        # ROM state
        self._range_min = tk.DoubleVar(value=0.0)
        self._range_max = tk.DoubleVar(value=90.0)
        self._cycle_freq = tk.DoubleVar(value=0.3)
        self._cycle_duration = tk.DoubleVar(value=30.0)
        self._custom_angle = tk.DoubleVar(value=45.0)

        # Speed & current limits (applied before every motion command)
        self._speed_deg_s = tk.DoubleVar(value=45.0)    # deg/s at output shaft
        self._current_lim = tk.DoubleVar(value=20.0)    # Amperes

        # Cycle mode: sinusoidal or constant speed
        self._cycle_mode = tk.StringVar(value=MODE_SINUSOIDAL)

        self._current_angle: float = 0.0
        self._cycle_running = False
        self._cycle_start: float = 0.0
        self._cycle_total: float = 1.0

        # Redraw when range limits change
        self._range_min.trace_add("write", lambda *_: self._redraw())
        self._range_max.trace_add("write", lambda *_: self._redraw())

        self._build_ui()
        self._poll_queues()

    # ── UI construction ────────────────────────────────────────────────────────

    def _build_ui(self):
        self._build_header()
        _sep(self).pack(fill="x")
        self._build_body()
        _sep(self).pack(fill="x")
        self._build_estop()
        _sep(self).pack(fill="x")
        self._build_log()

    # ── Header / connection bar ────────────────────────────────────────────────

    def _build_header(self):
        hdr = tk.Frame(self, bg=SURFACE, pady=8)
        hdr.pack(fill="x")

        _label(hdr, "Knee Orthosis Control", size=13, bold=True).pack(
            side="left", padx=16)

        self._conn_indicator = tk.Label(hdr, text="● DISCONNECTED",
                                        bg=SURFACE, fg=RED,
                                        font=("Consolas", 10, "bold"))
        self._conn_indicator.pack(side="right", padx=16)

        ctrl = tk.Frame(hdr, bg=SURFACE)
        ctrl.pack(side="right", padx=8)

        _label(ctrl, "Axis:", color=MUTED).pack(side="left")
        self._axis_var = tk.IntVar(value=0)
        ttk.Combobox(ctrl, textvariable=self._axis_var, values=[0, 1],
                     width=3, state="readonly").pack(side="left", padx=(2, 8))

        _label(ctrl, "Gear:", color=MUTED).pack(side="left")
        self._gear_var = tk.DoubleVar(value=64.0)
        tk.Entry(ctrl, textvariable=self._gear_var, width=5,
                 bg=BORDER, fg=WHITE, insertbackground=WHITE,
                 font=("Consolas", 9), relief="flat").pack(side="left", padx=(2, 8))

        self._sim_var = tk.BooleanVar(value=False)
        tk.Checkbutton(ctrl, text="Simulate", variable=self._sim_var,
                       bg=SURFACE, fg=WHITE, selectcolor=BORDER,
                       activebackground=SURFACE, activeforeground=WHITE,
                       font=("Consolas", 9)).pack(side="left", padx=(0, 8))

        self._conn_btn = FlatButton(ctrl, "Connect", self._on_connect,
                                    color="#285e50", pady=4)
        self._conn_btn.pack(side="left", padx=2)

        FlatButton(ctrl, "Calibrate", self._on_calibrate,
                   color="#5a4e28", pady=4).pack(side="left", padx=2)

    # ── Main body ─────────────────────────────────────────────────────────────

    def _build_body(self):
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", padx=PAD, pady=PAD)

        self._build_status_col(body)
        _sep(body, vertical=True).pack(side="left", fill="y", padx=8)
        self._build_visualizer_col(body)
        _sep(body, vertical=True).pack(side="left", fill="y", padx=8)
        self._build_control_col(body)

    # ── Left: live status ──────────────────────────────────────────────────────

    def _build_status_col(self, parent):
        col = tk.Frame(parent, bg=BG)
        col.pack(side="left", fill="y")

        _label(col, "LIVE STATUS", bold=True, color=MUTED).pack(
            anchor="w", pady=(0, 6))

        self._sc_angle = StatusCard(col, "Angle", "°")
        self._sc_angle.pack(fill="x", pady=2)

        self._sc_vel = StatusCard(col, "Velocity", "°/s")
        self._sc_vel.pack(fill="x", pady=2)

        self._sc_mode = StatusCard(col, "Mode")
        self._sc_mode.pack(fill="x", pady=2)

        self._sc_vbus = StatusCard(col, "Bus Voltage", "V")
        self._sc_vbus.pack(fill="x", pady=2)

        self._sc_iq = StatusCard(col, "Motor Iq", "A")
        self._sc_iq.pack(fill="x", pady=2)

        _label(col, "ERRORS", bold=True, color=MUTED).pack(
            anchor="w", pady=(10, 2))

        self._err_text = tk.Text(col, height=4, width=20,
                                 bg=CARD, fg=GREEN,
                                 font=("Consolas", 8), relief="flat",
                                 state="disabled")
        self._err_text.pack(fill="x")
        self._err_write("OK", GREEN)

    # ── Center: knee arc visualizer ────────────────────────────────────────────

    def _build_visualizer_col(self, parent):
        col = tk.Frame(parent, bg=BG)
        col.pack(side="left", fill="both", expand=True)

        _label(col, "RANGE OF MOTION", bold=True, color=MUTED).pack(
            anchor="w", pady=(0, 4))

        self._canvas = tk.Canvas(col, width=300, height=240,
                                 bg=SURFACE, highlightthickness=0)
        self._canvas.pack()

        self._angle_big = tk.Label(col, text="  0.0°", bg=BG, fg=WHITE,
                                   font=("Consolas", 28, "bold"))
        self._angle_big.pack(pady=(4, 0))

        self._range_lbl = tk.Label(col, text="", bg=BG, fg=MUTED,
                                   font=("Consolas", 9))
        self._range_lbl.pack()

        # Draw initial state after all widgets exist
        self._draw_knee(0.0)

    # ── Right: range setup + motion controls ───────────────────────────────────

    def _build_control_col(self, parent):
        col = tk.Frame(parent, bg=BG)
        col.pack(side="left", fill="y")

        # ── Range Setup ────────────────────────────────────────────────────────
        rng = tk.LabelFrame(col, text="  Range Setup  ", bg=SURFACE, fg=MUTED,
                             font=("Consolas", 9), bd=1, relief="groove",
                             labelanchor="nw", padx=8, pady=6)
        rng.pack(fill="x", pady=(0, PAD))

        r_min = _slider_row(rng, "Min angle (°)", self._range_min,
                            ANGLE_MIN_DEG, ANGLE_MAX_DEG, 0.5)
        r_min.pack(fill="x", pady=2)

        r_max = _slider_row(rng, "Max angle (°)", self._range_max,
                            ANGLE_MIN_DEG, ANGLE_MAX_DEG, 0.5)
        r_max.pack(fill="x", pady=2)

        teach_row = tk.Frame(rng, bg=SURFACE)
        teach_row.pack(fill="x", pady=(6, 0))
        FlatButton(teach_row, "▼ Set Min = Now",
                   lambda: self._range_min.set(round(self._current_angle, 1)),
                   color=BORDER, pady=4).pack(side="left", padx=(0, 4))
        FlatButton(teach_row, "▲ Set Max = Now",
                   lambda: self._range_max.set(round(self._current_angle, 1)),
                   color=BORDER, pady=4).pack(side="left")

        # ── Go To ──────────────────────────────────────────────────────────────
        goto = tk.LabelFrame(col, text="  Go To  ", bg=SURFACE, fg=MUTED,
                              font=("Consolas", 9), bd=1, relief="groove",
                              labelanchor="nw", padx=8, pady=6)
        goto.pack(fill="x", pady=(0, PAD))

        quick_row = tk.Frame(goto, bg=SURFACE)
        quick_row.pack(pady=(0, 6))
        FlatButton(quick_row, "▼ Min", self._on_go_min,
                   color=CARD, pady=6).pack(side="left", padx=(0, 4))
        FlatButton(quick_row, "◆ Center", self._on_go_center,
                   color=CARD, pady=6).pack(side="left", padx=(0, 4))
        FlatButton(quick_row, "▲ Max", self._on_go_max,
                   color=CARD, pady=6).pack(side="left")

        cust = _slider_row(goto, "Custom (°)", self._custom_angle,
                           ANGLE_MIN_DEG, ANGLE_MAX_DEG, 0.5, width=10, scale_len=100)
        cust.pack(fill="x", pady=2)
        FlatButton(goto, "Go to Custom Angle", self._on_go_custom,
                   color=ACCENT, pady=5).pack(fill="x", pady=(6, 0))

        # ── Speed & Current Limits ─────────────────────────────────────────────
        lim = tk.LabelFrame(col, text="  Speed & Limits  ", bg=SURFACE, fg=MUTED,
                             font=("Consolas", 9), bd=1, relief="groove",
                             labelanchor="nw", padx=8, pady=6)
        lim.pack(fill="x", pady=(0, PAD))

        spd = _slider_row(lim, "Max speed (°/s)", self._speed_deg_s,
                          2.0, 120.0, 1.0, width=16, scale_len=100)
        spd.pack(fill="x", pady=2)

        cur = _slider_row(lim, "Current limit (A)", self._current_lim,
                          1.0, 40.0, 0.5, width=16, scale_len=100)
        cur.pack(fill="x", pady=2)

        lim_hint = _label(lim, "Applied before every motion command.", color=MUTED, size=8)
        lim_hint.pack(anchor="w", pady=(2, 0))

        # ── Therapy Cycle ──────────────────────────────────────────────────────
        cyc = tk.LabelFrame(col, text="  Therapy Cycle  ", bg=SURFACE, fg=MUTED,
                             font=("Consolas", 9), bd=1, relief="groove",
                             labelanchor="nw", padx=8, pady=6)
        cyc.pack(fill="x", pady=(0, PAD))

        # Mode selector
        mode_row = tk.Frame(cyc, bg=SURFACE)
        mode_row.pack(fill="x", pady=(0, 4))
        for label, val in (("Sinusoidal", MODE_SINUSOIDAL), ("Constant Speed", MODE_CONST_VEL)):
            tk.Radiobutton(
                mode_row, text=label, variable=self._cycle_mode, value=val,
                bg=SURFACE, fg=WHITE, selectcolor=BORDER,
                activebackground=SURFACE, activeforeground=WHITE,
                font=("Consolas", 9),
                command=self._on_cycle_mode_changed,
            ).pack(side="left", padx=(0, 8))

        # Frequency row — only relevant for sinusoidal
        self._freq_row = _slider_row(cyc, "Frequency (Hz)", self._cycle_freq,
                                     0.05, 1.0, 0.05, width=16, scale_len=100)
        self._freq_row.pack(fill="x", pady=2)

        dur_row = _slider_row(cyc, "Duration (s)", self._cycle_duration,
                              5.0, 300.0, 5.0, width=16, scale_len=100)
        dur_row.pack(fill="x", pady=2)

        # Hint label (changes based on mode)
        self._cyc_mode_hint = _label(cyc, "", color=MUTED, size=8)
        self._cyc_mode_hint.pack(anchor="w", pady=(2, 0))

        self._cycle_progress = tk.DoubleVar(value=0.0)
        ttk.Progressbar(cyc, variable=self._cycle_progress,
                        maximum=100.0, length=250).pack(pady=(6, 2))
        self._cycle_lbl = _label(cyc, "", color=MUTED)
        self._cycle_lbl.pack(anchor="w")

        cyc_btns = tk.Frame(cyc, bg=SURFACE)
        cyc_btns.pack(pady=(6, 0))
        self._cyc_btn = FlatButton(cyc_btns, "▶  Start Cycle",
                                   self._on_start_cycle, color=GREEN, fg=BG)
        self._cyc_btn.pack(side="left", padx=(0, 6))
        FlatButton(cyc_btns, "■  Stop", self._on_estop, color=RED).pack(side="left")

    # ── Emergency stop ─────────────────────────────────────────────────────────

    def _build_estop(self):
        f = tk.Frame(self, bg=BG, pady=8)
        f.pack(fill="x", padx=PAD)
        FlatButton(f, "  ⬛  EMERGENCY STOP  ⬛  ", self._on_estop,
                   color=RED, pady=10).pack(fill="x")

    # ── Log ────────────────────────────────────────────────────────────────────

    def _build_log(self):
        lf = tk.LabelFrame(self, text="  Log  ", bg=BG, fg=MUTED,
                            font=("Consolas", 9), bd=1, relief="groove",
                            labelanchor="nw")
        lf.pack(fill="x", padx=PAD, pady=(4, PAD))
        self._log_text = tk.Text(lf, height=5, bg=SURFACE, fg=WHITE,
                                 font=("Consolas", 9), state="disabled",
                                 relief="flat", wrap="word")
        sb = ttk.Scrollbar(lf, command=self._log_text.yview)
        self._log_text.configure(yscrollcommand=sb.set)
        self._log_text.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        sb.pack(side="right", fill="y")

    # ── Knee arc visualizer ────────────────────────────────────────────────────

    def _draw_knee(self, angle_deg: float):
        c = self._canvas
        c.delete("all")

        W, H = 300, 240
        cx, cy = W // 2, H - 10
        R = 100

        rmin = self._range_min.get()
        rmax = self._range_max.get()
        clamped = max(ANGLE_MIN_DEG, min(ANGLE_MAX_DEG, angle_deg))

        # ── Full ROM background arc ────────────────────────────────────────────
        c.create_arc(cx - R, cy - R, cx + R, cy + R,
                     start=0, extent=ANGLE_MAX_DEG,
                     style="arc", outline=BORDER, width=12)

        # ── Configured range highlight ─────────────────────────────────────────
        if rmax > rmin:
            c.create_arc(cx - R, cy - R, cx + R, cy + R,
                         start=rmin, extent=(rmax - rmin),
                         style="arc", outline=CARD, width=12)

        # ── Current angle arc ──────────────────────────────────────────────────
        if clamped > 0:
            in_range = rmin <= clamped <= rmax
            arc_color = GREEN if in_range else YELLOW
            c.create_arc(cx - R, cy - R, cx + R, cy + R,
                         start=0, extent=clamped,
                         style="arc", outline=arc_color, width=12)

        # ── Range limit ticks ──────────────────────────────────────────────────
        def _tick(deg, color, tag):
            rad = math.radians(deg)
            x_in  = cx + (R - 12) * math.cos(rad)
            y_in  = cy - (R - 12) * math.sin(rad)
            x_out = cx + (R + 10) * math.cos(rad)
            y_out = cy - (R + 10) * math.sin(rad)
            c.create_line(x_in, y_in, x_out, y_out, fill=color, width=3)
            lx = cx + (R + 24) * math.cos(rad)
            ly = cy - (R + 24) * math.sin(rad)
            anchor = _text_anchor(deg)
            c.create_text(lx, ly, text=tag, fill=color,
                          font=("Consolas", 8, "bold"), anchor=anchor)

        _tick(rmin, ORANGE, f"{rmin:.0f}°\nMIN")
        _tick(rmax, PURPLE, f"{rmax:.0f}°\nMAX")

        # ── 0° baseline ────────────────────────────────────────────────────────
        c.create_line(cx, cy, cx - R - 18, cy, fill=BORDER, width=1, dash=(3, 4))
        c.create_text(cx - R - 22, cy, text="0°", fill=MUTED,
                      font=("Consolas", 8), anchor="e")

        # ── 115° endpoint label ────────────────────────────────────────────────
        rad115 = math.radians(ANGLE_MAX_DEG)
        c.create_text(cx + (R + 18) * math.cos(rad115),
                      cy - (R + 18) * math.sin(rad115),
                      text="115°", fill=MUTED, font=("Consolas", 8), anchor="se")

        # ── Current position dot ───────────────────────────────────────────────
        rad_cur = math.radians(clamped)
        dot_x = cx + R * math.cos(rad_cur)
        dot_y = cy - R * math.sin(rad_cur)
        in_range = rmin <= clamped <= rmax
        dot_color = GREEN if in_range else YELLOW
        c.create_oval(dot_x - 9, dot_y - 9, dot_x + 9, dot_y + 9,
                      fill=dot_color, outline=WHITE, width=2)

        # ── Shank line (visual) ────────────────────────────────────────────────
        shank_len = 65
        rad_cur2 = math.radians(clamped)
        sx = cx + shank_len * math.cos(rad_cur2)
        sy = cy - shank_len * math.sin(rad_cur2)
        c.create_line(cx, cy, sx, sy, fill=dot_color, width=4)
        # Fixed thigh line (horizontal right → left = 0°)
        c.create_line(cx, cy, cx - shank_len, cy, fill=WHITE, width=4)
        # Knee joint dot
        c.create_oval(cx - 6, cy - 6, cx + 6, cy + 6, fill=WHITE, outline="")

        # ── Update labels ──────────────────────────────────────────────────────
        angle_color = GREEN if (rmin <= angle_deg <= rmax) else YELLOW
        self._angle_big.configure(text=f"{angle_deg:+.1f}°", fg=angle_color)
        self._range_lbl.configure(
            text=f"Range: {rmin:.0f}° — {rmax:.0f}°   span: {rmax - rmin:.0f}°")

    def _redraw(self):
        self._draw_knee(self._current_angle)

    # ── Button callbacks ───────────────────────────────────────────────────────

    def _on_connect(self):
        if self._driver.is_connected:
            self._driver.disconnect()
            self._conn_btn.configure(text="Connect")
            self._conn_indicator.configure(text="● DISCONNECTED", fg=RED)
            return

        self._driver.axis_index = self._axis_var.get()
        self._driver.gear_ratio = self._gear_var.get()
        self._driver.simulate = self._sim_var.get()
        self._log_append("Connecting...")
        self._conn_btn.configure(state="disabled")

        def _do():
            ok = self._driver.connect(timeout=10.0)
            self.after(0, lambda: self._post_connect(ok))

        threading.Thread(target=_do, daemon=True).start()

    def _post_connect(self, ok: bool):
        self._conn_btn.configure(state="normal")
        if ok:
            self._conn_btn.configure(text="Disconnect")
            self._conn_indicator.configure(text="● CONNECTED", fg=GREEN)
        else:
            self._conn_indicator.configure(text="● FAILED", fg=YELLOW)

    def _on_calibrate(self):
        if not self._driver.is_connected:
            self._log_append("Not connected — cannot calibrate.")
            return
        self._log_append("Starting calibration...")
        self._driver.calibrate(done_callback=lambda ok: self.after(
            0, lambda: self._log_append(
                f"Calibration {'✓ OK' if ok else '✗ FAILED'}")))

    def _apply_limits(self):
        """Push current speed and current limit values to the driver."""
        self._driver.speed_deg_s = self._speed_deg_s.get()
        self._driver.current_lim = self._current_lim.get()

    def _on_go_min(self):
        self._go_to(self._range_min.get())

    def _on_go_max(self):
        self._go_to(self._range_max.get())

    def _on_go_center(self):
        self._go_to((self._range_min.get() + self._range_max.get()) / 2.0)

    def _on_go_custom(self):
        self._go_to(self._custom_angle.get())

    def _go_to(self, angle: float):
        if not self._driver.is_connected:
            self._log_append("Not connected.")
            return
        self._apply_limits()
        self._log_append(
            f"Moving to {angle:.1f}°  "
            f"(speed ≤ {self._speed_deg_s.get():.0f} °/s, "
            f"Ilim = {self._current_lim.get():.1f} A)"
        )
        self._driver.move_to_angle(angle)

    def _on_cycle_mode_changed(self):
        is_sin = self._cycle_mode.get() == MODE_SINUSOIDAL
        state = "normal" if is_sin else "disabled"
        for child in self._freq_row.winfo_children():
            try:
                child.configure(state=state)
            except tk.TclError:
                pass
        self._cyc_mode_hint.configure(
            text="" if is_sin
            else "Speed is taken from the Speed & Limits panel above.")

    def _on_start_cycle(self):
        if not self._driver.is_connected:
            self._log_append("Not connected.")
            return

        rmin = self._range_min.get()
        rmax = self._range_max.get()
        if rmax - rmin < 5.0:
            self._log_append("Range too small (< 5°). Adjust Min / Max first.")
            return

        dur = self._cycle_duration.get()
        self._apply_limits()
        self._cycle_running = True
        self._cyc_btn.configure(state="disabled")
        self._cycle_progress.set(0.0)
        self._cycle_start = time.time()
        self._cycle_total = dur
        self._update_cycle_progress()

        if self._cycle_mode.get() == MODE_CONST_VEL:
            speed = self._speed_deg_s.get()
            self._log_append(
                f"Constant-speed cycle  {rmin:.0f}°–{rmax:.0f}°  "
                f"{speed:.0f} °/s  T={dur:.0f} s  Ilim={self._current_lim.get():.1f} A"
            )
            self._driver.run_const_velocity_cycle(
                min_deg=rmin, max_deg=rmax,
                speed_deg_s=speed, duration_s=dur,
                done_callback=lambda: self.after(0, self._on_cycle_done),
            )
        else:
            center = (rmin + rmax) / 2.0
            amp    = (rmax - rmin) / 2.0
            freq   = self._cycle_freq.get()
            self._log_append(
                f"Sinusoidal cycle  {rmin:.0f}°–{rmax:.0f}°  "
                f"amp={amp:.1f}°  f={freq:.2f} Hz  T={dur:.0f} s  "
                f"Ilim={self._current_lim.get():.1f} A"
            )
            self._cycle_center = center
            self._cycle_amp    = amp
            self._cycle_freq_v = freq
            self._cycle_dur_v  = dur
            self._driver.move_to_angle(center)
            self._cycle_lbl.configure(text="Moving to center…")
            self.after(100, self._wait_for_center)

    def _wait_for_center(self):
        """Poll until the motor is within 2° of center, then start sinusoidal."""
        if not self._cycle_running:
            return
        err = abs(self._current_angle - self._cycle_center)
        if err > 2.0:
            self.after(100, self._wait_for_center)
            return
        # Arrived — reset the progress clock and launch sinusoidal
        self._cycle_start = time.time()
        self._cycle_total = self._cycle_dur_v
        self._cycle_lbl.configure(text="")
        self._driver.run_sinusoidal(
            amp_deg=self._cycle_amp,
            freq_hz=self._cycle_freq_v,
            duration_s=self._cycle_dur_v,
            dt=0.01,
            center_deg=self._cycle_center,
            done_callback=lambda: self.after(0, self._on_cycle_done),
        )

    def _update_cycle_progress(self):
        if not self._cycle_running:
            return
        elapsed = time.time() - self._cycle_start
        pct = min(elapsed / self._cycle_total * 100.0, 100.0)
        self._cycle_progress.set(pct)
        rem = max(0.0, self._cycle_total - elapsed)
        self._cycle_lbl.configure(
            text=f"Elapsed: {elapsed:.0f} s   Remaining: {rem:.0f} s")
        self.after(250, self._update_cycle_progress)

    def _on_cycle_done(self):
        self._cycle_running = False
        self._cycle_progress.set(100.0)
        self._cyc_btn.configure(state="normal")
        self._cycle_lbl.configure(text="Complete.")
        self._log_append("Therapy cycle complete.")

    def _on_estop(self):
        self._cycle_running = False
        self._cycle_progress.set(0.0)
        self._cyc_btn.configure(state="normal")
        self._cycle_lbl.configure(text="")
        self._driver.stop()
        self._log_append("STOP.")

    # ── State / log queues ─────────────────────────────────────────────────────

    def _enqueue_state(self, s: MotorState):
        try:
            self._state_queue.put_nowait(s)
        except queue.Full:
            pass

    def _enqueue_log(self, msg: str):
        try:
            self._log_queue.put_nowait(msg)
        except queue.Full:
            pass

    def _poll_queues(self):
        try:
            while True:
                s = self._state_queue.get_nowait()
                self._refresh_status(s)
        except queue.Empty:
            pass
        try:
            while True:
                msg = self._log_queue.get_nowait()
                self._log_append(msg)
        except queue.Empty:
            pass
        self.after(50, self._poll_queues)

    def _refresh_status(self, s: MotorState):
        self._current_angle = s.angle_deg

        rmin = self._range_min.get()
        rmax = self._range_max.get()
        in_range = rmin <= s.angle_deg <= rmax
        angle_color = GREEN if in_range else YELLOW

        self._sc_angle.set(f"{s.angle_deg:+.1f}", color=angle_color)
        vel_color = RED if abs(s.velocity_deg_s) > 200 else CYAN
        self._sc_vel.set(f"{s.velocity_deg_s:+.1f}", color=vel_color)
        self._sc_mode.set(self._driver.mode.upper(), color=YELLOW)
        self._sc_vbus.set(f"{s.bus_voltage:.1f}")
        self._sc_iq.set(f"{s.motor_current_q:+.2f}")

        has_err = s.axis_error or s.motor_error or s.encoder_error
        if has_err:
            err_msg = (f"axis  = {s.axis_error:#010x}\n"
                       f"motor = {s.motor_error:#010x}\n"
                       f"enc   = {s.encoder_error:#010x}")
        else:
            err_msg = "OK"
        self._err_write(err_msg, RED if has_err else GREEN)

        self._draw_knee(s.angle_deg)

    def _err_write(self, msg: str, color: str):
        self._err_text.configure(state="normal", fg=color)
        self._err_text.delete("1.0", "end")
        self._err_text.insert("end", msg)
        self._err_text.configure(state="disabled")

    def _log_append(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self._log_text.configure(state="normal")
        self._log_text.insert("end", f"[{ts}] {msg}\n")
        self._log_text.see("end")
        self._log_text.configure(state="disabled")


# ── Helpers ────────────────────────────────────────────────────────────────────

def _text_anchor(angle_deg: float) -> str:
    """Return a canvas text anchor appropriate for the angle's position on the arc."""
    if angle_deg <= 25:
        return "w"
    elif angle_deg <= 70:
        return "sw"
    elif angle_deg <= 100:
        return "s"
    else:
        return "se"


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = MotorControlApp()
    app.mainloop()
