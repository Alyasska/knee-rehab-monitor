"""Checks of the carrier board that can be run without hardware.  Usage: .venv/bin/python hw/test_board.py
1 netlist against the ADS1292 datasheet rules   2 board file against the netlist   3 KiCad design rule check
4 bypass capacitors close to their pins         5 input filter and reference loop   6 power budget
What this cannot show: noise, real EMG quality, radio interference, safety. Those need a soldered board.
"""
import json, math, pathlib, re, subprocess, sys, collections
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import design as D
PCB = HERE / "out" / "carrier.kicad_pcb"
res = []
def check(group, name, ok, note=""):
    res.append((group, name, bool(ok), note)); print(f"{'ok  ' if ok else 'FAIL'} [{group}] {name}{'  — ' + note if note else ''}")

def val(v):                                                    # "4n7 C0G" -> 4.7e-9, "10k" -> 1e4
    m = re.match(r"([\d.]+)([pnumkMR]?)(\d*)", v); k = dict(p=1e-12, n=1e-9, u=1e-6, m=1e-3, k=1e3, M=1e6, R=1)
    return float(m[1] + ("." + m[3] if m[3] else "")) * k.get(m[2], 1)

nets = collections.defaultdict(list)                           # net -> [(ref, pad)]
for ref, p in D.PARTS.items():
    for pad, n in p[6].items(): nets[n].append((ref, pad))
ads, xiao = D.PARTS["U2"][6], D.PARTS["U1"][6]
two = {r: p for r, p in D.PARTS.items() if r[0] in "RCF"}
def between(a, b, kind):                                        # two-pin parts of a kind joining nets a and b
    return [r for r, p in two.items() if r.startswith(kind) and set(p[6].values()) == {a, b}]
def cap(a, b="GND"): return sum(val(two[r][1]) for r in between(a, b, "C"))

# 1 ---- netlist against the datasheet (SBAS502C)
G = "netlist"
# Pin functions typed in from the datasheet pin table (p. 4-5), separately from design.py, and the net each function must
# sit on in this design. A swapped pair of pins in design.py shows up here.
ADS_PIN = "PGA1N PGA1P IN1N IN1P IN2N IN2P PGA2N PGA2P VREFP VREFN VCAP1 AVDD AVSS CLKSEL PWDN/RESET START CLK CS DIN SCLK DOUT DRDY DVDD DGND GPIO2 GPIO1 VCAP2 RLDINV RLDIN/RLDREF RLDOUT RESP_MODP/IN3P RESP_MODN/IN3N".split()
NET_OF = {"VREFN": "GND", "AVSS": "GND", "DGND": "GND", "CLKSEL": "3V3", "DVDD": "3V3", "PWDN/RESET": "ADS_RST", "START": "ADS_START",
          "CS": "ADS_CS", "DIN": "MOSI", "SCLK": "SCK", "DOUT": "MISO", "DRDY": "ADS_DRDY", "RLDIN/RLDREF": "AVDD",
          "RESP_MODP/IN3P": "AVDD", "RESP_MODN/IN3N": "AVDD"}
