"""
Sensor module, parametric model (build123d). Sizes come from parameters.csv.

    python cad/module.py            # writes cad/out/module.step, module_shank.step, module.glb, checks.json

Bodies: base, lid, carrier board, battery, Seeed XIAO nRF52840 Sense (board, shield, USB-C),
EMG front end, charging pads, magnets; the cradle the module snaps into.
The module has no strap lugs: it snaps into a cradle that is sewn to the thigh cuff or to the shank strap, so the module
always sits in the same place; module, lead harness and electrodes come off for cleaning.
Module A (thigh) has one opening for the plug of the electrode lead harness; module B (shank) is the same model without it (leads=0).
Board size from the routed board (hw/), cell and XIAO sizes from the manufacturers' documents; nothing was measured on real parts.
"""
import csv
import json
import pathlib

from build123d import (Align, Axis, Box, Color, Compound, Cylinder, Location, Plane, Pos, Rot,
                       export_gltf, export_step, fillet, mirror)

HERE = pathlib.Path(__file__).parent
OUT = HERE / "out"
C, MIN = Align.CENTER, Align.MIN
FLAT = (C, C, MIN)          # centred in x and y, sitting on z = 0
SNAP = dict(x0=-8.5, y=0.5) # snap arm of the cradle: where its root is along the wall; how far the catch goes into the pocket


def parameters():
    """Plain numbers from parameters.csv; derived rows are evaluated from the others."""
    p = {}
    for row in csv.DictReader(open(HERE / "parameters.csv")):
        e = row["expression"].replace(" mm", "")
        p[row["name"]] = float(e) if e.replace(".", "").isdigit() else eval(e, {}, p)
    return p


def rounded_box(l, w, h, r_vertical, r_edge=0.0):
    b = Box(l, w, h, align=FLAT)
    b = fillet(b.edges().filter_by(Axis.Z), r_vertical)
    if r_edge:
        b = fillet(b.edges().group_by(Axis.Z)[0] + b.edges().group_by(Axis.Z)[-1], r_edge)
    return b


