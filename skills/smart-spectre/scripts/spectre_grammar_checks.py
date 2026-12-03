# -*- coding: utf-8 -*-
"""Spectre netlist grammar checks — the executable companion of the skill's
``spectre-grammar.md`` page: the unit dialects and the reserved-word / name-form
tables in code, plus the format gates those tables belong to.

Auxiliary material, not a tool path: ``src/precheck.js`` is the authority a run
directory meets at submit time (the ``spectre_pre_check`` tool) and shares these
tables. This module exists so the grammar page's tables have one runnable form
and a project's optional ``gen_*.py`` assembly script can apply the same rules
before the netlist is written. Plain standard library, self-contained — it
imports nothing from the plugin's ``scripts/`` tree.

What it offers
--------------
Unit helpers (geometry and frequency dialects, plus counts):
- ``norm_length_si`` — geometry: the u/n suffix is REQUIRED and preserved
  ("1.5u", "60n"); a bare number means metres in Spectre (the unitless-value
  trap: a 6.0 ohm poly resistor becomes ~6 m long).
- ``norm_freq`` — bare number = Hz; ``10G`` / ``10Meg`` / ``100k`` accepted.
  ``m`` reads as mega here (frequencies have no milli use), unlike the R/C/L
  dialect below where case is significant.
- ``norm_count`` — non-negative integers only (bool does not count).
- ``fmt_num`` — the canonical number rendering; ``CheckError`` is the shared
  rejection type.
- ``parse_ideal_value`` — the ideal R/C/L literal dialect, case-sensitive
  exactly like Spectre (``m`` = 1e-3, ``M`` = 1e6, ``meg`` in any case = 1e6).
  Deliberately a different table from the frequency one.

Gate tables: ``IDEAL_RCL_RANGES``, ``MULT_RANGES``, ``NF_WARN``, the template
size gates, the merged official reserved-word tables (netlist keywords incl.
the prot/unprot abbreviations, the User-Guide keyword subset, constants, math
functions, reserved parameters, analogmodel, the known analysis and primitive
names) and the legal name forms (C identifier everywhere; net names
additionally a pure integer or a bang suffix; the backslash escape banned).

Checks
------
``check_netlist_format(text, parameters=None, template_name="template.scs",
rcl_ranges=None, mult_ranges=None, nf_warn=None)`` returns ``(errors,
warnings)``; message prefixes are ``format:`` / ``params:`` / ``rcl:`` /
``mult:`` / ``units:`` / ``naming:`` / ``input:``. ``format_report`` renders
them as a human-readable multi-line report.
- the netlist must declare ``simulator lang=spectre``;
- SPICE-only directives (.control/.endc/.end/.lib/.option/.include/.param) are
  rejected;
- no scientific notation anywhere on a code line — netlists use SI suffixes
  (1f, 100M, 200u) or plain decimals, never exponent form (no scale factor may
  hide in an exponent);
- subckt/ends counts pair;
- @@PARAM@@ placeholders live on the ``parameters`` statement and on
  ``include`` statements (the path/section text sweeps — dspf extracts, corner
  sections); @@temperature@@ on a simulatorOptions line stays the other
  exemption; anywhere else is an error — the circuit references parameters by
  name;
- every swept parameter needs its @@P@@ placeholder in the template, and every
  placeholder its config entry (the worker only substitutes config parameters);
  an undeclared @@temperature@@ is a WARNING — the worker fills the default
  27 degC, so a missing temperature never aborts the simulation;
- ideal resistor/capacitor/inductor instance values must sit inside the
  plausibility ranges (R 0.1..1M ohm, C 1f..1u farad, L 0.1p..10n henry,
  inclusive). Literals and name references are checked (a name resolves to the
  swept values plus the template's declared default); expressions at R/C/L
  value positions are REJECTED (the retired exemption let fF-scale scans slip
  an nF-tightened bound); the config-side prefix heuristic (C/R/L-initial
  names) covers parameters the circuit has not resolved precisely, with no
  expression exemption. ``m``/``M`` follow Spectre case sensitivity
  (m=1e-3, M=1e6);
- multiplier attributes: ``nf`` (device fingers) must be a positive integer
  inside the mult range, with a WARNING at or above the nf warning threshold
  (nf_warn, default 50); ``m`` (instance multiplier) is REJECTED by default —
  a ``// m-release`` comment on the m= line releases it, then the range gate
  applies;
- ``l|w|lr|wr|rl|rw`` swept name values must be u/n-suffixed strings, never
  bare numbers (Spectre reads a bare number as metres); literal bare geometry
  warns;
- reserved words and name forms: keyword / constant / math-function /
  reserved-parameter / analysis / primitive collisions on instance, subckt,
  model, net and parameter name slots are errors, as is every name form
  outside ``^[A-Za-z_][A-Za-z0-9_]*$`` (net names additionally a pure integer
  or a bang suffix) — the backslash escape is banned outright;
- template size gates: above 10 KB warn (move large definitions into included
  files), above 100 KB reject outright (split with include statements);
- the template name should be a ``template*.scs`` family name (warning).

Check parameters: ``<workspace>/.harnessams/check_params.json`` — the file the
HarnessAMS task sidebar's check view edits — supplies the rcl/mult tables, the
nf_warn threshold and the unit_check switch; the calling session's confirmed
table in ``sessions.json`` (``DSH_SESSION_ID``) merges per key on top. Discovery
walks up from the working directory (nearest ``.harnessams`` wins, 8 levels).
Every failure path is fail-open to the built-in defaults.
"""
import json
import math
import os
import re

