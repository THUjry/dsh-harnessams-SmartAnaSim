# -*- coding: utf-8 -*-
"""Read a Cadence ADE setup straight from its on-disk files -- no Virtuoso, no SKILL, no license.

An ADE setup is plain files. Both layouts share one setup database, a ``<setupdb>``
XML holding a single ``<active>`` block (the current setup) and a ``<history>``
of past runs where each entry carries a full copy of ``<active>``:

    <view>/master.tag        names the database file (``data.sdb`` for an ADE XL
                             ``adexl`` view, ``maestro.sdb`` for a Maestro view)
    <view>/<db>              the database: tests, variables, corners, run mode, run history
    <view>/<db>.cdslck       edit-lock stake: present while a session owns the view
    <view>/test_states/...   ADE XL: one directory per test state, one text file per component
    <view>/active.state      Maestro: the same per-test components packed as XML

The database is only the skeleton. Per-test detail -- analysis options, output
expressions, environment and simulator options, model sections -- lives in the
test state: ADE XL spreads it over ``test_states/<lib>/<cell>/<sim>/<state>/``
text files, Maestro packs it into ``active.state``. The database names each
test's state directory through its ``tooloptions`` (``lib`` / ``cell`` / ``sim``
/ ``state``).

CLI (pure stdlib):
  python ade_read_setup.py view <view_dir> [--tests T1,T2] [--keep TAG]... [--history] [--keep-paths]
  python ade_read_setup.py sdb <db.sdb> [--keep TAG]... [--history] [--keep-paths]
  python ade_read_setup.py state <file>... [--all] [--keep-paths]
  python ade_read_setup.py astate <active.state> [--sdb <db.sdb>] [--keep-paths]

``view`` is the one-shot report: database skeleton, run history, every enabled
test's state. ``sdb`` prints the kept ``<active>`` children as XML plus a
one-line-per-run history index. ``state`` renders component files (key/value
lines with the empty values dropped, struct fields compacted, output
expressions resolved from their assignment form). ``astate`` filters Maestro's
``active.state`` and drops the state blocks of tests that no longer exist in
the database. Path-like tokens are cut to their basename unless ``--keep-paths``
is given. Diagnostics go to stderr. Exit codes: 0 = read, 2 = usage / I/O,
3 = not an ADE file.
"""
import argparse
import copy
import re
import sys
import xml.etree.ElementTree as ET
from collections import OrderedDict
from pathlib import Path

# <active> children that carry setup content. Every other child is dropped and
# reported with its size, so an unknown tag can be added with --keep without
# opening the raw file.
SDB_KEEP = ("currentmode", "jobcontrolmode", "corners", "tests", "vars",
            "parameters", "specs", "parametersets", "overwritehistoryname")

# <historyentry> children kept in the one-line-per-run index; those in
# _LOCATION_KEYS name files or directories and are cut to their last segment.
HISTORY_INDEX = ("timestamp", "test", "resultsname", "psfdir", "runlog")
_LOCATION_KEYS = ("resultsname", "psfdir", "runlog")

# <test><tooloptions> options naming a test's state directory.
STATE_DIR_KEYS = ("lib", "cell", "sim", "state")

# Descendants of a kept <test> that only repeat other data (the state a test
# was copied from); dropped from the kept XML.
TEST_DROP = ("origoptions",)

# Per-test state files rendered by ``view``, in report order: (file, renderer).
STATE_FILES = (
    ("ADE_state.info", "info"),
    ("analyses", "kv"),
    ("variables", "structs"),
    ("outputs", "structs"),
    ("environmentOptions", "kv"),
    ("simulatorOptions", "kv"),
    ("turboOptions", "kv"),
    ("modelSetup", "models"),
)

# Struct fields printed beside a struct's name when they are not nil.
STRUCT_FIELDS = ("expression", "type", "evalType", "signal", "value", "plot", "save")

# Lock-stake keys reported from <db>.cdslck.
LOCK_KEYS = ("HostName", "ProcessIdentifier", "TimeEditLocked")

_DB_CANDIDATES = ("maestro.sdb", "data.sdb")

