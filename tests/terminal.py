"""Offline checks for the terminal front panel. No device discovery or hardware access."""
import csv
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import io
import math
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
import purrbridge as pb
from tui import build, data, modern, themes
from tui.app import render
from tui.meter import Meter, PAGES, LIMIT
from tui.panel import Panel, split_value


class VirtualPB2:
    """Only the discovery function is replaced. Exercise real 115200 M/W/S I/O."""
    def __init__(self, master):
        self.master = master
        self.quit = threading.Event()
        self.sent = threading.Event()
        self.release = threading.Event()
        self.release.set()
        self.last, self.captures = 999999, 10
        self.requests = []
        self.mode = "R"
        self.fault = ""
        self.direct = False
        self.errors = []

    def reply(self, body):
        if body == "ID?":
            clock = "8000000,1000" if self.direct else "64000000,20000"
            return "PB2,R1B,2.0.0," + clock + ",300,READY,FLASH"
        if body == "S?":
            cap = 0 if self.fault == "reset" and self.captures > 10 else self.captures
            return f"S,IDLE,{cap},0,{self.last}"
        if body.startswith("W,"):
            assert body == f"W,{self.last}"
            seq = self.last + int(self.fault == "wave")
            return f"W,{seq},64" + ",2011,2111"*64
        kind, seq, f, mv, g = body.split(",")
        assert kind == "M" and int(seq) == self.last % 999999 + 1
        self.last = int(seq)
        self.captures += 1
        self.sent.set()
        self.release.wait(1.5)
        ticks = round((125000 if self.direct else 1000000)/int(f))
        flags, v, ir, ii = 0, 200000, -100000, 0
        if not int(mv):
            assert g == "0"
            flags, v, ir = 12, 12, 21
        elif self.mode == "OPEN":
            assert g == "A"
            g, flags, v, ir, ii = "3", 8, 282843, 0, -720
        elif self.mode == "SHORT":
            assert g == "0"
            flags, v, ir = 4, 34, -88000
        elif self.mode == "CLIP":
            flags = 2
        elif self.mode == "SPAN":
            ir = -8200
        if g == "A":
            g = "1"
        gate = "ACTIVE" if self.fault == "active" else "IDLE"
        return (f"Z,{seq},M,{f},{ticks},64,{mv},{g},{flags},{v},0,{ir},{ii},"
                f"1647000,1647000,1250000,2010000,1540000,1750000,64,{ticks},{gate}")

    def serve(self):
        incoming = b""
        try:
            while not self.quit.is_set():
                if not select.select([self.master], [], [], .03)[0]:
                    continue
                incoming += os.read(self.master, 4096)
                while b"\n" in incoming:
                    line, incoming = incoming.split(b"\n", 1)
                    body = line.split(b"*")[0].decode("ascii")
                    self.requests.append(body)
                    if body not in ("ID?", "S?"):
                        assert pb.packet(body) == line+b"\n"
                    response = pb.packet(self.reply(body))
                    if self.fault == "crc" and body.startswith("M,"):
                        response = b"X" + response[1:]
                    os.write(self.master, response[:4])
                    os.write(self.master, response[4:])
        except BaseException as exc:
            self.errors.append(exc)


@contextmanager
def simulated():
    master, slave = pty.openpty()
    path = os.ttyname(slave)
    mock = VirtualPB2(master)
    thread = threading.Thread(target=mock.serve, daemon=True)
    thread.start()
    try:
        with patch.object(pb, "ports", return_value=[path]), ThreadPoolExecutor(max_workers=1) as pool:
            m = Meter(".")
            try:
                yield m, mock, pool
            finally:
                mock.release.set()
                if m.future is not None:
                    m.stop()
                    m.future.result(timeout=4)
                    m.tick(pool)
                m.close()
    finally:
        mock.quit.set()
        thread.join(2)
        os.close(slave)
        os.close(master)
        if mock.errors:
            raise mock.errors[0]


