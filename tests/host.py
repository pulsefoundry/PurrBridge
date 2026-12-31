"""Check real captures and the macOS CLI math offline. Never opens a port."""
import binascii
import csv
import json
import math
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
import make_archive
import purrbridge as pb


def close(a, b):
    assert math.isclose(float(a), float(b), rel_tol=1e-8, abs_tol=1e-8), (a, b)


def archive():
    assert (ROOT / "host/web/archive.js").read_text(encoding="utf-8") == make_archive.build()
    count = 0
    with zipfile.ZipFile(ROOT / "measurements/2026-12-25/raw.zip") as z:
        for name in z.namelist():
            if not name.endswith("/frames.csv"):
                continue
            for row in csv.DictReader(z.read(name).decode().splitlines()):
                v = complex(int(row["Vre_uVpk"]), int(row["Vim_uVpk"]))
                i = complex(int(row["Ire_uVpk"]), int(row["Iim_uVpk"]))
                imp, vrms, irms = pb.impedance(float(row["f_Hz"]), int(row["g"]), v, i)
                close(vrms, row["Vdut_mVrms"])
                close(irms, row["I_uArms"])
                if row["Z_ohm"]:
                    close(abs(imp), row["Z_ohm"])
                    close(imp.real, row["Rs_ohm"])
                    close(imp.imag, row["Xs_ohm"])
                count += 1
    print("Archive including shared controls:", count, "rows agree with reference")


def rejects(fn):
    try:
        fn()
    except (ValueError, pb.DeviceError):
        return
    raise AssertionError("Accepted an invalid response")


def serial():
    assert binascii.crc_hqx(b"123456789", 65535) == 0x29b1
    assert pb.packet("S,IDLE,0,0,0") == b"S,IDLE,0,0,0*1FCF\n"
    assert pb.decode(pb.packet("S,IDLE,0,0,0"))[1] == "IDLE"
    for bad in (b"AB", b"x"*1600, b"OK*0000\n", pb.packet("ERR,RX"), pb.packet("S,\nBAD")):
        rejects(lambda: pb.decode(bad))
    folder = ROOT/"measurements/2026-12-31"
    groups = [json.loads(line) for line in (folder/"usb.jsonl").read_text().splitlines()]
    csv_rows = list(csv.DictReader((folder/"usb.csv").read_text().splitlines()))
    frames = 0
    for group in groups:
        hdr, rows = group["initial"], group["rows"]
        end = group.get("final", group.get("reopened"))
        assert hdr["state"] == end["state"] == "IDLE"
        if group["test"] == "reject":
            assert end["captures"] == hdr["captures"] and end["rejects"] == hdr["rejects"] + len(rows)
            continue
        if group["test"] == "reopen":
            assert end["captures"] == hdr["captures"] + 1 and end["last_seq"] == hdr["last_seq"] + 1
            continue
        assert end["captures"] == hdr["captures"] + len(rows)
        for r in rows:
            cmd = "M,{seq},{requested_Hz},{drive_mVrms},{gain}".format(**r)
            data = ("Z,{seq},M,{requested_Hz},{adc_ticks},{adc_n},{drive_mVrms},{gain},{flags},"
                    "{Vre_uV},{Vim_uV},{Ire_uV},{Iim_uV},{Vdc_uV},{Idc_uV},{Vmin_uV},{Vmax_uV},"
                    "{Imin_uV},{Imax_uV},{dac_n},{dac_ticks},{gate}").format(**r)
            s = pb.decode(pb.packet(data))
            frame = pb.parse_frame(s, cmd, group["info"]["clock"])
            assert frame["Z_ohm"] is None and frame["flags"] & 8
            assert len(r["wave"]) == frame["adc_n"]
            assert all(len(pair) == 2 and 0 <= min(pair) <= max(pair) <= 4095 for pair in r["wave"])
            for k, val in frame.items():
                if k == "utc":
                    continue
                if isinstance(val, float):
                    close(val, r[k])
                    close(val, csv_rows[frames][k])
                else:
                    assert val == r[k], (k, val, r[k])
            for n, value in [(1, "0"), (4, "1"), (7, "4"), (8, "16"), (15, "-1"), (21, "ACTIVE")]:
                a = s.copy()
                a[n] = value
                rejects(lambda: pb.parse_frame(a, cmd, 64000000))
            frames += 1
    assert len(csv_rows) == frames == 67
    print("PB2:", frames, "saved frames, status counters, invalid packet and range checks OK")


if __name__ == "__main__":
    archive()
    serial()