_PATH_TOKEN = re.compile(r"(?<![\w$.])(?:~/|/)[^\s\"'<>()|,;\[\]]*")
_PATH_HEAD = re.compile(r"(?:~/|/)[^\s\"'<>()|,;\[\]]*")
_FILE_EXT = re.compile(r"\.[A-Za-z_]\w{0,5}$")
_STMT = re.compile(r"^\s*([A-Za-z_]\w*)->([A-Za-z_]\w*)\s*=\s*(.*)$")
# ``(envOpts key) value`` or ``analysis(ac fields start) value``
_KV = re.compile(r"^\s*(\w+\s*)?\(\s*([\w.\-]+(?:\s+[\w.\-]+)*)\s*\)\s*(.*)$")
_ASSIGN = re.compile(r"^([A-Za-z_][\w.]*)\s*=\s*(.*)$")
_EMPTY_VALUES = ('""', "nil")
# keys whose value is a file or directory location (projectDir, sensfile, ...)
_LOCATION_KEY = re.compile(r"(?i)(dir|path|file|files)$")


class SetupReadError(Exception):
    """An input cannot be read; ``code`` is the exit status (2 I/O, 3 not an ADE file)."""

    def __init__(self, message, code=3):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# paths
# ---------------------------------------------------------------------------

def redact_paths(text):
    """Cut path-like tokens to their basename.

    A token is path-like when it is absolute or home-relative, holds at least
    two slashes and ends in a directory slash or a short file extension --
    hierarchical net names such as /I1/IN never qualify.
    """
    def cut(match):
        tok = match.group(0)
        if tok.count("/") >= 2 and (tok.endswith("/") or _FILE_EXT.search(tok)):
            home = "~/" if tok.startswith("~/") else ""
            return home + tok.rstrip("/").rsplit("/", 1)[-1] + ("/" if tok.endswith("/") else "")
        return tok
    return _PATH_TOKEN.sub(cut, text)


def redact_tree(elem, red):
    """Apply ``red`` to every text node and attribute value in place."""
    for node in elem.iter():
        if node.text:
            node.text = red(node.text)
        for key, value in node.attrib.items():
            node.attrib[key] = red(value)
    return elem


def _prune(elem, tags, red):
    """Drop every descendant named in ``tags``, then redact the rest."""
    for parent in elem.iter():
        for child in list(parent):
            if child.tag in tags:
                parent.remove(child)
    return redact_tree(elem, red)


# ---------------------------------------------------------------------------
# s-expressions (the state files write SKILL values)
# ---------------------------------------------------------------------------

class Quoted(str):
    """A double-quoted source string (prints with its quotes)."""


def sexp_read(text, pos=0):
    """Read one s-expression from text[pos:]; return (value, next position).

    Lists become Python lists, quoted strings Quoted, everything else a bare
    string. Raises ValueError on an unbalanced or empty input.
    """
    size = len(text)
    while pos < size and text[pos].isspace():
        pos += 1
    if pos >= size:
        raise ValueError("unexpected end of input")
    ch = text[pos]
    if ch == "(":
        out, pos = [], pos + 1
        while True:
            while pos < size and text[pos].isspace():
                pos += 1
            if pos >= size:
                raise ValueError("unbalanced parenthesis")
            if text[pos] == ")":
                return out, pos + 1
            item, pos = sexp_read(text, pos)
            out.append(item)
    if ch == ")":
        raise ValueError("unbalanced parenthesis")
    if ch == '"':
        end = pos + 1
        while end < size and text[end] != '"':
            end += 1
        return Quoted(text[pos + 1:end]), end + 1
    if ch == "'":
        item, pos = sexp_read(text, pos + 1)
        return ["'", item], pos
    end = pos
    while end < size and not text[end].isspace() and text[end] not in "()'\"":
        end += 1
    return text[pos:end], end


def sexp_str(value):
    if isinstance(value, Quoted):
        return '"' + value + '"'
    if isinstance(value, list):
        if len(value) == 2 and value[0] == "'":
            return "'" + sexp_str(value[1])
        return "(" + " ".join(sexp_str(item) for item in value) + ")"
    return str(value)


