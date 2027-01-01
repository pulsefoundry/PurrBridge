#!/usr/bin/env python3
"""PurrBridge R1B · USB console. Use 'tui' for the ASCII front panel."""
import argparse
import binascii
import cmath
import csv
import datetime
import fcntl
import json
import math
import os
import plistlib
import re
import select
import subprocess
import sys
import termios
import time
from pathlib import Path

PRESETS = (100, 120, 200, 500, 1000, 2000, 5000, 10000, 20000)
FLAGS = ("V_CLIP", "I_CLIP", "V_LOW", "I_LOW")


class DeviceError(RuntimeError):
    """A validated rejection from the board."""


def ports():
    if sys.platform.startswith("linux"):
        found = []
        for tty in sorted(Path("/sys/class/tty").glob("ttyUSB*")):
            for node in tty.resolve().parents:
                try:
                    vid = (node / "idVendor").read_text().strip()
                    pid = (node / "idProduct").read_text().strip()
                except OSError:
                    continue
                if (vid.lower(), pid.lower()) == ("1a86", "7523"):
                    found.append("/dev/" + tty.name)
                break
        return found
    if sys.platform != "darwin":
        raise OSError("USB discovery requires macOS or Linux")
    raw = subprocess.check_output(["/usr/sbin/ioreg", "-a", "-r", "-c", "IOUSBHostDevice", "-l", "-w0"])
    if not raw.strip():
        return []

    def walk(nodes, parent_match=False):
        for node in nodes:
            match = parent_match
            if "idVendor" in node and "idProduct" in node:
                match = (node["idVendor"], node["idProduct"]) == (0x1a86, 0x7523)
            path = node.get("IOCalloutDevice", "")
            if match and re.fullmatch(r"/dev/cu\.(?:usbserial-|wchusbserial)[\w.-]+", path):
                yield path
            yield from walk(node.get("IORegistryEntryChildren", []), match)

    root = plistlib.loads(raw)
    return sorted(set(walk([root] if isinstance(root, dict) else root)))


def packet(body):
    b = body.encode("ascii")
    return b + b"*%04X\n" % binascii.crc_hqx(b, 0xffff)


def decode(line):
    if (not 7 <= len(line) <= 1500 or not re.fullmatch(rb"[ -~]+", line[:-6])
            or packet(line[:-6].decode("ascii")) != line):
        raise ValueError("PB2 length or checksum mismatch")
    parts = line[:-6].decode("ascii").split(",")
    if parts[0] == "ERR":
        raise DeviceError(",".join(parts[1:]))
    return parts


def integers(values):
    if not all(re.fullmatch(r"-?\d{1,10}", v) for v in values):
        raise ValueError("PB2 integer field")
    return list(map(int, values))


def dut_current(f, g, current):
    """Return the DUT peak phasor in µA from the inverting TIA output in µV."""
    jw = 2j * math.pi * f
    y = 1 / 100000 + jw * 22e-12
    if g < 3:
        y += 1 / (3.7 + 1 / (1 / (100, 1000, 10000)[g] + jw * (330, 100, 33)[g] * 1e-12))
    return -current * y


def impedance(f, g, voltage, current):
    """ADC peak phasors in µV. R1B nominal network, no correction for the fixture."""
    i = dut_current(f, g, current)
    return (voltage / (2 * i) if i else None), abs(voltage) / (2000 * math.sqrt(2)), abs(i) / math.sqrt(2)


def readings(f, g, level, flags, vr, vi, ir, ii):
    """Common conversion for PB2 and the earlier, read-only SWD recordings."""
    z, v, i = impedance(f, g, complex(vr, vi), complex(ir, ii))
    valid = bool(level and not flags and z and v and i)
    w = 2 * math.pi * f
    return dict(actual_Hz=f, drive_mVrms=level, gain=g, flags=flags,
                quality="|".join(name for j, name in enumerate(FLAGS) if flags & (1 << j)) or "OK",
                V_mVrms=v, I_uArms=i, Z_ohm=abs(z) if valid else None,
                phase_deg=math.degrees(cmath.phase(z)) if valid else None,
                Rs_ohm=z.real if valid else None, Xs_ohm=z.imag if valid else None,
                Cs_F=-1 / (w*z.imag) if valid and z.imag < 0 else None,
                Ls_H=z.imag / w if valid and z.imag > 0 else None,
                Vre_uV=vr, Vim_uV=vi, Ire_uV=ir, Iim_uV=ii)


