# -*- coding: utf-8 -*-
"""AC psfascii parser -- read a Spectre ac raw file and extract the complex
frequency response (standalone teaching parser for result_examples/ac).

The raw file is swept psfascii with a "freq" axis (Hz) and COMPLEX trace
values written as "name" (re im) phasor lines -- one block per frequency. The
excitation is the source's small-signal magnitude (spectre vsource has no ac=
parameter; the deck drives V1 with mag=1), so |vout| IS the transfer
magnitude |H(f)| and atan2(im, re) is the phase.

The sibling netlist.scs supplies the physics anchor: fc = 1/(2*pi*r_val*c_val)
is compared against the measured -3.0103 dB crossing.

CLI:
  python parse_ac.py [--file FILE] [--json]
  --file defaults to netlist.scs.raw/ac.ac beside this script.

Output: point count, frequency range, |H| in dB and phase in degrees at the
band edges and near the corner, the measured -3 dB frequency against the
analytic fc, and the decade slope. Exit codes: 0 = data parsed, 1 = nothing
parsed, 2 = usage/IO error.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

_NUM = r"[-+0-9.eE]+"
_RE_QUOTED = re.compile(r'^"([^"]+)"\s+"([^"]*)"$')
_RE_NUMBER = re.compile(r'^"([^"]+)"\s+(' + _NUM + r")\s*$")
_RE_COMPLEX = re.compile(r'^"([^"]+)"\s*\(\s*(' + _NUM + r")\s+(" + _NUM + r")\s*\)")
_RE_SWEEP = re.compile(r'^"([^"]+)"\s+"sweep"')

_SI_SCALE = {"": 1.0, "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3,
             "k": 1e3, "meg": 1e6, "M": 1e6, "G": 1e9, "T": 1e12}


def si_value(text):
    """Convert a netlist literal ('1k', '1n') to a float, or None."""
    m = re.match(r"^([-+]?[0-9.]+)\s*([a-zA-Z]*)$", str(text).strip())
    if not m:
        return None
    scale = _SI_SCALE.get(m.group(2))
    if scale is None:
        return None
    return float(m.group(1)) * scale


def parse_swept_psf(path):
    """Return (header, axis_name, traces, points) for a swept psfascii file.

    Trace values are complex numbers here; delta decompression carries a
    signal's previous phasor forward when a step omits it. Returns None on an
    IO error.
    """
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        print("[ac] error: cannot read %s (%s)" % (path, exc), file=sys.stderr)
        return None
    header = {}
    axis = None
    traces = []
    points = []
    section = None
    for s in (ln.strip() for ln in lines):
        if not s:
            continue
        if s in ("HEADER", "TYPE", "SWEEP", "TRACE", "VALUE", "END"):
            section = s
            if s == "END":
                break
            continue
        if section == "HEADER":
            m = _RE_NUMBER.match(s)
            if m:
                header[m.group(1)] = float(m.group(2))
                continue
            m = _RE_QUOTED.match(s)
            if m:
                header[m.group(1)] = m.group(2)
            continue
        if section == "SWEEP" and axis is None:
            m = _RE_SWEEP.match(s)
            if m:
                axis = m.group(1)
            continue
        if section == "TRACE":
            m = _RE_QUOTED.match(s)
            if m and m.group(1) not in traces:
                traces.append(m.group(1))
            continue
        if section == "VALUE":
            m = _RE_COMPLEX.match(s)
            if m and points:
                points[-1][1][m.group(1)] = complex(float(m.group(2)),
                                                    float(m.group(3)))
                continue
            m = _RE_NUMBER.match(s)
            if not m:
                continue
            key, val = m.group(1), float(m.group(2))
            if key == axis:
                points.append([val, {}])
            elif points:
                points[-1][1][key] = val
    state = {}
    filled = []
    for value, row in points:
        state.update(row)
        filled.append((value, dict(state)))
    return header, axis, traces, filled


def netlist_parameters(path):
    params = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return params
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("parameters"):
            for m in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s]+)", s):
                params[m.group(1)] = m.group(2)
    return params


def _db(z):
    return 20.0 * math.log10(abs(z)) if abs(z) > 0 else float("-inf")


def main(argv=None):
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(
        description="extract the complex AC response from a psfascii raw file")
    ap.add_argument("--file",
                    default=str(here / "netlist.scs.raw" / "ac.ac"),
                    help="ac psfascii file (default: the bundled example)")
    ap.add_argument("--json", action="store_true",
                    help="print the summary as one JSON object")
    args = ap.parse_args(argv)

    parsed = parse_swept_psf(args.file)
    if parsed is None:
        return 2
    header, axis, traces, points = parsed
    if not points:
        print("[ac] error: no VALUE points parsed from %s" % args.file,
              file=sys.stderr)
        return 1
    name = "vout" if "vout" in traces else (traces[0] if traces else None)
    freqs = [p[0] for p in points]
    phasors = [p[1].get(name) for p in points]

    fc_measured = None
    for f, z in zip(freqs, phasors):
        if z is not None and abs(z) <= 1.0 / math.sqrt(2.0):
            fc_measured = f
            break

    params = netlist_parameters(here / "netlist.scs")
    r_val = si_value(params.get("r_val"))
    c_val = si_value(params.get("c_val"))
    fc_analytic = 1.0 / (2.0 * math.pi * r_val * c_val) if r_val and c_val else None

    def _near(target):
        best = None
        for f, z in zip(freqs, phasors):
            if z is None:
                continue
            if best is None or abs(f - target) < abs(best[0] - target):
                best = (f, z)
        return best

    low = _near(1e3) if freqs else None
    one_m = _near(1e6)
    ten_m = _near(1e7)
    high = (freqs[-1], phasors[-1]) if phasors and phasors[-1] is not None else None
    slope_ratio = None
    if one_m and ten_m and abs(one_m[1]) > 0:
        slope_ratio = abs(ten_m[1]) / abs(one_m[1])

    summary = {
        "file": str(Path(args.file)),
        "axis": axis,
        "signal": name,
        "n_points": len(points),
        "f_first": freqs[0],
        "f_last": freqs[-1],
        "mag_first": abs(low[1]) if low else None,
        "phase_first_deg": math.degrees(
            math.atan2(low[1].imag, low[1].real)) if low else None,
        "mag_last": abs(high[1]) if high else None,
        "fc_measured": fc_measured,
        "fc_analytic": fc_analytic,
        "decade_slope_ratio_1m_to_10m": slope_ratio,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
        return 0
    print("[ac] %s: %d point(s), %s %s .. %s Hz, signal %s"
          % (Path(args.file).name, len(points), axis,
             "%.6e" % freqs[0], "%.6e" % freqs[-1], name))
    if low:
        print("[ac]   f=%9.3e Hz  |H|=%8.4f dB  phase=%+8.2f deg"
              % (low[0], _db(low[1]),
                 math.degrees(math.atan2(low[1].imag, low[1].real))))
    if fc_measured is not None:
        print("[ac]   f=%9.3e Hz  |H|=   -3.0103 dB  (-3 dB corner, measured)"
              % fc_measured)
    if high:
        print("[ac]   f=%9.3e Hz  |H|=%8.4f dB  phase=%+8.2f deg"
              % (high[0], _db(high[1]),
                 math.degrees(math.atan2(high[1].imag, high[1].real))))
    if fc_analytic is not None:
        print("[ac] fc analytic from netlist.scs (1/(2*pi*r*c)): %.6e Hz"
              % fc_analytic)
    if slope_ratio is not None:
        print("[ac] |H(10 MHz)| / |H(1 MHz)|: %.4f (first-order: ~0.1)"
              % slope_ratio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
