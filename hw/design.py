"""Carrier board of the thigh unit: the one description that the layout, the checks and the 3D model are built from.

Sources of the values:
  ADS1292 pins and support parts  TI datasheet SBAS502C: pin table (p. 4-5), figure 73 (single supply), figure 40 (RLD), section 8.3.9 (GPIO)
  XIAO pads                       Seeed OPL KiCad library, footprint XIAO-nRF52840-SMD and its symbol
  marked [own]                    chosen by me, not taken from a document
"""
BOARD = dict(w=42.0, h=24.0, r=2.0, t=1.0, x0=100.0, y0=100.0)      # mm; x0, y0 = top left corner on the KiCad sheet

LIB = "/app/extensions/Library/footprints"                           # KiCad library inside the flatpak
C0402, C0603 = "Capacitor_SMD:C_0402_1005Metric", "Capacitor_SMD:C_0603_1608Metric"
R0402, L0603 = "Resistor_SMD:R_0402_1005Metric", "Inductor_SMD:L_0603_1608Metric"

# ref: (footprint, value, x, y, rotation, side, {pad: net}); x, y in mm from the top left corner of the board
PARTS = {
 "U1": ("local:XIAO-nRF52840-SMD", "XIAO nRF52840 Sense", 0.55, 2.1, 270, "F", {
     "5": "ADS_RST", "6": "ADS_START", "7": "ADS_DRDY", "8": "ADS_CS", "9": "SCK", "10": "MISO", "11": "MOSI",
     "12": "3V3", "13": "GND", "14": "VBUS", "18": "GND", "19": "VBAT", "20": "GND"}),
 "U2": ("Package_QFP:TQFP-32_5x5mm_P0.5mm", "ADS1292IPBS", 31.5, 11.0, 180, "F", {
     "1": "PGA1N", "2": "PGA1P", "3": "IN1N", "4": "IN1P", "5": "IN2N", "6": "IN2P", "7": "PGA2N", "8": "PGA2P",
     "9": "VREFP", "10": "GND", "11": "VCAP1", "12": "AVDD", "13": "GND", "14": "3V3", "15": "ADS_RST", "16": "ADS_START",
     "17": "CLK", "18": "ADS_CS", "19": "MOSI", "20": "SCK", "21": "MISO", "22": "ADS_DRDY", "23": "3V3", "24": "GND",
     "25": "GPIO2", "26": "GPIO1", "27": "VCAP2", "28": "RLDINV", "29": "AVDD", "30": "RLDOUT", "31": "AVDD", "32": "AVDD"}),
 # supply, reference and bypass (figure 73)
 "FB1": (L0603, "600R@100MHz", 27.0, 4.6, 90, "F", {"1": "3V3", "2": "AVDD"}),                # [own] keeps radio noise out of the analog supply
 "C11": (C0603, "10u", 30.0, 2.4, 0, "F", {"1": "AVDD", "2": "GND"}),
 "C7":  (C0402, "1u", 29.3, 5.2, 90, "F", {"1": "GND", "2": "AVDD"}),
 "C8":  (C0402, "100n", 30.6, 5.2, 90, "F", {"1": "GND", "2": "AVDD"}),
 "C5":  (C0402, "1u", 31.9, 5.2, 90, "F", {"1": "GND", "2": "VCAP1"}),
 "C4":  (C0402, "100n", 33.2, 5.2, 90, "F", {"1": "GND", "2": "VREFP"}),
 "C3":  (C0603, "10u", 34.8, 5.0, 90, "F", {"1": "GND", "2": "VREFP"}),
 "C9":  (C0402, "1u", 24.6, 16.0, 90, "F", {"1": "3V3", "2": "GND"}),
 "C10": (C0402, "100n", 25.9, 16.0, 90, "F", {"1": "3V3", "2": "GND"}),
 "C6":  (C0402, "1u", 30.9, 16.8, 90, "F", {"1": "VCAP2", "2": "GND"}),
 # anti-aliasing capacitors on the amplifier outputs (figure 73)
 "C1":  (C0402, "4n7 C0G", 37.0, 15.2, 0, "F", {"1": "PGA1N", "2": "PGA1P"}),
 "C2":  (C0402, "4n7 C0G", 37.0, 7.4, 0, "F", {"1": "PGA2N", "2": "PGA2P"}),
 # electrode inputs: series resistor and differential capacitor [own values]
 "R1":  (R0402, "10k", 39.2, 12.3, 0, "F", {"1": "IN1P", "2": "E1P"}),
 "R2":  (R0402, "10k", 39.2, 13.5, 0, "F", {"1": "IN1N", "2": "E1N"}),
 "R3":  (R0402, "10k", 39.2, 8.7, 0, "F", {"1": "IN2P", "2": "E2P"}),
 "R4":  (R0402, "10k", 39.2, 9.9, 0, "F", {"1": "IN2N", "2": "E2N"}),
 "C12": (C0402, "4n7 C0G", 37.4, 12.9, 90, "F", {"1": "IN1N", "2": "IN1P"}),
 "C13": (C0402, "4n7 C0G", 37.4, 9.9, 90, "F", {"1": "IN2N", "2": "IN2P"}),
 # reference electrode drive (figure 40: 1 M and 1.5 nF); R6 limits the current into the skin [own value]
 "R5":  (R0402, "1M", 31.0, 18.7, 0, "F", {"1": "RLDINV", "2": "RLDOUT"}),
 "C14": (C0402, "1n5", 31.0, 19.9, 0, "F", {"1": "RLDINV", "2": "RLDOUT"}),
 "R6":  (R0402, "100k", 31.0, 21.1, 0, "F", {"1": "RLDOUT", "2": "REF"}),
 # pins that must not float (section 8.3.9: GPIO to DGND through a resistor); CLK is high-impedance with the internal clock [own]
 "R7":  (R0402, "10k", 29.6, 16.8, 90, "F", {"1": "GPIO1", "2": "GND"}),
 "R8":  (R0402, "10k", 28.3, 16.8, 90, "F", {"1": "GPIO2", "2": "GND"}),
 "R9":  (R0402, "10k", 25.4, 7.4, 90, "F", {"1": "GND", "2": "CLK"}),
 # Defined state of the control inputs while the controller pins are still high-impedance after power-up. [own values]
 # PWDN/RESET low: the ADS1292 stays powered down until the firmware starts it. START low: conversions are started by command.
 # CS high: the device stays off the bus (CS follows DVDD, so it never exceeds the supply). Cost: 33 uA through R10 while RESET is high.
 "R10": (R0402, "100k", 24.6, 10.0, 90, "F", {"1": "ADS_RST", "2": "GND"}),
 "R11": (R0402, "100k", 25.9, 10.0, 90, "F", {"1": "ADS_START", "2": "GND"}),
 "R12": (R0402, "100k", 25.2, 12.6, 0, "F", {"1": "ADS_CS", "2": "3V3"}),
 # leads to the five electrodes: IN1P, IN1N, IN2P, IN2N and the reference (RLD) electrode
 "J1":  ("Connector_JST:JST_SH_SM05B-SRSS-TB_1x05-1MP_P1.00mm_Horizontal", "electrodes", 37.3, 19.6, 0, "F",
         {"1": "E1P", "2": "E1N", "3": "E2P", "4": "E2N", "5": "REF", "MP": "GND"}),
 # solder pads on the underside: cell wires and the two charging contacts of the dock
 "TP1": ("TestPoint:TestPoint_Pad_D1.5mm", "BAT+", 36.4, 21.8, 0, "B", {"1": "VBAT"}),
 "TP2": ("TestPoint:TestPoint_Pad_D1.5mm", "BAT-", 39.0, 21.8, 0, "B", {"1": "GND"}),
 "TP3": ("TestPoint:TestPoint_Pad_D2.0mm", "CHG+", 40.4, 9.5, 0, "B", {"1": "VBUS"}),
 "TP4": ("TestPoint:TestPoint_Pad_D2.0mm", "CHG-", 40.4, 14.5, 0, "B", {"1": "GND"}),
 "H1":  ("MountingHole:MountingHole_2.2mm_M2", "M2", 39.4, 2.7, 0, "F", {}),
}

