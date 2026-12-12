"""Seated figure for the clinician screen. Run with Blender, not with the project's Python:

    .tools/blender/blender -b --python sim/figure/pose.py

Makes a neutral human with the MPFB extension (MakeHuman base mesh, CC0), poses its skeleton (seated, hands gripping the
side edges of the block), removes the exercised (right) leg, which the page draws from the anatomy atlas, and writes
sim/figure/figure.json in the atlas frame: mm, z up, front = -y, origin at the right knee of the standing atlas model.
"""
import base64, json, pathlib
import bpy, numpy as np
from mathutils import Vector

HIP_ATLAS = np.array([5.1, -27.3, 401.8])       # right hip joint relative to the right knee, from sim/anatomy/build.py
THIGH_ATLAS = float(np.linalg.norm(HIP_ATLAS))
SEAT_TOP_ATLAS = 316.0                         # underside of the seated atlas thigh (back of thigh 60 mm behind the knee axis)
OUT = pathlib.Path(__file__).with_name("figure.json")

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.preferences.addon_enable(module="bl_ext.user_default.mpfb")
from bl_ext.user_default.mpfb.services.humanservice import HumanService

from bl_ext.user_default.mpfb.services.targetservice import TargetService
macro = TargetService.get_default_macro_info_dict()
macro["weight"] = 0.4                              # the atlas leg is lean
macro["gender"] = 1.0                              # the open records are of men; flat chest keeps the figure neutral
body = HumanService.create_human(scale=0.1, feet_on_ground=True, macro_detail_dict=macro)
rig = HumanService.add_builtin_rig(body, "default", import_weights=True)
rig = [o for o in bpy.data.objects if o.type == "ARMATURE"][0]
P = rig.pose.bones
upd = bpy.context.view_layer.update
head = lambda n: (rig.matrix_world @ P[n].head).copy()

hip_r, knee_r = head("upperleg01.R"), head("lowerleg01.R")
k = THIGH_ATLAS / (hip_r - knee_r).length          # mm per Blender unit: thigh length matched to the atlas leg


def aim(name, direction, end=None):
    """Turn a bone (and everything hanging on it) by the shortest rotation so that it points along `direction`.
    With `end`, what is aligned is the line from this joint to the joint `end` (hip to knee, not the bone's own axis)."""
    pb = P[name]
    m = pb.matrix.copy()
    cur = (P[end].head - pb.head) if end else (pb.tail - pb.head)
    q = cur.normalized().rotation_difference(Vector(direction).normalized())
    r = q.to_matrix().to_4x4() @ m.to_3x3().to_4x4()
    r.translation = m.to_translation()
    pb.matrix = r
    upd()


def posed_mesh():
    upd()
    ob = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = bpy.data.meshes.new_from_object(ob)
    v = np.array([body.matrix_world @ x.co for x in me.vertices])
    return me, v


# the other (left) leg: thigh forward and slightly out, shank hanging down
aim("upperleg01.L", (0.10, -1, HIP_ATLAS[1] / HIP_ATLAS[2]), "lowerleg01.L")
aim("lowerleg01.L", (0.0, 0.06, -1), "foot.L")
# the exercised (right) leg: thigh exactly along the seated atlas thigh, knee straight. The page bends the knee itself,
# vertex by vertex, by the measured angle, so the skin stays in one piece
aim("upperleg01.R", (-HIP_ATLAS[0], -HIP_ATLAS[2], HIP_ATLAS[1]), "lowerleg01.R")
aim("lowerleg01.R", (0.0, -1, 0.0), "foot.R")

# the couch top is where the exercised (atlas) thigh rests; the other thigh may sink a little into the cushion
hl, kl = head("upperleg01.L"), head("lowerleg01.L")
seat_top = hip_r.z + (SEAT_TOP_ATLAS - HIP_ATLAS[2]) / k

# arms: two-bone reach so that the wrist lands just above the block beside the hip, elbow kept behind
for s, sg in (("L", 1), ("R", -1)):
    S, E, W = head(f"upperarm01.{s}"), head(f"lowerarm01.{s}"), head(f"wrist.{s}")
    lu, lf = (E - S).length, (W - E).length
    T = Vector((sg * (abs(hl.x) + 0.17), S.y - 0.06, seat_top + 0.030))
    d = T - S
    dist = min(d.length, (lu + lf) * 0.985)
    d.normalize()
    a = (lu * lu - lf * lf + dist * dist) / (2 * dist)
    h = max(lu * lu - a * a, 0) ** 0.5
    pole = Vector((sg * 0.5, 1.0, 0.2))
    pole = (pole - d * pole.dot(d)).normalized()
    elbow = S + d * a + pole * h
    aim(f"upperarm01.{s}", elbow - S, f"lowerarm01.{s}")
    aim(f"lowerarm01.{s}", (S + d * dist) - head(f"lowerarm01.{s}"), f"wrist.{s}")
    aim(f"wrist.{s}", (sg * 0.80, -0.60, -0.06))           # relaxed hand flat on the couch, turned outwards and forwards
    for i, f in enumerate("2345"):
        out = np.array([sg * 0.80, -0.60 + 0.10 * i, 0.0])
        aim(f"finger{f}-1.{s}", (*(out * 0.80), -0.55))    # fingers curve gently over the edge of the cushion
        aim(f"finger{f}-2.{s}", (*(out * 0.35), -0.94))
        aim(f"finger{f}-3.{s}", (*(out * 0.05), -1.0))

body.modifiers.new("smooth", "SUBSURF").levels = 1      # denser, smoother skin for the page
me, v = posed_mesh()
me.calc_loop_triangles()
tri = np.array([t.vertices[:] for t in me.loop_triangles])

# per vertex: how much it belongs to the exercised leg (colour) and to its shank and foot (follows the knee)
names = {g.index: g.name for g in body.vertex_groups}
part = lambda n: n.split(".")[0].rstrip("0123456789-") if n.endswith(".R") else ""
legw, shankw = np.zeros(len(me.vertices)), np.zeros(len(me.vertices))
for i, x in enumerate(me.vertices):
    for g in x.groups:
        p = part(names.get(g.group, ""))
        if p in ("upperleg", "lowerleg", "foot", "toe"):
            legw[i] += g.weight
        if p in ("lowerleg", "foot", "toe"):
            shankw[i] += g.weight

to_atlas = lambda p: (np.asarray(p) - np.array(hip_r)) * k + HIP_ATLAS
knuckle = [abs(to_atlas(head(f"finger3-1.{s}"))[0] - to_atlas((0, 0, 0))[0]) for s in "LR"]
mid_x = float(to_atlas((0, 0, 0))[0])
b64 = lambda a: base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()
out = dict(
    source="MakeHuman base mesh via the MPFB extension for Blender (CC0), posed in sim/figure/pose.py",
    v=b64(to_atlas(v).astype(np.float32)), f=b64(tri.astype(np.uint16)), faces=int(len(tri)),
    leg=b64(np.clip(legw, 0, 1).astype(np.float32)), shank=b64(np.clip(shankw, 0, 1).astype(np.float32)),
    knee=[float(x) for x in to_atlas(head("lowerleg01.R"))],
    seat=dict(top=SEAT_TOP_ATLAS, x=mid_x, half=float(np.mean(knuckle) - 8),
              front=float(to_atlas(kl)[1] + 75), back=float(to_atlas(hl)[1] + 260), height=480.0),
)
assert len(v) < 65536
OUT.write_text(json.dumps(out))
print("FIGURE verts", len(v), "faces", len(tri), "scale mm/unit", round(k, 1), "seat", {a: round(b) for a, b in out["seat"].items()})