wrong = [(i + 1, f, ads.get(str(i + 1))) for i, f in enumerate(ADS_PIN) if ads.get(str(i + 1)) != NET_OF.get(f, f)]
check(G, "every ADS1292 pin is on the net its datasheet function calls for", len(ADS_PIN) == 32 and not wrong, str(wrong or ""))
# XIAO pads by name, from the Seeed symbol (typed in here separately as well)
XIAO_PAD = {"5": "D4", "6": "D5", "7": "D6", "8": "D7", "9": "D8/SCK", "10": "D9/MISO", "11": "D10/MOSI", "12": "3V3", "13": "GND", "14": "VBUS", "18": "GND", "19": "VBAT", "20": "GND"}
XIAO_NET = {"D4": "ADS_RST", "D5": "ADS_START", "D6": "ADS_DRDY", "D7": "ADS_CS", "D8/SCK": "SCK", "D9/MISO": "MISO", "D10/MOSI": "MOSI"}
wrong = [(pad, f, xiao.get(pad)) for pad, f in XIAO_PAD.items() if xiao.get(pad) != XIAO_NET.get(f, f)]
check(G, "every used XIAO pad is on the net its name calls for (supply, cell, SPI)", not wrong and set(xiao) == set(XIAO_PAD), str(wrong or ""))
check(G, "analog supply reaches AVDD only through the filter bead", between("3V3", "AVDD", "F") and ads["12"] == "AVDD" and ads["23"] == "3V3")
ohm = lambda ref: float(D.PARTS[ref][1].replace("k", "e3").replace("M", "e6"))
check(G, "the three hold resistors are 10 k to 1 M (weak against the controller, strong against leakage)", all(1e4 <= ohm(r) <= 1e6 for r in ("R10", "R11", "R12")))
check(G, "RESET and START held low, CS held high while the controller pins float", between("ADS_RST", "GND", "R") and between("ADS_START", "GND", "R") and between("ADS_CS", "3V3", "R"))
check(G, "no net has a single pin", not [n for n, v in nets.items() if len(v) < 2], str([n for n, v in nets.items() if len(v) < 2] or ""))
check(G, "VREFN and AVSS and DGND on ground (pin table)", ads["10"] == ads["13"] == ads["24"] == "GND")
check(G, "CLKSEL tied high = internal clock (table 9)", ads["14"] == "3V3")
check(G, "VREFP has 10 µF + 0.1 µF to ground (fig. 73)", abs(cap("VREFP") - 10.1e-6) < 1e-7)
check(G, "VCAP1 and VCAP2 have 1 µF each (fig. 73)", math.isclose(cap("VCAP1"), 1e-6) and math.isclose(cap("VCAP2"), 1e-6))
check(G, "AVDD and DVDD each bypassed with ≥ 1 µF + 0.1 µF (fig. 73)", cap("AVDD") >= 1.1e-6 and cap("3V3") >= 1.1e-6)
check(G, "4.7 nF across each amplifier output pair (fig. 73)", math.isclose(cap("PGA1N", "PGA1P"), 4.7e-9) and math.isclose(cap("PGA2N", "PGA2P"), 4.7e-9))
check(G, "GPIO1/2 to ground through a resistor (8.3.9)", between("GPIO1", "GND", "R") and between("GPIO2", "GND", "R"))
check(G, "IN3P/IN3N (unused) and the RLDIN multiplexer input on AVDD (pin table; needs RLDREF_INT = 1, see design.py)", ads["31"] == ads["32"] == ads["29"] == "AVDD")
check(G, "reference amplifier has feedback R ‖ C (fig. 40)", between("RLDINV", "RLDOUT", "R") and between("RLDINV", "RLDOUT", "C"))
check(G, "each electrode input goes through a series resistor", all(between(a, b, "R") for a, b in (("IN1P", "E1P"), ("IN1N", "E1N"), ("IN2P", "E2P"), ("IN2N", "E2N"))))
check(G, "reference electrode is current-limited", between("RLDOUT", "REF", "R"))
spi = {"SCK": ("9", "20"), "MISO": ("10", "21"), "MOSI": ("11", "19")}
check(G, "SPI lines join XIAO D8/D9/D10 to SCLK/DOUT/DIN", all(xiao[a] == ads[b] == n for n, (a, b) in spi.items()))
check(G, "CS, DRDY, START, RESET each join the XIAO and the ADS1292", all({"U1", "U2"} <= {r for r, _ in nets[n]} for n in ("ADS_CS", "ADS_DRDY", "ADS_START", "ADS_RST")))