# Mechanics shared with cad/module.py (which turns the board half a turn: case X = w/2 - x, case Y = y - h/2):
#   the cell lies under the middle of the board, so the cell wires, the charging contacts and the one screw are all at the
#   far end from the antenna; the lid hooks in at the antenna end and is held by that screw
# no copper under the XIAO antenna (x, y, w, h)
ANTENNA_KEEPOUT = (0.0, 4.8, 2.0, 12.4)

# What the firmware must respect for this wiring to be right (ADS1292 datasheet SBAS502C):
#   - Pin 29 (RLDIN/RLDREF) is tied to AVDD. That is only correct while RLDREF_INT = 1 (the reset default, register RESP2),
#     so the reference amplifier takes its mid-supply reference internally, and while the input multiplexer is never set
#     to route RLDIN to a channel (MUX codes 0110, 0111, 1000). Clearing RLDREF_INT would drive the reference electrode to the rail.
#   - Power-up, as in the datasheet flow chart: drive PWDN/RESET high, wait 1 s (power-on reset 2^12 tMOD, oscillator start,
#     VCAP1 settling), send a reset pulse (low for at least 1 tMOD, shorter than 2^9 tMOD which would be power-down),
#     wait 18 tCLK, then configure. Until the firmware drives the pin, R10 holds the device in power-down.
#   - CLKSEL is high: internal clock. CONFIG2.CLK_EN must stay 0 so the CLK pin stays high-impedance (table 9).
# XIAO pads: numbers and names from the Seeed symbol XIAO-nRF52840-SMD (12 3V3_OUT, 13 GND, 14 VBUS, 18 GND, 19 VBAT, 20 GND;
# 9 D8 = SCK, 10 D9 = MISO, 11 D10 = MOSI). The symbol file itself is not stored in this repository.

# pads left open on purpose
NO_CONNECT = {"U1": ["1", "2", "3", "4", "15", "16", "17", "21", "22"]}

# Shank unit: movement only, so no EMG front end. Same outline, hole, cell pads and charging contacts as the thigh board,
# which lets both units use one enclosure and one dock; the free end of the board stays empty.
SHANK = {r: PARTS[r] for r in ("TP1", "TP2", "TP3", "TP4", "H1")}
SHANK["U1"] = PARTS["U1"][:6] + ({"13": "GND", "14": "VBUS", "18": "GND", "19": "VBAT", "20": "GND"},)
BOARDS = {"carrier": PARTS, "shank": SHANK}
