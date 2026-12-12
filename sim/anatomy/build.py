"""
Right-leg anatomy for the clinician screen: bones and the muscles around the knee.

    python sim/anatomy/build.py        # downloads the parts once into data/bodyparts3d/, writes sim/anatomy/leg.json

Source: BodyParts3D, (c) The Database Center for Life Science, licensed under CC Attribution-Share Alike 2.1 Japan.
The meshes are simplified here; leg.json is a derived work under the same licence.
"""
import base64, sys
import csv
import json
import pathlib
import urllib.request

import numpy as np
import trimesh

HERE = pathlib.Path(__file__).parent
RAW = HERE.parent.parent / "data" / "bodyparts3d"
URL = "https://raw.githubusercontent.com/Kevin-Mattheus-Moerman/BodyParts3D/main/assets/BodyParts3D_data/stl/"
b64 = lambda a: base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


def case(name="module"):
    """Base and lid of the printed enclosure from cad/module.py (cad/out/module.glb): millimetres, X along the board,
    Z up from the underside that lies on the strap. z_pcb is where the underside of the board sits."""
    f = HERE.parent.parent / "cad" / "out" / f"{name}.glb"
    if not f.exists(): return None
    sc = trimesh.load(f); out = {}
    for key in ("base", "lid"):
        ms = []
        for node in sc.graph.nodes_geometry:
            T, name = sc.graph[node]
            if node.startswith(key + "_"): ms.append(sc.geometry[name].copy().apply_transform(T))
        m = trimesh.util.concatenate(ms); v = m.vertices * 1000
        v = np.c_[v[:, 0], -v[:, 2], v[:, 1]] if np.ptp(v[:, 1]) < np.ptp(v[:, 2]) else v      # glTF is y-up
        assert len(v) < 65536; out[key] = dict(v=b64(v.astype(np.float32)), f=b64(m.faces.astype(np.uint16)))
        out[key + "_box"] = [np.round(v.min(0), 2).tolist(), np.round(v.max(0), 2).tolist()]
    par = {r.split(",")[0]: r.split(",")[2] for r in open(HERE.parent.parent / "cad" / "parameters.csv").read().splitlines()[1:]}
    num = lambda k: float(par[k].split()[0])
    out["z_pcb"] = num("wall") + num("bat_t") + num("bat_gap")
    return out

def pcb(name="carrier"):
    """The routed carrier board as KiCad exports it (hw/out/carrier.glb), packed for the page: millimetres, centred on the
    board, z up from its underside. The solder mask is not kept as a sheet: copper under it is simply coloured as seen
    through the mask, which avoids two surfaces 0.015 mm apart flickering on screen."""
    f = HERE.parent.parent / "hw" / "out" / f"{name}.glb"
    if not f.exists(): return None
    sys.path.insert(0, str(f.parent.parent)); import design
    B = design.BOARD; sc = trimesh.load(f); V, C, F, n = [], [], [], 0
    for node in sc.graph.nodes_geometry:
        T, name = sc.graph[node]; g = sc.geometry[name]; c = np.array(g.visual.material.baseColorFactor, float)
        c = c / 255 if c.max() > 1 else c
        v = trimesh.transform_points(g.vertices, T) * 1000
        v = np.c_[v[:, 0] - B["x0"] - B["w"] / 2, -(v[:, 2] - B["y0"] - B["h"] / 2), v[:, 1]]
        if c[3] < 0.88 and c[1] > c[0]: continue                                  # solder mask sheet
        rgb = c[:3]
        if abs(c[0] - 0.7) < 0.02 and c[2] < 0.05: rgb = np.array([0.16, 0.30, 0.19])   # copper under mask
        elif v[:, 2].min() > -0.01 and v[:, 2].max() < B["t"] and len(g.faces) > 20 and abs(c[0] - 0.42) < 0.03: rgb = np.array([0.07, 0.16, 0.11])   # bare board in the gaps
        elif c[3] < 0.95: v[:, 2] += 0.03 * np.sign(v[:, 2].mean() - B["t"] / 2)        # silkscreen, lifted clear of the copper
        V.append(v); C.append(np.tile(rgb, (len(v), 1))); F.append(g.faces + n); n += len(v)
    V, C, F = np.vstack(V), np.vstack(C), np.vstack(F); assert n < 65536, n
    return dict(q=0.002, v=b64(np.round(V / 0.002).astype(np.int16)), c=b64((C * 255).astype(np.uint8)), f=b64(F.astype(np.uint16)),
                size=[B["w"], B["h"], B["t"]], top=float(V[:, 2].max()))