def resolve_anf(form, env=None):
    """Collapse an assignment-form let body into one expression.

    The state files write expressions as nested lets whose bodies assign
    temporaries in order, each assignment being three flat items --
    ``(let (a b) a = 'kf b = (let ...) list(a b))``. Only the temporaries are
    resolved; every other head is kept as written, except the idiom
    ``(list 'quote x)`` which is how a quoted argument ``'x`` is spelled.
    """
    env = dict(env or {})
    if not isinstance(form, list):
        if isinstance(form, str) and not isinstance(form, Quoted):
            return env.get(form, form)
        return form
    if form and form[0] == "let":
        body, i, result = form[2:], 0, form
        while i < len(body):
            if i + 2 < len(body) and isinstance(body[i], str) and not isinstance(body[i], Quoted) and body[i + 1] == "=":
                env[body[i]] = resolve_anf(body[i + 2], env)
                i += 3
            else:
                result = resolve_anf(body[i], env)
                i += 1
        return result
    items = [resolve_anf(item, env) for item in form]
    if len(items) == 2 and items[0] == ["'", "quote"]:
        return items[1]                      # (list 'quote x) is how 'x is spelled
    if items and isinstance(items[0], list) and len(items[0]) == 2 and items[0][0] == "'":
        items[0] = items[0][1]               # a quoted head is a call: (db ...) not ('db ...)
    return items


def _balanced(text):
    """True when every parenthesis outside strings is closed."""
    depth, in_str, i = 0, False, 0
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        i += 1
    return depth <= 0 and not in_str


def struct_statements(text):
    """Parse ``tmp->field = value`` statements.

    Returns OrderedDict(struct -> OrderedDict(field -> value)). Structs are
    keyed by their variable; a second ``name`` on the same variable starts a
    new struct (the files reuse ``tmp1`` for every output). A value spanning
    lines (a let tree) is consumed until its parentheses balance; an
    unparseable value is kept as a Quoted copy of its text.
    """
    out, lines, i, seen = OrderedDict(), text.splitlines(), 0, {}
    while i < len(lines):
        match = _STMT.match(lines[i])
        if not match:
            i += 1
            continue
        var, field, buf = match.group(1), match.group(2), match.group(3)
        i += 1
        while not _balanced(buf) and i < len(lines):
            buf += "\n" + lines[i]
            i += 1
        try:
            value, end = sexp_read(buf)
            if buf[end:].strip():
                raise ValueError("trailing text")
        except ValueError:
            value = Quoted(buf.strip()) if buf.strip() else "nil"
        if field == "name":
            seen[var] = seen.get(var, 0) + 1
        key = var if seen.get(var, 0) <= 1 else "%s#%d" % (var, seen[var])
        out.setdefault(key, OrderedDict())[field] = value
    return out


def kv_entries(text):
    """Key/value lines as [(key, value)]; a continuation line joins the open value.

    Two grammars: ``[prefix](component field) value`` (analyses, envOpts,
    opts, turboOpts ...) and ``key = value`` (ADE_state.info).
    """
    out = []
    for line in text.splitlines():
        match = _KV.match(line)
        if match:
            key = "%s(%s)" % (match.group(1) or "", " ".join(match.group(2).split()))
            out.append((key, match.group(3).strip()))
            continue
        match = _ASSIGN.match(line)
        if match:
            out.append((match.group(1), match.group(2).strip()))
            continue
        if line.strip() and out:
            key, value = out[-1]
            out[-1] = (key, (value + " " + line.strip()).strip())
    return out


# ---------------------------------------------------------------------------
# component renderers
# ---------------------------------------------------------------------------

def render_kv(text, red, all_values=False):
    lines = []
    for key, value in kv_entries(text):
        if not all_values and value in _EMPTY_VALUES:
            continue
        if _LOCATION_KEY.search(key.rstrip(")").rsplit(" ", 1)[-1].rsplit("(", 1)[-1]):
            # a directory / file valued key: every path token loses its head, extension or not
            value = " ".join(_last_segment(tok) if tok.count("/") >= 2 else tok for tok in value.split(" "))
        lines.append("%s %s" % (key, red(value)))
    return lines


def _last_segment(token):
    """``(("/a/b/c.scs"`` -> ``(("c.scs"``: every path inside the token loses its head."""
    return _PATH_HEAD.sub(lambda match: match.group(0).rsplit("/", 1)[-1], token)


def render_structs(text, red):
    lines = []
    for fields in struct_statements(text).values():
        title = fields.get("name")
        if title is None:
            continue
        # a saved signal has no name: its signal is the title
        unnamed = sexp_str(title) in _EMPTY_VALUES and fields.get("signal") is not None
        row = [red(sexp_str(fields["signal"] if unnamed else title))]
        for field in STRUCT_FIELDS:
            value = fields.get(field)
            if value is None or sexp_str(value) in _EMPTY_VALUES or (unnamed and field == "signal"):
                continue
            row.append("%s = %s" % (field, red(sexp_str(resolve_anf(value)))))
        lines.append("  ".join(row))
    return lines