# ---- check parameters (check_params.json) ----------------------------------
# Shape contract shared with the top-level plugin (HarnessAMS
# src/server/checkparams.js) and the pre-check engine (SmartAnaSim
# src/precheck.js): {"rcl": {"r": [lo, hi], "c": [...], "l": [...]},
# "mult": {"nf": [lo, hi], "m": [...]}, "nf_warn": int, "unit_check": bool}.
# Legacy bias_check / strict_includes keys are ignored on read.
CHECK_PARAMS_DEFAULTS = {
    "rcl": {"r": (0.1, 1e6), "c": (1e-15, 1e-6), "l": (1e-13, 1e-8)},
    "mult": {"nf": (1, 128), "m": (1, 1000)},
    "nf_warn": 50,
    "unit_check": True,
}

_CHECK_PARAMS_CACHE = {}


def _valid_rcl_pair(value):
    """One [lo, hi] pair from an untrusted source: finite, positive, ordered."""
    if (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    and math.isfinite(v) and v > 0 for v in value)
            and value[0] < value[1]):
        return (float(value[0]), float(value[1]))
    return None


def _valid_mult_pair(value):
    """One [lo, hi] multiplier pair: positive integers, ordered."""
    if (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) and v > 0
                    for v in value)
            and value[0] < value[1]):
        return (int(value[0]), int(value[1]))
    return None


def _valid_nf_warn(value):
    """The nf warning threshold: a positive integer (integral floats match the
    JS engine's Number.isInteger acceptance)."""
    if (isinstance(value, (int, float)) and not isinstance(value, bool)
            and float(value).is_integer() and value > 0):
        return int(value)
    return None


def default_check_params():
    """A fresh copy of the built-in defaults (rcl/mult pairs as tuples)."""
    return {
        "rcl": dict(CHECK_PARAMS_DEFAULTS["rcl"]),
        "mult": dict(CHECK_PARAMS_DEFAULTS["mult"]),
        "nf_warn": CHECK_PARAMS_DEFAULTS["nf_warn"],
        "unit_check": CHECK_PARAMS_DEFAULTS["unit_check"],
    }


def _merge_check_layer(params, raw):
    """One layer (project file or session table) merged over params, per key,
    fail-open. Unknown keys are ignored."""
    if not isinstance(raw, dict):
        return
    raw_rcl = raw.get("rcl")
    if isinstance(raw_rcl, dict):
        for kind in ("r", "c", "l"):
            pair = _valid_rcl_pair(raw_rcl.get(kind))
            if pair:
                params["rcl"][kind] = pair
    raw_mult = raw.get("mult")
    if isinstance(raw_mult, dict):
        for kind in ("nf", "m"):
            pair = _valid_mult_pair(raw_mult.get(kind))
            if pair:
                params["mult"][kind] = pair
    nf_warn = _valid_nf_warn(raw.get("nf_warn"))
    if nf_warn is not None:
        params["nf_warn"] = nf_warn
    if isinstance(raw.get("unit_check"), bool):
        params["unit_check"] = raw["unit_check"]


def _read_project_params(cand):
    """Project layer: .harnessams/check_params.json merged over defaults (cached)."""
    cached = _CHECK_PARAMS_CACHE.get(cand)
    if cached is not None:
        return cached
    params = default_check_params()
    try:
        with open(cand, encoding="utf-8-sig") as f:
            raw = json.load(f)
        _merge_check_layer(params, raw)
    except (OSError, ValueError):
        pass
    _CHECK_PARAMS_CACHE[cand] = params
    return params


def _apply_session_params(sessions_path, session_id, params):
    """Session layer: the calling session's confirmed table (sessions.json,
    {sessions: {<sid>: {check_params: ...}}}) merged per-key over the project
    layer. Fail-open: a missing/corrupt file or a session without its own table
    leaves the project layer untouched."""
    cache_key = (sessions_path, session_id)
    cached = _CHECK_PARAMS_CACHE.get(cache_key)
    if cached is not None:
        return cached
    out = {"rcl": dict(params["rcl"]), "mult": dict(params["mult"]),
           "nf_warn": params["nf_warn"], "unit_check": params["unit_check"]}
    try:
        with open(sessions_path, encoding="utf-8-sig") as f:
            raw = json.load(f)
        sessions = raw.get("sessions") if isinstance(raw, dict) else None
        entry = sessions.get(session_id) if isinstance(sessions, dict) else None
        sess = entry.get("check_params") if isinstance(entry, dict) else None
        _merge_check_layer(out, sess)
    except (OSError, ValueError):
        pass
    _CHECK_PARAMS_CACHE[cache_key] = out
    return out


def read_check_params(start_dir):
    """Effective check parameters for the workspace tree above start_dir
    (fail-open). Resolution chain:

        built-in defaults  <-  .harnessams/check_params.json (project layer)
                           <-  the CALLING session's confirmed table in
                               .harnessams/sessions.json (session layer, only
                               when the DSH_SESSION_ID env var names a session
                               with its own table)

    Walks up from start_dir (nearest wins, max 8 levels) looking for a
    .harnessams store — this matches both placement conventions: the DSH
    workspace root (the parent of harnessams-workspace/) and a bare
    harnessams-workspace checkout. Values merge per-key, so a missing or
    corrupted file can never break an assembly run. Cached per resolved file
    path (+ session id for the top layer).
    """
    session_id = os.environ.get("DSH_SESSION_ID") or None
    d = os.path.abspath(start_dir)
    for _ in range(8):
        for cand_dir in (d, os.path.join(d, "harnessams-workspace")):
            store = os.path.join(cand_dir, ".harnessams")
            if not os.path.isdir(store):
                continue
            params = _read_project_params(os.path.join(store, "check_params.json"))
            if session_id:
                sessions_path = os.path.join(store, "sessions.json")
                if os.path.isfile(sessions_path):
                    params = _apply_session_params(sessions_path, session_id, params)
            return params
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return default_check_params()


def clear_check_params_cache():
    """Drop the resolved-parameter cache (a long-lived process that rewrites
    check_params.json, and the test suite, need the next read to hit disk)."""
    _CHECK_PARAMS_CACHE.clear()