def settle(m, worker):
    deadline = time.monotonic()+6
    while m.run:
        assert time.monotonic() < deadline, m.run
        m.due = 0
        m.tick(worker)
        time.sleep(.001)


def connect(m, device, worker):
    m.key("c")
    assert m.modal == "PORT" and device.requests == []
    m.key("enter")
    settle(m, worker)
    assert m.device and m.status["state"] == "IDLE", m.note
    assert device.requests == ["ID?", "S?"]


class LinkTest(unittest.TestCase):
    def test_zero_single_wrap_and_settings(self):
        with simulated() as (m, device, worker):
            connect(m, device, worker)
            m.key("b")
            settle(m, worker)
            self.assertEqual(device.requests[2:], ["M,1,1000,0,0", "W,1", "S?"])
            self.assertIsNone(m.current["Z_ohm"])
            for key in ["f", *"20001", "enter"]:
                m.key(key)
            self.assertEqual(m.modal, "FREQ")
            self.assertEqual(m.hz, 1000)
            for key in ["esc", "f", *"2000", "enter", "v", *"200", "enter", "g", "enter"]:
                m.key(key)
            self.assertEqual(m.modal, "ARM")
            self.assertEqual(device.captures, 11)
            m.key("y")
            settle(m, worker)
            self.assertEqual(device.requests[-3:], ["M,2,2000,200,0", "W,2", "S?"])
            self.assertEqual(len(m.current["wave"]), 64)
            self.assertIsNotNone(m.current["Z_ohm"])
            self.assertTrue(m.confirmed)
            m.key("r")
            self.assertFalse(m.recall)
            m.key("c")
            m.key("r")
            self.assertTrue(m.recall)
            self.assertEqual(len(m.history), 2)

    def test_sweep_limits_and_clipping(self):
        for direct, count in [(False, 9), (True, 5)]:
            with self.subTest(direct=direct), simulated() as (m, device, worker):
                device.direct = direct
                connect(m, device, worker)
                m.key("s")
                m.key("y")
                settle(m, worker)
                self.assertEqual([r["requested_Hz"] for r in m.sweep], list(pb.PRESETS[:count]))
                self.assertIn("Relative", Panel(72, 22).draw(m).plain())
                device.mode = "CLIP"
                m.key("s")
                settle(m, worker)
                self.assertEqual(len(m.sweep), 1)
                self.assertIsNone(m.current["Z_ohm"])
                self.assertIn("CLIP", m.note)
                self.assertEqual(len(m.history), count+1)
                m.history = [m.current]*LIMIT
                m.key("enter")
                self.assertFalse(m.run)

    def test_cancel_during_capture(self):
        for op in ("esc", "q"):
            with self.subTest(op=op), simulated() as (m, device, worker):
                connect(m, device, worker)
                device.release.clear()
                m.key("space")
                m.key("y")
                m.tick(worker)
                self.assertTrue(device.sent.wait(1))
                m.key("g")
                m.key("c")
                self.assertEqual(m.gain, "A")
                m.key(op)
                self.assertTrue(m.stopping)
                device.release.set()
                settle(m, worker)
                self.assertEqual(device.requests[2:], ["M,1,1000,100,A", "W,1", "S?"])
                self.assertEqual(len(m.history), 1)
                self.assertEqual(m.quitting, op == "q")

    def test_faults_drop_link_without_retry(self):
        for error in ("wave", "active", "reset", "crc"):
            with self.subTest(error=error), simulated() as (m, device, worker):
                connect(m, device, worker)
                device.fault = error
                m.key("space")
                m.key("y")
                settle(m, worker)
                self.assertIsNone(m.device)
                self.assertTrue(m.unknown)
                self.assertFalse(m.history)
                self.assertIn("IDLE UNKNOWN", Panel(80, 24).draw(m).plain())
                self.assertEqual(sum(cmd.startswith("M,") for cmd in device.requests), 1)

    def test_diagnostics_and_fixture(self):
        with tempfile.TemporaryDirectory() as folder, simulated() as (m, device, worker):
            m.folder = Path(folder)
            connect(m, device, worker)
            device.mode = "SPAN"
            m.key("enter")
            m.key("y")
            settle(m, worker)
            self.assertEqual(m.current["host_warning"], "I_SPAN")
            self.assertIn("I_SPAN", Panel(80, 24).draw(m).plain())
            for key, mode in (("o", "OPEN"), ("k", "SHORT")):
                device.mode = mode
                count = len(device.requests)
                m.key(key)
                m.key("enter")
                self.assertEqual(m.modal, "ARM")
                self.assertEqual(len(device.requests), count)
                m.key("y")
                settle(m, worker)
                batch = m.batches[mode]
                self.assertEqual(batch["state"], "DONE", batch.get("error"))
                self.assertEqual(len(batch["rows"]), data.BATCH)
                self.assertEqual(len(m.history), 1)
                self.assertTrue(all(r["Z_ohm"] is None for r in batch["rows"]))
                self.assertIn("SD", Panel(72, 22).draw(m).plain())
                m.key("e")
                with next(Path(folder).glob(f"PB-{mode}-*.csv")).open() as file:
                    exported = list(csv.DictReader(file))
                self.assertEqual(len(exported), data.BATCH)
                self.assertEqual(exported[-1]["batch_state"], "DONE")
            device.mode = "R"
            m.key("enter")
            m.key("y")
            settle(m, worker)
            self.assertEqual(m.batches["SHORT"]["state"], "REJECTED")
            self.assertEqual(len(m.batches["SHORT"]["rows"]), 1)


