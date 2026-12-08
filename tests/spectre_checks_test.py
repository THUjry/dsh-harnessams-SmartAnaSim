# -*- coding: utf-8 -*-
"""Python-only coverage of the smart-spectre grammar check library
(skills/smart-spectre/scripts/spectre_grammar_checks.py): the kwargs range
overrides, the template*.scs naming family, the nf_warn threshold plumbing,
the unit helpers, and one clean-run smoke over the full GOOD netlist. The
shared netlist contract surface (language format, sweep presence, RCL/mult
value gates, geometry suffixes) is owned by the JS engine's tests
(tests/precheck.test.mjs) — the tool path never runs this library, so the
mirrored cases are not duplicated here (the m policy / include exemption guards
below pin the local regexes against drift, not the contract).
Run as a plain script; invoked by tests/spectre.test.mjs.

Usage: python -B tests/spectre_checks_test.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "smart-spectre" / "scripts"))
import spectre_grammar_checks  # noqa: E402
from spectre_grammar_checks import (  # noqa: E402
    CheckError, IDEAL_RCL_RANGES, MULT_RANGES, check_netlist_format,
    norm_count, norm_freq, norm_length_si,
)

SWEEP_PARAMS = {"r_val": ["1k", "2k", "5k"], "c_val": ["1n", "2n", "5n"]}

# New-style template: @@P@@ placeholders ONLY on the parameters statement, the
# circuit references parameters by name, SI suffixes everywhere (no scientific
# notation).
GOOD = """\
simulator lang=spectre
parameters r_val=@@r_val@@ c_val=@@c_val@@ w_val=@@w_val@@ l_geo=@@l_geo@@
V1 (vin 0) vsource dc=0 mag=1
R1 (vin vout) resistor r=r_val
C1 (vout 0) capacitor c=c_val
Rlim (vin mid) res r=0.1
Rbig (mid vout) resistor r=1Meg
Cload (vout 0) cap c=1u
Lser (vin mid) inductor l=0.1p
Ltank (mid 0) ind l=10n
M1 (d g s b) nmos w=w_val l=l_geo
ac ac start=1k stop=1G dec=50
save vout
"""
GOOD_PARAMS = dict(SWEEP_PARAMS, w_val=["2u"], l_geo=["180n"])


def errors_of(text, **kw):
    return check_netlist_format(text, **kw)[0]


def warnings_of(text, **kw):
    return check_netlist_format(text, **kw)[1]


def test_in_range_passes():
    # one clean-run smoke over the full device spread: RCL ranges, multipliers,
    # geometry suffixes, the language declaration — all silent together
    errors, warnings = check_netlist_format(GOOD, parameters=GOOD_PARAMS)
    assert errors == [], errors
    assert warnings == [], warnings


def test_unit_helpers():
    # the frequency dialect: bare number = Hz, G/M/k suffixes, the Meg alias
    assert norm_freq("f1", "100k") == 100000
    assert norm_freq("f1", "10Meg") == 10000000
    assert norm_freq("f1", "10M") == 10000000
    assert norm_freq("f1", "2.5G") == 2500000000
    assert norm_freq("f1", 1e3) == 1000
    # geometry keeps the suffix (a bare number means metres); counts stay
    # positive integers
    assert norm_length_si("l", "1.5u") == "1.5u"
    assert norm_length_si("l", "60N") == "60n"
    assert norm_count("nf", 3) == 3
    for bad in (0, -1):
        try:
            norm_count("nf", bad)
            raise AssertionError("count must reject %r" % (bad,))
        except CheckError:
            pass


def test_rcl_ranges_override():
    t = "simulator lang=spectre\nL1 (a b) inductor l=0.5u\n"
    assert any(e.startswith("rcl:") for e in errors_of(t))
    widened = dict(IDEAL_RCL_RANGES, l=(1e-13, 1e-6))
    assert errors_of(t, rcl_ranges=widened) == []
    # multiplier ranges override the same way
    t2 = "simulator lang=spectre\nM1 (d g s b) nmos l=0.15u w=1u nf=200\n"
    assert any(e.startswith("mult:") for e in errors_of(t2))
    assert errors_of(t2, mult_ranges=dict(MULT_RANGES, nf=(1, 300))) == []


def test_non_rcl_instances_untouched():
    t = ("simulator lang=spectre\n"
         "XD (a b) sky13_fd_pr__nch2 w=2u l=180n\n"
         "X1 (a b) mysubckt r=5\n")
    assert errors_of(t) == [] and warnings_of(t) == []


def test_m_policy_include_exemption_nf_warn_mirrors():
    """Mirror guards for the python-local policy code: the m default-reject
    with its same-line // m-release release, the include-line @@ exemption,
    and the nf_warn kwarg override (the shared contract is owned by
    tests/precheck.test.mjs — these pin this library's own implementation)."""
    # m rejected by default; the release must ride the m= line itself
    t = "simulator lang=spectre\nR1 (a b) resistor r=1k m=2\n"
    assert any(e.startswith("mult:") and "m-release" in e for e in errors_of(t)), errors_of(t)
    t_rel = "simulator lang=spectre\nR1 (a b) resistor r=1k m=2 // m-release\n"
    assert errors_of(t_rel) == [], errors_of(t_rel)
    t_standalone = "// m-release\nsimulator lang=spectre\nR1 (a b) resistor r=1k m=2\n"
    assert any(e.startswith("mult:") for e in errors_of(t_standalone)), errors_of(t_standalone)
    # include statements carry @@ without a placement error, and an
    # include-only sweep is a clean run
    t_inc = 'simulator lang=spectre\ninclude "corner_@@corner@@.scs"\n'
    assert check_netlist_format(t_inc, parameters={"corner": ["tt"]}) == ([], [])
    # the nf warning threshold: the default warns, the kwarg overrides it
    t_nf = "simulator lang=spectre\nM1 (d g s b) nmos l=0.15u w=1u nf=64\n"
    assert any(w.startswith("mult:") and "64" in w for w in warnings_of(t_nf)), warnings_of(t_nf)
    assert warnings_of(t_nf, nf_warn=80) == [], warnings_of(t_nf, nf_warn=80)


def test_reserved_identifier_size_mirrors():
    """Mirror guards for the python-local name tables and gates: reserved-word
    collisions, name forms (escape ban), and the template size gates (the
    shared contract is owned by tests/precheck.test.mjs)."""
    # reserved: keyword instance name, reserved parameter declared, config key
    t = "simulator lang=spectre\nsave (a b) resistor r=1k\nparameters temp=27\n"
    errs = errors_of(t)
    assert any(e.startswith("naming:") and "'save'" in e for e in errs), errs
    assert any(e.startswith("naming:") and "'temp'" in e for e in errs), errs
    assert any(e.startswith("naming:") and "'time'" in e
               for e in errors_of("simulator lang=spectre\nR1 (a b) resistor r=1k\n",
                                  parameters={"time": [1]}))
    # forms: bang and integer nets legal, the backslash escape banned
    errs, warns = check_netlist_format(
        "simulator lang=spectre\nglobal vdd!\nR1 (vdd! 0) resistor r=1k\nR2 (07 7) resistor r=2k\n")
    assert errs == [] and warns == [], (errs, warns)
    t2 = "simulator lang=spectre\n\\2N2222 (a b) resistor r=1k\n"
    assert any(e.startswith("naming:") and "backslash" in e for e in errors_of(t2)), errors_of(t2)
    # size gates: ~11 KB warns with every family still running, past the cap
    # it is a structured input rejection
    big = "simulator lang=spectre\n" + "R1 (a b) resistor r=1k\n" * 500
    errs, warns = check_netlist_format(big)
    assert errs == [] and any("warning threshold" in w for w in warns), (errs, warns)
    huge = "simulator lang=spectre\n" + "R1 (a b) resistor r=1k\n" * 5000
    errs, warns = check_netlist_format(huge)
    assert any(e.startswith("input:") and "102400" in e for e in errs), errs
    assert errs == [e for e in errs if e.startswith("input:")], errs


def test_template_naming_family():
    """template*.scs family names pass silently.

    Only names outside the family warn; the exact template.scs requirement
    is the batch uploader's declared-vs-uploaded match.
    """
    def naming(name):
        _, warns = check_netlist_format(GOOD, parameters=GOOD_PARAMS, template_name=name)
        return [w for w in warns if w.startswith("naming:")]

    assert naming("template.scs") == []
    assert naming("template_thorough.scs") == []
    assert naming("some/dir/template_pss.scs") == []
    assert naming("net.scs"), "outside-family name must still warn"
    assert naming(None) == []


def main():
    test_in_range_passes()
    test_unit_helpers()
    test_rcl_ranges_override()
    test_non_rcl_instances_untouched()
    test_m_policy_include_exemption_nf_warn_mirrors()
    test_reserved_identifier_size_mirrors()
    test_template_naming_family()
    print("spectre checks tests ok")


if __name__ == "__main__":
    main()
