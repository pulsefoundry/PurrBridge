"""Shared character-cell layout and the original ASCII front panels."""
import math
from statistics import fmean, stdev

from . import data, themes
from .meter import FIXTURES, LIMIT, PAGES

MIN_W, MIN_H = 72, 22
MAX_W, MAX_H = 116, 32
PREFIX = {-15: "f", -12: "p", -9: "n", -6: "u", -3: "m", 0: "", 3: "k", 6: "M", 9: "G", 12: "T"}
SEGMENTS = ("abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc",
            "abcdefg", "abcdfg")


def split_value(x, unit, digits=5):
    if x is None or not math.isfinite(x):
        return "-----", unit
    if x == 0:
        return "0." + "0" * (digits-1), unit
    # Round before choosing the prefix so 999.999 mV reads 1.0000 V.
    x = float(f"{x:.{digits}g}")
    exponent = int(f"{abs(x):e}".split("e")[1])
    power = min(12, max(-15, exponent // 3 * 3))
    places = max(0, digits - 1 - (exponent - power))
    if not -15 <= exponent <= 14:
        return f"{x:.3e}", unit
    return f"{x / 10**power:.{places}f}", PREFIX[power] + unit


def fmt(x, unit, digits=5):
    return " ".join(split_value(x, unit, digits)) if x is not None else "--"


def ratio(x):
    return f"{x:.5g}" if x is not None else "--"


def angle(row):
    return f"{row['phase_deg']:+.2f} deg" if row and row["phase_deg"] is not None else "--"


def frequency(hz):
    return f"{hz:.3f}".rstrip("0").rstrip(".") + " Hz"


def quality(r):
    if not r["drive_mVrms"]:
        return "0 mV / OFF"
    if r["flags"] & 3:
        return ("", "V_CLIP", "I_CLIP", "VI_CLIP")[r["flags"] & 3]
    if r["host_warning"]:
        return "I_SPAN!"
    if r["flags"] & 12:
        return ("", "V_LOW", "I_LOW", "VI_LOW")[r["flags"] >> 2]
    return "OK" if r["Z_ohm"] else "NO DATA"


def diagnosis(r, symbol):
    if not r:
        return ""
    if not r["drive_mVrms"]:
        return "0 mV gate-off check. No impedance calculated."
    if r["flags"] & 3:
        return "CLIP: check contacts, source level and TIA range."
    if r["host_warning"]:
        return "I_SPAN: check TIA peaks on 5. Reading suspect."
    if r["flags"] & 12:
        return {4: "V_LOW: possible short or weak sense signal.",
                8: "I_LOW: possible open or weak current signal.",
                12: "VI_LOW: check all four Kelvin contacts."}[r["flags"] & 12]
    if r["Z_ohm"] is None:
        return "No usable AC signal."
    if symbol[0] in "CL" and abs(r["phase_deg"]) < 1:
        return "Near zero phase. Reactance is uncertain."
    if r["Rs_ohm"] < 0:
        return "Negative Rs. Check phase before interpreting ESR."
    if r["Cs_F"] and r["D"] and r["D"] >= .5 and (symbol[0] == "C" or r["phase_deg"] <= -15):
        return "High loss. Compare Cs and Cp on 5."
    return ""


def large(text, room, minimal=False):
    """Seven-segment phosphor display. Keep the decimal point between cells."""
    if "e" in text or len(text) > 7:
        return [""] * 3 + [text] + [""] * 3
    count = sum(c.isdigit() for c in text)
    minus = 3 if room < 40 else 4
    extra = (2 if "." in text else 0) + text.count("-") * minus
    width = min(8, (room-extra-len(text)+1)//count) if count else 6
    gap = "  " if count*width + extra + 2*(len(text)-1) <= room else " "
    lines = [""] * 7
    for char in text:
        if char == ".":
            glyph = ["  "] * 6 + [" ." if minimal else "##"]
        elif char == "-":
            glyph = [" " * minus] * 3 + [("-" if minimal else "#") * minus] + [" " * minus] * 3
        else:
            mask = SEGMENTS[int(char)]
            if minimal:
                def stroke(seg):
                    return ("_" if seg in mask else " ") * (width-2)

                def edge(a, b, seg="-"):
                    return ("|" if a in mask else " ") + stroke(seg) + ("|" if b in mask else " ")

                glyph = ([" " + stroke("a") + " "] + [edge("f", "b")] * 2
                         + [edge("f", "b", "g")] + [edge("e", "c")] * 2 + [edge("e", "c", "d")])
                if char == "1":
                    glyph = [" "*width] + ["|".center(width)] * 6
            else:
                def bar(seg):
                    return " " + ("#" if seg in mask else " ") * (width-2) + " "

                def sides(a, b):
                    return ("##" if a in mask else "  ") + " "*(width-4) + ("##" if b in mask else "  ")

                top, bottom = sides("f", "b"), sides("e", "c")
                middle = bar("g") if "g" in mask else top
                glyph = [bar("a"), top, top, middle, bottom, bottom, bar("d")]
                if char == "1":
                    glyph = ["##".center(width)] * 7
        lines = [s + (gap if s else "") + g for s, g in zip(lines, glyph)]
    return lines


class Panel:
    wave_inks = ("bright", "warn")

    def __init__(self, cols, lines):
        self.w, self.h = min(MAX_W, cols), min(MAX_H, lines)
        self.text = [[" "] * self.w for _ in range(self.h)]
        self.ink = [["base"] * self.w for _ in range(self.h)]
        self.minimal = False

    def clean(self, text):
        return "".join(c if " " <= c <= "~" else "?" for c in text)

    def put(self, y, x, text, ink="base", limit=None):
        text = self.clean(str(text))
        room = self.w - x if limit is None else min(self.w - x, limit)
        if room <= 0 or not (0 <= y < self.h) or x < 0:
            return
        if len(text) > room:
            text = text[:room-1] + ">"
        self.text[y][x:x+len(text)] = text
        self.ink[y][x:x+len(text)] = [ink] * len(text)

    def center(self, y, text, ink="base", start=1, end=None):
        end = self.w-1 if end is None else end
        self.put(y, max(start, (start+end-len(text))//2), text, ink, end-start)

    def right(self, y, text, ink="base", end=None):
        end = self.w-3 if end is None else end
        self.put(y, end-len(text), text, ink)

    def rule(self, y):
        if self.minimal:
            if y in (1, self.h-7):
                self.put(y, 2, "-"*(self.w-4), "rail")
        else:
            self.put(y, 0, "+" + "-"*(self.w-2) + "+", "rail")

    def plain(self):
        return "\n".join("".join(row).rstrip() for row in self.text)

    def draw(self, m):
        w, h = self.w, self.h
        if w < MIN_W or h < MIN_H:
            self.put(0, 0, "PURRBRIDGE  /  Resize to 72 x 22", "warn")
            self.put(1, 0, "Q Quit   Esc Stop")
            self.put(2, 0, "IDLE NOT VERIFIED" if m.unknown else m.note or m.run, "warn")
            return self
        self.minimal = m.theme in ("minimal", "modern")
        self.heading(m)
        if m.modal and m.modal != "THEME":
            self.dialog(m)
        elif m.page in FIXTURES:
            self.fixture(m)
        else:
            getattr(self, "draw_" + m.page.lower())(m)
        choices = themes.LABELS if m.modal == "THEME" else PAGES
        for i, name in enumerate(choices):
            active = themes.CHOICES[i] == m.theme if m.modal == "THEME" else name == m.page
            label = f"{i+1} {name}"
            selected = f" {label} " if self.minimal else f"[{label}]"
            self.center(h-6, selected if active else label, "tab" if active else "base",
                        1+(w-2)*i//len(choices), 1+(w-2)*(i+1)//len(choices))
        self.footer(m)
        return self

    def heading(self, m):
        w, h = self.w, self.h
        if self.minimal:
            self.put(0, 3, "PurrBridge  R1B", "bright")
            self.put(0, 22, "4-WIRE LCR METER")
        else:
            self.put(0, 2, "=^.^=  P U R R B R I D G E", "bright")
            self.put(0, 32, "R1B  /  4-WIRE LCR", "base")
        state = ("CHECK IDLE" if m.unknown else "STOPPING" if m.stopping else m.run or
                 ("RECALL" if m.recall else "IDLE" if m.device else "OFFLINE"))
        self.right(0, state if self.minimal else f" [ {state} ] ",
                   "alarm" if m.unknown else "tab" if m.device and not m.run and not self.minimal else "warn")
        if not self.minimal:
            for y in range(1, h-6):
                self.put(y, 0, "|", "rail")
                self.put(y, w-1, "|", "rail")
        for y in (1, 3, h-7):
            self.rule(y)
        if m.recall:
            self.put(2, 3, f"MEM {m.sample+1:02d}/{len(m.samples):02d}    {m.samples[m.sample][0]}", "warn")
            detail = "MEANS" if m.page == "SWEEP" else f"{m.index+1:02d}/{len(m.rows):02d}"
            self.right(2, "SWD  2026-12-25     " + detail)
        else:
            gain = "AUTO" if m.gain == "A" else "G" + m.gain
            if m.page in FIXTURES:
                gain = "AUTO > G3" if m.page == "OPEN" else "G0"
            self.put(2, 3, f"SET   {m.hz} Hz    {m.mv} mV    {gain}", "bright")
            if m.device:
                info = m.device.info
                self.right(2, f"PB2 {info['version']}   {info['source']}  /  AC")
            else:
                self.right(2, "USB DISCONNECTED", "warn")

    def footer(self, m):
        w, h = self.w, self.h
        if m.modal == "THEME":
            a = "THEME    " + themes.DESCRIPTIONS[themes.CHOICES.index(m.theme)]
            b = f"1-{len(themes.CHOICES)} or arrows  Preview    ENTER Save    ESC Cancel" + ("    SPACE Stop" if m.run else "")
        elif m.modal:
            a, b = "ESC Cancel     Q Quit", ""
        elif m.run and m.run != "PLAY":
            a, b = "ESC Stop after frame     Q Stop and quit", "Wait for IDLE before touching the fixture."
        elif m.page in FIXTURES:
            a, b = "O Open     K Short     ENTER Test     E CSV     ESC Back", "F Frequency    V Level     C USB     W Wave CSV"
        elif m.recall and m.page == "SWEEP":
            a = "[ ] Sample     E Export means     T Theme"
            b = "Individual archived batches   /   No interpolation"
        elif m.recall:
            usb = "" if m.demo else "    C USB"
            a = "[ ] Sample    , . Frame    SPACE " + ("Pause" if m.run else "Play") + "    ENTER Last" + usb
            b = "U Function    M Model    E CSV    W Wave CSV    T Theme"
        elif m.device:
            a = "ENTER Single   SPACE Run   B 0mV   S Sweep   O Open   K Short"
            b = "F Hz   V mV   G Gain   U Func   M Model   E CSV   T Theme   C USB"
        else:
            a = "C Connect USB     R Recall     E CSV     W Wave CSV"
            b = "F Hz    V mV    G Gain    U Function    M Model    T Theme"
        self.center(h-4, a)
        self.center(h-3, b, "dim")
        if not self.minimal:
            self.put(h-2, 1, "-"*(w-2), "rail")
        symbol, _ = data.field(m.current, m.quantity, m.model)
        alert = m.note or ("" if m.modal or m.page in (*FIXTURES, "SWEEP") else diagnosis(m.current, symbol))
        if m.unknown:
            alert = "IDLE UNKNOWN - reconnect before changing leads."
        if m.recall:
            note = "ARCHIVE  /  Offline  /  Uncalibrated"
        else:
            note = ("Remove DUT  /  Isolated fixture only" if m.page in FIXTURES else
                    "AC ONLY  /  Isolated, discharged, nonpolar DUT")
        self.put(h-1, 2, alert or note, "warn" if alert else "dim", w-18)
        self.right(h-1, "? Help  Q Quit", "bright", w-1)
        if m.note and (len(m.note) > w-18 or m.unknown):
            self.center(h-3, " "*(w-2))
            self.center(h-3, m.note, "warn")

    def draw_meter(self, m):
        w, h = self.w, self.h
        split = w-22 if w < 90 else w-28
        r = m.current
        symbol, key = data.field(r, m.quantity, m.model)
        mode = "SERIES" if m.model == "s" else "PARALLEL"
        self.put(4, 3, f"{m.quantity} / {mode}", "dim")
        if r:
            hold = not m.recall and (not m.device or m.index != len(m.rows)-1 or r["seq"] != m.status["last_seq"])
            lead = "" if m.recall else f"{'HOLD ' if hold else ''}#{r['seq']}   "
            line = (f"{lead}{frequency(r['actual_Hz'])}   "
                    f"{r['drive_mVrms']} mV   G{r['gain']}   {quality(r)}")
            if r[key] is not None and len(line) <= w-41:
                self.put(4, 22, fmt(r[key], data.UNITS[key]), "base")
            self.right(4, line, "warn" if quality(r) != "OK" or hold else "base")
        else:
            self.right(4, "NO READING", "dim")
        if not self.minimal:
            for y in range(5, h-10):
                self.put(y, split, "|", "rail")
        top = (h-12)//2
        value, unit = split_value(r[key] if r else None, data.UNITS[key])
        if r and value == "-----" and r["Z_ohm"]:
            self.center(top+3, symbol + "  /  MODEL N.A.", "warn", 1, split)
        else:
            glyphs = large(value, split-13, self.minimal)
            self.put(top+3, 3, symbol, "bright")
            for i, line in enumerate(glyphs):
                self.center(top+i, line, "bright", 7, split-6)
            self.put(top+5, split-6, unit, "bright")
        self.secondary(m, split, top, 3)

    def secondary(self, m, split, top, step):
        w, h, r = self.w, self.h, m.current
        block = [("PHASE", angle(r)), ("|Z|", fmt(r["Z_ohm"], "Ohm") if r else "--")]
        use_q = bool(r and r["phase_deg"] is not None and r["phase_deg"] > 1)
        label = "Q" if use_q else "D"
        factor = r[label] if r and abs(r["phase_deg"] or 0) > 1 else None
        block.append((label, ratio(factor)))
        for i, (name, val) in enumerate(block):
            self.put(top+step*i, split+2, name, "dim")
            self.right(top+step*i, val, "bright")
        self.rule(h-10)
        if not self.minimal:
            self.put(h-10, split, "+", "rail")
        vals = [("R"+m.model, fmt(r["R"+m.model+"_ohm"], "Ohm") if r else "--"),
                ("X"+m.model, fmt(r["X"+m.model+"_ohm"], "Ohm") if r else "--"),
                ("DUT V / RMS", fmt(r["V_mVrms"]/1e3, "V", 4) if r and not r["flags"] & 5 else "--"),
                ("DUT I / RMS", fmt(r["I_uArms"]/1e6, "A", 4) if r and not r["flags"] & 10 else "--")]
        for i, (name, val) in enumerate(vals):
            start, end = 1+(w-2)*i//4, 1+(w-2)*(i+1)//4
            self.center(h-9, name, "dim", start, end)
            self.center(h-8, val, "bright", start, end)

    def title(self, m, text):
        self.put(4, 3, text, "bright")
        r = m.current
        if r:
            self.right(4, f"#{r['seq']}   {frequency(r['actual_Hz'])}   G{r['gain']}   {quality(r)}",
                       "base" if quality(r) == "OK" else "warn")

    def plot(self, values, lo, hi, top, bottom, mark, selected=None, ink="bright"):
        left, right = 4, self.w-5
        n = len(values)
        def ypos(value):
            return round(bottom - (bottom-top) * (value-lo) / (hi-lo))
        mid = ypos(0) if lo < 0 < hi else (top+bottom)//2
        for j in range(top, bottom+1):
            self.put(j, left, "."*(right+1-left) if j == mid else " "*(right+1-left), "rail")
            for k in range(5):
                self.put(j, left+round((right-left)*k/4), "+" if j == mid else ":", "rail")
        for i, v in enumerate(values):
            x = left+round((right-left)*i/max(1, n-1))
            if v is not None:
                self.put(ypos(v), x, mark, ink)
        if selected is not None and values[selected] is not None:
            x = left+round((right-left)*selected/max(1, n-1))
            self.put(ypos(values[selected]), x, "@", "warn")

    def draw_wave(self, m):
        r = m.current
        self.title(m, "ADC  /  FIRST CYCLE")
        if not r or not r.get("wave"):
            self.center((self.h-3)//2, "ENTER recalls the last frame with a waveform." if m.recall
                        else "No waveform recorded.")
            return
        mid = (5+self.h-7)//2
        for ix, (top, end, name) in enumerate(((5, mid-1, "V   /  ADC1"), (mid, self.h-8, "TIA /  ADC2"))):
            ink = self.wave_inks[ix]
            dc = r["Idc_uV" if ix else "Vdc_uV"]
            values = [(p[ix]*3300000/4096-dc)/1e6 for p in r["wave"]]
            extent = max(max(map(abs, values)), .00081)
            self.put(top, 3, name + "   +/- " + fmt(extent, "V", 3), ink)
            self.right(top, (f"{len(values)} pts   DC removed" if not ix else "Inverting   /   auto scale"), "dim")
            self.plot(values, -extent, extent, top+1, end, "o" if ix else "*", ink=ink)

    def draw_trend(self, m):
        r = m.current
        symbol, key = data.field(r, m.quantity, m.model)
        self.title(m, symbol + "  /  TREND")
        if not r:
            self.center(self.h//2, "No frames recorded.")
            return
        # Do not combine unlike gain, drive or frequency settings into statistics.
        def same(s):
            return all(s[k] == r[k] for k in ("actual_Hz", "gain", "drive_mVrms", "source"))
        lo, hi = m.index, m.index+1
        while lo and hi-lo < 100 and same(m.rows[lo-1]):
            lo -= 1
        while hi < len(m.rows) and hi-lo < 100 and same(m.rows[hi]):
            hi += 1
        values = [row[key] if not row["host_warning"] else None for row in m.rows[lo:hi]]
        valid = [v for v in values if v is not None]
        if not valid:
            self.center(self.h//2, "No clean readings for this quantity and setup.")
            return
        unit = data.UNITS[key]
        lower, upper = min(valid), max(valid)
        margin = (upper-lower)*.05 if lower != upper else abs(upper)*.01 or 1
        self.put(5, 3, f"{len(valid)}/{len(values)} valid     @ selected", "dim")
        self.right(5, "MAX  " + fmt(upper, unit, 6))
        self.plot(values, lower-margin, upper+margin, 6, self.h-10, "*", m.index-lo)
        self.right(self.h-9, "MIN  " + fmt(lower, unit, 6))
        sigma = fmt(stdev(valid), unit, 4) if len(valid) > 1 else "--"
        self.put(self.h-8, 3, "MEAN  " + fmt(fmean(valid), unit, 6) + "      SD  " + sigma, "bright")

    def draw_sweep(self, m):
        points = m.points
        title = "BATCH MEANS   /   " + str(points[0]["drive_mVrms"]) + " mV" if m.recall else "SWEEP   /   |Z|"
        self.put(4, 3, title, "bright")
        self.right(4, "Relative to largest |Z|", "dim")
        if not points:
            self.center(self.h//2-1, "S starts a new sweep." if m.device else "C connects to a PB2.")
            self.center(self.h//2+1, "USB mode   /   " + "  ".join(str(f) for f in m.presets) + " Hz", "dim")
            return
        peak = max((r["Z_ohm"] or 0 for r in points), default=0) or 1
        self.put(5, 3, "  ACTUAL Hz   G           |Z|       PHASE  " + (" FRAMES" if m.recall else " STATUS"), "dim")
        for i, r in enumerate(points):
            y = 7+2*i if m.recall else 6+i
            ratio_z = (r["Z_ohm"] or 0)/peak
            status = f"  {r['frames']:2d}" if m.recall else quality(r)
            self.put(y, 3, f"{r['actual_Hz']:11.3f}  G{r['gain']}  {fmt(r['Z_ohm'],'Ohm'):>13}"
                     f"  {angle(r):>11}  {status}", "base" if m.recall or status == "OK" else "warn")
            if ratio_z:
                self.sweep_bar(y, max(1, round((self.w-60)*ratio_z)))

    def sweep_bar(self, y, length):
        self.put(y, 57, "#"*length, "bright")

    def draw_detail(self, m):
        self.title(m, "PARAMETERS  /  UNCAL")
        r = m.current
        if not r:
            self.center(self.h//2, "No frames recorded.")
            return
        reactive = abs(r["phase_deg"] or 0) > 1
        def val(k):
            return fmt(r[k], data.UNITS[k])
        def pp(k):
            return fmt(r[k]/1e6, "V") if r[k] is not None else "--"
        left = [("|Z|", val("Z_ohm")), ("PHASE", angle(r)), ("Rs", val("Rs_ohm")), ("Xs", val("Xs_ohm")),
                ("Cs", val("Cs_F")), ("Ls", val("Ls_H")), ("Rp", val("Rp_ohm")), ("Xp", val("Xp_ohm")),
                ("Cp", val("Cp_F")), ("Lp", val("Lp_H"))]
        right = [("Q", ratio(r["Q"]) if reactive else "--"), ("D", ratio(r["D"]) if reactive else "--"),
                 ("V EST", fmt(r["V_mVrms"]/1000, "V")), ("I EST", fmt(r["I_uArms"]/1e6, "A")),
                 ("V DC", pp("Vdc_uV")), ("TIA DC", pp("Idc_uV")), ("TIA p-p", pp("TIA_pp_uV")),
                 ("BASE p-p", pp("TIA_fundamental_pp_uV")), ("ADC / PERIOD", str(r["adc_n"])),
                 ("DRIVE", str(r["drive_mVrms"]) + " mV")]
        mid = self.w//2
        for col, pairs in enumerate((left, right)):
            for j, (name, val_) in enumerate(pairs):
                self.put(5+j, mid*col+4, name, "dim")
                self.right(5+j, val_, "bright", mid*(col+1)-4)
                if not self.minimal:
                    self.put(5+j, mid, "|", "rail")
        if self.h >= 23:
            self.center(self.h-8, "FLAGS  " + r["quality"] + "   /   HOST  " + (r["host_warning"] or
                        ("NO EXTREMA" if r["TIA_pp_uV"] is None else "OK")), "warn" if r["host_warning"] else "base")

    def draw_log(self, m):
        total = len(m.rows)
        self.put(4, 3, f"LOG  /  {total} RECORDS", "bright")
        self.right(4, "UP/DN Select    HOME/END", "dim")
        self.put(5, 3, "  SEQ     ACTUAL Hz   mV   G       |Z|        PHASE      STATUS", "dim")
        count = self.h-13
        start = max(0, min(m.index-count//2, total-count))
        for i, r in enumerate(m.rows[start:start+count]):
            label = (f"{r['seq']:6}  {r['actual_Hz']:11.3f}  {r['drive_mVrms']:3}  G{r['gain']} "
                     f" {fmt(r['Z_ohm'],'Ohm'):>12}  {angle(r):>11}   {quality(r)}")
            sel = i+start == m.index
            self.put(i+6, 2, (">" if sel else " ") + label.ljust(self.w-6),
                     "tab" if sel else "warn" if quality(r) != "OK" else "base")
        if not total:
            self.center(self.h//2, f"No frames recorded. Capacity {LIMIT}.")

    def fixture(self, m):
        kind = m.page
        op = kind == "OPEN"
        batch = m.batches.get(kind, {})
        rows, state = batch.get("rows", []), batch.get("state", "READY")
        self.put(4, 3, "KELVIN   /   " + kind, "bright")
        self.right(4, f"{state}   {len(rows):02}/{data.BATCH}", "warn")
        self.center(5, "HCUR -----+             +----- LCUR", "bright")
        self.center(6, "          |             |          " if op else
                    "          +=============+          ", "bright")
        self.center(7, "HPOT -----+             +----- LPOT", "bright")
        self.center(8, "Both jaws on each clip touching. Separate red and black." if op
                    else "Four jaws on one short, thick, isolated copper link.")
        if rows:
            first = rows[0]
            self.center(10, f"LAST BATCH   {frequency(first['actual_Hz'])}   {first['drive_mVrms']} mV"
                        f"   G{first['gain']}    #{rows[-1]['seq']}   {quality(rows[-1])}")
        if state == "DONE":
            mean, other, sd, weak = data.summary(kind, rows)
            unit = "pF" if op else "mOhm"
            self.center(11, (f"Cp  {mean:+.5g} pF     Gp  {other:+.5g} nS" if op else
                        f"Rs  {mean:+.5g} mOhm     Xs  {other:+.5g} mOhm") + f"     SD  {sd:.4g} {unit}", "bright")
            warning = sum(bool(row["host_warning"]) for row in rows)
            self.center(12, f"I_SPAN in {warning} frames. Suspect batch." if warning else
                        "Near noise floor" if weak else "Signed residuals", "warn" if weak or warning else "base")
        elif batch.get("error"):
            self.center(12, batch["error"], "warn")
        self.center(self.h-8, "AC test   /   No DUT or external voltage   /   No automatic correction", "dim")

    def dialog(self, m):
        self.put(4, 3, m.modal, "bright")
        self.right(4, "ESC Cancel", "dim")
        if m.modal == "HELP":
            lines = ["1-6 / F1-F6   Meter   Wave   Trend   Sweep   Detail   Log",
                     "C   Select USB / disconnect        R   Recall / bench",
                     "[ ] Sample or preset Hz            , . Older / newer frame",
                     "ENTER Last replay frame            SPACE Play / stop replay",
                     "USB ENTER Single   SPACE Run   B 0mV   S Sweep   ESC Stop",
                     "F   Set Hz     V Set mV     G Gain     O Open    K Short",
                     "U   Auto / |Z| / R / C / L         M   Series / parallel",
                     "E   Save CSV    W Wave CSV    D Clear USB log    T Theme",
                     "Q   Quit        NO BIAS: discharged, isolated nonpolar DUT",
                     "CSV  " + str(m.folder)]
            for i, line in enumerate(lines):
                self.put(i+5, 3, line, "base" if i != 9 else "dim", self.w-6)
        elif m.modal == "PORT":
            self.center(6, "CH340   /   choose the PurrBridge USB device")
            n = self.h-17
            first = max(0, min(len(m.ports)-n, m.port_index-n//2))
            for i, path in enumerate(m.ports[first:first+n]):
                on = m.port_index == i+first
                self.center(8+i, (" > " if on else "   ") + path + "   ", "tab" if on else "base")
            self.center(self.h-8, "UP/DOWN Select    ENTER Check identity and IDLE")
        elif m.modal in ("FREQ", "LEVEL"):
            hz = m.modal == "FREQ"
            self.center(7, f"Frequency   /   100 to {m.max_hz} Hz" if hz else "AC source   /   100 to 300 mV RMS")
            self.center(9, "  " + m.entry + "_  " + ("Hz" if hz else "mV") + "  ", "tab")
            self.center(12, "ENTER Set     ESC Keep current value")
        elif m.modal == "ARM":
            self.center(6, "ENABLE AC   /   " + m.intent, "warn")
            rate = f"{len(m.presets)} frequencies" if m.intent == "SWEEP" else str(m.hz)+" Hz"
            self.center(7, f"{rate}   /   {m.mv} mV RMS   /   NO DC BIAS")
            self.center(9, {"OPEN": "No DUT. Both clips closed, red and black apart.",
                            "SHORT": "No DUT. All four jaws on one isolated copper link."}.get(
                             m.intent, "Isolated, discharged, nonpolar passive DUT only."))
            self.center(10, "No external voltage or ground. Wait for IDLE to change leads.")
            self.center(12, "Y  Confirm and start      ESC  Cancel", "bright")
        elif m.modal == "CLEAR":
            self.center(8, f"Clear {len(m.history)} USB records and sweep from memory?")
            self.center(10, "Y  Clear      ESC  Keep records", "warn")
