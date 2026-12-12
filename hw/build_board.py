"""Build hw/out/<board>.kicad_pcb from design.py; <board> is carrier (thigh, default) or shank. Run inside KiCad's Python,
with the board name as an optional last argument:
   flatpak run --command=python3 org.kicad.KiCad hw/build_board.py place   -> placed board + carrier.dsn for the autorouter
   flatpak run --command=python3 org.kicad.KiCad hw/build_board.py finish  -> import routed carrier.ses, pour ground, save
"""
import sys, pathlib, pcbnew
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import design as D
NAME = sys.argv[2] if len(sys.argv) > 2 else "carrier"; PARTS = D.BOARDS[NAME]
OUT = HERE / "out"; PCB = str(OUT / f"{NAME}.kicad_pcb")
mm = pcbnew.FromMM
B = D.BOARD
P = lambda x, y: pcbnew.VECTOR2I(mm(B["x0"] + x), mm(B["y0"] + y))

def outline(board):
    w, h, r = B["w"], B["h"], B["r"]
    def add(kind, a, b, c=None):
        s = pcbnew.PCB_SHAPE(board); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1))
        if kind == "line": s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(P(*a)); s.SetEnd(P(*b))
        else: s.SetShape(pcbnew.SHAPE_T_ARC); s.SetArcGeometry(P(*a), P(*c), P(*b))
        board.Add(s)
    k = r * (1 - 0.7071068)
    add("line", (r, 0), (w - r, 0)); add("line", (w, r), (w, h - r)); add("line", (w - r, h), (r, h)); add("line", (0, h - r), (0, r))
    add("arc", (w - r, 0), (w, r), (w - k, k)); add("arc", (w, h - r), (w - r, h), (w - k, h - k))
    add("arc", (r, h), (0, h - r), (k, h - k)); add("arc", (0, r), (r, 0), (k, k))

def place():
    board = pcbnew.CreateEmptyBoard() if hasattr(pcbnew, "CreateEmptyBoard") else pcbnew.BOARD()
    ds = board.GetDesignSettings(); ds.SetBoardThickness(mm(B["t"])); ds.SetCopperLayerCount(2)
    ds.m_TrackMinWidth = mm(0.15); ds.m_MinClearance = mm(0.15); ds.m_CopperEdgeClearance = mm(0.3); ds.m_ViasMinSize = mm(0.5); ds.m_MinThroughDrill = mm(0.25)
    nc = board.GetAllNetClasses()["Default"] if hasattr(board, "GetAllNetClasses") else ds.m_NetSettings.GetDefaultNetclass()
    nc.SetTrackWidth(mm(0.2)); nc.SetClearance(mm(0.15)); nc.SetViaDiameter(mm(0.6)); nc.SetViaDrill(mm(0.3))
    outline(board)
    nets = {}
    def net(name):
        if name not in nets:
            nets[name] = pcbnew.NETINFO_ITEM(board, name); board.Add(nets[name])
        return nets[name]
    for ref, (fpid, value, x, y, rot, side, pins) in PARTS.items():
        lib, name = fpid.split(":")
        fp = pcbnew.FootprintLoad(str(HERE / "lib.pretty") if lib == "local" else f"{D.LIB}/{lib}.pretty", name)
        assert fp, fpid
        fp.SetReference(ref); fp.SetValue(value); board.Add(fp); fp.SetPosition(P(x, y))
        if side == "B": fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(rot)
        seen = set()
        for pad in fp.Pads():
            n = pad.GetNumber()
            if n in pins: pad.SetNet(net(pins[n])); seen.add(n)
        assert seen == set(pins), (ref, set(pins) - seen)
        if ref == "U1":                                        # appearance model of the module, see xiao_model.py
            m = pcbnew.FP_3DMODEL(); m.m_Filename = "${KIPRJMOD}/xiao.step"   # relative to the board file; fp.Models().push_back(m)
        if ref == "U2":                                        # the library has no model under this name; the LQFP body has the same outline
            for m in fp.Models(): m.m_Filename = m.m_Filename.replace("TQFP-32_5x5mm", "LQFP-32_5x5mm")
        if ref not in ("U1", "U2", "J1"): fp.Reference().SetVisible(False)   # 0402 labels do not fit; positions are in design.py
    x, y, w, h = D.ANTENNA_KEEPOUT                            # nothing conductive under the antenna
    z = pcbnew.ZONE(board); z.SetIsRuleArea(True); z.SetLayerSet(pcbnew.LSET.AllCuMask()); z.SetZoneName("antenna")
    z.SetDoNotAllowZoneFills(True); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    o = z.Outline(); o.NewOutline()
    for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h)): o.Append(P(a, b).x, P(a, b).y)
    board.Add(z)
    board.Save(PCB)
    ok = pcbnew.ExportSpecctraDSN(board, str(OUT / f"{NAME}.dsn"))
    dsn = OUT / f"{NAME}.dsn"                                   # the router gets a wider gap than the 0.2 mm rule that KiCad checks afterwards
    dsn.write_text(dsn.read_text().replace("(clearance 150)", "(clearance 210)")); print("placed", len(PARTS), "parts,", len(nets), "nets; dsn", ok)

def finish():
    board = pcbnew.LoadBoard(PCB)
    assert pcbnew.ImportSpecctraSES(board, str(OUT / f"{NAME}.ses"))
    for t in board.GetTracks():                                # the router necks a few stubs down to 0.1 mm; bring them back to the rule
        if t.GetClass() == "PCB_TRACK" and t.GetWidth() < mm(0.2): t.SetWidth(mm(0.2))
    gnd = board.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):                   # ground pour on both sides
        z = pcbnew.ZONE(board); z.SetLayer(layer); z.SetNetCode(gnd.GetNetCode()); z.SetZoneName("GND")
        o = z.Outline(); o.NewOutline()
        for x, y in ((0, 0), (B["w"], 0), (B["w"], B["h"]), (0, B["h"])): o.Append(P(x, y).x, P(x, y).y)
        z.SetLocalClearance(mm(0.2)); z.SetMinThickness(mm(0.2)); z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.2)); z.SetThermalReliefSpokeWidth(mm(0.3)); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(PCB); print("tracks", len(board.GetTracks()))

{"place": place, "finish": finish}[sys.argv[1]]()
