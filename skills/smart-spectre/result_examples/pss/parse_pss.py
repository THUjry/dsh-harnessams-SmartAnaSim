# -*- coding: utf-8 -*-
"""PSS psfascii parser -- read a swept-PSS raw directory and reduce both the
frequency-domain (fd) and time-domain (td) results per sweep point
(standalone teaching parser for result_examples/pss).

A `sweeppss` sweep writes one file per sweep point, flat in the raw
directory: sweeppss-XXX_pss.fd.pss (harmonic phasors), sweeppss-XXX_pss.td.pss
(one steady-state period, strobed samples), and a sweeppss-XXX_pss.fi.pss
variant this example does not ship. The sweep axis itself lives in
sweeppss_pss_{fd,fi,td}.sweep parent files (also not shipped); each shipped
file is self-contained -- its HEADER carries the point's "fundamental".

Both file shapes are ordinary swept psfascii: the fd files sweep "freq" with
COMPLEX trace phasors (DC block at freq 0, then the fundamental and its
harmonics), the td files sweep "time" with REAL trace samples over exactly
one period (the first and last samples coincide -- periodic closure).

Per fd point the parser reports the detected DC, the harmonic amplitudes of
the saved signals, and the port power at the fundamental,
P = 0.5*Re(V(vin) * conj(I(PORT0:p))) -- the same V-I contract the Load-pull
chapter of spectre-cli.md documents for Pout. The formula measures power
absorbed by the port's termination: it reads positive at a loaded output
port and NEGATIVE at this example's driven input port, whose magnitude is
the power the port delivers into the network. The td face reports the period
against 1/fin, the sample count and the vout envelope.

CLI:
  python parse_pss.py [--raw-dir DIR] [--point N] [--json]
  --raw-dir defaults to netlist.scs.raw beside this script; --point picks the
  sweep point whose harmonic table is printed in full (default: 0).

Output: one fd summary line per sweep point, one td summary line per sweep
point, and the harmonic table of the selected point. Exit codes: 0 = data
parsed, 1 = nothing parsed, 2 = usage/IO error.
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
_RE_POINT = re.compile(r"^sweeppss-(\d+)_pss\.(fd|td)\.pss$")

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

    Trace values are complex phasors (fd) or real samples (td) -- both shapes
    parse through the same scanner; delta decompression carries a previous
    value forward. Returns None on an IO error.
    """
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        print("[pss] error: cannot read %s (%s)" % (path, exc), file=sys.stderr)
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


def _fundamental_row(points, fin):
    """The VALUE block whose axis value sits closest to the fundamental."""
    best = None
    for value, row in points:
        if best is None or abs(value - fin) < abs(best[0] - fin):
            best = (value, row)
    return best


def reduce_fd(path):
    """Per-point fd reduction: DC, harmonic amplitudes, port power at f0."""
    parsed = parse_swept_psf(path)
    if parsed is None:
        return None
    header, axis, traces, points = parsed
    fin = header.get("fundamental")
    if fin is None or not points:
        return None
    fund = _fundamental_row(points, fin)
    vin, vout = fund[1].get("vin"), fund[1].get("vout")
    iport = fund[1].get("PORT0:p")
    p_fund = None
    if vin is not None and iport is not None:
        p_fund = 0.5 * (vin.real * iport.real + vin.imag * iport.imag)
    dc_vout = points[0][1].get("vout")
    harmonics = [{"freq": value, "vout_mag": abs(row.get("vout", 0.0)),
                  "i_mag": abs(row.get("PORT0:p", 0.0))}
                 for value, row in points]
    return {"fin": fin, "harms": header.get("harms"), "dc_vout":
            abs(dc_vout) if dc_vout is not None else None,
            "vout_fund_mag": abs(vout) if vout is not None else None,
            "p_fund_w": p_fund, "harmonics": harmonics}


def reduce_td(path):
    """Per-point td reduction: period, samples, envelope, periodic closure."""
    parsed = parse_swept_psf(path)
    if parsed is None:
        return None
    header, axis, traces, points = parsed
    period = header.get("period")
    vout = [row.get("vout") for _value, row in points]
    real = [v for v in vout if v is not None]
    if not real or period is None:
        return None
    first = points[0][1].get("vout")
    last = points[-1][1].get("vout")
    closure = None
    if first is not None and last is not None:
        closure = abs(first - last)
    return {"period": period, "n_samples": len(points),
            "vout_min": min(real), "vout_max": max(real),
            "closure": closure}


