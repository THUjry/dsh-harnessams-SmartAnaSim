# -*- coding: utf-8 -*-
"""DC-sweep psfascii parser -- read a Spectre dc raw file and check the sweep
table (standalone teaching parser for result_examples/dc).

The raw file is swept psfascii: a SWEEP section naming the swept parameter
(here "vin_dc", from the dc analysis statement `dc dc param=vin_dc ...`), a
TRACE list (this example saves "vout"), and a VALUE section with one block per
sweep point. Numbers are real (no phasors in a DC sweep), and each block
carries the axis line first, then the traces present at that point.

The example circuit is a plain RC low-pass: the capacitor is an open at DC,
so the expected relation is vout == vin_dc at every point -- the parser
reports the largest deviation from that identity.

CLI:
  python parse_dc.py [--file FILE] [--json]
  --file defaults to netlist.scs.raw/dc.dc beside this script.

Output: point count, swept range, per-signal stats, the head and tail of the
sweep table, and the max |vout - vin_dc| deviation. Exit codes: 0 = data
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
_RE_SWEEP = re.compile(r'^"([^"]+)"\s+"sweep"')


def parse_swept_psf(path):
    """Return (header, axis_name, traces, points) for a swept psfascii file.

    points is a list of (axis_value, {trace: float}) with delta decompression
    applied. Returns None on an IO error.
    """
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        print("[dc] error: cannot read %s (%s)" % (path, exc), file=sys.stderr)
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


def main(argv=None):
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(
        description="read a dc psfascii sweep table and check the identity")
    ap.add_argument("--file",
                    default=str(here / "netlist.scs.raw" / "dc.dc"),
                    help="dc psfascii file (default: the bundled example)")
    ap.add_argument("--json", action="store_true",
                    help="print the summary as one JSON object")
    args = ap.parse_args(argv)

    parsed = parse_swept_psf(args.file)
    if parsed is None:
        return 2
    header, axis, traces, points = parsed
    if not points:
        print("[dc] error: no VALUE points parsed from %s" % args.file,
              file=sys.stderr)
        return 1
    names = [name for name in traces if name != axis]
    max_dev = None
    if "vout" in names:
        max_dev = 0.0
        for value, row in points:
            vout = row.get("vout")
            if vout is not None:
                max_dev = max(max_dev, abs(vout - value))
    summary = {
        "file": str(Path(args.file)),
        "axis": axis,
        "traces": names,
        "n_points": len(points),
        "axis_first": points[0][0],
        "axis_last": points[-1][0],
        "vout_first": points[0][1].get("vout"),
        "vout_last": points[-1][1].get("vout"),
        "max_identity_deviation": max_dev,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
        return 0
    print("[dc] %s: %d point(s), %s %s .. %s"
          % (Path(args.file).name, len(points), axis,
             "%.6e" % points[0][0], "%.6e" % points[-1][0]))
    head = points[:3]
    tail = points[-3:]
    shown = head + ([("...", {})] if len(points) > 6 else []) + tail \
        if len(points) > 6 else points
    for entry in shown:
        if entry[0] == "...":
            print("[dc]   ...")
            continue
        value, row = entry
        cells = " ".join("%s=%.6e" % (n, row.get(n, float("nan"))) for n in names)
        print("[dc]   %s=%.6e %s" % (axis, value, cells))
    if max_dev is not None:
        print("[dc] max |vout - %s| across the sweep: %.3e" % (axis, max_dev))
    return 0


if __name__ == "__main__":
    sys.exit(main())
