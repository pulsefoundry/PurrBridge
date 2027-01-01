"""Translate real records for the terminal. No command or display policy here."""
import csv
import datetime
import json
import math
import pkgutil
import statistics

import purrbridge as pb

SAMPLES = {
    "224J100": "224J100   FILM", "100R": "99.99 Ohm   REF",
    "1k": "1 kOhm   REF", "SWD": "10 kOhm   REF", "10R": "10 Ohm   RES",
    "683J": "683J   FILM", "104P": "104P   CERAMIC", "47uF": "47 uF   AL / BIAS",
}
UNITS = {"Cs_F": "F", "Cp_F": "F", "Ls_H": "H", "Lp_H": "H",
         "Rs_ohm": "Ohm", "Rp_ohm": "Ohm", "Xs_ohm": "Ohm", "Xp_ohm": "Ohm", "Z_ohm": "Ohm"}
BATCH = 24


def enrich(row):
    """Parallel equivalents and the same whole-frame TIA warning as the Mac host."""
    r, x, z = (row[k] for k in ("Rs_ohm", "Xs_ohm", "Z_ohm"))
    w = 2 * math.pi * row["actual_Hz"]
    row.update(Rp_ohm=None, Xp_ohm=None, Cp_F=None, Lp_H=None, Q=None, D=None,
               TIA_pp_uV=None, TIA_fundamental_pp_uV=None, host_warning="")
    if z:
        row.update(Rp_ohm=z*z/r if r > 0 else None, Xp_ohm=z*z/x if x else None,
                   Cp_F=-x/(w*z*z) if x < 0 else None, Lp_H=z*z/(w*x) if x > 0 else None,
                   Q=abs(x/r) if r > 0 else None, D=abs(r/x) if r > 0 and x else None)
    if row.get("Imin_uV") is not None:
        span = row["Imax_uV"] - row["Imin_uV"]
        fundamental = 2 * math.hypot(row["Ire_uV"], row["Iim_uV"])
        row.update(TIA_pp_uV=span, TIA_fundamental_pp_uV=fundamental)
        if row["drive_mVrms"] and span > 80000 and span > 3 * fundamental:
            row["host_warning"] = "I_SPAN"
    return row


def field(row, quantity, model):
    if quantity == "AUTO":
        phase = row.get("phase_deg") if row else None
        quantity = ("Z" if phase is None else "R" if abs(phase) < 15 else
                    "C" if phase < -45 else "L" if phase > 45 else "Z")
    if quantity == "Z":
        return "|Z|", "Z_ohm"
    symbol = quantity + model
    return symbol, symbol + "_" + {"R": "ohm", "L": "H", "C": "F"}[quantity]


def archive():
    # Load the Mac host's generated data as JSON, never evaluate JavaScript.
    text = pkgutil.get_data("purrbridge", "web/archive.js").decode("utf-8").strip()
    items = json.loads(text.removeprefix("window.PB_ARCHIVE = ").removesuffix(";"))
    samples = []
    for item in items:
        frames = []
        for seq, (vr, vi, ir, ii, vd, idc) in enumerate(item["frames"], 1):
            row = pb.readings(item["hz"], item["gain"], item["mv"], 0, vr, vi, ir, ii)
            row.update(utc="2026-12-25", source=item["path"], seq=seq, mode="B" if item["bias"] else "M",
                       requested_Hz=item["request"], Vdc_uV=vd, Idc_uV=idc, adc_n=item["n"])
            frames.append(enrich(row))
        frames[-1]["wave"] = item["wave"]
        samples.append((SAMPLES[item["path"].split("/")[0]], frames))
    return samples


def capture(device, previous, hz, mv, gain):
    """Only publish after the matching M/W replies AND an independent S? check."""
    row = device.measure(hz, mv, gain, wave=True)
    state = device.status()
    if (state["state"] != "IDLE" or row["gate"] != "IDLE" or state["last_seq"] != row["seq"]
            or row["seq"] != previous["last_seq"] % 999999 + 1
            or state["captures"] != previous["captures"] + 1 or state["rejects"] != previous["rejects"]):
        raise ValueError("PB2 status changed or board reset")
    row["source"] = "PB2/" + device.info["source"]
    return enrich(row), state