def render_models(text, red):
    """modelSetup: ``(file section)`` pairs grouped per file."""
    groups = OrderedDict()

    def walk(node):
        if not isinstance(node, list):
            return
        if (len(node) == 2 and isinstance(node[0], Quoted) and isinstance(node[1], Quoted)
                and "/" in node[0]):
            groups.setdefault(red(str(node[0])), []).append(str(node[1]))
            return
        for item in node:
            walk(item)

    pos = 0
    try:
        while True:
            value, pos = sexp_read(text, pos)
            walk(value)
    except ValueError:
        pass
    if not groups:
        return [red(line) for line in text.splitlines() if line.strip()]
    return ["%s: %s" % (name, " ".join(sections)) for name, sections in groups.items()]


def compact_component(text, red):
    """Component body: drop ``(x y) ""`` / ``nil`` lines, keep every other line."""
    lines = []
    for line in text.splitlines():
        match = _KV.match(line)
        if match and match.group(3).strip() in _EMPTY_VALUES:
            continue
        lines.append(red(line))
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def render_file(path, red, all_values=False):
    """One component file -> report lines; the renderer follows the file name."""
    how = dict(STATE_FILES).get(path.name)
    text = path.read_text(encoding="utf-8", errors="replace")
    if how == "kv":
        return render_kv(text, red, all_values)
    if how == "info":
        return render_kv(text, red, True)
    if how == "structs":
        return render_structs(text, red)
    if how == "models":
        return render_models(text, red)
    if "->" in text:
        return render_structs(text, red)
    if any(_KV.match(line) for line in text.splitlines()):
        return render_kv(text, red, all_values)
    return [red(line) for line in text.splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# the setup database
# ---------------------------------------------------------------------------

def parse_xml(path):
    try:
        return ET.parse(str(path)).getroot()
    except (ET.ParseError, OSError, ValueError) as exc:
        raise SetupReadError("%s is not an ADE XML file (%s)" % (path, exc))


def find_database(view_dir):
    """master.tag names the database; fall back to the known names, then a lone *.sdb."""
    tag = view_dir / "master.tag"
    if tag.is_file():
        for line in tag.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("--") and (view_dir / line).is_file():
                return view_dir / line
    for name in _DB_CANDIDATES:
        if (view_dir / name).is_file():
            return view_dir / name
    found = sorted(p for p in view_dir.glob("*.sdb") if p.is_file())
    if len(found) == 1:
        return found[0]
    raise SetupReadError("no setup database under %s (master.tag absent or names a missing file)" % view_dir, 2)


def read_lock(view_dir, db):
    """Describe the edit-lock stake beside the database."""
    path = view_dir / (db.name + ".cdslck")
    if not path.is_file():
        return "none -- the files are the truth"
    info = OrderedDict()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(r"^\s*(\w+)\s+(.+?)\s*$", line)
        if match and match.group(1) in LOCK_KEYS:
            info[match.group(1)] = match.group(2)
    return ("present -- disk is the last save, unsaved edits live only in that session ("
            + ", ".join("%s=%s" % item for item in info.items()) + ")")


def _indent(elem, level=0):
    pad = "\n" + "  " * level
    if len(elem):
        if not (elem.text or "").strip():
            elem.text = pad + "  "
        for child in elem:
            _indent(child, level + 1)
            if not (child.tail or "").strip():
                child.tail = pad + "  "
        if not (elem[-1].tail or "").strip():
            elem[-1].tail = pad


def filter_sdb(root, keep=SDB_KEEP, history=False, red=redact_paths):
    """Kept ``<active>`` children plus a history index.

    Returns (xml_text, dropped {tag: bytes}, n_runs, checkpoint_bytes).
    """
    dropped, checkpoint_bytes = OrderedDict(), 0
    out = ET.Element(root.tag, dict(root.attrib))
    for active in root.findall("active"):
        new_active = ET.SubElement(out, "active")
        if (active.text or "").strip():
            new_active.text = active.text.strip()
        for child in active:
            if child.tag in keep:
                new_active.append(_prune(copy.deepcopy(child), TEST_DROP, red))
            else:
                dropped[child.tag] = dropped.get(child.tag, 0) + len(ET.tostring(child))
    entries = root.findall("history/historyentry")
    if entries:
        if history:
            out.append(redact_tree(copy.deepcopy(root.find("history")), red))
        else:
            new_history = ET.SubElement(out, "history", {"runs": str(len(entries))})
            for n, entry in enumerate(entries, 1):
                row = OrderedDict([("n", str(n))])
                row.update(entry.attrib)
                for key in HISTORY_INDEX:
                    if entry.find(key) is not None:
                        value = (entry.findtext(key) or "").strip()
                        # result locations are cut to their last segment even without an extension
                        row[key] = _last_segment(value) if key in _LOCATION_KEYS else red(value)
                ET.SubElement(new_history, "entry", row)
                checkpoint_bytes += len(ET.tostring(entry))
    _indent(out)
    return ET.tostring(out, encoding="unicode").strip(), dropped, len(entries), checkpoint_bytes


def sdb_tests(active):
    """[(name, enabled, {option: value})] in ``<tests>`` order; ``enabled`` is None when absent."""
    out = []
    for test in active.findall("tests/test"):
        options = OrderedDict()
        for option in test.findall("tooloptions/option"):
            options[(option.text or "").strip()] = (option.findtext("value") or "").strip()
        flag = test.get("enabled")
        out.append(((test.text or "").strip(), None if flag is None else flag not in ("0", "false"), options))
    return out


def state_dir(view_dir, options, name):
    """Resolve a test's state directory from its tooloptions, else by search."""
    parts = [options.get(key) for key in STATE_DIR_KEYS]
    root = view_dir / "test_states"
    if not root.is_dir():
        return None
    if all(parts):
        base = root / parts[0] / parts[1] / parts[2] / parts[3]
        if base.is_dir():
            return base
    if parts[3]:
        for pattern in ("*/*/*/%s" % parts[3], "*/%s" % parts[3]):
            hits = sorted(root.glob(pattern))
            if hits:
                return hits[0]
    hits = sorted(root.rglob(name + "_active"))
    return hits[0] if hits else None


def filter_astate(root, valid_tests, red):
    """Maestro active.state -> (xml_text, dropped test names); ``valid_tests`` None keeps all."""
    out = ET.Element(root.tag, dict(root.attrib))
    dropped = []
    for test in root.findall("Test"):
        if valid_tests is not None and test.get("Name") not in valid_tests:
            dropped.append(test.get("Name"))
            continue
        new_test = ET.SubElement(out, "Test", dict(test.attrib))
        for comp in test.findall("component"):
            new_comp = ET.SubElement(new_test, "component", dict(comp.attrib))
            if len(comp) == 0 and comp.text:
                new_comp.text = "\n" + compact_component(comp.text, red) + "\n"
            else:
                new_comp.append(redact_tree(copy.deepcopy(comp), red))
    _indent(out)
    return ET.tostring(out, encoding="unicode").strip(), dropped


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------

def _dropped_note(dropped, n_runs, checkpoint_bytes):
    note = "dropped from <active>: " + (", ".join("%s (%d bytes)" % item for item in dropped.items()) or "nothing")
    if n_runs and checkpoint_bytes:
        note += "\nhistory: %d runs folded into the index (%d bytes of checkpoints not shown; --history keeps them)" % (
            n_runs, checkpoint_bytes)
    return note


def cmd_sdb(args, red):
    xml_text, dropped, n_runs, checkpoint_bytes = filter_sdb(parse_xml(args.sdb), SDB_KEEP + tuple(args.keep), args.history, red)
    return [xml_text], _dropped_note(dropped, n_runs, checkpoint_bytes)


def cmd_state(args, red):
    lines = []
    for name in args.files:
        path = Path(name)
        if not path.is_file():
            raise SetupReadError("no such component file: %s" % path, 2)
        lines.append("# %s" % path)
        lines.extend(render_file(path, red, args.all))
    return lines, None


def cmd_astate(args, red):
    valid = None
    if args.sdb:
        valid = {name for name, _, _ in sdb_tests(parse_xml(args.sdb).find("active"))}
    xml_text, dropped = filter_astate(parse_xml(args.astate), valid, red)
    note = None
    if dropped:
        note = "dropped state blocks of tests absent from the database: " + ", ".join(str(n) for n in dropped)
    return [xml_text], note


def cmd_view(args, red):
    target = Path(args.view_dir)
    db = target if target.suffix == ".sdb" else find_database(target)
    view_dir = db.parent
    root = parse_xml(db)
    xml_text, dropped, n_runs, checkpoint_bytes = filter_sdb(root, SDB_KEEP + tuple(args.keep), args.history, red)
    lines = ["# view %s" % view_dir,
             "# database %s (setupdb version %s); lock: %s" % (db.name, root.get("version", "?"), read_lock(view_dir, db)),
             "# " + _dropped_note(dropped, n_runs, checkpoint_bytes).replace("\n", "\n# "),
             "## setup", xml_text]
    note = None
    tests = sdb_tests(root.find("active")) if root.find("active") is not None else []
    wanted = [t.strip() for t in args.tests.split(",") if t.strip()] if args.tests else None
    # disabled tests stay unread unless --tests names them; with an explicit
    # list only the named tests matter, so no disabled note is printed
    skipped = [] if wanted else [name for name, enabled, _ in tests if enabled is False]
    if skipped:
        lines.append("# disabled tests (not read; name them in --tests to force): " + ", ".join(skipped))
    if (view_dir / "test_states").is_dir():
        for name, enabled, options in tests:
            if name in skipped or (wanted and name not in wanted):
                continue
            lines.append("## test %s (enabled=%s)" % (name, "?" if enabled is None else "1" if enabled else "0"))
            found = state_dir(view_dir, options, name)
            if found is None:
                lines.append("# state directory not found under test_states/")
                continue
            lines.append("# state %s" % found.relative_to(view_dir).as_posix())
            for fname, _ in STATE_FILES:
                path = found / fname
                if path.is_file():
                    body = render_file(path, red)
                    if body:
                        lines.append("### %s" % fname)
                        lines.extend(body)
    elif (view_dir / "active.state").is_file():
        text, tombs = filter_astate(parse_xml(view_dir / "active.state"), {name for name, _, _ in tests}, red)
        lines.append("## test states (active.state)")
        lines.append(text)
        if tombs:
            lines.append("# dropped state blocks of tests absent from the database: " + ", ".join(str(t) for t in tombs))
    else:
        lines.append("# no test_states/ or active.state beside the database: only the skeleton is readable")
    return lines, note


_HELP = """Read a Cadence ADE setup from its on-disk files (ADE XL adexl view or Maestro view); no Virtuoso needed.

view    one view directory: database skeleton, run history, every enabled test's state
sdb     the setup database alone (kept <active> children + a one-line-per-run history index)
state   per-test component files (analyses, outputs, environmentOptions, ...)
astate  Maestro active.state (state blocks of removed tests are dropped)
"""


def _parser():
    parser = argparse.ArgumentParser(prog="ade_read_setup.py", description=_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def database_options(p):
        p.add_argument("--keep", action="append", default=[], metavar="TAG",
                       help="extra <active> child to keep, repeatable (the dropped tags are reported)")
        p.add_argument("--history", action="store_true", help="keep the full history checkpoints")
        p.add_argument("--keep-paths", action="store_true", help="print path-like tokens verbatim")

    p = sub.add_parser("view")
    p.add_argument("view_dir")
    p.add_argument("--tests", default="", metavar="T1,T2", help="only these tests (also forces disabled ones)")
    database_options(p)
    p = sub.add_parser("sdb")
    p.add_argument("sdb")
    database_options(p)
    p = sub.add_parser("state")
    p.add_argument("files", nargs="+")
    p.add_argument("--all", action="store_true", help="keep the empty-valued lines")
    p.add_argument("--keep-paths", action="store_true")
    p = sub.add_parser("astate")
    p.add_argument("astate")
    p.add_argument("--sdb", help="the sibling database: its test list drops removed tests' state")
    p.add_argument("--keep-paths", action="store_true")
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    red = (lambda s: s) if args.keep_paths else redact_paths
    try:
        if args.command == "view":
            lines, note = cmd_view(args, red)
        elif args.command == "sdb":
            lines, note = cmd_sdb(args, red)
        elif args.command == "state":
            lines, note = cmd_state(args, red)
        else:
            lines, note = cmd_astate(args, red)
    except SetupReadError as exc:
        sys.stderr.write("ade_read_setup: %s\n" % exc)
        return exc.code
    out = sys.stdout
    if hasattr(out, "reconfigure"):
        out.reconfigure(errors="replace")
    out.write("\n".join(lines).rstrip("\n") + "\n")
    if note:
        sys.stderr.write("# " + note + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