# 2, 4 ---- the board file itself (read as text, no KiCad needed)
txt = PCB.read_text()
fps = {}
for blk in re.split(r"\n\t\(footprint ", txt)[1:]:
    ref = re.search(r'\(property "Reference" "([^"]+)"', blk)[1]
    at = re.search(r"\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)", blk); x, y, rot = float(at[1]), float(at[2]), float(at[3] or 0)
    pads = {}
    for m in re.finditer(r'\(pad "([^"]*)" \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+)[^)]*\)([\s\S]*?)\n\t\t\)', blk):
        n = re.search(r'\(net (?:\d+ )?"([^"]*)"\)', m[4]); a = math.radians(rot); px, py = float(m[2]), float(m[3])
        pads.setdefault(m[1], []).append((x + px * math.cos(a) + py * math.sin(a), y - px * math.sin(a) + py * math.cos(a), n[1] if n else ""))
    fps[ref] = pads
G = "board"
check(G, "every part of the netlist is on the board", set(fps) == set(D.PARTS), str(set(D.PARTS) ^ set(fps) or ""))
bad = [(r, p) for r, part in D.PARTS.items() for p, n in part[6].items() if any(q[2] != n for q in fps.get(r, {}).get(p, [(0, 0, None)]))]
check(G, "every pad carries the net of the netlist", not bad, str(bad[:5] or ""))
stray = [(r, p) for r, pads in fps.items() for p, q in pads.items() if q[0][2] and p not in D.PARTS[r][6]]
check(G, "no pad has a net that the netlist does not give it", not stray, str(stray[:5] or ""))
def dist(a, b): return min(math.hypot(p[0] - q[0], p[1] - q[1]) for p in fps[a[0]][a[1]] for q in fps[b[0]][b[1]])
G = "layout"
for capref, pin, lim in (("C8", "12", 4), ("C7", "12", 4), ("C10", "23", 6), ("C9", "23", 6), ("C4", "9", 4), ("C3", "9", 5), ("C5", "11", 4), ("C6", "27", 4), ("C1", "1", 4), ("C2", "8", 4)):
    hot = [p for p, n in D.PARTS[capref][6].items() if n != "GND"][0]; d = dist((capref, hot), ("U2", pin))
    check(G, f"{capref} within {lim} mm of U2 pin {pin}", d <= lim, f"{d:.1f} mm")

# 3 ---- KiCad design rule check
G = "DRC"
def drc(pcb, out):
    """KiCad's own rule check. The old report is removed first, so a failed run cannot pass on a stale file."""
    out.unlink(missing_ok=True)
    r = subprocess.run(["flatpak", "run", "--command=kicad-cli", "org.kicad.KiCad", "pcb", "drc", "--format", "json", "--severity-all", "-o", str(out), str(pcb)], capture_output=True, text=True)
    if not out.exists():
        check("DRC", f"KiCad rule check ran on {pcb.name}", False, (r.stderr or r.stdout).strip()[-120:]); return dict(violations=[dict(severity="error", type="not run")], unconnected_items=[None])
    return json.loads(out.read_text())

d = drc(PCB, HERE / "out" / "drc.json"); err = [v for v in d["violations"] if v["severity"] == "error"]
warn = collections.Counter(v["type"] for v in d["violations"] if v["severity"] != "error")
check(G, "no rule errors (clearance, courtyards, edges, holes)", not err, str(collections.Counter(v["type"] for v in err) or ""))
check(G, "no unconnected pads (board fully routed)", not d["unconnected_items"], f"{len(d['unconnected_items'])} open connections")
print("     warnings, not counted:", dict(warn))

kx, ky, kw, kh = D.ANTENNA_KEEPOUT; ox, oy = D.BOARD["x0"], D.BOARD["y0"]
inside = lambda x, y: ox + kx < x < ox + kx + kw and oy + ky < y < oy + ky + kh
segs = [m for m in re.finditer(r"\((?:segment|via)\s*\((?:start|at) ([-\d.]+) ([-\d.]+)\)(?:\s*\(end ([-\d.]+) ([-\d.]+)\))?", txt)]
def crosses(m):                                                 # any point of the segment, not only its ends
    x1, y1 = float(m[1]), float(m[2]); x2, y2 = (float(m[3]), float(m[4])) if m[3] else (x1, y1)
    return any(inside(x1 + (x2 - x1) * q / 50, y1 + (y2 - y1) * q / 50) for q in range(51))