def parse_frame(parts, command, clock):
    kind, seq, hz, mv, gain = command.split(",")
    if (len(parts) != 22 or parts[:4] != ["Z", seq, kind, hz] or parts[6] != mv
            or parts[-1] != "IDLE" or (gain != "A" and parts[7] != gain)):
        raise ValueError("Wrong PB2 frame or output still active")
    ticks, n, level, g, flags, vr, vi, ir, ii, vd, idc, vl, vh, il, ih, dn, dt = integers(parts[4:21])
    if not (32 <= n <= 128 and n in (32, 64, 128) and 0 <= g <= 3 and 0 <= flags <= 15
            and 0 < ticks <= 65536 and 0 < dn <= 1024 and 0 < dt <= 65536 and n * ticks == dn * dt
            and 0 <= vl <= vd <= vh <= 3300000 and 0 <= il <= idc <= ih <= 3300000
            and max(map(abs, (vr, vi, ir, ii))) < 4000000):
        raise ValueError("PB2 timer, ADC or range mismatch")
    f = clock / (n * ticks)
    if abs(f / int(hz) - 1) > .03:
        raise ValueError("PB2 rate mismatch")
    return dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"),
                seq=int(seq), mode=kind, requested_Hz=int(hz),
                **readings(f, g, level, flags, vr, vi, ir, ii),
                Vdc_uV=vd, Idc_uV=idc, Vmin_uV=vl, Vmax_uV=vh, Imin_uV=il, Imax_uV=ih,
                adc_n=n, adc_ticks=ticks, dac_n=dn, dac_ticks=dt, gate="IDLE")