def load(fma):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / f"{fma}.stl"
    if not path.exists():
        urllib.request.urlretrieve(URL + f"{fma}.stl", path)
    m = trimesh.load(path)
    m.merge_vertices()
    return m


def main():
    rows = list(csv.DictReader(open(HERE / "parts.csv")))
    femur, tibia = load("FMA24474"), load("FMA24477")
    # knee axis: left-right line through the middle of the femoral condyles (lowest 28 mm of the femur)
    low = femur.vertices[femur.vertices[:, 2] < femur.bounds[0, 2] + 28]
    knee = [float(low[:, 0].mean()), float((low[:, 1].min() + low[:, 1].max()) / 2 + 6), float(low[:, 2].mean())]
    parts, total = [], 0
    for r in rows:
        m = load(r["fma"])
        if r["clip"]:
            # rigid parts cannot follow the joint: a muscle that crosses the knee is cut off short of it,
            # otherwise its end sticks out of the leg as soon as the knee bends
            side, z = r["clip"].split(":")
            m = m.slice_plane([0, 0, knee[2] + float(z)], [0, 0, 1 if side == "above" else -1], cap=True)
        n = int(r["faces"])
        if len(m.faces) > n:
            m = m.simplify_quadric_decimation(face_count=n)
        v = (m.vertices - knee).astype(np.float32)             # millimetres, origin at the knee
        parts.append(dict(name=r["name"], fma=r["fma"], group=r["group"], kind=r["kind"],
                          v=b64(v), f=b64(m.faces.astype(np.uint16))))
        total += len(m.faces)
    # hip joint: centre of the femoral head (the medial part of the top 45 mm of the femur)
    top = femur.vertices[(femur.vertices[:, 2] > femur.bounds[1, 2] - 45) & (femur.vertices[:, 0] > femur.vertices[:, 0].max() - 46)]
    hip = [float(top[:, 0].mean()), float(top[:, 1].mean()), float(top[:, 2].mean())]
    skin = load("FMA7163")
    c = skin.triangles_center
    legs = (c[:, 2] < hip[2] - 15) & (np.abs(c[:, 0]) < 205)

    def add(mesh, name, group, kind, faces=None):
        nonlocal total
        if faces and len(mesh.faces) > faces:
            mesh = mesh.simplify_quadric_decimation(face_count=faces)
        parts.append(dict(name=name, fma="FMA7163", group=group, kind=kind,
                          v=b64((mesh.vertices - knee).astype(np.float32)), f=b64(mesh.faces.astype(np.uint16))))
        total += len(mesh.faces)

    def sub(mask):
        m = skin.copy()
        m.update_faces(mask)
        m.remove_unreferenced_vertices()
        return m

    def neutral(m):
        """Neutral figure, no hole and no bite: at the top of the thigh whatever sticks out near the midline is pressed
        back to the front level of the thigh and onto a thin inner wall 12 mm from the midline."""
        mv = m.vertices.copy()
        top = (mv[:, 2] > hip[2] - 170) & (mv[:, 2] < hip[2] + 70)
        ref = top & (mv[:, 0] < -60) & (mv[:, 0] > -110)
        if ref.any():
            mid = top & (mv[:, 0] > -55)
            mv[mid, 1] = np.maximum(mv[mid, 1], np.percentile(mv[ref, 1], 15))
        mv[top & (mv[:, 0] > -12), 0] = -12
        m.vertices = mv
        return m

    # the seated figure, skin of the exercised leg included, is made and posed in Blender: sim/figure/pose.py
    fig = json.loads((HERE.parent / "figure" / "figure.json").read_text())
    parts.append(dict(name="seated figure", fma="", group="torso", kind="figure", v=fig["v"], f=fig["f"], leg=fig["leg"], shank=fig["shank"]))
    total += fig["faces"]
    # its exercised leg (exported with a straight knee) back in the frame of the standing atlas leg, for placing what is worn
    dec = lambda k, t: np.frombuffer(base64.b64decode(fig[k]), t)
    fv, ff, fl = dec("v", np.float32).reshape(-1, 3).astype(float), dec("f", np.uint16).reshape(-1, 3), dec("leg", np.float32)
    r = fv + np.array([0, hip[2] - knee[2] - (hip[1] - knee[1]), -(hip[1] - knee[1]) - (hip[2] - knee[2])])
    in_leg = np.c_[r[:, 0], -r[:, 2], r[:, 1]] + knee
    leg_skin = trimesh.Trimesh(in_leg, ff[(fl[ff] > 0.5).all(axis=1)], process=False)
    from scipy.spatial import cKDTree
    skin_tree, skin_sw = cKDTree(in_leg), dec("shank", np.float32)
    follows = lambda pts: skin_sw[skin_tree.query(np.asarray(pts, float))[1]]      # how much a point on the skin moves with the shank
    # where each measured muscle lies under the skin: the page tints this patch of skin while the muscle works
    from scipy.spatial import cKDTree
    over = {}
    for key in ("vm", "rf"):
        mv = np.vstack([np.frombuffer(base64.b64decode(p["v"]), np.float32).reshape(-1, 3) for p in parts if p["kind"] == key]) + knee
        d = cKDTree(mv).query(in_leg)[0]
        w = np.clip((d.min() + 22 - d) / 16, 0, 1) * (fl > 0.5) * np.clip((330 - (in_leg[:, 2] - knee[2])) / 40, 0, 1)
        over[key] = w
        parts[-1][key] = b64((w * w * (3 - 2 * w)).astype(np.float32))
        print(key, "skin over muscle: nearest", round(float(d.min()), 1), "mm, tinted vertices", int((w > 0).sum()))

    # ---- what the patient wears, placed on the skin of the standing model (z is measured from the knee axis) ----
    N = 72
    ang = np.linspace(0, 2 * np.pi, N, endpoint=False)

    def outline(z):
        """Skin cross-section at height z as radius over angle around its own centre."""
        p = leg_skin.section(plane_origin=[0, 0, knee[2] + z], plane_normal=[0, 0, 1]).discrete
        p = max(p, key=lambda q: np.ptp(q[:, :2], axis=0).prod())[:, :2]          # the outer loop
        ctr = p.mean(0)
        a = np.arctan2(p[:, 1] - ctr[1], p[:, 0] - ctr[0])
        r = np.hypot(p[:, 0] - ctr[0], p[:, 1] - ctr[1])
        o = np.argsort(a)
        return ctr, np.interp(ang, a[o], r[o], period=2 * np.pi)

    def on_skin(z, a, lift=0.0):
        """Point on the skin at height z in direction a (radians in the horizontal plane), and the outward direction."""
        ctr, r = outline(z)
        d = np.array([np.cos(a), np.sin(a)])
        rr = np.interp(a % (2 * np.pi), ang, r, period=2 * np.pi) + lift
        return [float(ctr[0] + d[0] * rr - knee[0]), float(ctr[1] + d[1] * rr - knee[1]), float(z)], [float(d[0]), float(d[1]), 0.0]

    def strap(z, width=25.0, thick=2.5):
        rings = []
        for dz in (-width / 2, width / 2):
            ctr, r = outline(z + dz)
            for rad in (r + 0.5, r + 0.5 + thick):
                rings.append(np.c_[ctr[0] + np.cos(ang) * rad, ctr[1] + np.sin(ang) * rad, np.full(N, knee[2] + z + dz)])
        v = np.vstack(rings)                                   # rings: low-inner, low-outer, high-inner, high-outer
        f = []
        for a_, b_ in ((1, 3), (2, 0), (0, 1), (3, 2)):        # outer wall, inner wall, lower rim, upper rim
            for i in range(N):
                j = (i + 1) % N
                f += [[a_ * N + i, a_ * N + j, b_ * N + j], [a_ * N + i, b_ * N + j, b_ * N + i]]
        return trimesh.Trimesh(v, np.array(f), process=False)

    A = lambda x, y: float(np.arctan2(y, x))                   # direction: x + = patient's left (medial for the right leg), y - = front
    Z_THIGH, Z_SHANK = 150.0, -120.0
    add(strap(Z_THIGH), "thigh strap", "thigh", "strap")
    add(strap(Z_SHANK), "shank strap", "shank", "strap")
    mod_a, mod_b = A(-0.35, -1.0), A(-0.45, -1.0)              # both modules on the front, slightly to the outside
    def over_muscle(key, z):
        """Direction (around the thigh, at height z) of the skin that lies closest over the muscle."""
        near = np.abs(in_leg[:, 2] - knee[2] - z) < 12
        best = in_leg[near][np.argsort(-over[key][near])[:6]].mean(0)
        ctr, _ = outline(z)
        return A(best[0] - ctr[0], best[1] - ctr[1])

    sites = {                                                  # electrode pairs along the muscle, 20 mm apart, on the skin over it
        "rf": [(z, over_muscle("rf", 210.0)) for z in (220.0, 200.0)],     # rectus femoris, front of the thigh
        "vm": [(z, over_muscle("vm", 85.0)) for z in (95.0, 75.0)],        # vastus medialis, lower inner front
        # reference (right-leg-drive) electrode away from both muscles: lateral side of the distal thigh, over the
        # iliotibial tract [design choice, not validated on a person]
        "ref": [(70.0, A(-1.0, 0.1))],
    }
    rig = dict(modules=[], electrodes=[], leads=[])
    for group, z, a in (("thigh", Z_THIGH, mod_a), ("shank", Z_SHANK, mod_b)):
        p, n = on_skin(z, a, lift=3.0)
        rig["modules"].append(dict(group=group, p=p, n=n))
    for name, pts in sites.items():
        for z, a in pts:
            p, n = on_skin(z, a, lift=0.7)        # disposable gel electrode on the skin, snap stud outwards
            rig["electrodes"].append(dict(group="thigh", ch=name, p=p, n=n, w=float(follows([np.array(p) + knee])[0])))
            # lead from the module's lead exit to the snap, laid along the skin
            da = (a - mod_a + np.pi) % (2 * np.pi) - np.pi
            z_exit = Z_THIGH + (16.0 if z > Z_THIGH else -16.0)
            pts = [on_skin(z_exit + (z - z_exit) * q, mod_a + da * q, lift=3.5 + 3.0 * np.sin(np.pi * q))[0] for q in np.linspace(0.0, 1.0, 9)]
            rig["leads"].append(dict(group="thigh", pts=pts))
    rig["pcb"] = pcb()
    rig["pcb_shank"] = pcb("shank")
    rig["case"] = case()
    rig["case_shank"] = case("module_shank")
    out = dict(seat=fig["seat"], figure_knee=fig["knee"], figure_source=fig["source"], rig=rig, hip=[hip[k] - knee[k] for k in range(3)], midline_x=float(-knee[0]), source="BodyParts3D, (c) The Database Center for Life Science, CC BY-SA 2.1 Japan; simplified",
               axes="x: patient's left (+), y: back (+), z: up (+); mm; origin at the knee axis; standing pose, knee straight",
               femur_top_z=float(femur.bounds[1, 2] - knee[2]), tibia_bottom_z=float(tibia.bounds[0, 2] - knee[2]), parts=parts)
    json.dump(out, open(HERE / "leg.json", "w"), separators=(",", ":"))
    print("parts", len(parts), "faces", total, "knee", np.round(knee, 1), "size", round((HERE / "leg.json").stat().st_size / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