hit = [m[0][:40] for m in segs if crosses(m)]
check("layout", "no track or via under the XIAO antenna", segs and not hit, f"{len(segs)} tracks and vias looked at")

# 5 ---- filters, from the part values
G = "analog"
R, C = val(D.PARTS["R1"][1]), val(D.PARTS["C12"][1]); fin = 1 / (2 * math.pi * 2 * R * C)
check(G, "input filter passes the EMG band and stops radio frequencies (corner 450 Hz to 5 kHz)", 450 < fin < 5000, f"corner {fin:.0f} Hz with 2×{R/1e3:.0f} kΩ and {C*1e9:.1f} nF")
fpga = 1 / (2 * math.pi * 2 * 2e3 * val(D.PARTS["C1"][1]))      # 2 kΩ inside each output; the datasheet states 8.4 kHz
check(G, "amplifier output filter matches the datasheet figure of 8.4 kHz", abs(fpga - 8400) < 200, f"corner {fpga/1e3:.1f} kHz")
frld = 1 / (2 * math.pi * val(D.PARTS["R5"][1]) * val(D.PARTS["C14"][1]))
check(G, "reference loop has full gain at 50 Hz mains (corner above 50 Hz)", frld > 50, f"corner {frld:.0f} Hz")
ilim = 3.3 / val(D.PARTS["R6"][1]) * 1e6
check(G, "reference electrode current stays under 50 µA if the output sticks to a rail", ilim <= 50, f"{ilim:.0f} µA through {D.PARTS['R6'][1]}; limit taken from IEC 60601-1 patient auxiliary current, single fault, from memory")

# 6 ---- power budget: an estimate printed for the record, not counted as a check (two of three currents are assumed)
ads_ma = 0.205 + 0.075                                         # datasheet: 205 µA analog at 3 V, 75 µA digital at 3.3 V, both channels on
mcu_ma, imu_ma, cell = 3.0, 0.9, 140                           # [assumed] nRF52840 streaming over BLE; LSM6DS3TR-C at 104 Hz; cell: 140 mAh minimum, Jauch data sheet
print(f"     estimate: {cell * 0.85 / (ads_ma + mcu_ma + imu_ma):.0f} h of streaming per charge at {ads_ma + mcu_ma + imu_ma:.2f} mA; only the 0.28 mA of the ADS1292 is from a datasheet")

# 7 ---- the shank board (XIAO only): right pads on the right nets, routed, no rule errors
G = "shank"
st = (HERE / "out" / "shank.kicad_pcb").read_text()
want = {(r, pad): n for r, part in D.SHANK.items() for pad, n in part[6].items()}
got = {}
for blk in re.split(r"\n\t\(footprint ", st)[1:]:
    ref = re.search(r'\(property "Reference" "([^"]+)"', blk)[1]
    for m in re.finditer(r'\(pad "([^"]*)" \w+ \w+[\s\S]*?\n\t\t\)', blk):
        n = re.search(r'\(net (?:\d+ )?"([^"]*)"\)', m[0])
        if n and n[1]: got[(ref, m[1])] = n[1]
check(G, "every pad carries the net of the netlist and nothing else", got == want, str(set(got.items()) ^ set(want.items()) or ""))
check(G, "no front-end parts on it", not re.search(r'"Reference" "(U2|J1|C\d+|R\d+|FB\d+)"', st))
sd = drc(HERE / "out" / "shank.kicad_pcb", HERE / "out" / "drc_shank.json")
check(G, "no rule errors", not [v for v in sd["violations"] if v["severity"] == "error"], str(collections.Counter(v["type"] for v in sd["violations"] if v["severity"] == "error") or ""))
check(G, "no unconnected pads", not sd["unconnected_items"], f"{len(sd['unconnected_items'])} open")

fail = [r for r in res if not r[2]]
print(f"\n{len(res) - len(fail)} of {len(res)} checks passed" + ("" if not fail else "; failed: " + "; ".join(f"[{g}] {n}" for g, n, _, _ in fail)))
sys.exit(1 if fail else 0)
