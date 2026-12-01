# -*- coding: utf-8 -*-
"""Self-test for the result_examples parsers: run each standalone parser over
the bundled real-run psfascii datasets and pin the physics the decks promise
(step-response tau, DC identity, -3 dB corner, S-parameter anchors, swept-PSS
harmonic trends).

Usage: python -B tests/result_example_test.py
Exit 0 = every anchor holds, 1 = at least one failure.
"""
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REX = ROOT / "skills" / "smart-spectre" / "result_examples"

FAILURES = []


def check(label, condition, detail=""):
    if condition:
        print("[ok] %s" % label)
    else:
        FAILURES.append(label)
        print("[fail] %s %s" % (label, detail))


def run_json(parser):
    proc = subprocess.run([sys.executable, "-B", str(parser), "--json"],
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise AssertionError("%s exited %d: %s" % (parser.name, proc.returncode,
                                                   proc.stderr.strip()))
    return json.loads(proc.stdout)


def test_tran():
    s = run_json(REX / "tran" / "parse_tran.py")
    check("tran: 65 points, t 0 -> 6 us",
          s["n_points"] == 65 and s["t_first"] == 0.0
          and abs(s["t_last"] - 6e-6) < 1e-12, "got %r" % s["n_points"])
    check("tran: charging plateau ~ 1-exp(-3)",
          0.94 < s["vout_max"] < 0.965, "got %r" % s["vout_max"])
    last = s["traces"]["vout"]["last"]
    check("tran: discharge tail ~ 0.05", 0.045 < last < 0.06, "got %r" % last)
    check("tran: t63 ~ tau", 0.8e-6 < s["t63"] < 1.3e-6, "got %r" % s["t63"])
    check("tran: tau from netlist = 1 us", abs(s["tau"] - 1e-6) < 1e-12,
          "got %r" % s["tau"])


def test_dc():
    s = run_json(REX / "dc" / "parse_dc.py")
    check("dc: 21 points, vin_dc 0 -> 1",
          s["n_points"] == 21 and s["axis_first"] == 0.0
          and abs(s["axis_last"] - 1.0) < 1e-9)
    check("dc: vout tracks vin_dc exactly",
          s["max_identity_deviation"] < 1e-9,
          "got %r" % s["max_identity_deviation"])
    check("dc: endpoints 0 and 1",
          abs(s["vout_first"]) < 1e-9 and abs(s["vout_last"] - 1.0) < 1e-9)


def test_ac():
    s = run_json(REX / "ac" / "parse_ac.py")
    check("ac: 251 log points, 1 kHz -> 100 MHz",
          s["n_points"] == 251 and abs(s["f_first"] - 1e3) < 1e-6
          and abs(s["f_last"] - 1e8) < 1e-6)
    check("ac: passband flat at 1 kHz", s["mag_first"] > 0.998,
          "got %r" % s["mag_first"])
    check("ac: stopband at 100 MHz", s["mag_last"] < 0.01,
          "got %r" % s["mag_last"])
    check("ac: -3 dB corner on the 50/decade grid",
          1.55e5 < s["fc_measured"] < 1.75e5, "got %r" % s["fc_measured"])
    check("ac: analytic fc 1/(2*pi*r*c) ~ 159 kHz",
          1.58e5 < s["fc_analytic"] < 1.60e5, "got %r" % s["fc_analytic"])
    check("ac: first-order decade slope", 0.09 < s["decade_slope_ratio_1m_to_10m"] < 0.11,
          "got %r" % s["decade_slope_ratio_1m_to_10m"])
    check("ac: near-zero phase at 1 kHz", -1.0 < s["phase_first_deg"] < 0.0,
          "got %r" % s["phase_first_deg"])


def test_sp():
    s = run_json(REX / "sp" / "parse_sp.py")
    check("sp: 2 ports at 50 ohm, 101 points",
          s["n_ports"] == 2 and s["z0_ohm"] == [50.0, 50.0] and s["n_points"] == 101)
    s21f = abs(complex(*s["s_first"]["s21"]))
    s11f = abs(complex(*s["s_first"]["s11"]))
    s21l = abs(complex(*s["s_last"]["s21"]))
    check("sp: S21(1 kHz) ~ 100/1100", 0.0905 < s21f < 0.0913, "got %r" % s21f)
    check("sp: S11(1 kHz) ~ 1000/1100", 0.9085 < s11f < 0.9095, "got %r" % s11f)
    check("sp: S21(100 MHz) rolled off", s21l < 0.01, "got %r" % s21l)
    check("sp: reciprocal (|s21-s12| ~ 0)",
          s["max_reciprocity_deviation"] < 1e-12,
          "got %r" % s["max_reciprocity_deviation"])


def test_pss():
    s = run_json(REX / "pss" / "parse_pss.py")
    check("pss: 10 fd + 10 td sweep points", s["n_fd"] == 10 and s["n_td"] == 10)
    pts = s["points"]
    fins = [p["fin"] for p in pts]
    expected = [50e3 * (i + 1) for i in range(10)]
    check("pss: fin grid 50k..500k step 50k",
          all(abs(a - b) < 1.0 for a, b in zip(fins, expected))
          and [p["index"] for p in pts] == list(range(10)))
    dc = [p["dc_vout"] for p in pts]
    check("pss: detected DC rises with fin",
          all(x < y for x, y in zip(dc, dc[1:])) and 0.30 < dc[0] < 0.34
          and 0.55 < dc[-1] < 0.62, "got %r" % dc)
    v1 = [p["vout_fund_mag"] for p in pts]
    check("pss: fundamental ripple falls with fin",
          all(x > y for x, y in zip(v1, v1[1:])) and 0.50 < v1[0] < 0.55
          and 0.31 < v1[-1] < 0.35, "got %r" % v1)
    check("pss: driven input port absorbs negative power",
          all(p["p_fund_w"] < 0 for p in pts))
    td_ok = all(
        p.get("td") and abs(p["td"]["period"] - 1.0 / p["fin"]) < 1e-3 * p["td"]["period"]
        and p["td"]["n_samples"] == 17
        and p["td"]["closure"] < 1e-9
        and p["td"]["vout_max"] > 0.9
        and p["td"]["vout_min"] > -0.05
        for p in pts)
    check("pss: td period = 1/fin, 17 samples, periodic closure", td_ok)
    check("pss: netlist anchor fc ~ 159 kHz",
          1.58e5 < s["fc_analytic"] < 1.60e5, "got %r" % s["fc_analytic"])


def main(argv=None):
    del argv
    for fn in (test_tran, test_dc, test_ac, test_sp, test_pss):
        fn()
    if FAILURES:
        print("result_example tests FAILED (%d)" % len(FAILURES), file=sys.stderr)
        return 1
    print("result_example tests ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
