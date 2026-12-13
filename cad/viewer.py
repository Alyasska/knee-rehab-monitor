"""
Self-contained 3D page of the module: drag to turn, wheel to zoom, slider to take it apart.

    python cad/viewer.py            # writes cad/out/module_viewer.html (opens from disk, no server)
"""
import base64
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
from module import OUT, build

LIFT = {"lid": 20, "xiao_board": 13, "xiao_shield": 13, "xiao_usb": 13, "emg_front_end": 9, "emg_inputs": 9,
        "pcb": 9, "lead_exit": 9, "battery": 4, "charge_pad_1": -5, "charge_pad_2": -5, "magnet_1": -8, "magnet_2": -8, "cradle": -7}
LABEL = {"base": "Основание", "lid": "Крышка", "battery": "Аккумулятор",
         "charge_pad_1": "Зарядка", "magnet_1": "Магниты", "lead_exit": "Разъём жгута электродов", "cradle": "Ложемент (вшивается)"}
METAL = {"battery", "xiao_shield", "xiao_usb", "charge_pad_1", "charge_pad_2", "magnet_1", "magnet_2"}


DUMMY = {"pcb", "xiao_board", "xiao_shield", "xiao_usb", "emg_front_end", "emg_inputs"}   # fit-check blocks, replaced by the real board


def board(z_pcb):
    """The routed carrier board as KiCad exports it (hw/out/carrier.glb), turned into the frame of the case."""
    import numpy as np
    sys.path.insert(0, str(HERE.parent / "sim" / "anatomy")); import build as anatomy
    b = anatomy.pcb(); dec = lambda k, t: np.frombuffer(base64.b64decode(b[k]), t)
    v = dec("v", np.int16).reshape(-1, 3) * b["q"]
    v = np.c_[-v[:, 0], -v[:, 1], v[:, 2] + z_pcb].astype(np.float32)          # half a turn about z, then up onto the posts
    w, h = b["size"][:2]
    return dict(name="board", label=f"Плата {w:.0f} × {h:.0f} мм",
                lift=9, metal=False, color=[0.16, 0.30, 0.19], vb=base64.b64encode(v.tobytes()).decode(), cb=b["c"], fb=b["f"])


def main():
    p, parts = build()
    data = [board(p["wall"] + p["bat_t"] + p["bat_gap"])]
    for name, shape in parts.items():
        if name in DUMMY:
            continue
        v, t = shape.tessellate(0.02, 0.15)
        data.append(dict(name=name, label=LABEL.get(name, ""), lift=LIFT.get(name, 0), metal=name in METAL,
                         color=[round(c, 3) for c in tuple(shape.color)[:3]],
                         v=[round(c, 3) for q in v for c in (q.X, q.Y, q.Z)], t=[i for tri in t for i in tri]))
    three = base64.b64encode((HERE / "viewer" / "lib" / "three.module.js").read_bytes()).decode()
    html = (HERE / "viewer" / "template.html").read_text()
    html = html.replace("/*THREE*/", "data:text/javascript;base64," + three).replace("/*PARTS*/", json.dumps(data))
    html = html.replace("/*SIZE*/", f"{p['body_l']:.0f} × {p['body_w']:.0f} × {p['body_h']:.1f} мм")
    (OUT / "module_viewer.html").write_text(html)
    print(OUT / "module_viewer.html", round(len(html) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
