"""
Pattern of the thigh cuff: a neoprene wrap cut to a size class, with what is added to it, drawn to scale.

    python cad/cuff.py            # writes cad/out/cuff_flat.svg and cad/out/cuff_flat.json

The drawing is the cuff unrolled: each height is drawn at its own length round the thigh, so the strip is longer at the
top than at the bottom. The true flat piece is a curved band with these lengths; its curvature is not worked out here.
s: distance back from the edge of the outer end, round the thigh at that height; y: up from the lower (knee-side) edge;
millimetres; the outer face is shown.

All positions come from the figure (sim/anatomy/build.py -> leg.json): one body, a right thigh. They are a starting
point for fitting on people, not a validated pattern.
"""
import json
import pathlib

import numpy as np

HERE = pathlib.Path(__file__).parent
OUT = HERE / "out"
NAME = {"rf": "RF", "vm": "VM", "ref": "REF"}
COL = {"rf": "#8fa6bd", "vm": "#c8452c", "ref": "#2e9e6b"}
GROMMET_D = 14.0          # hole for the snap connector of a lead [to be set from the connector that is bought]
EDGE_MIN = 22.0           # least distance from the centre of a grommet to an edge of the strip
MODULE = (59.8, 41.8)     # footprint of the cradle with its sewing flange (cad/out/checks.json)