def main(argv=None):
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(
        description="reduce a swept-PSS raw directory (fd + td) per sweep point")
    ap.add_argument("--raw-dir", default=str(here / "netlist.scs.raw"),
                    help="raw directory holding sweeppss-XXX_pss.{fd,td}.pss")
    ap.add_argument("--point", type=int, default=0,
                    help="sweep point whose harmonic table is printed in full")
    ap.add_argument("--json", action="store_true",
                    help="print the summary as one JSON object")
    args = ap.parse_args(argv)

    raw = Path(args.raw_dir)
    if not raw.is_dir():
        print("[pss] error: raw directory not found: %s" % raw, file=sys.stderr)
        return 2
    files = {}
    for entry in sorted(raw.iterdir()):
        m = _RE_POINT.match(entry.name)
        if m:
            files.setdefault((m.group(2), int(m.group(1))), entry)
    if not files:
        print("[pss] error: no sweeppss-XXX_pss.{fd,td}.pss files under %s"
              % raw, file=sys.stderr)
        return 1

    fd_points = []
    td_points = {}
    for (kind, idx) in sorted(files, key=lambda k: (k[0], k[1])):
        if kind == "fd":
            reduced = reduce_fd(files[(kind, idx)])
            if reduced:
                reduced["index"] = idx
                fd_points.append(reduced)
        else:
            reduced = reduce_td(files[(kind, idx)])
            if reduced:
                td_points[idx] = reduced
    if not fd_points:
        print("[pss] error: no fd point parsed under %s" % raw, file=sys.stderr)
        return 1

    params = netlist_parameters(here / "netlist.scs")
    r_val = si_value(params.get("r_val"))
    c_val = si_value(params.get("c_val"))
    fc = 1.0 / (2.0 * math.pi * r_val * c_val) if r_val and c_val else None

    summary = {
        "raw_dir": str(raw),
        "n_fd": len(fd_points),
        "n_td": len(td_points),
        "fc_analytic": fc,
        "points": [],
    }
    for reduced in fd_points:
        idx = reduced["index"]
        entry = {k: reduced[k] for k in
                 ("index", "fin", "harms", "dc_vout", "vout_fund_mag", "p_fund_w")}
        if idx in td_points:
            entry["td"] = td_points[idx]
        summary["points"].append(entry)

    if args.json:
        print(json.dumps(summary, indent=2))
        return 0

    print("[pss] fd face: %d sweep point(s) under %s" % (len(fd_points), raw))
    print("[pss]   idx  fin[Hz]     DC[V]    |V(f0)|[V]  P(f0)[W]")
    for reduced in fd_points:
        print("[pss]   %3d  %.4e  %8.4f  %10.4f  %+10.3e"
              % (reduced["index"], reduced["fin"], reduced["dc_vout"] or 0.0,
                 reduced["vout_fund_mag"] or 0.0, reduced["p_fund_w"] or 0.0))
    if td_points:
        print("[pss] td face: %d sweep point(s) (period = 1/fin, periodic closure)"
              % len(td_points))
        print("[pss]   idx  period[s]      n   vout_min[V]  vout_max[V]  |first-last|")
        for idx in sorted(td_points):
            td = td_points[idx]
            print("[pss]   %3d  %.4e  %3d  %11.4f  %11.4f  %.2e"
                  % (idx, td["period"], td["n_samples"], td["vout_min"],
                     td["vout_max"], td["closure"] or 0.0))
    picked = [p for p in fd_points if p["index"] == args.point]
    if picked:
        reduced = picked[0]
        print("[pss] harmonic table of point %d (fd, fin=%.4e Hz):"
              % (args.point, reduced["fin"]))
        print("[pss]   freq[Hz]     |vout|[V]   |I(PORT0)|[A]")
        for h in reduced["harmonics"]:
            print("[pss]   %.4e  %9.4f  %11.3e"
                  % (h["freq"], h["vout_mag"], h["i_mag"]))
    if fc is not None:
        print("[pss] netlist anchor: fc = 1/(2*pi*r_val*c_val) = %.4e Hz"
              % fc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
