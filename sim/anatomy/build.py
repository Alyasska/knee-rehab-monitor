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
    for key in ("base", "lid", "lead_exit", "cradle"):
        ms = []
        for node in sc.graph.nodes_geometry:
            T, name = sc.graph[node]
            if node.startswith(key + "_"): ms.append(sc.geometry[name].copy().apply_transform(T))
        if not ms: continue                                    # the shank module has no lead exit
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

    def add(mesh, name, group, kind, faces=None, w=None):
        nonlocal total
        if faces and len(mesh.faces) > faces:
            mesh = mesh.simplify_quadric_decimation(face_count=faces)
        parts.append(dict(name=name, fma="FMA7163", group=group, kind=kind,
                          v=b64((mesh.vertices - knee).astype(np.float32)), f=b64(mesh.faces.astype(np.uint16))))
        if w is not None:
            parts[-1]["w"] = b64(np.asarray(w, np.float32))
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
    follows = lambda pts: skin_sw[skin_tree.query(np.asarray(pts, float), k=8)[1]].mean(axis=1)      # how much a point on the skin moves with the shank (mean of the 8 nearest skin vertices, so an edge stays smooth)
    # where each measured muscle lies under the skin: the page tints this patch of skin while the muscle works
    from scipy.spatial import cKDTree
    over = {}
    for key in ("vm", "rf"):
        mv = np.vstack([np.frombuffer(base64.b64decode(p["v"]), np.float32).reshape(-1, 3) for p in parts if p["kind"] == key]) + knee
        d = cKDTree(mv).query(in_leg)[0]
        w = np.clip((d.min() + 22 - d) / 16, 0, 1) * (fl > 0.5) * np.clip((330 - (in_leg[:, 2] - knee[2])) / 40, 0, 1)
        if key == "rf":                           # the lower third of the atlas rectus femoris is tendon: only the belly is tinted
            w = w * np.clip((in_leg[:, 2] - knee[2] - 100) / 50, 0, 1)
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
            for rad in (r + 1.0, r + 1.0 + thick):
                rings.append(np.c_[ctr[0] + np.cos(ang) * rad, ctr[1] + np.sin(ang) * rad, np.full(N, knee[2] + z + dz)])
        v = np.vstack(rings)                                   # rings: low-inner, low-outer, high-inner, high-outer
        f = []
        for a_, b_ in ((1, 3), (2, 0), (0, 1), (3, 2)):        # outer wall, inner wall, lower rim, upper rim
            for i in range(N):
                j = (i + 1) % N
                f += [[a_ * N + i, a_ * N + j, b_ * N + j], [a_ * N + i, b_ * N + j, b_ * N + i]]
        return trimesh.Trimesh(v, np.array(f), process=False)

    def shell(z0, z1, lo, hi, a0=None, a1=None, step=8.0):
        """A layer of material that follows the skin between heights z0 and z1, from lo to hi mm off the skin: all the
        way round, or only between directions a0 and a1."""
        zs = np.linspace(z0, z1, max(2, int(round((z1 - z0) / step)) + 1))
        ring = a0 is None
        aa = ang if ring else np.linspace(a0, a1, max(2, int(round(abs(a1 - a0) / (2 * np.pi / N))) + 1))
        na, nz = len(aa), len(zs)
        v = []
        for off in (lo, hi):
            for z in zs:
                ctr, r = outline(z)
                rad = np.interp(aa % (2 * np.pi), ang, r, period=2 * np.pi) + off
                v.append(np.c_[ctr[0] + np.cos(aa) * rad, ctr[1] + np.sin(aa) * rad, np.full(na, knee[2] + z)])
        idx = lambda layer, iz, ia: (layer * nz + iz) * na + ia % na
        f = []
        quad = lambda a, b, c, d: f.extend([[a, b, c], [a, c, d]])
        for ia in range(na if ring else na - 1):
            for iz in range(nz - 1):
                quad(idx(1, iz, ia), idx(1, iz, ia + 1), idx(1, iz + 1, ia + 1), idx(1, iz + 1, ia))      # outer face
                quad(idx(0, iz, ia + 1), idx(0, iz, ia), idx(0, iz + 1, ia), idx(0, iz + 1, ia + 1))      # inner face
            quad(idx(0, 0, ia), idx(0, 0, ia + 1), idx(1, 0, ia + 1), idx(1, 0, ia))                      # lower edge
            quad(idx(1, nz - 1, ia), idx(1, nz - 1, ia + 1), idx(0, nz - 1, ia + 1), idx(0, nz - 1, ia))  # upper edge
        if not ring:
            for ia in (0, na - 1):
                for iz in range(nz - 1):
                    quad(idx(0, iz, ia), idx(1, iz, ia), idx(1, iz + 1, ia), idx(0, iz + 1, ia))
        return trimesh.Trimesh(np.vstack(v), np.array(f), process=False)

    A = lambda x, y: float(np.arctan2(y, x))                   # direction: x + = patient's left (medial for the right leg), y - = front
    Z_THIGH, Z_SHANK = 150.0, -120.0
    # Thigh cuff. The base is a product that can be bought: an adjustable neoprene thigh wrap, a contoured strip that
    # wraps round the thigh and closes with hook straps on its own loop-faced outer side (reference: Mueller Adjustable
    # Thigh Support, item 4491, for 38 to 88 cm round the thigh; wraps of this kind are listed at about 660 x 235 mm, 3 mm
    # thick). A one-size strip is too long for a lean thigh: its inner end would come round under the sensors, so the
    # strip is cut to a size class so that the two ends lie double over WRAP degrees of the back of the thigh, and because
    # the thigh tapers the strip is a curved band, longer at the top. Nothing is pulled over the operated knee. Added to it: five grommets that hold the snap connectors of the
    # leads (the disposable electrodes are snapped on from the inside before the cuff is put on), the sewn-on cradle
    # of the module, lead clips and a printed mark for the patella. The leads run on the outside, so a lead can be replaced.
    # Lower edge 20 mm above the patella, so the cuff stays clear of the dressing and does not fold when the knee bends.
    CUFF_H, WRAP = 235.0, 80.0                                 # height [typical listed size of such wraps]; degrees of the thigh the outer end lies double
    CUFF_LO, CUFF_IN, CUFF_T = 40.0, 2.2, 3.0                  # lower edge above the knee axis; gap for the electrodes; thickness
    CUFF_HI = CUFF_LO + CUFF_H
    # what is worn moves with the skin under it: each vertex carries the bend weight of the nearest skin vertex
    def worn(m, name, kind):
        add(m, name, "thigh", kind, w=follows(m.vertices))
        if kind == "cuff":                        # the tint of the working muscle shows through the cuff: same weights as the skin under it
            near = skin_tree.query(m.vertices, k=4)[1]
            for key in ("vm", "rf"):
                wk = over[key][near].mean(axis=1)
                parts[-1][key] = b64((wk * wk * (3 - 2 * wk)).astype(np.float32))
    worn(shell(CUFF_LO, CUFF_HI, CUFF_IN, CUFF_IN + CUFF_T), "thigh cuff", "cuff")
    TOP = CUFF_IN + CUFF_T                                     # outer face of the cuff, mm off the skin
    deg = np.radians
    radius = lambda z, a: float(np.interp(a % (2 * np.pi), ang, outline(z)[1], period=2 * np.pi))
    girth = lambda z: float(np.hypot(*np.diff(np.c_[np.cos(np.r_[ang, ang[0]]) * np.r_[outline(z)[1], outline(z)[1][0]], np.sin(np.r_[ang, ang[0]]) * np.r_[outline(z)[1], outline(z)[1][0]]], axis=0).T).sum())
    Z_MID = (CUFF_LO + CUFF_HI) / 2
    A_EDGE = 160.0                                             # direction of the edge of the outer end (180 = straight outwards)
    a_in = A_EDGE - WRAP                                       # where the inner end stops, under the outer end
    print("cuff: girth", [round(girth(z)) for z in (CUFF_LO, Z_MID, CUFF_HI)], "mm at the lower edge, middle, upper edge")
    worn(shell(CUFF_LO, CUFF_HI, TOP + 0.05, TOP + 0.05 + CUFF_T, deg(a_in), deg(A_EDGE)), "cuff outer end", "flap")
    for z0, z1 in ((CUFF_LO, CUFF_LO + 5), (CUFF_HI - 5, CUFF_HI)):          # bound edges
        worn(shell(z0, z1, CUFF_IN - 0.3, TOP + 0.35), "edge binding", "trim")
    STRAPS, STRAP_OUT = ((75.0, 125.0), (175.0, 225.0)), 40.0  # the two hook straps on the outer end; how far they reach past its edge
    r_e = radius(Z_MID, deg(A_EDGE))
    def tongue(z0, z1, a0, length, lo, hi, r_end=14.0, nz=8, ds=2.0):
        """A strap lying on the cuff: from direction a0 it runs `length` mm round the thigh and ends in a rounded tip.
        lo and hi (mm off the skin) are numbers, or functions of the distance along the strap."""
        f_lo, f_hi = (lo if callable(lo) else lambda _: lo), (hi if callable(hi) else lambda _: hi)
        zc, hh = (z0 + z1) / 2, (z1 - z0) / 2
        ss = np.r_[np.arange(0.0, length - r_end, ds), np.linspace(length - r_end, length - 0.4, 12)]
        v = []
        for layer in (f_lo, f_hi):
            for sx in ss:
                h = hh if sx < length - r_end else hh - r_end + np.sqrt(max(r_end ** 2 - (sx - (length - r_end)) ** 2, 0.0))
                a = a0 + sx / r_e
                for z in np.linspace(zc - h, zc + h, nz):
                    ctr, r = outline(z)
                    rad = np.interp(a % (2 * np.pi), ang, r, period=2 * np.pi) + layer(sx)
                    v.append([ctr[0] + np.cos(a) * rad, ctr[1] + np.sin(a) * rad, knee[2] + z])
        ns = len(ss); idx = lambda layer, i, j: (layer * ns + i) * nz + j
        f = []; quad = lambda a_, b_, c_, d_: f.extend([[a_, b_, c_], [a_, c_, d_]])
        for i in range(ns - 1):
            for j in range(nz - 1):
                quad(idx(1, i, j), idx(1, i + 1, j), idx(1, i + 1, j + 1), idx(1, i, j + 1))
                quad(idx(0, i + 1, j), idx(0, i, j), idx(0, i, j + 1), idx(0, i + 1, j + 1))
            for j in (0, nz - 1):
                quad(idx(0, i, j), idx(0, i + 1, j), idx(1, i + 1, j), idx(1, i, j))
        for i in (0, ns - 1):
            for j in range(nz - 1):
                quad(idx(0, i, j), idx(1, i, j), idx(1, i, j + 1), idx(0, i, j + 1))
        return trimesh.Trimesh(np.array(v), np.array(f), process=False)

    BACK = 34.0                                                # how much of each strap is sewn onto the outer end
    for z0, z1 in STRAPS:
        # on the outer end the strap lies on its fabric; past the edge it drops onto the cuff and holds there
        step = lambda sx: float(np.clip((BACK + 5.0 - sx) / 5.0, 0.0, 1.0)) * (CUFF_T + 0.05)
        worn(tongue(z0, z1, deg(A_EDGE) - BACK / r_e, BACK + STRAP_OUT, lambda sx: TOP + 0.08 + step(sx), lambda sx: TOP + 1.5 + step(sx)), "hook strap", "tab")
    m = strap(Z_SHANK, width=38.0)                             # wider than the cradle is across
    add(m, "shank strap", "shank", "strap", w=follows(m.vertices))
    mod_a, mod_b = A(-0.35, -1.0), A(-0.45, -1.0)              # both modules on the front, slightly to the outside
    # ---- electrode sites after the SENIAM recommendations for the quadriceps (Hermens et al. 2000, seniam.org) ----
    # bony landmarks from the atlas bones, in the same frame as the skin
    bone = lambda name: next(np.frombuffer(base64.b64decode(q["v"]), np.float32).reshape(-1, 3) for q in parts if q["name"] == name)
    hb, pat, fem = bone("right hip bone"), bone("right patella"), bone("right femur")
    up = hb[hb[:, 2] > hip[2] - knee[2] + 60]
    asis = up[np.argmin(up[:, 1])]                                             # anterior superior iliac spine: foremost point of the iliac crest
    pat_top = np.array([pat[:, 0].mean(), pat[:, 1].min(), pat[:, 2].max()])   # superior edge of the patella
    low = fem[np.abs(fem[:, 2]) < 8]
    joint_med = np.array([low[:, 0].max(), -20.0, 0.0])                        # medial joint space, in front of the medial collateral ligament

    def closed(z):
        try:
            _, r = outline(z)
            return r.max() < 2.2 * r.min()
        except ValueError:
            return False

    Z_TOP = next(z for z in np.arange(340.0, 200.0, -5.0) if leg_skin.section(plane_origin=[0, 0, knee[2] + z], plane_normal=[0, 0, 1]) is not None and closed(z))
    print('thigh outline closed up to', Z_TOP)
    Z_TOP_OLD = 320.0                                                              # highest level where the thigh is a closed outline

    def to_skin(pt):
        """(z, direction) of the skin point that lies radially outside pt."""
        ctr, _ = outline(min(pt[2], Z_TOP))
        return float(pt[2]), A(pt[0] + knee[0] - ctr[0], pt[1] + knee[1] - ctr[1])

    def on_line(p0, p1, q):
        """Point at fraction q of the line p0 - p1 laid over the skin: a straight line on the unrolled surface, (z, direction)."""
        (z0, a0), (z1, a1) = to_skin(p0), to_skin(p1)
        return z0 + (z1 - z0) * q, a0 + ((a1 - a0 + np.pi) % (2 * np.pi) - np.pi) * q

    def over_muscle(key, z):
        """Direction (around the thigh, at height z) of the skin that lies closest over the muscle."""
        near = np.abs(in_leg[:, 2] - knee[2] - z) < 12
        ctr, _ = outline(z)
        d = in_leg[near][:, :2] - ctr                          # middle of the patch of skin over the muscle: weighted mean direction
        u = (d / np.linalg.norm(d, axis=1)[:, None] * (over[key][near] ** 2)[:, None]).sum(0)
        return A(u[0], u[1])

    def pair(key, p0, p1, q, across=False, gap=20.0):
        """Two electrodes gap mm apart (centre to centre), set along the line p0 - p1 or across it. The level along the limb is
        fraction q of that line (the SENIAM rule). Around the limb the pair is centred on the skin over the belly of the muscle
        in the atlas: on a person the line is a way to find the belly, here the belly is known, and the atlas bones and the
        skin of the figure do not match well enough for the landmark line alone to land on it."""
        (z, a), (zb, ab) = on_line(p0, p1, q), on_line(p0, p1, q + 0.02)
        # along the limb too: if the level from the line falls outside the middle half of the patch of skin over the
        # muscle, the pair goes to the middle of that patch
        zs, ws = in_leg[:, 2] - knee[2], over[key] ** 2
        o = np.argsort(zs); cw = np.cumsum(ws[o]) / ws.sum()
        lo, mid, hi = (float(zs[o][np.searchsorted(cw, f)]) for f in (0.25, 0.5, 0.75))
        print(key, "level from the SENIAM line", round(z), "mm; middle half of the patch over the muscle", round(lo), "to", round(hi), "mm")
        if not lo <= z <= hi:
            zb, z = zb - z + mid, mid
        # and the cuff sets where a pair can be
        zc = float(np.clip(z, CUFF_LO + 25, CUFF_HI - 32))      # every grommet at least 22 mm from an edge
        if zc != z:
            print(key, "moved from", round(z), "to", round(zc), "mm to stay inside the cuff")
            zb, z = zb - z + zc, zc
        ab, a = ab - a + over_muscle(key, z), over_muscle(key, z)
        r = float(np.interp(a % (2 * np.pi), ang, outline(z)[1], period=2 * np.pi))
        t = np.array([zb - z, r * (ab - a)]); t /= np.linalg.norm(t)           # unit step along the line: (dz, arc length)
        if across:
            t = np.array([-t[1], t[0]])
        return [(z + s * gap / 2 * t[0], a + s * gap / 2 * t[1] / r) for s in (1, -1)]

    sites = {
        # rectus femoris: 50 % of the line ASIS - superior edge of the patella, electrodes along that line
        "rf": pair("rf", asis, pat_top, 0.5),
        # vastus medialis: 80 % of the line ASIS - medial joint space, electrodes almost perpendicular to that line
        "vm": pair("vm", asis, joint_med, 0.8, across=True),
        # reference (driven by the RLD output): outer side of the distal thigh just above the lateral epicondyle, over the
        # iliotibial tract: tendon and bone under it, no muscle belly; below the lower hook strap [design choice, not the SENIAM site]
        "ref": [(CUFF_LO + 23.0, float(deg(205.0)))],
    }
    print("ASIS", np.round(asis), "patella top", np.round(pat_top), "medial joint space", np.round(joint_med))
    for k_, v_ in sites.items():
        print(k_, [(round(z), round(float(np.degrees(a)))) for z, a in v_])
    # mark on the lower edge of the cuff that is set over the middle of the patella when the cuff is put on
    a_pat = to_skin(np.array([pat[:, 0].mean(), pat[:, 1].min(), pat[:, 2].mean()]))[1]
    MARK_Z = CUFF_LO + 14.0                                    # a printed arrowhead on the cuff, pointing at the knee
    EXIT = -1.0                                                # the lead exit faces the knee: three of the five electrodes are below the module
    sys.path.insert(0, str(HERE.parent.parent / 'hw')); import design
    X_EXIT = design.PARTS['J1'][2] - design.BOARD['w'] / 2     # along the module, towards increasing direction angle as worn
    SEAT = 1.5                                                 # underside of the module above the fabric: the floor of the sewn-on cradle
    rig = dict(modules=[], electrodes=[], leads=[])
    rig["pcb"] = pcb()
    rig["pcb_shank"] = pcb("shank")
    rig["case"] = case()
    rig["case_shank"] = case("module_shank")
    ex = np.frombuffer(base64.b64decode(rig["case"]["lead_exit"]["v"]), np.float32).reshape(-1, 3)
    Y_STUB = float(ex[:, 1].max())                             # how far the stub of cable reaches from the middle of the module
    LIFT_STUB = TOP + SEAT + 0.5 + float(ex[ex[:, 1] > Y_STUB - 0.1][:, 2].mean())   # and how high above the skin it ends

    for group, z, a in (("thigh", Z_THIGH, mod_a), ("shank", Z_SHANK, mod_b)):
        p, n = on_skin(z, a, lift=(TOP if group == "thigh" else 3.5) + SEAT)   # in its cradle, sewn to the cuff or to the shank strap
        rig["modules"].append(dict(group=group, p=p, n=n, w=float(follows([np.array(p) + knee])[0])))
    r_mod = float(np.interp(mod_a % (2 * np.pi), ang, outline(Z_THIGH)[1], period=2 * np.pi))
    rel = lambda a: (a - mod_a + np.pi) % (2 * np.pi) - np.pi
    for name, pts in sites.items():
        for z, a in pts:
            p, n = on_skin(z, a, lift=0.7)        # disposable gel electrode on the skin, snap stud outwards
            rig["electrodes"].append(dict(group="thigh", ch=name, p=p, n=n, w=float(follows([np.array(p) + knee])[0])))
    # leads: all five leave the module through its one exit, as drawn with the case, and run on the outside of the cuff to
    # the snap studs. The two leads of a pair run side by side and part 22 mm before the studs. Guides hold them at the turns.
    a_e, z_e = mod_a + X_EXIT / r_mod, Z_THIGH + EXIT * (Y_STUB - 1.0)        # end of the stub of cable drawn with the case
    WIRE, SNAP = TOP + 1.3, TOP + 2.2                          # height of a lead lying on the cuff, and at its snap connector
    mean_a = lambda pts: float(np.arctan2(np.mean([np.sin(a) for _, a in pts]), np.mean([np.cos(a) for _, a in pts])))
    near = lambda a, ref: ref + ((a - ref + np.pi) % (2 * np.pi) - np.pi)    # the same direction, written close to ref
    start = [(z_e, a_e, LIFT_STUB), (z_e - 9.0, a_e, WIRE)]
    a_rf, a_vm, (z_ref, a_ref) = near(mean_a(sites["rf"]), a_e), near(mean_a(sites["vm"]), a_e), sites["ref"][0]
    a_run = a_rf - 12.0 / r_mod                                # the rectus femoris pair goes up past the outer end of the module
    routes = {
        "vm": [(z_e - 22.0, a_e + 6.0 / r_mod, WIRE), (88.0, a_e + 0.6 * (a_vm - a_e), WIRE)],
        "rf": [(z_e - 13.0, a_e - 8.0 / r_mod, WIRE), (z_e - 13.0, a_run + 8.0 / r_mod, WIRE), (z_e - 5.0, a_run, WIRE), (226.0, a_run, WIRE)],
        "ref": [(z_e - 24.0, a_e - 10.0 / r_mod, WIRE), (64.0, near(a_ref, a_e) + 14.0 / r_mod, WIRE)],
    }
    guides = [(z_e - 11.0, a_e, 9.0, 5.0)]                      # (level, direction, length round the thigh, height): all five leads under one
    for name, pts in sites.items():
        trunk = start + routes[name]
        zm, am = float(np.mean([z for z, _ in pts])), near(mean_a(pts), a_e)
        z0, a0, _ = trunk[-1]
        L_ = np.hypot(zm - z0, (am - a0) * r_mod)
        if len(pts) > 1 and L_ > 30:
            q = 1.0 - 22.0 / L_
            trunk.append((z0 + (zm - z0) * q, a0 + (am - a0) * q, WIRE))         # where the pair parts
        za, aa_, _ = trunk[len(start) + (1 if name != "rf" else 3)]
        guides.append((za, aa_, 8.0, 6.0) if name == "rf" else (za, aa_, 7.0, 7.0))
        for k, (z, a) in enumerate(pts):
            off = (k - (len(pts) - 1) / 2) * 2.8                                  # side by side, 2.8 mm apart
            way = [trunk[0]] + [(zz + off * 0.7, dd + off * 0.7 / r_mod, ll) for zz, dd, ll in trunk[1:]] + [(z, near(a, a_e), SNAP)]
            out_ = []
            for (z1, a1, l1), (z2, a2, l2) in zip(way, way[1:]):
                n_ = max(2, int(np.hypot(z2 - z1, (a2 - a1) * r_mod) / 7))
                for q in np.linspace(0.0, 1.0, n_, endpoint=False):
                    out_.append(on_skin(z1 + (z2 - z1) * q, a1 + (a2 - a1) * q, lift=l1 + (l2 - l1) * q)[0])
            out_.append(on_skin(z, a, lift=SNAP)[0])
            rig["leads"].append(dict(group="thigh", ch=name, pts=out_, w=[float(x) for x in follows(np.array(out_) + knee)]))
    for z, a, la, lz in guides:
        worn(shell(z - lz / 2, z + lz / 2, TOP + 0.05, TOP + 3.1, a - la / 2 / r_mod, a + la / 2 / r_mod, step=3.0), "lead guide", "tab")
    rig["cuff_top"] = TOP
    pm, nm = on_skin(MARK_Z, a_pat, lift=TOP + 1.5)
    rig["mark"] = dict(p=pm, n=nm, w=float(follows([np.array(pm) + knee])[0]))
    # what is put on the strip, for cad/cuff.py: s = distance back from the edge of the outer end, measured round the
    # thigh at that height; y = height above the lower edge
    def back(z, a):
        t = ((deg(A_EDGE) - a) % (2 * np.pi)) / 60
        return float(sum(radius(z, deg(A_EDGE) - (k + 0.5) * t) * t for k in range(60)))
    ys = np.linspace(0.0, CUFF_H, 8)
    rig["cuff"] = dict(height=CUFF_H, thickness=CUFF_T, wrap_deg=WRAP, lower_edge_above_knee_axis=CUFF_LO,
                       profile=[dict(y=float(y), girth=girth(CUFF_LO + y), length=girth(CUFF_LO + y) + back(CUFF_LO + y, deg(a_in))) for y in ys],
                       straps=[dict(y0=z0 - CUFF_LO, y1=z1 - CUFF_LO, out=STRAP_OUT, sewn=BACK) for z0, z1 in STRAPS],
                       mark=back(CUFF_LO, a_pat),
                       module=dict(s=back(Z_THIGH, mod_a), y=Z_THIGH - CUFF_LO, exit_s=back(Z_THIGH, a_e), exit_y=z_e - CUFF_LO),
                       grommets=[dict(ch=name, s=back(z, a), y=z - CUFF_LO) for name, pts in sites.items() for z, a in pts],
                       guides=[dict(s=back(z, a), y=z - CUFF_LO) for z, a, _, _ in guides])
    out = dict(seat=fig["seat"], figure_knee=fig["knee"], figure_source=fig["source"], rig=rig, hip=[hip[k] - knee[k] for k in range(3)], midline_x=float(-knee[0]), source="BodyParts3D, (c) The Database Center for Life Science, CC BY-SA 2.1 Japan; simplified",
               axes="x: patient's left (+), y: back (+), z: up (+); mm; origin at the knee axis; standing pose, knee straight",
               femur_top_z=float(femur.bounds[1, 2] - knee[2]), tibia_bottom_z=float(tibia.bounds[0, 2] - knee[2]), parts=parts)
    json.dump(out, open(HERE / "leg.json", "w"), separators=(",", ":"))
    print("parts", len(parts), "faces", total, "knee", np.round(knee, 1), "size", round((HERE / "leg.json").stat().st_size / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