def build(leads=5):
    p = parameters()
    L, W, H, t = p["body_l"], p["body_w"], p["body_h"], p["wall"]
    z_pcb = t + p["bat_t"] + p["bat_gap"]                 # underside of the PCB
    z_seam = z_pcb + p["pcb_t"] + 1.0                     # lid meets base 1 mm above the PCB
    lip = 0.9                                             # lid tongue that goes into the base
    in_l, in_w = L - 2 * t, W - 2 * t

    outer = rounded_box(L, W, H, p["fillet_out"], 1.5)
    cavity = Pos(0, 0, t) * rounded_box(in_l, in_w, H - 2 * t, p["fillet_out"] - t)
    shell = outer - cavity

    below = Box(L + 30, W + 30, z_seam, align=FLAT)
    base = shell & below
    lid = shell - below

    # lid tongue: a ring just inside the base wall
    ring = (rounded_box(in_l - 0.2, in_w - 0.2, lip, p["fillet_out"] - t)
            - rounded_box(in_l - 1.8, in_w - 1.8, lip, 0.6))
    lid += Pos(0, 0, z_seam - lip) * ring

    # posts carry the PCB; the one under board hole H1 takes the screw
    px, py = in_l / 2 - 1.5, in_w / 2 - 1.5
    posts = [(sx * px, sy * py) for sx in (-1, 1) for sy in (-1, 1)]
    for x, y in posts:
        base += Pos(x, y, t) * Box(3, 3, z_pcb - t, align=FLAT)
    # one screw, where the routed board has its hole (hw/design.py); the lid hooks in at the antenna end.
    # The board lies half a turn from the KiCad sheet: X = w/2 - x, Y = y - h/2
    import sys; sys.path.insert(0, str(HERE.parent / "hw")); import design
    hx, hy = design.PARTS["H1"][2:4]
    screws = [(design.BOARD["w"] / 2 - hx, hy - design.BOARD["h"] / 2)]
    for x, y in screws:
        base += Pos(x, y, t) * Box(3, 3, z_pcb - t, align=FLAT)
        base -= Pos(x, y, z_pcb - 4) * Cylinder(0.8, 4, align=FLAT)              # pilot for an M2 self-tapper
        lid += (Pos(x, y, z_pcb + p["pcb_t"]) * Cylinder(1.9, H - t - z_pcb - p["pcb_t"], align=FLAT)) & cavity
        lid -= Pos(x, y, z_pcb) * Cylinder(1.1, H, align=FLAT)                   # screw shaft
        lid -= Pos(x, y, H - 1.0) * Cylinder(2.0, 1.0, align=FLAT)               # head pocket, under the label

    # no strap lugs: two pockets in the long walls take the snap arms of the cradle
    PK = dict(x=1.5, l=5.0, d=0.6, z=3.0, h=1.6)          # 1.0 mm of wall is left behind a pocket [the least a print shop recommends for MJF PA12]
    for s in (-1, 1):
        base -= Pos(PK["x"], s * (W / 2 - PK["d"] / 2), PK["z"]) * Box(PK["l"], PK["d"], PK["h"], align=FLAT)

    # charging pads and alignment magnets in the floor, at the end away from the antenna
    x_dock = -(in_l / 2 - 2.0)
    pads, magnets = [], []
    for s in (-1, 1):
        y_pad, y_mag = s * p["pogo_pitch"] / 2, s * 8.0
        base -= Pos(x_dock, y_pad, 0) * Cylinder(p["pogo_d"] / 2, t, align=FLAT)
        pads.append(Pos(x_dock, y_pad, 0) * Cylinder(p["pogo_d"] / 2, t, align=FLAT))
        base -= Pos(x_dock, y_mag, 0) * Cylinder(p["magnet_d"] / 2, p["magnet_t"], align=FLAT)
        magnets.append(Pos(x_dock, y_mag, 0) * Cylinder(p["magnet_d"] / 2, p["magnet_t"], align=FLAT))

    # opening for the plug of the lead harness, in front of the side-entry socket J1 on the board. The harness (five snap
    # leads joined in one plug) is a separate part: it is unplugged to take the module off or to replace a lead.
    # [JST SH is a board-level connector, not made for daily mating: the connector for the product is not selected.
    #  The opening has no seal drawn.]
    if leads:
        jx, jy = design.PARTS["J1"][2:4]
        x = design.BOARD["w"] / 2 - jx
        z_n, y_sock = z_pcb + p["pcb_t"], 7.6 + 2.0       # top of the board; front face of the socket
        hole = Pos(x, (y_sock + W / 2 + 0.5) / 2, z_n) * Box(9.0, W / 2 + 0.5 - y_sock, 3.2, align=FLAT)   # through the wall and the lid tongue
        base -= hole; lid -= hole
        y_in, y_out = y_sock + 0.1, W / 2 + 0.3
        lead_exit = Pos(x, (y_in + y_out) / 2, z_n + 0.15) * Box(8.6, y_out - y_in, 2.9, align=FLAT)          # plug
        lead_exit += Pos(x, W / 2 + 0.3 + 2.5, z_n - 0.6) * rounded_box(11.0, 5.0, 4.4, 1.2)                  # grip
        lead_exit += Pos(x, W / 2 + 5.3 + 5.0, z_n + 1.2) * Box(1.0 * leads, 10.0, 0.8, align=FLAT)           # first 10 mm of the five leads

    # cradle: one printed part, a tray the module is pressed into; two snap arms in its long walls catch the pockets of
    # the base. A flange with stitch holes runs round it: it is sewn to the thigh cuff or to the shank strap, as the
    # stitched-in sensor cradle of commercial motion-sensor straps. Nothing passes through to the skin side but thread.
    # The module is lifted out by the lid, which stands 9 mm above the walls. [Snap force not tested.]
    cw, cf, ch, gap, FL = 1.6, 1.5, 5.0, 0.3, 5.0
    cradle = Pos(0, 0, -cf) * rounded_box(L + 2 * (gap + cw), W + 2 * (gap + cw), cf + ch, p["fillet_out"] + gap + cw)
    cradle += Pos(0, 0, -cf) * rounded_box(L + 2 * (gap + cw + FL), W + 2 * (gap + cw + FL), 1.0, p["fillet_out"] + gap + cw + FL)
    cradle -= rounded_box(L + 2 * gap, W + 2 * gap, ch + 1, p["fillet_out"] + gap)
    # snap arm: a strip of the long wall, free along its underside and at one end, so it bends outwards over SNAP["L"].
    # Its catch has a 45 degree underside: the module comes out when it is pulled by hand, not by its own weight.
    yw = W / 2 + gap
    arm = Pos((SNAP["x0"] + PK["x"] + 2.4) / 2, yw + cw / 2, 0.6) * Box(PK["x"] + 2.4 - SNAP["x0"], cw + 1, 0.8, align=FLAT)        # slit under the arm
    arm += Pos(PK["x"] + 2.8, yw + cw / 2, 0.6) * Box(0.8, cw + 1, ch, align=FLAT)                                                 # slit at its free end
    catch = Pos(PK["x"], yw - SNAP["y"] / 2 - 0.15, PK["z"] + 0.2) * Box(PK["l"] - 1.0, SNAP["y"] + 0.3, PK["h"] - 0.4, align=FLAT)
    catch -= Pos(PK["x"], yw, PK["z"] + 0.2) * Rot(X=135) * Box(PK["l"], 3, 3, align=(C, MIN, MIN))
    for part, sign in ((arm, -1), (catch, 1)):
        for side in (part, mirror(part, Plane.XZ)):
            cradle = cradle - side if sign < 0 else cradle + side
    # stitch holes 1.5 mm every 5 mm, in the middle of the flange
    hx, hy = L / 2 + gap + cw + FL / 2, W / 2 + gap + cw + FL / 2
    pts = [(x, sy * hy) for sy in (-1, 1) for x in [-22.5 + 5 * k for k in range(10)]] + [(sx * hx, y) for sx in (-1, 1) for y in [-12.5 + 5 * k for k in range(6)]]
    holes = Pos(pts[0][0], pts[0][1], -cf) * Cylinder(0.75, 1.0, align=FLAT)
    for x, y in pts[1:]:
        holes += Pos(x, y, -cf) * Cylinder(0.75, 1.0, align=FLAT)
    cradle -= holes

    # lid: status light window and an orientation mark (points down the leg, to the foot: the lead exit of the thigh module then faces the knee)
    lid -= Pos(L / 2 - 7, 0, H - t) * Cylinder(0.9, t, align=FLAT)
    lid -= Pos(-4, 0, H - 0.4) * Box(8, 1.2, 0.4, align=FLAT)
    lid -= Pos(-10, 0, H - 0.4) * Cylinder(1.4, 0.4, align=FLAT)

    # dummy parts for the fit check
    pcb = Pos(0, 0, z_pcb) * Box(p["pcb_l"], p["pcb_w"], p["pcb_t"], align=FLAT)
    for x, y in screws:
        pcb -= Pos(x, y, z_pcb) * Cylinder(1.2, p["pcb_t"], align=FLAT)
    battery = Pos(0, 0, t) * Box(p["bat_l"], p["bat_w"], p["bat_t"], align=FLAT)
    z_top = z_pcb + p["pcb_t"]
    # Seeed XIAO nRF52840 Sense soldered flat on the carrier: antenna at the +x end, USB-C towards the middle
    x_xiao = p["pcb_l"] / 2 - 0.55 - p["xiao_l"] / 2
    xiao = Pos(x_xiao, 0, z_top) * Box(p["xiao_l"], p["xiao_w"], p["xiao_t"], align=FLAT)
    z_x = z_top + p["xiao_t"]
    shield = Pos(x_xiao + 2.5, 0, z_x) * Box(11, 11, 2.0, align=FLAT)
    usb = Pos(x_xiao - p["xiao_l"] / 2 + 7.3 / 2 - 1.53, 0, z_x) * Box(7.3, 8.94, 3.21, align=FLAT)   # socket size and overhang from the Seeed 3D model
    # EMG front end ADS1292 (5 x 5 mm body) and its input parts on the free end of the carrier
    afe = Pos(design.BOARD["w"] / 2 - design.PARTS["U2"][2], design.PARTS["U2"][3] - design.BOARD["h"] / 2, z_top) * Box(5, 5, 1.0, align=FLAT)
    inputs = Pos(-p["pcb_l"] / 2 + 4.7, 7.6, z_top) * Box(8.0, 4.0, 4.3, align=FLAT)   # JST-SH socket of the electrode leads

    parts = {
        "base": (base, (0.93, 0.93, 0.91)),
        "lid": (lid, (0.16, 0.45, 0.62)),
        "pcb": (pcb, (0.10, 0.42, 0.22)),
        "battery": (battery, (0.72, 0.74, 0.78)),
        "xiao_board": (xiao, (0.08, 0.08, 0.10)),
        "xiao_shield": (shield, (0.78, 0.78, 0.76)),
        "xiao_usb": (usb, (0.70, 0.70, 0.72)),
        "emg_front_end": (afe, (0.15, 0.15, 0.15)),
        "emg_inputs": (inputs, (0.55, 0.42, 0.25)),
        "charge_pad_1": (pads[0], (0.85, 0.68, 0.25)),
        "charge_pad_2": (pads[1], (0.85, 0.68, 0.25)),
        "magnet_1": (magnets[0], (0.55, 0.55, 0.58)),
        "magnet_2": (magnets[1], (0.55, 0.55, 0.58)),
        "cradle": (cradle, (0.36, 0.40, 0.44)),
    }
    if leads:
        parts["lead_exit"] = (lead_exit, (0.14, 0.16, 0.18))
    for name, (shape, rgb) in parts.items():
        shape.label, shape.color = name, Color(*rgb)
    return p, {k: v[0] for k, v in parts.items()}


