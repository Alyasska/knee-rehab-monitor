"""Run every check of the repository and print one table.
    .venv/bin/python check_all.py            # about 1 minute
Needs: the UCI data in data/uci-lowerlimb/ (for the replay line) and KiCad as a flatpak (for the board rule check).
"""
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).parent
PY = sys.executable


def run(*cmd):
    p = subprocess.run([PY, *cmd], cwd=HERE, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


rows = []
for name, cmd, n_min in (("live pipeline", ["tests/test_stream.py"], 2), ("two modules: clocks and knee angle", ["tests/test_imu.py"], 11),
                         ("motor driver, simulated", ["tests/test_driver.py"], 7)):
    code, out = run(*cmd)
    n_ok = len(re.findall(r"^(?:ok|PASS)\b", out, re.M))
    rows.append((name, code == 0 and n_ok >= n_min, f"{n_ok} tests"))

code, out = run("hw/test_board.py")
m = re.search(r"(\d+) of (\d+) checks passed", out)
rows.append(("boards: netlist, layout, KiCad rules", code == 0 and bool(m) and int(m[2]) >= 43, m[0] if m else out.strip()[-80:]))

code, out = run("-m", "monitor.replay")
m = re.search(r"(\d+) of (\d+) records", out)
rows.append(("repetition count equals the goniometer reference", bool(m) and m[1] == m[2] == "21", m[0] if m else out.strip()[-80:]))

c = json.loads((HERE / "cad" / "out" / "checks.json").read_text())
rows.append(("enclosure: no parts overlap", not c["interference_mm3"], f"outer {c['outer_size_mm']} mm, as last built by cad/module.py (not rebuilt here)"))
code, out = run("cad/cuff.py")
m = re.search(r"length (\d+) to (\d+) mm", out)
rows.append(("cuff: grommets clear of edges and of the double part", code == 0 and bool(m), f"strip {m[1]} to {m[2]} mm, 5 grommets" if m else out.strip()[-80:]))

SIM, CAD, HW = HERE / "sim", HERE / "cad", HERE / "hw"
scene = [SIM / "clinic_template.html", SIM / "anatomy" / "leg.json", SIM / "anatomy" / "build.py"]
built_from = {p: scene for p in SIM.glob("clinic_*.html") if p.name != "clinic_template.html"}
built_from.update({p: [SIM / "replay_template.html"] for p in SIM.glob("replay_*.html") if p.name != "replay_template.html"})
built_from[CAD / "out" / "module_viewer.html"] = [CAD / "viewer" / "template.html", CAD / "viewer.py", CAD / "out" / "module.glb", HW / "out" / "carrier.glb"]
built_from[SIM / "anatomy" / "leg.json"] = [HW / "out" / "carrier.glb", HW / "out" / "shank.glb", CAD / "out" / "module.glb"]
stale = [p.name for p, src in built_from.items() if p.stat().st_mtime < max(s.stat().st_mtime for s in src if s.exists())]
rows.append(("pages are newer than what they are built from", not stale, ", ".join(sorted(stale)) or f"{len(built_from)} files"))

w = max(len(r[0]) for r in rows)
for name, ok, note in rows:
    print(f"{'ok  ' if ok else 'FAIL'} {name:<{w}}  {note}")
sys.exit(0 if all(r[1] for r in rows) else 1)