class ModernTest(unittest.TestCase):
    def test_preview_is_local_and_obeys_the_device_limit(self):
        for direct in (False, True):
            with self.subTest(direct=direct), simulated() as (m, device, worker):
                device.direct = direct
                connect(m, device, worker)
                m.theme = "modern"
                for key in ("f", "down"):
                    m.key(key)
                draft = 100 if direct else 2000
                self.assertEqual((m.hz, m.draft_hz), (1000, draft))
                screen = render(m, 72, 22).plain()
                self.assertIn(f"PREVIEW  {draft} Hz", screen)
                self.assertEqual("20 kHz" in screen, not direct)
                m.key("esc")
                self.assertEqual(m.hz, 1000)
                for key in ("f", "up", "enter"):
                    m.key(key)
                self.assertEqual(m.hz, 500)
                for key in ("f", "down", *"20001", "enter"):
                    m.key(key)
                self.assertEqual((m.modal, m.hz), ("FREQ", 500))
                for key in ("esc", "f", "down", *"850", "enter", "g"):
                    m.key(key)
                self.assertEqual((m.hz, m.gain), (850, "0"))
                self.assertFalse(m.tick(worker))
                self.assertEqual(device.requests, ["ID?", "S?"])

    def test_measuring_clipping_and_recovery(self):
        with simulated() as (m, device, worker):
            connect(m, device, worker)
            m.theme = "modern"
            device.mode = "CLIP"
            m.key("space")
            m.key("y")
            self.assertIn("MEASURING", render(m, 80, 24).plain())
            settle(m, worker)
            p = render(m, 80, 24)
            self.assertFalse(m.run)
            self.assertIn("OVERLOAD   /   I_CLIP", p.plain())
            self.assertIn("alarm", p.ink[4])
            device.mode = "R"
            m.key("enter")
            settle(m, worker)
            p = render(m, 80, 24)
            self.assertNotIn("OVERLOAD", p.plain())
            self.assertNotIn("alarm", p.ink[4])
            m.key(",")
            self.assertIn("HOLD", render(m, 72, 22).plain())
            self.assertIn("I_CLIP", render(m, 72, 22).plain())
            self.assertEqual(device.captures, 12)

    def test_only_the_ink_moves(self):
        m = Meter(".", "modern")
        motion = modern.Motion()
        motion.advance(m, 0)
        motion.advance(m, 1)
        self.assertFalse(motion.active)
        self.assertFalse(motion.advance(m, 2))
        m.key("right")
        motion.advance(m, 3)
        p = render(m, 80, 24, motion)
        motion.advance(m, 3.25)
        q = render(m, 80, 24, motion)
        self.assertEqual(p.text, q.text)
        self.assertNotEqual(p.ink, q.ink)
        self.assertIn("G0", q.plain())
        m.key("space")
        motion.advance(m, 4)
        p = render(m, 80, 24, motion)
        motion.advance(m, 4.3)
        q = render(m, 80, 24, motion)
        self.assertEqual(p.text, q.text)
        self.assertIn("REPLAYING", q.plain())
        self.assertNotEqual(p.ink[0], q.ink[0])
        self.assertFalse(modern.Motion(False).advance(m, 4))
        m.key("esc")
        motion.advance(m, 5)
        self.assertFalse(motion.active)

    def test_trace_cells_and_gaps(self):
        self.assertEqual(modern.trace([1, 1], 0, 1, 1, 1), ["⠉"])
        self.assertEqual(modern.trace([0, 0], 0, 1, 1, 1), ["⣀"])
        self.assertEqual(modern.trace([1, None, 0], 0, 1, 3, 1), ["⠁ ⢀"])
        self.assertEqual(modern.trace([None, None], 0, 1, 3, 1), ["   "])
        m = Meter(".", "modern")
        m.key("2")
        wave = render(m, 80, 24)
        self.assertTrue(any("\u2801" <= ch <= "\u28ff" for ch in wave.plain()))
        self.assertTrue(render(m, 80, 24, utf8=False).plain().isascii())
        m.key(",")
        self.assertIn("last frame", render(m, 80, 24).plain())

    def test_modern_package_is_an_override_not_a_preference(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"XDG_CONFIG_HOME": folder}):
            themes.save("amber")
            app = Path(folder)/"PurrBridge-Modern.command"
            build.build(app, "modern")
            cmd = [sys.executable, "-B", app, "--snapshot"]
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            modern_page = subprocess.check_output(cmd, cwd=folder, env=env).decode()
            self.assertIn("▰", modern_page)
            self.assertIn("210.41 nF", modern_page)
            self.assertIn("_____", subprocess.check_output(cmd+["--theme", "minimal"], cwd=folder).decode("ascii"))
            self.assertIn("210.41 nF", subprocess.check_output(cmd+["--ascii"], cwd=folder).decode("ascii"))
            env["PYTHONIOENCODING"] = "ascii"
            self.assertTrue(subprocess.check_output(cmd, cwd=folder, env=env).isascii())
            self.assertEqual(themes.preferred(), "amber")