def snap_estimate(p, E=1700.0, mu=0.3, wall=1.6, height=3.6):
    """Beam estimate for the two snap arms of the cradle. E: tensile modulus of MJF PA12 in MPa [typical data-sheet value,
    not measured]; mu: friction PA12 on PA12 [assumed]. Not a test: a printed pair has to be pulled on a scale."""
    L = 1.5 + 2.0 - SNAP["x0"] - 2.0                      # root to the middle of the catch
    y = SNAP["y"]
    force = 3 * E * (height * wall ** 3 / 12) * y / L ** 3
    pull = 2 * force * (1 + mu) / (1 - mu)                # 45 degree face
    mass = 0.020                                          # module about 20 g [shell 6.6 g, cell and board estimated]
    return {"arm_length_mm": round(L, 1), "strain_percent": round(150 * wall * y / L ** 2, 2), "pull_out_force_N": round(pull, 1),
            "module_weight_N": round(mass * 9.81, 2), "holds_acceleration_g": round(pull / (mass * 9.81))}


def checks(p, parts):
    """Fit checks from FUSION-PLAN.md that can be computed. Volumes in mm3, mass for PA12 at 1.01 g/cm3."""
    names = list(parts)
    clash = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if {a, b} & {"charge_pad_1", "charge_pad_2", "magnet_1", "magnet_2"}:
                continue
            v = (parts[a] & parts[b]).volume if (parts[a] & parts[b]) is not None else 0.0
            if v > 0.01:
                clash[f"{a} / {b}"] = round(v, 2)
    box = (parts["base"] + parts["lid"]).bounding_box()
    cb = parts["cradle"].bounding_box()
    shell_mm3 = parts["base"].volume + parts["lid"].volume
    ant_x = p["pcb_l"] / 2 - 0.7
    mag_x = -(p["body_l"] / 2 - p["wall"] - 2.0)
    return {
        "outer_size_mm": [round(box.size.X, 1), round(box.size.Y, 1), round(box.size.Z, 1)],
        "cradle_size_mm": [round(cb.size.X, 1), round(cb.size.Y, 1), round(cb.size.Z, 1)],
        "height_on_fabric_mm": round(box.max.Z - cb.min.Z, 1),
        "shell_volume_mm3": round(shell_mm3),
        "shell_mass_g_pa12": round(shell_mm3 * 1.01e-3, 1),
        "interference_mm3": clash,
        "snap": snap_estimate(p),
        "magnet_to_antenna_end_mm": round(ant_x - mag_x - p["magnet_d"] / 2, 1),
        "free_above_battery_mm": round(p["bat_gap"], 2),
        "free_above_tallest_part_mm": round(p["top_gap"], 2),
    }


def main():
    OUT.mkdir(exist_ok=True)
    p, parts = build()
    assembly = Compound(label="sensor_module", children=list(parts.values()))
    export_step(assembly, OUT / "module.step")
    export_gltf(assembly, str(OUT / "module.glb"), binary=True, linear_deflection=0.05)
    _, shank = build(leads=0)                              # shank unit: same case without the plug opening
    export_gltf(Compound(label="sensor_module_shank", children=[shank[k] for k in ("base", "lid", "cradle")]), str(OUT / "module_shank.glb"), binary=True, linear_deflection=0.05)
    # shank unit as a full assembly for CAD: no plug opening, and a board without the EMG front end and its lead socket
    export_step(Compound(label="sensor_module_shank", children=[v for k, v in shank.items() if k not in ("emg_front_end", "emg_inputs")]), OUT / "module_shank.step")
    result = checks(p, parts)
    json.dump(result, open(OUT / "checks.json", "w"), indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
