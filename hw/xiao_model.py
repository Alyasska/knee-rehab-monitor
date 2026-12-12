"""Light model of the Seeed XIAO nRF52840 Sense for the 3D view of the carrier (hw/out/xiao.step).
Sizes and positions of the board, shield, USB-C socket and the larger parts are measured on Seeed's own 3D model
(XIAO-nRF52840 v15.step from wiki.seeedstudio.com/XIAO_BLE, 16 MB, 84 solids); this file redraws them as boxes so the
pages stay small. Small parts are left out. In footprint axes: x across, y towards the USB end."""
import pathlib
from build123d import Box, Pos, Compound, Color, export_step, Cylinder
OUT = pathlib.Path(__file__).resolve().parent / "out"
W, L, T = 17.8, 21.0, 1.25
def part(shape, name, rgb):
    shape.label = name; shape.color = Color(*rgb); return shape
items = [
    part(Pos(W / 2, L / 2, T / 2) * Box(W, L, T), "board", (0.07, 0.07, 0.08)),
    part(Pos(W / 2, 8.72, T + 1.0) * Box(12.6, 10.6, 2.0), "shield", (0.78, 0.79, 0.80)),
    part(Pos(W / 2, 15.18 + 3.65, T + 1.605) * Box(8.94, 7.3, 3.21), "usb-c", (0.72, 0.73, 0.75)),
    part(Pos(7.08, 1.07, T + 0.25) * Box(3.2, 1.6, 0.5), "antenna", (0.85, 0.85, 0.82)),
    part(Pos(13.48, 1.55, T + 0.47) * Box(3.5, 2.65, 0.94), "part", (0.2, 0.2, 0.22)),
    part(Pos(3.17, 19.08, T + 0.315) * Box(1.6, 2.6, 0.63), "button", (0.9, 0.9, 0.85)),
]
for k in range(7):
    for x in (0.0, W):
        items.append(part(Pos(x, 2.88 + 2.54 * k, T / 2) * Cylinder(0.55, T + 0.02), f"pad{k}{int(x)}", (0.83, 0.68, 0.21)))
export_step(Compound(children=items, label="XIAO nRF52840 Sense"), str(OUT / "xiao.step"))
print("xiao.step written")