class DisplayTest(unittest.TestCase):
    def test_downloaded_launchers_match_sources(self):
        # Compare uncompressed files so that different zlib versions work too.
        with zipfile.ZipFile(ROOT/"host/tui/PurrBridge-Terminal.zip") as download:
            self.assertEqual(set(download.namelist()), {"PurrBridge.command", "PurrBridge-Modern.command"})
            for name, theme in (("PurrBridge.command", None), ("PurrBridge-Modern.command", "modern")):
                self.assertTrue(download.getinfo(name).external_attr >> 16 & 0o111)
                raw = download.read(name)
                self.assertTrue(raw.startswith(b"#!/usr/bin/env python3\n"))
                with zipfile.ZipFile(io.BytesIO(raw)) as actual, \
                        zipfile.ZipFile(io.BytesIO(build.launcher(theme))) as expected:
                    self.assertEqual(actual.namelist(), expected.namelist())
                    for key in expected.namelist():
                        self.assertEqual(actual.read(key), expected.read(key), key)

    def test_theme_preview_cancel_and_save(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"XDG_CONFIG_HOME": folder, "NO_COLOR": ""}):
            self.assertEqual(themes.preferred(), "minimal")
            m = Meter(folder, themes.preferred())
            first = Panel(80, 24).draw(m).plain()
            self.assertIn("210.41 nF", first)
            self.assertIn("_____", first)
            self.assertNotIn("#####", first)
            m.key("t")
            for i, name in enumerate(themes.CHOICES, 1):
                m.key(str(i))
                self.assertEqual(m.theme, name)
                self.assertEqual(m.page, "METER")
                self.assertIn("210.41 nF", render(m, 80, 24).plain())
            m.key("esc")
            self.assertEqual(m.theme, "minimal")
            self.assertFalse(themes.setting().exists())
            for key in ("t", "right", "enter"):
                m.key(key)
            self.assertEqual(themes.preferred(), "green")
            self.assertEqual(themes.setting().read_text().strip(), "green")
            self.assertIn("#####", Panel(80, 24).draw(m).plain())
            self.assertFalse(m.run)
            themes.setting().write_text("invalid")
            self.assertEqual(themes.preferred(), "minimal")

    def test_theme_keys_never_trigger_acquisition(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"XDG_CONFIG_HOME": folder}):
            with simulated() as (m, device, worker):
                connect(m, device, worker)
                for key in ("t", "3", "enter", "t", "5", "enter", "t", "1", "enter"):
                    m.key(key)
                    m.tick(worker)
                self.assertEqual(m.theme, "minimal")
                self.assertFalse(m.run)
                self.assertEqual(device.requests, ["ID?", "S?"])

    def test_all_recordings(self):
        m = Meter(".")
        with zipfile.ZipFile(ROOT/"measurements/2026-12-25/raw.zip") as z:
            for j, (_, rows) in enumerate(m.samples):
                m.select(j)
                recorded = list(csv.DictReader(io.StringIO(z.read(rows[0]["source"]+"/frames.csv").decode())))
                self.assertEqual(len(rows), 12)
                for i, (r, raw) in enumerate(zip(rows, recorded)):
                    m.index = i
                    self.assertEqual(bool(r.get("wave")), i == 11)
                    for key, ref in (("Z_ohm", "Z_ohm"), ("phase_deg", "angle_deg"), ("Rs_ohm", "Rs_ohm"),
                                     ("Xs_ohm", "Xs_ohm"), ("V_mVrms", "Vdut_mVrms"), ("I_uArms", "I_uArms")):
                        self.assertTrue(math.isclose(r[key], float(raw[ref]), rel_tol=1e-8, abs_tol=1e-8))
                    if r["Cs_F"]:
                        self.assertTrue(math.isclose(r["Cs_F"]/r["Cp_F"], 1+r["D"]**2, rel_tol=1e-13))
                    for page in PAGES:
                        m.page = page
                        p = Panel(72, 22).draw(m)
                        self.assertTrue(p.plain().isascii())
                        self.assertTrue(all(len(line) == 72 for line in p.text))
                        if page == "METER":
                            self.assertNotIn(">", p.plain())
                        m.theme = "modern"
                        screen = render(m, 72, 22)
                        self.assertTrue(all(len(line) == 72 for line in screen.text))
                        # Only the log's selected row has an intentional > marker.
                        self.assertEqual(screen.plain().count(">"), int(page == "LOG"))
                        m.theme = "minimal"
        self.assertEqual(split_value(.9999999, "V"), ("1.0000", "V"))
        self.assertEqual(split_value(1.0054e-9, "F"), ("1.0054", "nF"))

    def test_recall_keys_and_export(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(pb, "ports", side_effect=AssertionError):
            m = Meter(folder, demo=True)
            self.assertIn("224J100", Panel(80, 24).draw(m).plain())
            m.key("c")
            m.key("space")
            m.tick(None)
            m.key("esc")
            self.assertEqual(m.index, 0)
            m.key("2")
            self.assertIn("last frame", Panel(80, 24).draw(m).plain())
            m.key("w")
            self.assertFalse(list(Path(folder).glob("*")))
            m.key("enter")
            m.key("w")
            m.key("e")
            files = sorted(Path(folder).glob("*.csv"))
            self.assertEqual(len(files), 2)
            self.assertEqual(sorted(len(f.read_text().splitlines()) for f in files), [13, 65])
            self.assertIn("host_warning", files[0].read_text())
            m.key("right")
            m.key("5")
            self.assertIn("100.42 Ohm", Panel(80, 24).draw(m).plain())
            self.assertIn("Resize", Panel(44, 14).draw(m).plain())

    def test_executable_and_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)/"PurrBridge.command"
            build.build(app)
            output = subprocess.check_output([sys.executable, "-B", app, "--snapshot", "--theme", "minimal", "--page", "detail"],
                                             cwd=folder, encoding="ascii")
            self.assertIn("210.41 nF", output)
            self.assertEqual(len(output.splitlines()), 24)
            sweep = subprocess.check_output([sys.executable, "-B", app, "--snapshot", "--theme", "minimal", "--page", "sweep"],
                                            cwd=folder, encoding="ascii")
            self.assertIn("7.3329 kOhm", sweep)
            self.assertIn("756.48 Ohm", sweep)

    def test_means_and_export_are_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            m = Meter(folder)
            m.key("4")
            for i in range(8):
                m.select(i)
                rates = [p["actual_Hz"] for p in m.points]
                self.assertEqual(rates, sorted(set(rates)))
                self.assertIn(len(rates), (3, 4))
                self.assertEqual(len(set(p["drive_mVrms"] for p in m.points)), 1)
            m.select(0)
            m.key("e")
            with next(Path(folder).glob("PB-COMPARE-*.csv")).open() as file:
                compare = list(csv.DictReader(file))
            self.assertEqual(len(compare), 4)
            self.assertAlmostEqual(float(compare[-1]["mean_Z_ohm"]),
                                   sum(r["Z_ohm"] for r in m.rows)/len(m.rows))
            self.assertNotEqual(float(compare[-1]["mean_Z_ohm"]), m.current["Z_ohm"])

    def test_archive_fixture_residuals(self):
        folder = ROOT/"measurements/2026-12-25"
        with next(folder.glob("*SHORT*.csv")).open() as f:
            reference = list(csv.DictReader(f))
        groups = {}
        with zipfile.ZipFile(folder/"raw.zip") as z:
            for name in z.namelist():
                if not (name.startswith("SHORT/") and name.endswith("/frames.csv")):
                    continue
                for rec in csv.DictReader(io.StringIO(z.read(name).decode())):
                    if not int(rec["set_mVrms"]):
                        continue
                    raw = [int(rec[k+"_uVpk"]) for k in ("Vre", "Vim", "Ire", "Iim")]
                    flags = sum(1<<j for j, flag in enumerate(pb.FLAGS) if flag in rec["flags"].split("|"))
                    r = pb.readings(float(rec["f_Hz"]), int(rec["g"]), int(rec["set_mVrms"]), flags, *raw)
                    r["mode"] = "M"
                    setup = "B" if rec["label"].startswith("second_") else "A"
                    rows = groups.setdefault((setup, r["actual_Hz"], r["drive_mVrms"]), [])
                    rows.append(r)
                    data.residual("SHORT", r, rows[0])
                    self.assertIsNone(r["Z_ohm"])
        self.assertEqual(sum(map(len, groups.values())), 288)
        for ref in reference:
            if not int(ref["set_mVrms"]):
                continue
            rows = groups[ref["setup"], float(ref["f_Hz"]), int(ref["set_mVrms"])]
            self.assertEqual(len(rows), int(ref["N"]))
            # The historical 1 kHz / 300 mV groups include two 24-frame runs.
            with patch.object(data, "BATCH", int(ref["N"])):
                mean, x, sd, _ = data.summary("SHORT", rows)
            for val, k in [(mean, "Rdiag_mean_mohm"), (x, "Xdiag_mean_mohm"), (sd, "Rdiag_sd_mohm")]:
                self.assertAlmostEqual(val, float(ref[k]), places=8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
