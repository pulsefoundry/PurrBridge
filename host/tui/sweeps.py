"""Fixed, documented frequency comparisons from the 25 December archive."""
import csv
from functools import lru_cache
import json
from pathlib import Path
import pkgutil
import statistics
import zipfile
from zipimport import zipimporter

# One fixed-level batch per point. No interpolation or synthesized readings.
SELECTION = {
    "224J100": "film_100_300_g1 film_200_300_g1 film_500_300_g1 film_1k_300_g1_b",
    "104P": "mlcc_100_300_g1 mlcc_200_300_g1 mlcc_500_300_g1 mlcc_1k_300_g1_b",
    "683J": "film_100_300_g2 film_200_300_g2 film_500_300_g2 film_1k_300_g1_b",
    "47uF": "cap_100_200 cap_120_200_b cap_200_200",
    **{part: " ".join(f"{label}_{f}_200" for f in ("100", "500", "1k"))
       for part, label in (("100R", "r100"), ("10R", "r10"), ("1k", "r1k"), ("SWD", "r10k"))},
}


def batch(archive, path):
    rows = list(csv.DictReader(archive.read(path + "/frames.csv").decode().splitlines()))
    settings = {(float(r["f_Hz"]), int(r["set_mVrms"]), int(r["g"]), r["flags"]) for r in rows}
    if len(settings) != 1 or rows[0]["flags"] != "OK":
        raise ValueError("Mixed or invalid archive batch: " + path)
    (hz, level, gain, _), = settings
    return dict(source=path, actual_Hz=hz, drive_mVrms=level, gain=gain, frames=len(rows),
                Z_ohm=statistics.fmean(float(r["Z_ohm"]) for r in rows),
                phase_deg=statistics.fmean(float(r["angle_deg"]) for r in rows))


@lru_cache(maxsize=1)
def archive():
    if isinstance(__spec__.loader, zipimporter):
        return json.loads(pkgutil.get_data("tui", "sweeps.json"))
    path = Path(__file__).resolve().parents[2]/"measurements/2026-12-25/raw.zip"
    with zipfile.ZipFile(path) as z:
        return {k: [batch(z, k+"/"+name) for name in labels.split()] for k, labels in SELECTION.items()}