def _check_params():
    """Effective check parameters for the working directory (fail-open)."""
    try:
        return read_check_params(os.getcwd())
    except OSError:
        return {}


# ---- numbers and units -----------------------------------------------------

class CheckError(ValueError):
    """Assembly-layer rejection; the message is a user-facing description."""


# Frequency suffixes: bare number = Hz, these multiply. The lookup upper-cases
# the suffix, so 'g'/'m'/'k' ride along ('M' = mega — a frequency has no milli
# meaning; 'meg' is the explicit alias). The R/C/L table below is the opposite
# dialect: there m/M is case-significant and m really is milli.
_FREQ_SUFFIX = {"G": 1e9, "M": 1e6, "K": 1e3, "k": 1e3, "meg": 1e6}


def _unit_check_enabled():
    try:
        return bool(_check_params().get("unit_check", True))
    except Exception:
        return True


def _finite_float(text):
    """float(text) when it parses to a finite number, else None."""
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def norm_length_si(name, value, positive=True):
    """spectre length normalization: the u/n suffix is required and preserved.

    Returns a canonical suffixed string ("1.5u", "60n"). A bare number/string is
    rejected on purpose: Spectre would read it as metres. Workspace switch:
    unit_check=false (check_params.json) turns that rejection off — a bare
    number then passes through as the base-unit (metre) float.
    """
    m = None
    if isinstance(value, str):
        m = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*([un])", value.strip(), re.I)
    if m:
        num = float(m.group(1))
        out = fmt_num(num)
        # positivity is judged AFTER fmt_num: fmt_num collapses (0, 1e-12)
        # positives to 0, and a value that EMITS as 0 is a short, not the
        # positive length the caller asked for
        if positive and out <= 0:
            raise CheckError("%s: length must be positive, got %r" % (name, value))
        return "%s%s" % (out, m.group(2).lower())
    if not _unit_check_enabled():
        num = _finite_float(value)
        if num is not None:
            if positive and num <= 0:
                raise CheckError("%s: length must be positive, got %r" % (name, value))
            return num
    raise CheckError("%s: spectre length must be a u/n-suffixed string "
                     "(e.g. '1.5u'/'60n'), got %r" % (name, value))


