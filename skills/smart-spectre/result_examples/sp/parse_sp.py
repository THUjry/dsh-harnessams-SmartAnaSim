# -*- coding: utf-8 -*-
"""S-parameter psfascii parser -- read a Spectre sp raw file and assemble the
per-frequency S matrices (standalone teaching parser for result_examples/sp).

The raw file's HEADER carries the port bookkeeping ("number of ports", and
"PORTk:r" / "PORTk:num" per port); the TRACE section lists the flattened
matrix entries ("s11", "s21", "s12", "s22" for two ports -- concatenated
spelling while every port index is a single digit, colon spelling `s1:12`
from ten ports up); the VALUE section holds one complex phasor per entry per
frequency block.

The example network is a series R between two 50-ohm ports with a shunt C on
the output, so the low-frequency anchors are S11 = (R)/(R + 2*50) after
port normalization and S21 = 2*50 / (R + 2*50) -- the parser prints S21/S11
in dB at the band edges plus the reciprocity check |s21 - s12|.

CLI:
  python parse_sp.py [--file FILE] [--json]
  --file defaults to netlist.scs.raw/sp.sp beside this script.

Output: port count and reference impedances, frequency range, S-parameters at
the first and last frequency (dB and degrees), and the max |s21-s12|
reciprocity deviation. Exit codes: 0 = data parsed, 1 = nothing parsed,
2 = usage/IO error.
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


def parse_swept_psf(path):
    """Return (header, axis_name, traces, points) for a swept psfascii file.

    Trace values are complex S-parameter phasors; delta decompression carries
    a previous phasor forward when a frequency block omits an entry. Returns
    None on an IO error.
    """
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        print("[sp] error: cannot read %s (%s)" % (path, exc), file=sys.stderr)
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


def _db(z):
    return 20.0 * math.log10(abs(z)) if abs(z) > 0 else float("-inf")


def _deg(z):
    return math.degrees(math.atan2(z.imag, z.real))


def main(argv=None):
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(
        description="assemble per-frequency S matrices from an sp psfascii file")
    ap.add_argument("--file",
                    default=str(here / "netlist.scs.raw" / "sp.sp"),
                    help="sp psfascii file (default: the bundled example)")
    ap.add_argument("--json", action="store_true",
                    help="print the summary as one JSON object")
    args = ap.parse_args(argv)

    parsed = parse_swept_psf(args.file)
    if parsed is None:
        return 2
    header, axis, traces, points = parsed
    if not points:
        print("[sp] error: no VALUE points parsed from %s" % args.file,
              file=sys.stderr)
        return 1
    nports = int(header.get("number of ports", 0))
    z0 = {}
    for k in range(nports):
        z0["PORT%d" % k] = header.get("PORT%d:r" % k)

    first, last = points[0], points[-1]
    max_recip = None
    if "s21" in traces and "s12" in traces:
        max_recip = 0.0
        for _f, row in points:
            s21, s12 = row.get("s21"), row.get("s12")
            if s21 is not None and s12 is not None:
                max_recip = max(max_recip, abs(s21 - s12))

    def _matrix(row):
        return {"s%d%d" % (i + 1, j + 1): row.get("s%d%d" % (i + 1, j + 1))
                for i in range(nports) for j in range(nports)}

    summary = {
        "file": str(Path(args.file)),
        "axis": axis,
        "n_ports": nports,
        "z0_ohm": list(z0.values()),
        "n_points": len(points),
        "f_first": first[0],
        "f_last": last[0],
        "s_first": {k: [v.real, v.imag] for k, v in _matrix(first[1]).items()
                    if v is not None},
        "s_last": {k: [v.real, v.imag] for k, v in _matrix(last[1]).items()
                   if v is not None},
        "max_reciprocity_deviation": max_recip,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
        return 0
    print("[sp] %s: %d port(s) z0=%s, %d frequency point(s), %s .. %s Hz"
          % (Path(args.file).name, nports, list(z0.values()), len(points),
             "%.4e" % first[0], "%.4e" % last[0]))
    for label, entry in (("first", first), ("last", last)):
        f, row = entry
        cells = []
        for i in range(nports):
            for j in range(nports):
                key = "s%d%d" % (i + 1, j + 1)
                v = row.get(key)
                if v is not None:
                    cells.append("%s=%+7.3f dB / %+7.2f deg"
                                 % (key, _db(v), _deg(v)))
        print("[sp]   f=%.4e Hz  %s" % (f, "  ".join(cells)))
    if max_recip is not None:
        print("[sp] max |s21 - s12| (reciprocity): %.3e" % max_recip)
    print("[sp] anchors: S21(low f) = 2*z0/(R + 2*z0), S11(low f) = R/(R + 2*z0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
