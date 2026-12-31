"""Make eight real, read-only traces from the 25 December R1B raw archive."""
from pathlib import Path
import csv
import json
import zipfile

ROOT = Path(__file__).resolve().parent
SAMPLES = {
    "薄膜 · 224J100": "224J100/film_1k_300_g1_b",
    "标准电阻 · 99.99 Ω": "100R/r100_1k_300_repeat",
    "标准电阻 · 1 kΩ": "1k/r1k_1k_300_repeat",
    "标准电阻 · 10 kΩ": "SWD/r10k_1k_300_repeat",
    "电阻 · 10 Ω": "10R/r10_1k_300_repeat",
    "透明薄膜 · 683J": "683J/film_1k_300_g1_b",
    "独石 · 104P": "104P/mlcc_1k_300_g1_b",
    "固态铝电解 · 47 µF": "47uF/cap_120_200_b",
}


def build():
    samples = []
    with zipfile.ZipFile(ROOT.parent / "measurements/2026-12-25/raw.zip") as z:
        for title, path in SAMPLES.items():
            def rows(f):
                return list(csv.DictReader(z.read(path + "/" + f + ".csv").decode().splitlines()))
            raw = rows("frames")
            trace = rows("last-wave")
            r = raw[-1]
            hz = float(r["f_Hz"])
            n = round(1e6 / (float(trace[1]["t_us"]) * hz))
            assert n in (32, 64, 128) and len(raw) == 12
            assert all(t["flags"] == "OK" and t["g"] == r["g"] for t in raw)
            keys = ("Vre_uVpk", "Vim_uVpk", "Ire_uVpk", "Iim_uVpk", "Vdc_uV", "Idc_uV")
            frames = [[int(t[k]) for k in keys] for t in raw]
            wave = [[int(t["ADC1_V_code"]), int(t["ADC2_TIA_code"])] for t in trace[:n]]
            assert len(wave) == n
            samples.append(dict(title=title, path=path, hz=hz, request=round(hz), n=n,
                                gain=int(r["g"]), mv=int(r["set_mVrms"]), bias=path.startswith("47uF/"),
                                frames=frames, wave=wave))
    return "window.PB_ARCHIVE = " + json.dumps(samples, separators=(",", ":"), ensure_ascii=False) + ";\n"


if __name__ == "__main__":
    (ROOT / "web/archive.js").write_text(build(), encoding="utf-8")
