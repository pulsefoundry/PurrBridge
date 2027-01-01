"""Optional modern terminal skin. All animation state belongs to the display."""
from . import data
from .meter import FIXTURES
from .panel import Panel, SEGMENTS, fmt, frequency, quality, split_value

# Indexed xterm colors. Never modify the user's terminal palette.
RAMP = (86, 80, 81, 117, 111, 147, 141, 183, 218, 216, 215, 222)
FAINT = (30, 30, 31, 67, 67, 61, 61, 97, 132, 131, 137, 137)
GLYPHS = "─│·●›▰▱█▀▄"
DOTS = ((1, 2, 4, 64), (8, 16, 32, 128))


def palette(c):
    """Use 256 colors when available, with readable 8-color and monochrome maps."""
    full = c.has_colors() and c.COLORS >= 256
    bg = 233 if full else c.COLOR_BLACK
    styles, pairs = {}, {}

    def style(name, color, basic=c.COLOR_WHITE, attr=0, selected=False):
        pair = 0
        if c.has_colors():
            key = (color, 236 if selected else bg) if full else (basic, bg)
            if key not in pairs and len(pairs)+1 < c.COLOR_PAIRS:
                index = len(pairs)+1
                c.init_pair(index, *key)
                pairs[key] = c.color_pair(index)
            pair = pairs.get(key, 0)
        styles[name] = pair | attr

    style("base", 252)
    style("bright", 231, attr=c.A_BOLD)
    style("dim", 146)
    style("rail", 239, c.COLOR_BLUE)
    style("warn", 222, c.COLOR_YELLOW, c.A_BOLD)
    style("alarm", 215, c.COLOR_YELLOW, c.A_REVERSE)
    style("danger", 203, c.COLOR_RED, c.A_REVERSE)
    style("tab", 153, c.COLOR_CYAN, c.A_REVERSE)
    style("cool", 86, c.COLOR_CYAN, c.A_BOLD)
    style("blue", 117, c.COLOR_CYAN)
    style("iris", 183, c.COLOR_MAGENTA)
    style("key", 153, c.COLOR_CYAN)
    style("glow", 231, attr=c.A_BOLD)
    style("focus", 231, attr=c.A_BOLD, selected=True)
    style("track", 242, c.COLOR_BLUE, selected=True)
    for i, (color, low) in enumerate(zip(RAMP, FAINT)):
        basic = (c.COLOR_CYAN, c.COLOR_MAGENTA, c.COLOR_YELLOW)[i//4]
        style(f"lit{i}", color, basic)
        style(f"sel{i}", color, basic, selected=True)
        style(f"low{i}", low, c.COLOR_BLUE)
    return styles


class Motion:
    """Time-based highlights. No timers, threads or callbacks into the meter."""
    def __init__(self, enabled=True):
        self.enabled = enabled
        self._target = self.pulse = self.scan = self.highlight = None

    def advance(self, m, now):
        """Return True for a new visual frame, including the last stationary one."""
        before = self.pulse, self.scan
        self.pulse = self.scan = None
        if not self.enabled or m.theme != "modern" or m.unknown or m.stopping:
            self._target = None
        else:
            actual = m.current["gain"] if m.current else None
            target = ("freq", m.draft_hz) if m.modal == "FREQ" else ("gain", m.gain, actual)
            if self._target != target:
                # Keep the last frame fixed when the operator edits the next setup.
                if m.modal == "FREQ":
                    self.highlight = "freq"
                elif m.recall or (self._target and self._target[0] == "gain" and self._target[2] != actual):
                    self.highlight = "actual"
                else:
                    self.highlight = "set"
                self._target, self._changed = target, now
            duration = .90 if m.modal == "FREQ" else .55
            elapsed = now - self._changed
            if elapsed < duration:
                self.pulse = int(elapsed * 20) / (duration * 20)
            if m.run:
                self.scan = (int(now * 20) % 36) / 36
        return before != (self.pulse, self.scan)

    @property
    def active(self):
        return self.pulse is not None or self.scan is not None


def trace(values, lo, hi, width, height):
    """Map two columns by four rows to each Braille cell. None breaks the line."""
    cells = [[0] * width for _ in range(height)]
    last = None
    for i, value in enumerate(values):
        if value is None:
            last = None
            continue
        x = round((2*width-1) * i / max(1, len(values)-1))
        y = round((4*height-1) * (hi-min(hi, max(lo, value))) / (hi-lo))
        x0, y0 = last or (x, y)
        distance = max(abs(x-x0), abs(y-y0), 1)
        for step in range(distance+1):
            px = x0 + round((x-x0)*step/distance)
            py = y0 + round((y-y0)*step/distance)
            cells[py//4][px//2] |= DOTS[px%2][py%4]
        last = x, y
    return ["".join(chr(0x2800+b) if b else " " for b in line) for line in cells]


def digits(text, tall, unicode):
    """Fixed-width numerals keep decimal places steady during acquisition."""
    bar, top, base = ("█", "▀", "▄") if unicode else ("#", "#", "#")
    height = 7 if tall else 5
    if "e" in text or len(text) > 7:
        return [""] * (height//2) + [text] + [""] * (height//2)
    lines = [""] * height
    for char in text:
        if char == ".":
            part = [" "]*(height-1) + [base]
        elif char == "-":
            part = ["   "]*(height//2) + [base*3] + ["   "]*(height//2)
        elif char == "1":
            part = ["  "+bar+"  "]*height
        else:
            mask = SEGMENTS[int(char)]

            def row(left, right, mid="", fill=" "):
                stroke = fill if mid in mask else " "
                return (bar if left in mask else stroke) + stroke*3 + (bar if right in mask else stroke)

            part = [row("f", "b", "a", top)] + [row("f", "b")]*(height//2-1)
            part += [row("f", "b", "g", base)] + [row("e", "c")]*(height//2-1)
            part += [row("e", "c", "d", base)]
        lines = [line + (" " if line else "") + piece for line, piece in zip(lines, part)]
    return lines


class ModernPanel(Panel):
    wave_inks = ("cool", "iris")

    def __init__(self, cols, lines, motion=None, utf8=True):
        super().__init__(cols, lines)
        self.motion = motion or Motion(False)
        self.utf8 = utf8

    def clean(self, text):
        # Only our one-cell symbols are allowed in addition to printable ASCII.
        if not self.utf8 or text.isascii():
            return super().clean(text)
        return "".join(ch if " " <= ch <= "~" or ch in GLYPHS or "\u2800" <= ch <= "\u28ff"
                       else "?" for ch in text)

    def rule(self, y):
        self.put(y, 2, ("─" if self.utf8 else "-") * (self.w-4), "rail")

    def scale(self, y, x, total, filled, kind, selected=False):
        """A segmented ordinal scale. Light only the actual selection."""
        solid, empty = ("▰", "▱") if self.utf8 else ("#", "-")
        faint = kind == "freq" and not selected
        prefix = "low" if faint else "sel" if selected else "lit"
        for i in range(total):
            role = "track" if selected else "rail"
            if i < filled:
                role = prefix + str(i*len(RAMP)//total)
                if not faint and kind == self.motion.highlight and self.motion.pulse is not None:
                    pos = self.motion.pulse * (filled+5) - 2
                    if abs(i-pos) < 1.6:
                        role = "focus" if selected else "glow"
            self.put(y, x+i, solid if i < filled else empty, role)

    def heading(self, m):
        self.put(0, 3, "=^.^=", "cool")
        self.put(0, 10, "PurrBridge", "bright")
        self.put(0, 22, "R1B   /   4-WIRE LCR", "dim")
        active = {"PLAY": "REPLAYING", "CONT": "MEASURING", "SINGLE": "MEASURING",
                  "LINK": "CONNECTING", "ZERO": "GATE CHECK", "SWEEP": "SWEEPING"}
        state = ("CHECK IDLE" if m.unknown else "STOPPING" if m.stopping else
                 active.get(m.run, m.run) or ("RECALL" if m.recall else "IDLE" if m.device else "OFFLINE"))
        role = ("danger" if m.unknown else "warn" if m.stopping else
                "iris" if m.run else "cool" if m.device or m.recall else "dim")
        x = self.w-3-len(state)
        self.put(0, x-2, "●" if self.utf8 else "*", role)
        self.put(0, x, state, role)
        if self.motion.scan is not None:
            pos = self.motion.scan * (len(state)+7) - 3
            for i, ch in enumerate(state):
                delta = abs(i-pos)
                if delta < 3:
                    self.put(0, x+i, ch, "glow" if delta < 1.1 else "blue")
        for y in (1, self.h-7, self.h-2):
            self.rule(y)
        if m.recall:
            self.put(2, 3, f"MEM {m.sample+1:02d}/{len(m.samples):02d}", "blue")
            self.put(2, 16, m.samples[m.sample][0], "bright")
            detail = "MEANS" if m.page == "SWEEP" else f"{m.index+1:02d}/{len(m.rows):02d}"
            self.right(2, "SWD   2026-12-25    " + detail, "dim")
        else:
            self.put(2, 3, "SET", "blue")
            self.put(2, 9, f"{m.hz} Hz   {m.mv} mV", "bright")
            if m.page in FIXTURES:
                self.put(2, 30, "AUTO > G3" if m.page == "OPEN" else "G0", "iris")
            else:
                self.put(2, 30, "AUTO" if m.gain == "A" else "G"+m.gain, "iris")
                self.scale(2, 35, 8, 0 if m.gain == "A" else 2*(1+int(m.gain)), "set")
            if m.device:
                info = m.device.info
                self.right(2, f"PB2 {info['version']}   {info['source']}  /  AC", "dim")
            else:
                self.right(2, "USB DISCONNECTED", "dim")

    def draw_meter(self, m):
        w, h, r = self.w, self.h, m.current
        split = w - max(23, w//4+3)
        symbol, key = data.field(r, m.quantity, m.model)
        value, unit = split_value(r[key] if r else None, data.UNITS[key])
        mode = "SERIES" if m.model == "s" else "PARALLEL"
        self.put(4, 3, symbol, "cool")
        self.put(4, 9, fmt(r[key], data.UNITS[key]) if r else "--", "bright")
        hold = r and not m.recall and (not m.device or m.index != len(m.rows)-1
                                       or r["seq"] != m.status["last_seq"])
        self.right(4, f"{m.quantity} / {mode}", "dim", split-9 if hold else split-2)
        clip = r is not None and r["flags"] & 3
        if r:
            status = quality(r)
            # Leave space for a six-digit sequence number and a long quality code.
            self.put(4, split+2, f"#{r['seq']}", "dim")
            if hold:
                self.put(4, split-7, " HOLD ", "warn")
            self.right(4, f" {status} " if clip else status,
                       "alarm" if clip else "cool" if status == "OK" else "warn")
            self.put(h-12, 3, "ACTUAL", "dim")
            self.put(h-12, 12, frequency(r["actual_Hz"]), "blue")
            self.put(h-12, 29, f"{r['drive_mVrms']} mV", "base")
            self.put(h-12, split+2, f"G{r['gain']}", "iris")
            self.scale(h-12, w-15, 12, (1+r["gain"])*3, "actual")
        else:
            self.right(4, "NO READING", "dim")
            self.put(h-12, 3, "Awaiting a frame" if m.device else "No USB records", "dim")

        tall = h >= 25
        step = 3 if tall else 2
        mid = (h-8)//2
        for y in range(mid-step, mid+step+1):
            self.put(y, split, "│" if self.utf8 else "|", "rail")
        if clip:
            self.center(mid, "  OVERLOAD   /   "+quality(r)+"  ", "alarm", 3, split-1)
        elif r and value == "-----" and r["Z_ohm"]:
            self.center(mid, symbol+"   /   MODEL N.A.", "warn", 3, split-1)
        else:
            glyphs = digits(value, tall, self.utf8)
            width = max(map(len, glyphs))
            x = (split-width-len(unit)-2)//2
            for i, line in enumerate(glyphs):
                self.put(mid-step+i, x, line, "bright" if value != "-----" else "rail")
            if value != "-----":
                self.put(mid+step, x+width+2, unit, "cool")
        self.secondary(m, split, mid-step, step)
        for j, ink in enumerate(("iris", "iris", "cool", "blue")):
            start, end = 1+(w-2)*j//4, 1+(w-2)*(j+1)//4
            self.ink[h-9][start:end] = [ink]*(end-start)

    def sweep_bar(self, y, length):
        self.scale(y, 57, self.w-60, length, "sweep")

    def plot(self, values, lo, hi, top, bottom, mark, selected=None, ink="cool"):
        if not self.utf8:
            return super().plot(values, lo, hi, top, bottom, mark, selected, ink)
        width, height = self.w-8, bottom-top+1
        for y in range(height):
            for j in range(5):
                self.put(top+y, 4+round((width-1)*j/4), "·", "rail")
        for y, line in enumerate(trace(values, lo, hi, width, height)):
            for x, ch in enumerate(line):
                if ch != " ":
                    self.put(top+y, x+4, ch, ink)
        if selected is not None and values[selected] is not None:
            x = round((width*2-1)*selected/max(1, len(values)-1))//2
            y = round((height*4-1)*(hi-values[selected])/(hi-lo))//4
            self.put(top+y, 4+x, "@", "warn")

    def dialog(self, m):
        if m.modal != "FREQ":
            return super().dialog(m)
        self.put(4, 3, "FREQUENCY", "bright")
        self.put(4, 16, f"100 - {m.max_hz} Hz", "dim")
        self.right(4, ("TYPE  "+m.entry+"_" if m.entry else f"PREVIEW  {m.draft_hz}")+" Hz", "cool")
        options = m.presets
        top = 5+(self.h-13-len(options))//2
        width = len(options) * (4 if self.w >= 84 else 3)
        left = (self.w-width-30)//2
        for i, hz in enumerate(options):
            y, selected = top+i, hz == m.draft_hz
            focus = "focus" if selected else "base"
            if selected:
                self.put(y, 3, " "*(self.w-6), "focus")
                self.put(y, left, "›" if self.utf8 else ">", focus)
            name = f"{hz//1000} kHz" if hz >= 1000 else f"{hz} Hz"
            self.put(y, left+3, name, focus)
            self.scale(y, left+14, width, width*(i+1)//len(options), "freq", selected)
            if hz == m.hz:
                self.put(y, left+width+18, "SET", "sel0" if selected else "cool")
        self.center(self.h-8, "UP/DOWN Select    0-9 Type Hz    ENTER Set    ESC Cancel", "dim")

    def footer(self, m):
        super().footer(m)
        if m.modal == "FREQ":
            self.center(self.h-4, " "*(self.w-2))
            self.center(self.h-4, f"Current setting   {m.hz} Hz     /     Source   {m.mv} mV RMS")
            self.center(self.h-3, "Setting the frequency does not start a measurement.", "dim")
        elif not m.modal and not m.run and m.recall and not m.demo and m.page != "SWEEP":
            self.center(self.h-3, " "*(self.w-2))
            self.center(self.h-3, "U Function   M Model   E CSV   W Wave CSV   R Bench   T Theme", "dim")
        # Accentuate key names separately from their actions.
        for y in (self.h-4, self.h-3):
            line = "".join(self.text[y])
            for word in ("[ ]", ", .", "SPACE", "ENTER", "ESC", "C", "E", "F", "G", "K",
                         "M", "O", "Q", "R", "S", "T", "U", "V", "W", "B"):
                i = line.find(" "+word+" ")
                if i >= 0 and self.ink[y][i+1] in ("base", "dim"):
                    self.ink[y][i+1:i+1+len(word)] = ["key"]*len(word)