class Bridge:
    def __init__(self, port=None):
        found = ports()
        if port is None and len(found) == 1:
            port = found[0]
        if not port or port not in found:
            raise ValueError(f"Select exactly one CH340 with --port. Available: {found}")
        self.port = port
        self.saved = None
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(self.fd, termios.TIOCEXCL)
            self.saved = termios.tcgetattr(self.fd)
            attr = termios.tcgetattr(self.fd)
            attr[0] = attr[1] = attr[3] = 0
            attr[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            attr[4] = attr[5] = termios.B115200
            attr[6][termios.VMIN] = attr[6][termios.VTIME] = 0
            termios.tcsetattr(self.fd, termios.TCSANOW, attr)
            time.sleep(0.12)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
            ident = self.query("ID?")
            if (len(ident) != 8 or ident[:2] != ["PB2", "R1B"] or not re.fullmatch(r"2\.\d+\.\d+", ident[2])
                    or ident[6] != "READY" or ident[7] not in ("RAM", "FLASH")):
                raise ValueError(f"Unexpected firmware or startup fault: {ident}")
            self.clock, self.max_hz, self.max_mv = integers(ident[3:6])
            if (self.clock, self.max_hz) not in ((64000000, 20000), (8000000, 1000)) or self.max_mv != 300:
                raise ValueError("Unexpected PB2 capabilities")
            self.info = dict(port=port, version=ident[2], clock=self.clock, max_Hz=self.max_hz,
                             max_mVrms=self.max_mv, source=ident[-1])
            self.initial = self.status()
            self.seq = self.initial["last_seq"]
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()

    def close(self):
        if self.fd is not None:
            try:
                if self.saved:
                    termios.tcsetattr(self.fd, termios.TCSANOW, self.saved)
            finally:
                os.close(self.fd)
                self.fd = None

    def exchange(self, data):
        end = time.monotonic() + 2.5
        answer = bytearray()
        while time.monotonic() < end:
            rd, wr, _ = select.select([self.fd], [self.fd] if data else [], [], 0.05)
            if rd:
                fragment = os.read(self.fd, 1536)
                if not fragment:
                    raise OSError("USB serial disconnected")
                answer.extend(fragment)
                if len(answer) > 1500 or b"\n" in answer[:-1]:
                    raise ValueError("Unsolicited or oversized serial input")
                if answer.endswith(b"\n"):
                    if data:
                        raise ValueError("Reply before end of command")
                    return decode(bytes(answer))
            if wr:
                data = data[os.write(self.fd, data):]
        raise TimeoutError("PB2 reply timed out, command was not repeated")

    def query(self, text):
        return self.exchange((text + "\n").encode("ascii") if text in ("ID?", "S?") else packet(text))

    def status(self):
        s = self.query("S?")
        if len(s) != 5 or s[:2] != ["S", "IDLE"]:
            raise ValueError(f"Cannot confirm idle state: {s}")
        captures, rejects, last = integers(s[2:])
        if not 0 <= last <= 999999 or min(captures, rejects) < 0:
            raise ValueError("Invalid sequence ID or counter")
        return dict(state=s[1], captures=captures, rejects=rejects, last_seq=last)

    def measure(self, hz=1000, mv=100, gain="A", wave=False, biased=False):
        gain = str(gain)
        if not (type(hz) is int and 100 <= hz <= self.max_hz and type(mv) is int
                and gain in ("A", "0", "1", "2", "3") and (100 <= mv <= self.max_mv or (mv == 0 and gain == "0"))):
            raise ValueError("Outside PB2 limits")
        if biased and not (hz in (100, 120, 200) and gain == "0" and 100 <= mv <= 200):
            raise ValueError("Experimental bias requires 100/120/200 Hz, 100–200 mV and G0")
        self.seq = self.seq % 999999 + 1
        command = f"{'B' if biased else 'M'},{self.seq},{hz},{mv},{gain}"
        frame = parse_frame(self.query(command), command, self.clock)
        if wave:
            values = self.query(f"W,{self.seq}")
            n = frame["adc_n"]
            if values[:3] != ["W", str(self.seq), str(n)] or len(values) != 3 + 2*n:
                raise ValueError("Wrong waveform")
            codes = integers(values[3:])
            if min(codes) < 0 or max(codes) > 4095:
                raise ValueError("ADC code outside 12-bit range")
            frame["wave"] = list(zip(codes[::2], codes[1::2]))
        return frame


def main():
    if sys.argv[1:2] == ["tui"]:
        from tui.app import main as panel
        return panel(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("ports", "info", "baseline", "measure", "sweep", "tui"))
    parser.add_argument("--port", help="e.g. /dev/cu.usbserial-10")
    parser.add_argument("--hz", type=int, default=1000, help="frequency for one shot, in Hz")
    parser.add_argument("--mv", type=int, default=100, help="source mV RMS, before DUT loading")
    parser.add_argument("--gain", choices=("A", "0", "1", "2", "3"), default="A")
    parser.add_argument("--wave", action="store_true", help="include one cycle in JSON output")
    parser.add_argument("--csv", type=Path, help="new file for scalar records in addition to JSON")
    parser.add_argument("--discharged-red-positive", action="store_true",
                        help="experimental B mode, single shot only. Isolated, discharged, red +, black −")
    args = parser.parse_args()
    if args.action == "tui":
        parser.error("put tui first, e.g. purrbridge.py tui --help")
    if args.action == "ports":
        print(json.dumps(ports()))
        return
    if args.discharged_red_positive and args.action != "measure":
        parser.error("B mode only available for a single measurement")
    if args.csv and args.csv.exists():
        parser.error("choose a new output file")
    if args.action in ("measure", "sweep") and not 100 <= args.mv <= 300:
        parser.error("--mv is 100–300 for an active measurement")
    with Bridge(args.port) as dev:
        if args.action == "info":
            print(json.dumps({**dev.info, **dev.status()}))
            return
        mv, gain = (0, "0") if args.action == "baseline" else (args.mv, args.gain)
        frequencies = [f for f in PRESETS if f <= dev.max_hz] if args.action == "sweep" else [args.hz]
        csv_file = args.csv.open("x", encoding="utf-8", newline="") if args.csv else None
        writer = None
        try:
            for freq in frequencies:
                row = dev.measure(freq, mv, gain, args.wave, args.discharged_red_positive)
                print(json.dumps(row, allow_nan=False), flush=True)
                if csv_file:
                    scalar = {k: v for k, v in row.items() if k != "wave"}
                    if not writer:
                        writer = csv.DictWriter(csv_file, fieldnames=list(scalar))
                        writer.writeheader()
                    writer.writerow(scalar)
                    csv_file.flush()
                if args.action == "sweep" and row["flags"] & 3:
                    raise RuntimeError("Clipping detected, sweep stopped")
            stat = dev.status()
            if stat["last_seq"] != dev.seq:
                raise RuntimeError("Sequence changed, check for board reset")
            print(json.dumps(stat), file=sys.stderr)
        finally:
            if csv_file:
                csv_file.close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, termios.error, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"PurrBridge: {error}")