def norm_freq(name, value, positive=True):
    """Frequency normalization: bare number = Hz; '10G' = 1e10; '10Meg'/'10M' = 1e7;
    '100k' = 1e5. Returns Hz."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise CheckError("%s: frequency must be a number or a G/M/k-suffixed string, got %r"
                         % (name, value))
    if isinstance(value, (int, float)):
        hz = float(value)
        src = repr(value)
    else:
        text = value.strip()
        if re.fullmatch(r"[+-]?[0-9]*\.?[0-9]+([eE][+-]?[0-9]+)?", text):
            hz = float(text)                      # bare numeric string = Hz
        else:
            m = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*(meg|[gmk])", text, re.I)
            if m:
                suf = m.group(2)
                factor = _FREQ_SUFFIX["meg"] if suf.lower() == "meg" else _FREQ_SUFFIX[suf.upper()]
                hz = float(m.group(1)) * factor
            elif not _unit_check_enabled() and _finite_float(text) is not None:
                # unit checks off: any float-parseable text is taken at face
                # value (Hz) instead of enforcing the suffix whitelist
                hz = float(text)
            else:
                raise CheckError("%s: frequency accepts only a bare number (Hz) or a G/M/k suffix "
                                 "(e.g. '10G'/'10Meg'), got %r" % (name, value))
        src = text
    if positive:
        out_hz = fmt_num(hz)
        # judged AFTER fmt_num for the same sub-1e-12 collapse reason as
        # norm_length_si: an emitted 0 Hz is not a positive frequency
        if out_hz <= 0:
            raise CheckError("%s: frequency must be positive, got %s" % (name, src))
        return out_hz
    return fmt_num(hz)


def norm_count(name, value, minimum=1):
    """Count parameters (nf etc.): integers >= minimum, default >= 1 (bool does
    not count as an integer here)."""
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        else:
            raise CheckError("%s: count must be an integer, got %r" % (name, value))
    if value < minimum:
        raise CheckError("%s: count must be >= %s, got %s" % (name, minimum, value))
    return int(value)


def fmt_num(x):
    """Number formatting: integers drop the .0; floats keep enough significant digits."""
    if abs(x - round(x)) < 1e-12 and abs(x) < 1e15:
        return int(round(x))
    return float("%.10g" % x)


# ---- gate tables -----------------------------------------------------------

_LENGTH_ATTRS = {"l", "w", "lr", "wr", "rl", "rw"}
_SPICE_DIRECTIVES = (".control", ".endc", ".end", ".lib", ".option",
                     ".include", ".param", ".model", ".tran", ".ac", ".dc")
_PLACEHOLDER = re.compile(r"@@(\w+)(?::[^@]*)?@@")
_PARAMETERS_STMT = re.compile(r"^parameters\s+(.+)$", re.I)
_SIMOPTS_STMT = re.compile(r"^simulatorOptions\b", re.I)
_PARAM_ASSIGN = re.compile(r"(\w+)\s*=\s*([^\s]+)")
# Ideal R/C/L instances: device name (case-insensitive) -> canonical value kind.
_RCL_DEVICE = {"resistor": "r", "res": "r", "capacitor": "c", "cap": "c",
               "inductor": "l", "ind": "l"}
# Ideal plausibility ranges (inclusive) for generated netlists: 0.1 ohm..1M ohm,
# 1 fF..1 uF, 0.1 pH..10 nH. Override via check_netlist_format(rcl_ranges=...);
# derived from CHECK_PARAMS_DEFAULTS — the single python-side copy of the table
# (the JS engine mirrors it in src/precheck.js).
IDEAL_RCL_RANGES = {
    "r": tuple(CHECK_PARAMS_DEFAULTS["rcl"]["r"]),
    "c": tuple(CHECK_PARAMS_DEFAULTS["rcl"]["c"]),
    "l": tuple(CHECK_PARAMS_DEFAULTS["rcl"]["l"]),
}
# Multiplier plausibility ranges (inclusive): device fingers and the instance
# multiplier are counts. Override via check_netlist_format(mult_ranges=...);
# the same defaults table (mult rows).
MULT_RANGES = {
    "nf": tuple(CHECK_PARAMS_DEFAULTS["mult"]["nf"]),
    "m": tuple(CHECK_PARAMS_DEFAULTS["mult"]["m"]),
}
# The nf warning threshold (a count at or above it warns). Override via
# check_netlist_format(nf_warn=...); the same defaults table.
NF_WARN = CHECK_PARAMS_DEFAULTS["nf_warn"]
# m-usage probe and the release comment for the default-rejected m policy
# (mirrors src/precheck.js: the token must sit in a // comment on the SAME
# line as the m= usage; whole-line comments are dropped before this runs).
_M_USAGE = re.compile(r"\bm\s*=")
_M_RELEASE = re.compile(r"//.*\bm-release\b")
# Template size gates (mirrors src/precheck.js): a hand-written template*.scs
# is typically a few KB — past the warn line large definitions belong in their
# own included files, past the hard cap the file is almost certainly a
# generated or flattened netlist mounted in the netlist_template slot.
TEMPLATE_WARN_BYTES = 10 * 1024
TEMPLATE_MAX_BYTES = 100 * 1024
# Reserved-word tables, the merged official lists (mirrors src/precheck.js):
# Reference netlist keywords (39 plus the prot/unprot abbreviations, both
# cases), the User-Guide keyword subset that extends to net/parameter names
# (39 minus the seven net-legal words), constants, math functions, the
# reserved parameters (must not be declared), analogmodel, and the
# avoid-surface approximations. Membership is case-sensitive ("case
# specified").
_KEYWORDS = frozenset((
    "altergroup", "correlate", "else", "end", "ends", "export", "for",
    "function", "global", "ic", "if", "in", "input", "inline", "invisible",
    "library", "local", "march", "model", "nodeset", "out", "output",
    "parameters", "paramset", "plot", "print", "protect", "pwr", "real",
    "return", "save", "sens", "statistics", "subckt", "to", "truncate",
    "unprotect", "vary", "visible", "prot", "PROT", "unprot", "UNPROT"))
_UG_KEYWORDS = frozenset((
    "altergroup", "correlate", "else", "end", "ends", "export", "for",
    "function", "global", "ic", "if", "inline", "library", "local", "march",
    "model", "nodeset", "parameters", "paramset", "plot", "print", "protect",
    "pwr", "real", "return", "save", "sens", "statistics", "subckt", "to",
    "truncate", "vary", "visible"))
_CONSTANTS = frozenset((
    "M_1_PI", "M_2_PI", "M_2_SQRTPI", "M_DEGPERRAD", "M_E", "M_LN10",
    "M_LN2", "M_LOG10E", "M_LOG2E", "M_PI", "M_PI_2", "M_PI_4", "M_SQRT1_2",
    "M_SQRT2", "M_TWO_PI", "P_C", "P_CELSIUS0", "P_EPS0", "P_H", "P_K",
    "P_Q", "P_U0"))
_MATH_FUNCS = frozenset((
    "abs", "acos", "acosh", "asin", "asinh", "atan", "atan2", "atanh", "ceil",
    "cos", "cosh", "exp", "floor", "hypot", "int", "log", "log10", "max",
    "min", "pow", "sin", "sinh", "sqrt", "tan", "tanh"))
_RESERVED_PARAMS = frozenset(("temp", "tnom", "scale", "scalem", "freq", "time"))
_ANALYSIS_NAMES = frozenset(("ac", "dc", "sp", "tran", "pss", "sweeppss",
                             "noise", "stb", "xf", "fourier", "envlp"))
_PRIMITIVE_NAMES = frozenset(("resistor", "res", "capacitor", "cap", "inductor",
                              "ind", "vsource", "isource", "port", "bsource",
                              "tline", "nmos", "pmos"))
# Position-specific ban sets — every collision is an ERROR (no warning tier):
# `m` is owned by the multiplier gate (already stricter than the official
# implicit-parameter rule).
_NAME_BAN = frozenset(_KEYWORDS | _CONSTANTS | _MATH_FUNCS | _ANALYSIS_NAMES
                      | _PRIMITIVE_NAMES | {"analogmodel"})
_NET_BAN = frozenset(_CONSTANTS | _MATH_FUNCS | _UG_KEYWORDS)
_PARAM_BAN = frozenset(_RESERVED_PARAMS | _CONSTANTS | _MATH_FUNCS
                       | _UG_KEYWORDS | {"analogmodel"})
# Name-slot extraction shapes: any parenthesized net list after the head marks
# a device instance (statements never carry one after subckt is handled
# first); analysis lines (ac ac start=... / sp sp ports=[...]) have none.
_INSTANCE_SHAPE = re.compile(r"^(\S+)\s*\(([^)]*)\)")
_SUBCKT_DEF = re.compile(r"^(?:inline\s+)?subckt\s+(\S+)\s*\(([^)]*)\)", re.I)
_MODEL_STMT = re.compile(r"^model\s+(\S+)", re.I)
_GLOBAL_STMT = re.compile(r"^global\s+(.+)$", re.I)
# Legal unescaped name forms: a strict C identifier everywhere; net names
# additionally a pure integer or a bang suffix. The backslash escape (the
# official legacy compatibility back door) is banned outright.
_IDENT_FORM = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_INT_NET_FORM = re.compile(r"^[0-9]+$")
_BANG_NET_FORM = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*!$")
_IDEAL_RCL_RANGE_TEXT = {"r": "0.1..1M ohm", "c": "1f..1u farad", "l": "0.1p..10n henry"}
_RCL_UNIT = {"r": "ohm", "c": "farad", "l": "henry"}
_RCL_INSTANCE = re.compile(r"^\s*(\w+)\s*\(([^)]*)\)\s*([A-Za-z_]\w*)\s+(.*)$")
_RCL_ATTR_VALUE = re.compile(r"\b([rcl])\s*=\s*([^\s]+)")
_MULT_ATTR_VALUE = re.compile(r"\b(nf|m)\s*=\s*([^\s]+)")
_RCL_NUMBER = re.compile(r"([+-]?[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?)([a-zA-Z]*)")
# Spectre suffixes are case-sensitive only for M (mega) vs m (milli); the rest
# pair upper/lower. 'meg' (any case) is tolerated as an alias for M.
_RCL_SUFFIX = {"T": 1e12, "G": 1e9, "M": 1e6, "K": 1e3, "k": 1e3, "m": 1e-3,
               "U": 1e-6, "u": 1e-6, "N": 1e-9, "n": 1e-9, "P": 1e-12,
               "p": 1e-12, "F": 1e-15, "f": 1e-15}
# Literal geometry without a unit suffix (the metres trap). The lookahead
# class includes '.' — without it the engine backtracks the number
# ('l=0.15u' would match as 'l=0' with '.' passing the lookahead).
_LITERAL_LENGTH = re.compile(r"\b(l|w|lr|wr|rl|rw)\s*=\s*"
                             r"([0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?)"
                             r"(?![0-9a-zA-Z_.])")
_GEOM_NAME_REF = re.compile(r"\b(l|w|lr|wr|rl|rw)\s*=\s*([A-Za-z_]\w*)\b", re.I)
# Scientific notation anywhere on a code line (comments already stripped):
# number-shaped only — the lookbehind keeps identifier tails (a net named
# 'n1e5') out of the match, so '1e-15', '2.5e-4' and '1e+03' all flag.
_SCI_NOTATION = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?[eE][+-]?\d+")


# ---- value parsing ---------------------------------------------------------

def parse_ideal_value(text):
    """Parse an ideal R/C/L netlist value ('1k', '2.5u', '0.1', '1Meg') into the
    base unit (ohm/farad/henry). A bare number is the base unit — unlike geometry
    lengths there is no metres trap for ideal devices. Returns None when ``text``
    is not a plain literal (name, expression or unknown suffix), so the caller
    can skip it instead of guessing."""
    token = text.strip().rstrip(",;")
    m = _RCL_NUMBER.fullmatch(token)
    if not m:
        return None
    suffix = m.group(2)
    if not suffix:
        return float(m.group(1))
    if suffix.lower() == "meg":
        factor = 1e6
    else:
        factor = _RCL_SUFFIX.get(suffix)
        if factor is None:
            return None
    return float(m.group(1)) * factor


def _ideal_number(value):
    """Base-unit number for a sweep-config value: strings parse as SI literals,
    numbers are taken as-is (bare = base unit); bool/other types are uncheckable."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        return parse_ideal_value(value)
    return None