def main():
    c = json.loads((HERE.parent / "sim" / "anatomy" / "leg.json").read_text())["rig"]["cuff"]
    H, prof = c["height"], c["profile"]
    yy, ll, gg = [np.array([q[k] for q in prof]) for k in ("y", "length", "girth")]
    length = lambda y: float(np.interp(y, yy, ll))
    girth = lambda y: float(np.interp(y, yy, gg))
    Lmax, out = float(ll.max()), c["straps"][0]["out"]
    M, S = 46, 1.55           # margin and scale (px per mm)
    X = lambda s: M + (Lmax - s) * S + 0 * out          # the outer end is on the right
    Y = lambda y: M + (H - y) * S
    P = lambda pts: " ".join(f"{X(s):.1f},{Y(y):.1f}" for s, y in pts)
    e = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {X(-out) + M + 30:.0f} {Y(0) + 190:.0f}" font-family="Liberation Sans, Arial, sans-serif" font-size="12">',
         '<rect width="100%" height="100%" fill="#fff"/>']
    left = [(length(y), y) for y in yy]
    e.append(f'<polygon points="{P([(0, 0), (0, H)] + left[::-1])}" fill="#f3f5f6" stroke="#0f2a3d" stroke-width="1.5"/>')
    # the two ends that lie double
    e.append(f'<polygon points="{P([(0, 0), (0, H)] + [(length(y) - girth(y), y) for y in yy[::-1]])}" fill="#e3e8eb"/>')
    e.append(f'<polygon points="{P([(girth(y), y) for y in yy] + left[::-1])}" fill="#e3e8eb"/>')
    e.append(f'<text x="{X(length(H) - 8)}" y="{Y(H) + 18}" fill="#566b7b">inner end, lies under</text>')
    e.append(f'<text x="{X(8)}" y="{Y(H) + 18}" text-anchor="end" fill="#566b7b">outer end, lies on top</text>')
    for s_ in c["straps"]:
        y0, y1, r = Y(s_["y1"]), Y(s_["y0"]), 14 * S
        x0, x1 = X(s_["sewn"]), X(-s_["out"])
        e.append(f'<path d="M{x0},{y0} H{x1 - r} A{r},{r} 0 0 1 {x1},{y0 + r} V{y1 - r} A{r},{r} 0 0 1 {x1 - r},{y1} H{x0} Z" fill="#cfd6db" stroke="#0f2a3d"/>')
        e.append(f'<text x="{(x0 + x1) / 2}" y="{(y0 + y1) / 2 + 4}" text-anchor="middle">hook strap {s_["y1"] - s_["y0"]:.0f} mm</text>')
    m = c["module"]
    e.append(f'<rect x="{X(m["s"] + MODULE[0] / 2)}" y="{Y(m["y"] + MODULE[1] / 2)}" width="{MODULE[0] * S}" height="{MODULE[1] * S}" rx="6" fill="#2a79a0" fill-opacity=".15" stroke="#2a79a0"/>')
    e.append(f'<text x="{X(m["s"])}" y="{Y(m["y"] + MODULE[1] / 2) - 6}" text-anchor="middle">cradle, sewn on through its flange  (s {m["s"]:.0f}, y {m["y"]:.0f})</text>')
    e.append(f'<circle cx="{X(m["exit_s"])}" cy="{Y(m["exit_y"])}" r="3" fill="#0f2a3d"/><text x="{X(m["exit_s"]) + 7}" y="{Y(m["exit_y"]) + 4}" fill="#566b7b">lead exit</text>')
    for g in c["guides"]:
        e.append(f'<rect x="{X(g["s"]) - 6}" y="{Y(g["y"]) - 4}" width="12" height="8" fill="none" stroke="#566b7b" stroke-dasharray="3 2"/>')
    rows, bad = [], []
    for k, g in enumerate(c["grommets"], 1):
        e.append(f'<circle cx="{X(g["s"])}" cy="{Y(g["y"])}" r="{GROMMET_D / 2 * S}" fill="#fff" stroke="{COL[g["ch"]]}" stroke-width="3"/>')
        e.append(f'<text x="{X(g["s"])}" y="{Y(g["y"]) + 4}" text-anchor="middle" font-size="11">{k}</text>')
        rows.append((k, NAME[g["ch"]], g["s"], g["y"]))
        single = length(g["y"]) - girth(g["y"]) + EDGE_MIN <= g["s"] <= girth(g["y"]) - EDGE_MIN      # not where the ends lie double
        if not (EDGE_MIN <= g["y"] <= H - EDGE_MIN and single):
            bad.append(k)
    e.append(f'<line x1="{X(c["mark"])}" y1="{Y(0)}" x2="{X(c["mark"])}" y2="{Y(16)}" stroke="#0f7d6f" stroke-width="4"/>')
    e.append(f'<text x="{X(c["mark"])}" y="{Y(0) + 16}" text-anchor="middle" fill="#0f7d6f">patella mark (s {c["mark"]:.0f})</text>')
    e.append(f'<text x="{X(length(0) / 2)}" y="{Y(0) + 38}" text-anchor="middle" font-weight="bold">{length(0):.0f} mm at the lower edge (thigh {girth(0):.0f})</text>')
    e.append(f'<text x="{X(length(H) / 2)}" y="{Y(H) - 10}" text-anchor="middle" font-weight="bold">{length(H):.0f} mm at the upper edge (thigh {girth(H):.0f})</text>')
    e.append(f'<text x="{X(Lmax) - 14}" y="{Y(H / 2)}" text-anchor="middle" font-weight="bold" transform="rotate(-90 {X(Lmax) - 14} {Y(H / 2)})">{H:.0f} mm</text>')
    y = Y(0) + 70
    e.append(f'<text x="{M}" y="{y}" font-weight="bold">Grommets, {GROMMET_D:.0f} mm hole: s back from the edge of the outer end, y up from the lower edge, mm</text>')
    for k, name, gs, gy in rows:
        e.append(f'<text x="{M + (k - 1) * 170}" y="{y + 22}">{k}  {name}   s {gs:.0f}   y {gy:.0f}</text>')
    e.append(f'<text x="{M}" y="{y + 50}" fill="#566b7b">Neoprene {c["thickness"]:.0f} mm, outer face loop fabric, edges bound. Cradle sewn on; lead clips (dashed) hold by hook pads. The ends lie double over {c["wrap_deg"]:.0f} degrees at the back of the thigh.</text>')
    e.append(f'<text x="{M}" y="{y + 68}" fill="#566b7b">Lower edge worn {c["lower_edge_above_knee_axis"]:.0f} mm above the knee axis (about 20 mm above the patella). Unrolled view: the true flat piece is a curved band.</text>')
    e.append(f'<text x="{M}" y="{y + 86}" fill="#566b7b">Positions from one body model (right thigh): fit on people before use.</text>')
    e.append("</svg>")
    OUT.mkdir(exist_ok=True)
    (OUT / "cuff_flat.svg").write_text("\n".join(e))
    (OUT / "cuff_flat.json").write_text(json.dumps(dict(c, grommet_hole_mm=GROMMET_D, edge_min_mm=EDGE_MIN, grommets_too_close=bad), indent=1))
    print(OUT / "cuff_flat.svg")
    for r in rows:
        print("grommet %d %-3s s %.0f y %.0f" % r)
    print("length %.0f to %.0f mm, mark s %.0f, module s %.0f y %.0f" % (length(0), length(H), c["mark"], m["s"], m["y"]))
    print("grommets nearer than %.0f mm to an edge or to the double part:" % EDGE_MIN, bad or "none")
    return not bad


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
