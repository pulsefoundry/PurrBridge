"""Single operator, one outstanding PB2 transaction. No terminal dependency."""
from pathlib import Path
import subprocess
import termios
import time

import purrbridge as pb
from . import data, sweeps, themes

LIMIT = 5000
FIXTURES = ("OPEN", "SHORT")
PAGES = ("METER", "WAVE", "TREND", "SWEEP", "DETAIL", "LOG")
IO_ERRORS = (OSError, ValueError, RuntimeError, termios.error, subprocess.SubprocessError)


def cycle(options, current, step=1):
    return options[(options.index(current) + step) % len(options)]


class Meter:
    def __init__(self, folder, theme="minimal", demo=False):
        self.folder = Path(folder).expanduser()
        self.theme = theme
        self.before_theme = theme
        self.demo = demo
        self.samples = data.archive()
        self.sample = 0
        self.recall = True
        self.history, self.sweep, self.batches = [], [], {}
        self.index = len(self.rows) - 1
        self.page = PAGES[0]
        self.quantity, self.model = "AUTO", "s"
        self.hz, self.mv, self.gain = 1000, 100, "A"
        self.freq_cursor = None
        self.ports, self.port_index = [], 0
        self.device = self.status = self.future = None
        self.run = self.modal = self.entry = self.intent = self.note = ""
        self.unknown = self.stopping = self.quitting = self.confirmed = False
        self.due = 0.0

    @property
    def rows(self):
        return self.samples[self.sample][1] if self.recall else self.history

    @property
    def current(self):
        return self.rows[self.index] if self.rows else None

    @property
    def points(self):
        if not self.recall:
            return self.sweep
        return sweeps.archive()[self.current["source"].split("/")[0]]

    @property
    def max_hz(self):
        return self.device.max_hz if self.device else 20000

    @property
    def presets(self):
        return [f for f in pb.PRESETS if f <= self.max_hz]

    @property
    def draft_hz(self):
        return int(self.entry) if self.entry else self.freq_cursor or self.hz

    def select(self, index):
        self.sample = index % len(self.samples)
        self.index = len(self.rows) - 1

    def switch(self, recall):
        self.recall = recall
        self.page = PAGES[0]
        self.index = len(self.rows) - 1

    def close(self):
        device, self.device = self.device, None
        self.confirmed = False
        if device:
            try:
                device.close()
            except IO_ERRORS as exc:
                self.note = "Close failed: " + str(exc)

    def connect(self, port=None, auto=False):
        if self.demo:
            self.note = "Read-only demo. Restart without --demo for USB."
            return
        try:
            self.ports = pb.ports()
        except IO_ERRORS as exc:
            self.note = "Discovery failed: " + str(exc)
            return
        self.port_index = 0
        if port is not None and port not in self.ports:
            self.note = "Selected CH340 not found. C to rescan."
        elif not self.ports:
            self.note = "No CH340 found. Check USB. C to rescan."
        elif port or (auto and len(self.ports) == 1):
            self.link(port or self.ports[0])
        else:
            self.modal = "PORT"

    def link(self, port):
        self.switch(False)
        self.port = port
        self.run = "LINK"
        self.due = 0
        self.note = "Checking PB2 identity and IDLE ..."

    def stop(self):
        if self.run and self.future is not None:
            self.stopping = True
            self.note = "Stopping after current transaction. Do not change leads."
        elif self.run:
            self.finish("STOPPED")

    def finish(self, status="DONE"):
        if self.run in FIXTURES:
            batch = self.batches[self.run]
            batch["state"] = status
            for r in batch["rows"]:
                r["batch_state"] = status
        self.run = ""
        self.stopping = False
        self.note = ""

    def start(self, action):
        if not self.device or self.recall or self.run:
            self.note = "Connect to a PB2 with C first."
            return
        if action not in FIXTURES:
            needed = len(self.presets) if action == "SWEEP" else 1
            if len(self.history) + needed > LIMIT:
                self.note = "Log full. E exports CSV, D clears the log."
                return
        if action in FIXTURES or (action != "ZERO" and not self.confirmed):
            self.intent, self.modal = action, "ARM"
            return
        self.begin(action)

    def begin(self, action):
        if action in FIXTURES:
            self.batches[action] = {"rows": [], "state": "RUN"}
            self.confirmed = False
        elif action == "SWEEP":
            self.page, self.sweep = "SWEEP", []
        elif self.page in FIXTURES or self.page == "SWEEP":
            self.page = "METER"
        self.run = action
        self.due = 0
        self.note = ""

    def request(self):
        if self.run == "ZERO":
            return self.hz, 0, "0"
        if self.run in FIXTURES:
            return self.hz, self.mv, "A" if self.run == "OPEN" else "0"
        hz = self.presets[len(self.sweep)] if self.run == "SWEEP" else self.hz
        return hz, self.mv, self.gain

    def accept(self, row):
        if self.run in FIXTURES:
            rows = self.batches[self.run]["rows"]
            row["fixture"] = self.run
            rows.append(row)
            try:
                data.residual(self.run, row, rows[0])
            except ValueError as exc:
                self.batches[self.run]["error"] = str(exc)
                self.finish("REJECTED")
                return
            if self.stopping or len(rows) == data.BATCH:
                self.finish("STOPPED" if self.stopping else "DONE")
            return
        self.history.append(row)
        self.index = len(self.history) - 1
        if self.run == "SWEEP":
            self.sweep.append(row)
        if row["flags"] & 3:
            self.finish()
            self.note = "CLIP - stopped. Check level, gain and contacts."
        elif self.stopping or self.run in ("SINGLE", "ZERO"):
            self.finish()
        elif self.run == "SWEEP" and len(self.sweep) >= len(self.presets):
            self.finish()
        elif len(self.history) >= LIMIT:
            self.finish()
            self.note = "Log full. E exports CSV, D clears the log."

    def tick(self, worker):
        """Submit at most one whole transaction. Never queue, retry or interrupt M."""
        if not self.run:
            return False
        now = time.monotonic()
        if self.future is None:
            if now < self.due:
                return False
            if self.run == "PLAY":
                self.index = (self.index + 1) % len(self.rows)
                self.due = now + .6
            elif self.run == "LINK":
                self.future = worker.submit(pb.Bridge, self.port)
            else:
                self.future = worker.submit(data.capture, self.device, self.status, *self.request())
            return True
        if not self.future.done():
            return False
        result, self.future = self.future, None
        try:
            if self.run == "LINK":
                self.device = result.result()
                self.status = self.device.initial
                self.unknown = False
                self.hz = min(self.hz, self.max_hz)
                if self.stopping:
                    self.close()
                self.finish()
            else:
                row, self.status = result.result()
                self.accept(row)
                self.due = now + (.30 if self.run == "CONT" else .075)
        except IO_ERRORS as exc:
            if self.run != "LINK":
                self.unknown = True
            self.finish("LINK ERROR")
            self.close()
            self.note = str(exc) or "USB link lost"
        return True

    def save(self, wave):
        if self.page in FIXTURES:
            rows = self.batches.get(self.page, {}).get("rows", [])
            name = self.page
        elif self.page == "SWEEP":
            rows = self.points
            name = "COMPARE" if self.recall else "SWEEP"
        else:
            rows = self.rows
            name = "MEM" + str(self.sample + 1) if self.recall else "USB"
        if wave and rows:
            rows = [rows[-1] if self.page in (*FIXTURES, "SWEEP") else self.current]
        try:
            path = data.export(self.folder, rows, name, wave)
            self.note = "Saved " + (str(path) if len(str(path)) <= 63 else path.name)
        except (ValueError, OSError) as exc:
            self.note = "Export: " + str(exc)

    def dialog(self, key):
        if self.modal == "THEME":
            if key == "esc":
                self.theme, self.modal = self.before_theme, ""
                self.stop()
            elif key == "space" and self.run:
                self.stop()
            elif key == "enter":
                self.modal = ""
                try:
                    themes.save(self.theme)
                    self.note = "Theme saved: " + self.theme
                except OSError:
                    self.note = "Theme applied for this session. Could not save preference."
            elif len(key) == 1 and key.isdigit() and 1 <= int(key) <= len(themes.CHOICES):
                self.theme = themes.CHOICES[int(key)-1]
            elif key in ("left", "right", "up", "down", "[", "]", "t"):
                step = -1 if key in ("left", "up", "[") else 1
                self.theme = cycle(themes.CHOICES, self.theme, step)
        elif key == "esc" or (self.modal == "HELP" and key in ("?", "h", "enter")):
            self.modal = self.note = ""
        elif self.modal == "PORT":
            if key in ("up", "down"):
                self.port_index = (self.port_index + (1 if key == "down" else -1)) % len(self.ports)
            elif key == "enter":
                self.modal = ""
                self.link(self.ports[self.port_index])
        elif self.modal in ("FREQ", "LEVEL"):
            if (self.theme == "modern" and self.modal == "FREQ"
                    and key in ("up", "down", "left", "right", "[", "]")):
                # The cursor is a draft. Only Enter commits it to the next setup.
                value = self.draft_hz
                options = self.presets
                if key in ("up", "left", "["):
                    value = next((f for f in reversed(options) if f < value), options[-1])
                else:
                    value = next((f for f in options if f > value), options[0])
                self.freq_cursor = value
                self.entry = self.note = ""
            elif key == "backspace":
                self.freq_cursor = None
                self.entry = self.entry[:-1]
                self.note = ""
            elif key.isdigit() and len(key) == 1 and len(self.entry) < 5:
                self.freq_cursor = None
                self.entry += key
                self.note = ""
            elif key == "enter":
                top = self.max_hz if self.modal == "FREQ" else 300
                preset = self.theme == "modern" and self.modal == "FREQ"
                value = self.draft_hz if preset else int(self.entry or 0)
                if not 100 <= value <= top:
                    self.note = f"Enter a whole number from 100 to {top}."
                    return
                if self.modal == "FREQ":
                    self.hz = value
                else:
                    self.mv = value
                self.modal = self.note = ""
        elif key == "y" and self.modal == "CLEAR":
            self.history.clear()
            self.sweep.clear()
            self.index = -1
            self.modal = self.note = ""
        elif key == "y" and self.modal == "ARM":
            self.modal = ""
            self.confirmed = self.intent not in FIXTURES
            self.begin(self.intent)

    def key(self, key):
        if key == "q":
            self.quitting = True
            self.stop()
            return
        if self.modal:
            self.dialog(key)
            return
        if self.run and key in ("esc", "space"):
            self.stop()
            return
        if key == "t":
            self.before_theme, self.modal = self.theme, "THEME"
            self.note = ""
            return
        if self.run == "PLAY" and key not in ("1", "2", "3", "5", "6", "u", "m"):
            self.finish()
        if self.run in FIXTURES or self.run == "LINK" or self.stopping:
            return
        if key in ("1", "2", "3", "4", "5", "6"):
            self.page = PAGES[int(key)-1]
            self.note = ""
            return
        if key == "m":
            self.model = "p" if self.model == "s" else "s"
            return
        if key == "u":
            self.quantity = cycle(("AUTO", "Z", "R", "C", "L"), self.quantity)
            return
        if self.run:
            return
        self.note = ""
        if key in ("?", "h"):
            self.modal = "HELP"
        elif key == "c":
            if self.device:
                self.close()
            else:
                self.connect()
        elif key == "r":
            if self.device:
                self.note = "Use C to disconnect before recall."
            elif not self.demo and not self.unknown:
                self.switch(not self.recall)
        elif key in ("e", "w"):
            self.save(key == "w")
        elif key in ("left", "right", "[", "]"):
            step = 1 if key in ("right", "]") else -1
            if self.recall:
                self.select(self.sample + step)
            else:
                options = sorted(set(self.presets + [self.hz]))
                self.hz = cycle(options, self.hz, step)
        elif key in ("up", "down", ",", ".", "home", "end") and self.rows and self.page not in (*FIXTURES, "SWEEP"):
            last = len(self.rows) - 1
            target = {"home": 0, "end": last}.get(key, self.index + (1 if key in ("down", ".") else -1))
            self.index = min(last, max(0, target))
        elif self.recall:
            if key == "space" and self.page != "SWEEP":
                self.run, self.due = "PLAY", 0
            elif key == "enter":
                self.index = len(self.rows) - 1
        elif key in ("f", "v"):
            self.freq_cursor = None
            self.modal, self.entry = ("FREQ" if key == "f" else "LEVEL"), ""
        elif key == "g":
            self.gain = cycle(("A", "0", "1", "2", "3"), self.gain)
        elif key in ("o", "k"):
            self.page = "OPEN" if key == "o" else "SHORT"
        elif key == "esc" and self.page in FIXTURES:
            self.page = "METER"
        elif key == "d" and self.history and self.page not in FIXTURES:
            self.modal = "CLEAR"
        elif self.page in FIXTURES:
            if key == "enter":
                self.start(self.page)
        elif key in ("b", "enter", "space", "s"):
            self.start({"b": "ZERO", "enter": "SINGLE", "space": "CONT", "s": "SWEEP"}[key])