def _range_text(kind, lo, hi):
    if (lo, hi) == IDEAL_RCL_RANGES[kind]:
        return _IDEAL_RCL_RANGE_TEXT[kind]
    return "%g..%g %s" % (lo, hi, _RCL_UNIT[kind])


def _parse_count(value):
    """Integer count from a numeric or numeric-string value, else None — the
    value forms a multiplier position accepts."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        return int(value.strip())
    return None


def _mult_violation(value, lo, hi):
    """Why a multiplier value is bad, or None when it is a count in range."""
    num = _parse_count(value)
    if num is None:
        return "is not a positive integer (multipliers are counts)"
    if not lo <= num <= hi:
        return "outside the multiplier range %d..%d" % (lo, hi)
    return None


# ---- name slots ------------------------------------------------------------

def _collect_names(code):
    """Every name-bearing slot as (kind, line, name) tuples — kinds: instance,
    subckt, model, param, net. Extraction runs on the pre-comment body of each
    code line (inline // tails stay in the line and their tokens must never
    masquerade as names). The instance master slot is deliberately not
    extracted: it names an external library object, not a hand-written name."""
    out = []
    for n, s in code:
        body = s.split("//")[0]
        sm = _SUBCKT_DEF.match(body)
        if sm:
            out.append(("subckt", n, sm.group(1)))
            out.extend(("net", n, net) for net in sm.group(2).split())
            continue
        im = _INSTANCE_SHAPE.match(body)
        if im:
            out.append(("instance", n, im.group(1)))
            out.extend(("net", n, net) for net in im.group(2).split())
            continue
        mm = _MODEL_STMT.match(body)
        if mm:
            out.append(("model", n, mm.group(1)))
            continue
        pm = _PARAMETERS_STMT.match(body)
        if pm:
            for tok in pm.group(1).split():
                eq = tok.find("=")
                if eq > 0:
                    out.append(("param", n, tok[:eq]))
            continue
        gm = _GLOBAL_STMT.match(body)
        if gm:
            out.extend(("net", n, net) for net in gm.group(1).split())
    return out


def _describe_reserved(name):
    """Which official list a banned name comes from (message detail)."""
    if name in _RESERVED_PARAMS:
        return "a reserved parameter (must not be declared)"
    if name in _KEYWORDS or name in _UG_KEYWORDS:
        return "a Spectre netlist keyword"
    if name in _CONSTANTS:
        return "a built-in math/physics constant"
    if name in _MATH_FUNCS:
        return "a built-in math function"
    if name in _ANALYSIS_NAMES:
        return "an analysis name"
    if name in _PRIMITIVE_NAMES:
        return "a built-in primitive name"
    return "reserved (analogmodel)"


# Message slot labels (reserved words use "parameter" for param slots,
# identifiers use "parameter name" — the two message shapes differ).
_SLOT_TEXT = {"instance": "instance name", "subckt": "subckt name",
              "model": "model name", "net": "net name", "param": "parameter"}
_IDENT_SLOT_TEXT = {"instance": "instance name", "subckt": "subckt name",
                    "model": "model name", "net": "net name",
                    "param": "parameter name"}


def _check_reserved_words(code, parameters):
    """Reserved-word collisions on name slots and swept-config keys — every
    collision is an error, no tiers."""
    errors = []
    for kind, n, name in _collect_names(code):
        ban = _NET_BAN if kind == "net" else _PARAM_BAN if kind == "param" else _NAME_BAN
        if name in ban:
            errors.append("naming: %s '%s' (line %d) is %s — rename it"
                          % (_SLOT_TEXT[kind], name, n, _describe_reserved(name)))
    if parameters is not None:
        for name in parameters:
            if name in _PARAM_BAN:
                errors.append("naming: swept parameter '%s' is %s — rename it"
                              % (name, _describe_reserved(name)))
    return errors


def _check_identifiers(code):
    """Name-form errors: strict C identifiers everywhere, integer and bang
    forms on net names only, the backslash escape banned outright."""
    errors = []
    for kind, n, name in _collect_names(code):
        if _IDENT_FORM.fullmatch(name):
            continue
        if kind == "net" and (_INT_NET_FORM.fullmatch(name)
                              or _BANG_NET_FORM.fullmatch(name)):
            continue
        if name.startswith("\\"):
            errors.append("naming: %s '%s' (line %d) uses the backslash escape — "
                          "a legacy compatibility back door, not allowed here; "
                          "rename it" % (_IDENT_SLOT_TEXT[kind], name, n))
            continue
        if kind != "net" and name[0].isdigit():
            errors.append("naming: %s '%s' (line %d) must begin with a letter or "
                          "underscore (node names may be integers) — rename it"
                          % (_IDENT_SLOT_TEXT[kind], name, n))
            continue
        errors.append("naming: %s '%s' (line %d) has an illegal form — only "
                      "letters, digits and underscores fit a name (net names may "
                      "add a bang suffix); rename it"
                      % (_IDENT_SLOT_TEXT[kind], name, n))
    return errors


# ---- the check -------------------------------------------------------------

def check_netlist_format(text, parameters=None, template_name="template.scs",
                         rcl_ranges=None, mult_ranges=None, nf_warn=None):
    """Return (errors, warnings) for a Spectre netlist template.

    parameters: the sweep_config.parameters mapping (optional; when given it is
    used for the placeholder-presence and value checks).
    rcl_ranges / mult_ranges / nf_warn: explicit overrides for the ideal R/C/L
    ranges, the nf/m ranges and the nf warning threshold (default: the
    check_params.json tables, falling back to the built-in constants; ranges
    as kind -> (low, high) in the base unit).
    """
    errors = []
    warnings = []
    cfg = _check_params()
    unit_check = bool(cfg.get("unit_check", True))
    code = [(i + 1, s.strip()) for i, s in enumerate(text.splitlines())
            if s.strip() and not s.strip().startswith("//")]
    # Size gates: past the hard cap the text is almost certainly a generated
    # or flattened netlist mounted in the netlist_template slot — reject it
    # before the regex passes see it.
    if len(text) > TEMPLATE_MAX_BYTES:
        errors.append("input: template %s is %d bytes, over the %d-byte pre-check "
                      "limit — split the netlist with include statements (a "
                      "hand-written template*.scs is typically a few KB)"
                      % (template_name, len(text), TEMPLATE_MAX_BYTES))
        return errors, warnings
    if len(text) > TEMPLATE_WARN_BYTES:
        warnings.append("format: template is %d bytes, above the %d-byte warning "
                        "threshold — move large circuit definitions into separate "
                        "files and include them" % (len(text), TEMPLATE_WARN_BYTES))

    if not any(re.match(r"^simulator\s+lang\s*=\s*spectre\b", s, re.I) for _, s in code):
        errors.append("format: missing 'simulator lang=spectre' declaration")

    for n, s in code:
        low = s.lower()
        for directive in _SPICE_DIRECTIVES:
            if low == directive or low.startswith(directive + " "):
                errors.append("format: SPICE-only directive %r is not valid in a Spectre "
                              "netlist (line %d)" % (directive, n))
                break

    # Scientific notation is banned in netlists: every number is a plain decimal
    # or carries an explicit SI suffix, so no scale factor can hide in an
    # exponent form (the retired c=(cpf*1e-15) idiom).
    for n, s in code:
        m = _SCI_NOTATION.search(s)
        if m:
            errors.append("format: scientific notation %r at line %d — netlists use SI "
                          "suffixes (1f, 100M, 200u) or plain decimals, never exponent form"
                          % (m.group(0), n))

    n_sub = sum(1 for _, s in code if re.match(r"^(inline\s+)?subckt\b", s, re.I))
    n_ends = sum(1 for _, s in code if re.match(r"^ends\b", s, re.I))
    if n_sub != n_ends:
        errors.append("format: subckt(%d) and ends(%d) counts do not pair" % (n_sub, n_ends))

    # @@ placement: placeholders live on the parameters statement; two
    # exemptions — @@temperature@@ on a simulatorOptions line (spectre does not
    # reliably take a parameter reference there) and include statements, whose
    # path/section text sweeps (the worker substitutes text-wide, so the
    # placeholder resolves there exactly like a parameters-line one).
    for n, s in code:
        if "@@" not in s:
            continue
        names = _PLACEHOLDER.findall(s)
        if re.match(r"^parameters\b", s, re.I):
            continue
        if re.match(r"^include\b", s, re.I):
            continue
        if _SIMOPTS_STMT.match(s):
            bad = [x for x in names if x != "temperature"]
            if bad:
                errors.append("format: @@%s@@ outside the parameters statement (line %d) "
                              "— only @@temperature@@ is allowed on a simulatorOptions line"
                              % (bad[0], n))
            continue
        errors.append("format: %s placeholder outside the parameters statement (line %d) "
                      "— the circuit must reference parameters by name"
                      % (", ".join("@@%s@@" % x for x in names), n))

    # sweep-parameter presence: @@P@@ <-> config entry, both directions (the
    # worker only substitutes config parameters; anything else reaches spectre
    # as literal text).
    used = set()
    # Include-line placeholders resolve through the same text-wide substitution
    # (the swept string lands in the include path or the section= value).
    include_used = set()
    for _, s in code:
        names = _PLACEHOLDER.findall(s)
        used.update(names)
        if re.match(r"^include\b", s, re.I):
            include_used.update(names)
    if parameters is not None:
        declared = set(parameters.keys())
        # Temperature is the one placeholder that may stay undeclared: the
        # sweep worker fills the default 27 degC (warn, never block).
        missing = sorted(name for name in used - declared if name != "temperature")
        if missing:
            errors.append("params: template placeholders not declared in "
                          "sweep_config.parameters: %s" % ", ".join(missing))
        if "temperature" in used and "temperature" not in declared:
            warnings.append("params: @@temperature@@ is not declared in "
                            "sweep_config.parameters — the worker fills the "
                            "default 27 (degC)")
        absent = sorted(declared - used)
        if absent:
            errors.append("params: swept parameters without a @@P@@ placeholder in "
                          "the template: %s — the sweep cannot vary them" % ", ".join(absent))
        # A sweep that only varies include text needs no parameters statement:
        # include-line placeholders take effect through substitution, so the
        # no-statement note fires only for parameters nothing else covers.
        if (declared and not any(re.match(r"^parameters\b", s, re.I) for _, s in code)
                and any(name not in include_used for name in declared)):
            warnings.append("format: no 'parameters' statement found although the sweep "
                            "declares parameters")
        circuit = "\n".join(s for _, s in code if not re.match(r"^parameters\b", s, re.I))
        for name in sorted(declared):
            if not re.search(r"\b%s\b" % re.escape(name), circuit):
                warnings.append("params: swept parameter %s is never referenced by the "
                                "circuit" % name)
    elif used:
        errors.append("params: the template carries @@P@@ placeholders but no sweep "
                      "parameters were given")

    # template-level 'parameters' statement (name -> literal default), used to
    # resolve parameter references in ideal R/C/L and multiplier values (last
    # statement wins)
    template_params = {}
    for _, s in code:
        pm = _PARAMETERS_STMT.match(s)
        if pm:
            for am in _PARAM_ASSIGN.finditer(pm.group(1)):
                template_params[am.group(1)] = am.group(2)

    # Names already checked precisely at an ideal-RCL value position — the
    # prefix heuristic below skips them to avoid duplicate findings.
    resolved_names = set()
    geom_checked = set()
    mult_checked = set()

    def _values_for(name):
        if parameters is not None and name in parameters:
            v = parameters[name]
            return v if isinstance(v, (list, tuple)) else [v]
        if name in template_params:
            return [template_params[name]]
        return []

    ranges = rcl_ranges if rcl_ranges is not None else (cfg.get("rcl") or IDEAL_RCL_RANGES)
    mults = mult_ranges if mult_ranges is not None else (cfg.get("mult") or MULT_RANGES)
    warn_nf = nf_warn if nf_warn is not None else cfg.get("nf_warn", NF_WARN)

    # m is rejected by default: any m= usage — instance line, parameters
    # statement, literal / name / expression — errors unless that same line
    # carries a // m-release comment. Writing m= without an error is not
    # results scaling by m: only primitives and subckt instances scale,
    # Verilog-A/CMI models ignore the reserved name, and sources/tline leave
    # it meaningless — hence the explicit per-line release. The range gates
    # below still run on released lines.
    for n, s in code:
        if not _M_USAGE.search(s):
            continue
        if _M_RELEASE.search(s):
            continue
        errors.append("mult: line %d uses m= — the instance multiplier is rejected by "
                      "default (only primitives and subckt instances scale; Verilog-A/CMI "
                      "models ignore it); verify the semantics and add a // m-release "
                      "comment on that line (the %d..%d range gate then applies)"
                      % (n, mults["m"][0], mults["m"][1]))

    for n, s in code:
        if re.match(r"^parameters\b", s, re.I):
            continue
        im = _RCL_INSTANCE.match(s)
        if not im:
            continue
        kind = _RCL_DEVICE.get(im.group(3).lower())
        if kind is not None:
            # ideal resistor/capacitor/inductor: value range gate (inclusive
            # bounds). Literals and name references (swept values plus the
            # declared default) are handled; anything else — an expression —
            # is REJECTED (the scale cannot be verified). The range text
            # follows the ACTIVE range so the message always matches what was
            # enforced.
            lo, hi = ranges[kind]
            range_text = _range_text(kind, lo, hi)
            for am in _RCL_ATTR_VALUE.finditer(s):
                attr, token = am.group(1), am.group(2).rstrip(",;")
                if attr != kind:
                    continue
                if token.startswith("@@"):
                    continue  # the placement pass above reports it
                num = parse_ideal_value(token)
                if num is not None:
                    # 0 is the legal degenerate element (r=0/l=0 short, c=0
                    # open — the r=0 ruling extended to every kind); the range
                    # applies above it
                    if num != 0 and not lo <= num <= hi:
                        errors.append("rcl: %s (%s) %s=%s (%g %s) outside the ideal range %s"
                                      % (im.group(1), im.group(3), attr, token, num,
                                         _RCL_UNIT[kind], range_text))
                    continue
                if re.fullmatch(r"[A-Za-z_]\w*", token):
                    resolved_names.add(token)
                    if token not in template_params:
                        errors.append("params: %s (%s) %s=%s references a parameter with "
                                      "no 'parameters' declaration"
                                      % (im.group(1), im.group(3), attr, token))
                        continue
                    for value in _values_for(token):
                        num = _ideal_number(value)
                        if num is not None and num != 0 and not lo <= num <= hi:
                            errors.append("rcl: %s (%s) %s=%s value %r outside the ideal "
                                          "range %s" % (im.group(1), im.group(3), attr,
                                                        token, value, range_text))
                    continue
                errors.append("rcl: %s (%s) %s=%s — expressions are not allowed at ideal "
                              "R/C/L value positions; use %s=<param> with suffixed sweep "
                              "values" % (im.group(1), im.group(3), attr, token, attr))
        else:
            # geometry on non-ideal-RCL lines: the metres trap. A bare number
            # means metres (warning); a swept name must carry u/n suffixes
            # (error) — the whole pass is gated by the unit_check switch.
            if unit_check:
                if _LITERAL_LENGTH.search(s):
                    warnings.append("units: literal geometry value without a unit suffix "
                                    "in %r (Spectre reads it as metres)" % s[:120])
                if parameters is not None:
                    for am in _GEOM_NAME_REF.finditer(s):
                        geom_checked.add(am.group(2))
                        vals = parameters.get(am.group(2))
                        if not isinstance(vals, (list, tuple)):
                            continue
                        for value in vals:
                            if not isinstance(value, str) or not re.fullmatch(
                                    r"[0-9]*\.?[0-9]+\s*[un]", value.strip(), re.I):
                                errors.append("units: %s=%s swept value %r must be a "
                                              "u/n-suffixed string (e.g. '1.5u'); a bare "
                                              "number means metres in Spectre"
                                              % (am.group(1).lower(), am.group(2), value))
                                break
        # multiplier gates (nf/m) apply to every instance line, ideal RCL
        # included; expressions are skipped (unknown scale).
        for am in _MULT_ATTR_VALUE.finditer(s):
            attr, token = am.group(1), am.group(2).rstrip(",;")
            lo, hi = mults[attr]
            if re.fullmatch(r"[0-9]+", token):
                if not lo <= int(token) <= hi:
                    errors.append("mult: %s %s=%s outside the multiplier range %d..%d"
                                  % (im.group(1), attr, token, lo, hi))
                if attr == "nf" and int(token) >= warn_nf:
                    warnings.append("mult: %s nf=%s is at or above the nf warning threshold "
                                    "%d — large finger counts are unusual; verify the device "
                                    "(threshold: check_params nf_warn)"
                                    % (im.group(1), token, warn_nf))
                continue
            if re.fullmatch(r"[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?", token):
                errors.append("mult: %s %s=%s is not a positive integer (multipliers are "
                              "counts)" % (im.group(1), attr, token))
                continue
            if re.fullmatch(r"[A-Za-z_]\w*", token):
                if token not in template_params:
                    errors.append("params: %s %s=%s references a parameter with no "
                                  "'parameters' declaration" % (im.group(1), attr, token))
                    continue
                mult_checked.add(token)
                for value in _values_for(token):
                    bad = _mult_violation(value, lo, hi)
                    if bad:
                        errors.append("mult: %s=%s value %r %s" % (attr, token, value, bad))
                    if attr == "nf":
                        count = _parse_count(value)
                        if count is not None and count >= warn_nf:
                            warnings.append("mult: nf=%s value %r is at or above the nf "
                                            "warning threshold %d — large finger counts are "
                                            "unusual; verify the device (threshold: "
                                            "check_params nf_warn)"
                                            % (token, value, warn_nf))

    if parameters is not None:
        # exact-name config parameters nf / m
        for attr in ("nf", "m"):
            vals = parameters.get(attr)
            if vals is None or attr in mult_checked:
                continue
            lo, hi = mults[attr]
            for value in (vals if isinstance(vals, (list, tuple)) else [vals]):
                bad = _mult_violation(value, lo, hi)
                if bad:
                    errors.append("mult: swept parameter %s value %r %s" % (attr, value, bad))
                if attr == "nf":
                    count = _parse_count(value)
                    if count is not None and count >= warn_nf:
                        warnings.append("mult: swept parameter nf value %r is at or above "
                                        "the nf warning threshold %d — large finger counts "
                                        "are unusual; verify the device (threshold: "
                                        "check_params nf_warn)" % (value, warn_nf))
        # prefix heuristic (the "find the C-prefixed parameter and check it as
        # a capacitor" net): applies to parameters the netlist has NOT resolved
        # precisely at a bare-name R/C/L value (those skip to avoid duplicate
        # findings). No expression exemption: expressions at R/C/L value
        # positions are errors, and a c/r/l-prefixed config value is checkable
        # as-is wherever it is used.
        for name in sorted(parameters.keys()):
            if not re.match(r"^[cCrRlL]", name):
                continue
            if (name in resolved_names or name in geom_checked
                    or name in _LENGTH_ATTRS):
                continue
            kind = name[0].lower()
            lo, hi = ranges[kind]
            range_text = _range_text(kind, lo, hi)
            vals = parameters[name]
            for value in (vals if isinstance(vals, (list, tuple)) else [vals]):
                num = _ideal_number(value)
                if num is not None and num != 0 and not lo <= num <= hi:
                    errors.append("rcl: swept parameter %s value %r outside the ideal %s "
                                  "range %s (name starts with '%s')"
                                  % (name, value, kind.upper(), range_text, name[0]))

    errors.extend(_check_reserved_words(code, parameters))
    errors.extend(_check_identifiers(code))

    if template_name and not re.fullmatch(r"template[\w.-]*\.scs",
                                          os.path.basename(template_name)):
        warnings.append("naming: netlist_template should be a template*.scs family "
                        "name (default template.scs) matching the uploaded template file")
    return errors, warnings


def format_report(errors, warnings):
    """Human-readable multi-line report used by gen scripts."""
    out = []
    for e in errors:
        out.append("ERROR   " + e)
    for w in warnings:
        out.append("WARNING " + w)
    return "\n".join(out)