def residual(kind, row, first):
    """Diagnostics only. A low-signal channel may be the numerator, never the divisor."""
    if any(row[k] != first[k] for k in ("actual_Hz", "drive_mVrms", "gain")):
        raise ValueError("Frequency, drive or range changed")
    f, g, mv, flags = (row[k] for k in ("actual_Hz", "gain", "drive_mVrms", "flags"))
    if row["mode"] != "M" or not 100 <= mv <= 300 or flags & 3 or flags & 12 == 12:
        raise ValueError("Check drive, clipping and Kelvin contacts")
    v = complex(row["Vre_uV"], row["Vim_uV"]) / 2
    i = pb.dut_current(f, g, complex(row["Ire_uV"], row["Iim_uV"]))
    w = 2 * math.pi * f
    if kind == "OPEN":
        if g != 3 or flags & 4 or not .60*mv <= row["V_mVrms"] <= 1.25*mv:
            raise ValueError("OPEN needs G3 and good voltage sense")
        y = i / v
        if abs(y) > 1.5e-6 + w * 150e-12:
            raise ValueError("OPEN current too high. Separate clips and remove DUT")
        row.update(Gopen_S=y.real, Bopen_S=y.imag, Copen_pF=y.imag/w*1e12)
    elif kind == "SHORT":
        if g or flags & 8 or not 3*mv <= row["I_uArms"] <= 10*mv:
            raise ValueError("SHORT needs G0 and good current contact")
        z = v / i
        if abs(z) > .5:
            raise ValueError("SHORT above 0.5 Ohm. Check all four contacts")
        row.update(Rshort_ohm=z.real, Xshort_ohm=z.imag)
    else:
        raise ValueError("Unknown fixture test")


def summary(kind, rows):
    if len(rows) != BATCH:
        raise ValueError("Incomplete fixture test")
    if kind == "OPEN":
        primary = [r["Copen_pF"] for r in rows]
        other = statistics.fmean(r["Gopen_S"] * 1e9 for r in rows)
    else:
        primary = [r["Rshort_ohm"] * 1000 for r in rows]
        other = statistics.fmean(r["Xshort_ohm"] * 1000 for r in rows)
    mean, sd = statistics.fmean(primary), statistics.stdev(primary)
    return mean, other, sd, abs(mean) <= 3 * sd / math.sqrt(len(rows))


# Keep the desktop CSV names/order, including the distinction between requested
# and synthesized frequency. A recording without extrema leaves these blank.
COLUMNS = (
    "utc source seq requested_Hz actual_Hz drive_mVrms gain positive_bias quality Z_ohm phase_deg "
    "Rs_ohm Xs_ohm Cs_F Ls_H Q D Rp_ohm Xp_ohm Cp_F Lp_H V_mVrms I_uArms Vre_uV Vim_uV Ire_uV Iim_uV "
    "Vdc_uV Idc_uV adc_n adc_ticks dac_n dac_ticks Vmin_uV Vmax_uV Imin_uV Imax_uV "
    "TIA_pp_uV TIA_fundamental_pp_uV host_warning"
).split()
HEADINGS = {"utc": "UTC_or_date", "requested_Hz": "set_Hz", "quality": "flags",
            "adc_n": "samples_per_period", "dac_n": "dac_samples",
            **{name: name + "pk" for name in ("Vre_uV", "Vim_uV", "Ire_uV", "Iim_uV")}}


def export(folder, rows, tag, wave=False):
    if not rows or (wave and not rows[-1].get("wave")):
        raise ValueError("No waveform on this frame" if wave else "No records")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = folder / f"PB-{tag}{'-wave' if wave else ''}-{stamp}.csv"
    with path.open("x", encoding="ascii", newline="") as file:
        writer = csv.writer(file)
        if wave:
            r = rows[-1]
            writer.writerow(("UTC_or_date", "source", "seq", "actual_Hz", "gain", "drive_mVrms",
                             "positive_bias", "t_us", "ADC1_V_code", "ADC2_TIA_code"))
            for j, pair in enumerate(r["wave"]):
                writer.writerow([r[k] for k in ("utc", "source", "seq", "actual_Hz", "gain", "drive_mVrms")]
                                + [str(r["mode"] == "B").lower(), j*1e6/(r["actual_Hz"]*r["adc_n"]), *pair])
        elif tag == "COMPARE":
            fields = ("source", "actual_Hz", "drive_mVrms", "gain", "frames", "Z_ohm", "phase_deg")
            writer.writerow((*fields[:-2], "mean_Z_ohm", "mean_phase_deg"))
            for r in rows:
                writer.writerow([r[k] for k in fields])
        else:
            keys = COLUMNS
            if tag in ("OPEN", "SHORT"):
                keys = keys + "fixture batch_state Gopen_S Bopen_S Copen_pF Rshort_ohm Xshort_ohm".split()
            writer.writerow([HEADINGS.get(k, k) for k in keys])
            for r in rows:
                writer.writerow([str(r["mode"] == "B").lower() if k == "positive_bias" else r.get(k)
                                 for k in keys])
    return path
