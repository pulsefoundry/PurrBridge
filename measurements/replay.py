"""Recompute the R1B tables in a temporary directory, without a connected board."""
import csv
import hashlib
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
BENCH = ROOT / "2026-12-25"
JOBS = {
    "SWD": ("resistor", "SWD"),
    "1k": ("resistor", "1k"),
    "100R": ("resistor", "100R"),
    "10R": ("resistor", "10R"),
    "SHORT": ("short",),
    "683J": ("capacitor", "68"),
    "47uF": ("polymer",),
    "224J100": ("capacitor", "220"),
    "104P": ("capacitor", "100"),
}


def compare(expected, actual):
    """Allow small floating-point differences between math library versions."""
    with expected.open(newline="") as a, actual.open(newline="") as b:
        for row, (before, after) in enumerate(zip(csv.reader(a), csv.reader(b), strict=True), 1):
            for col, (x, y) in enumerate(zip(before, after, strict=True), 1):
                if x == y:
                    continue
                try:
                    if math.isclose(float(x), float(y), rel_tol=1e-10, abs_tol=1e-8):
                        continue
                except ValueError:
                    pass
                raise ValueError(f"{expected}: row {row}, column {col}: {x!r} != {y!r}")


def run(archive, group, job, unique):
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp)
        fw = "polymer" if group == "47uF" else "meter"
        shutil.copyfile(ROOT.parent / "firmware" / fw / "meter.py", dest / "meter.py")
        shutil.copyfile(ROOT / "analysis" / (job[0] + ".py"), dest / "compute.py")
        folders = sorted({name.split("/")[1] for name in archive.namelist()
                          if name.startswith(group + "/") and name.endswith("/header.bin")})
        for label in folders:
            if not re.fullmatch(r"[a-z0-9_-]+", label):
                raise ValueError(label)
            folder = dest / "data" / label
            folder.mkdir(parents=True)
            inputs = []
            for file, size in (("header.bin", 672), ("v.bin", 2048), ("i.bin", 2048)):
                data = archive.read(f"{group}/{label}/{file}")
                if len(data) != size:
                    raise ValueError(f"Wrong size: {group}/{label}/{file}")
                (folder / file).write_bytes(data)
                inputs.append(data)
            idle = archive.read(f"{group}/{label}/probe.log")
            if idle.strip() != b"IDLE A=0 B=1 DAC=2048 TIM2=0 TIM6=0":
                raise ValueError(f"Idle state not confirmed: {group}/{label}")
            (folder / "probe.log").write_bytes(idle)
            unique[hashlib.sha256(b"".join(inputs)).digest()] = struct.unpack_from("<I", inputs[0], 32)[0]
        subprocess.run([sys.executable, "compute.py", *job[1:]], cwd=dest,
                       check=True, stdout=subprocess.DEVNULL)
        expected = BENCH / f"PurrBridge-R1B-{group}-20261225.csv"
        compare(expected, dest / "summary.csv")
        for label in folders:
            for file in ("frames.csv", "last-wave.csv"):
                reference = dest / ("expected-" + file)
                reference.write_bytes(archive.read(f"{group}/{label}/{file}"))
                compare(reference, dest / "data" / label / file)
        print(f"{group:8s}  {len(folders):2d} batches: summary, frames and last waveforms match")


def main():
    unique = {}
    with zipfile.ZipFile(BENCH / "raw.zip") as archive:
        for group, job in JOBS.items():
            run(archive, group, job, unique)
    if (len(unique), sum(unique.values())) != (159, 1662):
        raise ValueError("Unexpected number of distinct captures")
    print(f"{len(unique)} unique batches, {sum(unique.values())} frames")


if __name__ == "__main__":
    main()
