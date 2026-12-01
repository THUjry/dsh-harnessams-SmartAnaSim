# -*- coding: utf-8 -*-
"""Transient psfascii parser -- reduce a Spectre tran raw file to the
step-response numbers (standalone teaching parser for result_examples/tran).

The raw file is swept psfascii: a HEADER of key/values, a SWEEP section naming
the "time" axis, a TRACE list (this example saves "vin" and "vout"), and a
VALUE section with one block per output point -- the axis line first, then the
traces present at that step. Spectre may delta-compress a step (only the
changed signals are written); this parser carries the last seen value forward
so the reduced series stay complete.

The sibling netlist.scs supplies the physics anchor: tau = r_val * c_val is
compared against t63, the first time vout crosses 63.21% of the step level.

CLI:
  python parse_tran.py [--file FILE] [--json]
  --file defaults to netlist.scs.raw/tran.tran.tran beside this script.

Output: point count, time range, per-signal first/min/max/last, the charging
plateau, and t63 measured against tau from the netlist. Exit codes: 0 = data
parsed, 1 = nothing parsed, 2 = usage/IO error.
"""
import argparse
import json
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
    """Convert a netlist literal ('1k', '50n', '0.05') to a float, or None."""
    m = re.match(r"^([-+]?[0-9.]+)\s*([a-zA-Z]*)$", str(text).strip())
    if not m:
        return None
    scale = _SI_SCALE.get(m.group(2))
    if scale is None:
        return None
    return float(m.group(1)) * scale


def parse_swept_psf(path):
    """Return (header, axis_name, traces, points) for a swept psfascii file.

    points is a list of (axis_value, {trace: float-or-complex}) with delta
    decompression applied: signals missing from a step carry the previous
    value forward. Returns None on an IO error.
    """
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        print("[tran] error: cannot read %s (%s)" % (path, exc), file=sys.stderr)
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
    """Read the parameters statement of a netlist into a name->literal dict."""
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


def _stats(values):
    real = [v for v in values if v is not None]
    if not real:
        return None
    return {"first": real[0], "min": min(real), "max": max(real), "last": real[-1]}


def main(argv=None):
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(
        description="reduce a tran psfascii raw file to step-response numbers")
    ap.add_argument("--file",
                    default=str(here / "netlist.scs.raw" / "tran.tran.tran"),
                    help="tran psfascii file (default: the bundled example)")
    ap.add_argument("--json", action="store_true",
                    help="print the summary as one JSON object")
    args = ap.parse_args(argv)

    parsed = parse_swept_psf(args.file)
    if parsed is None:
        return 2
    header, axis, traces, points = parsed
    if not points:
        print("[tran] error: no VALUE points parsed from %s" % args.file,
              file=sys.stderr)
        return 1
    times = [p[0] for p in points]
    series = {name: [p[1].get(name) for p in points]
              for name in traces if name != axis}
    stats = {name: _stats(vals) for name, vals in series.items()}

    vout = series.get("vout") or []
    vin = series.get("vin") or []
    step_level = max((v for v in vin if v is not None), default=None)
    vout_max = vout_max_t = t63 = None
    if vout:
        for t, v in zip(times, vout):
            if v is None:
                continue
            if vout_max is None or v > vout_max:
                vout_max, vout_max_t = v, t
        if step_level:
            for t, v in zip(times, vout):
                if v is not None and v >= 0.6321 * step_level:
                    t63 = t
                    break

    params = netlist_parameters(here / "netlist.scs")
    tau = None
    r_val = si_value(params.get("r_val"))
    c_val = si_value(params.get("c_val"))
    if r_val and c_val:
        tau = r_val * c_val

    summary = {
        "file": str(Path(args.file)),
        "axis": axis,
        "n_points": len(points),
        "t_first": times[0],
        "t_last": times[-1],
        "traces": {name: stats[name] for name in stats if stats[name]},
        "step_level": step_level,
        "vout_max": vout_max,
        "vout_max_t": vout_max_t,
        "t63": t63,
        "tau": tau,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
        return 0
    print("[tran] %s: %d point(s), %s %s .. %s s"
          % (Path(args.file).name, len(points), axis,
             ("%.6e" % times[0]) if times else "-",
             ("%.6e" % times[-1]) if times else "-"))
    for name in sorted(stats):
        st = stats[name]
        if not st:
            continue
        print("[tran] %-4s: first %.6e min %.6e max %.6e last %.6e"
              % (name, st["first"], st["min"], st["max"], st["last"]))
    if vout_max is not None:
        print("[tran] charging plateau: vout max %.6e at t=%.6e s"
              % (vout_max, vout_max_t))
    if t63 is not None:
        print("[tran] t63 (first vout >= 0.6321 * step): %.6e s" % t63)
    if tau is not None:
        print("[tran] tau from netlist.scs (r_val * c_val): %.6e s" % tau)
    return 0


if __name__ == "__main__":
    sys.exit(main())
