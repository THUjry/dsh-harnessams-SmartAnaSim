# -*- coding: utf-8 -*-
"""Self-test for the ade_read_setup reader: synthetic ADE XL and Maestro view
directories pin the on-disk reading contract -- the kept database children, the
folded history index, path redaction, the per-test component renderers (key /
value lines, resolved output expressions, grouped model sections), the
active.state tombstone rule and the exit codes.

Usage: python -B tests/ade_read_test.py
Exit 0 = every check holds, 1 = at least one failure.
"""
import contextlib
import io
import sys
import tempfile
from pathlib import Path
import scratch  # noqa: F401  scratch directories under tests_workspace/

ROOT = Path(__file__).resolve().parents[1]
ADE = ROOT / "skills" / "smart-spectre" / "scripts" / "ade"

sys.path.insert(0, str(ADE))
import ade_read_setup as m  # noqa: E402

FAILURES = []

try:  # pytest collection: the script-style helpers take the directory as a
    # parameter, which pytest otherwise mistakes for an unknown fixture (the
    # standalone `python -B tests/ade_read_test.py` path supplies it in main()).
    import pytest

    @pytest.fixture
    def tmp():
        with tempfile.TemporaryDirectory() as d:
            yield Path(d)
except ImportError:
    pass


def check(label, condition, detail=""):
    if condition:
        print("[ok] %s" % label)
    else:
        FAILURES.append(label)
        print("[fail] %s %s" % (label, detail))


def run(argv):
    """Drive the CLI in-process; returns (exit, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = m.main(argv)
    return code, out.getvalue(), err.getvalue()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


SDB_XL = """<?xml version="1.0"?>
<setupdb version="6">data
<active>Active Setup
<currentmode>Single Run, Sweeps and Corners</currentmode>
<jobcontrolmode>LSF</jobcontrolmode>
<corners><corner enabled="1">_default</corner><corner enabled="0">ff<models><model><modelfile>/proj/kit/models/main.scs</modelfile><modelsection>"ff"</modelsection></model></models></corner></corners>
<tests>
<test enabled="1">T1<tool>ADE</tool><outputs><output><name>vin</name><expr>VF("/I1/IN")</expr></output><output><evalType>point</evalType>gain</output></outputs><tooloptions><option>cell</option><value>tb_amp</value><option>lib</option><value>play</value><option>path</option><value>$AXL_SETUPDB_DIR/test_states</value><option>sim</option><value>spectre</value><option>state</option><value>T1_active</value></tooloptions><prerunscript>0</prerunscript><origoptions><option>state</option><value>T0_active</value></origoptions></test>
<test enabled="0">T2<tool>ADE</tool><tooloptions><option>cell</option><value>tb_amp</value><option>lib</option><value>play</value><option>sim</option><value>spectre</value><option>state</option><value>T2_active</value></tooloptions></test>
</tests>
<vars><var enabled="1">vdd<value>1.2</value><dependentTests><dependentTest enabled="1" omitted="0">T1</dependentTest></dependentTests></var><var>Nf<value>4</value><dependentTests><dependentTest enabled="1" omitted="0">T1</dependentTest></dependentTests></var></vars>
<parameters><parameter>R1<value>1k</value></parameter></parameters>
<plottingoptions><plottingoption>plottingmode<value>Append</value></plottingoption></plottingoptions>
<disabledtests><test>gone</test></disabledtests>
</active>
<history>History
<historyentry assemblerOrExplorer="adexl" roOrView="view"><timestamp>Aug 26 15:49:46 2026</timestamp><uuid>{u1}</uuid><resultsname>/proj/run/data/Interactive.1.rdb</resultsname><psfdir>/proj/scratch/sim/Interactive.1</psfdir><runlog>Interactive.1.log</runlog><test>all</test><checkpoint><currentmode>Single Run, Sweeps and Corners</currentmode></checkpoint></historyentry>
<historyentry assemblerOrExplorer="adexl" roOrView="view"><timestamp>Aug 26 15:54:50 2026</timestamp><resultsname>Interactive.2.rdb</resultsname><psfdir>Interactive.2</psfdir><runlog>Interactive.2.log</runlog><test>all</test><checkpoint><currentmode>x</currentmode></checkpoint></historyentry>
</history>
</setupdb>
"""

ANALYSES = """analysis(ac fields dec) ""
analysis(ac fields enable) (t)
analysis(ac fields start) "1"
analysis(ac fields stop) "10G"
analysis(ac fields sprobesListHeader) (nil choices ("Port#   Name")
 value nil)
analysis(ac options paramtype) "yz"
"""

OUTPUTS = """_outputList = nil
savedComponent = (let
(tmp1)
(unless tmp1
tmp1 = make_sevOutputStruct()
)
)
tmp1->name = "gain"
tmp1->expression = (let
(tmp1 tmp2 tmp3)
tmp1 = 'dB20
tmp2 = (let
(tmp1 tmp2)
tmp1 = 'mag
tmp2 = 'VF
list(tmp1 tmp2)
)
list(tmp1 tmp2 20)
)
tmp1->type = nil
tmp1->evalType = "point"
tmp1->plot = 't
tmp1->save = nil
tmp1 = make_sevOutputStruct()
tmp1->name = "s12"
tmp1->expression = (let
(tmp1 tmp2)
tmp1 = 'dB20
tmp2 = (let
(tmp1 tmp2)
tmp1 = 'spm
tmp2 = (let
(tmp1 tmp2)
tmp1 = 'quote
tmp2 = 'sp
list(tmp1 tmp2)
)
list(tmp1 tmp2 2 1)
)
list(tmp1 tmp2)
)
tmp1->plot = 't
tmp1 = make_sevOutputStruct()
tmp1->name = nil
tmp1->signal = "/OUT"
tmp1->type = 'net
tmp1->save = 't
tmp1->plot = nil
"""

VARIABLES = """savedComponent = (let
(tmp1)
(unless tmp1
tmp1 = make_sevVariableStruct()
)
)
tmp1->name = "cl"
tmp1->expression = "1p"
tmp1->type = nil
tmp1 = make_sevVariableStruct()
tmp1->name = "rl"
tmp1->expression = ""
"""

ENV = """(envOpts definitionFiles) nil
(envOpts modelFiles) (("/proj/kit/models/all.scs" "tt") ("/proj/kit/models/all.scs" "ff"))
(envOpts projectDir) "/proj/scratch/sim/run"
(envOpts reltol) ""
(envOpts stopViewList) ("spectre")
"""

SIM = """(opts gmin) "1e-12"
(opts temp) ""
(opts cols) "80"
"""

TURBO = """(turboOpts apsplus) t
(turboOpts mtOption) ""
"""

MODELS = '(("/proj/kit/models/main.scs" "tt") ("/proj/kit/models/main.scs" "ff") ("/proj/kit/models/bip.scs" "tt_bip"))\n'

INFO = """projectDir = '"/proj/scratch/sim/test_user"
designInfo = '("play" "tb_amp" "schematic" "spectre")
descriptionText = "None"
"""

SDB_MAESTRO = """<?xml version="1.0"?>
<setupdb version="6">data
<active>Active Setup
<tests><test enabled="1">TB_AC<tooloptions><option>state</option><value>TB_AC_active</value></tooloptions></test></tests>
<vars><var enabled="1">cl<value>1p</value></var></vars>
</active>
</setupdb>
"""

ASTATE = """<?xml version="1.0"?>
<statedb><Test Name="TB_AC"><component Name="adeInfo">projectDir = "/proj/scratch/sim/test_user/"</component><component Name="analyses">analysis(ac fields start) "1"
analysis(ac fields dec) ""</component><component Name="otherInfo">(other x) ""</component></Test><Test Name="removed_tb"><component Name="analyses">analysis(tran fields stop) "1n"</component></Test></statedb>
"""

LOCK = "#\n# Edit Lock-Stake file.\n#\nLockStakeVersion               1.1\nHostName                       node_b\nProcessIdentifier              4242\nTimeEditLocked                 Tue Dec  1 13:26:36 2026 CST\n"


def build_xl(root):
    """An ADE XL view: master.tag -> data.sdb plus one test state directory."""
    view = root / "tb_amp" / "adexl"
    write(view / "master.tag", "-- Master.tag File, Rev:1.0\ndata.sdb\n")
    write(view / "data.sdb", SDB_XL)
    state = view / "test_states" / "play" / "tb_amp" / "spectre" / "T1_active"
    for name, text in (("ADE_state.info", INFO), ("analyses", ANALYSES), ("variables", VARIABLES),
                       ("outputs", OUTPUTS), ("environmentOptions", ENV), ("simulatorOptions", SIM),
                       ("turboOptions", TURBO), ("modelSetup", MODELS)):
        write(state / name, text)
    return view


def build_maestro(root):
    """A Maestro view: master.tag -> maestro.sdb plus active.state."""
    view = root / "tb_amp" / "maestro"
    write(view / "master.tag", "-- Master.tag File, Rev:1.0\nmaestro.sdb\n")
    write(view / "maestro.sdb", SDB_MAESTRO)
    write(view / "active.state", ASTATE)
    return view


def test_redaction():
    red = m.redact_paths
    check("redact: file with extension -> basename", red('"/proj/kit/models/main.scs"') == '"main.scs"')
    check("redact: home-relative file keeps ~/", red("~/x/y.il") == "~/y.il")
    check("redact: directory token -> last directory", red("/a/b/c/") == "c/")
    check("redact: hierarchical net name untouched", red('VF("/I1/IN")') == 'VF("/I1/IN")')
    check("redact: $-variable reference untouched", red("$AXL_SETUPDB_DIR/test_states") == "$AXL_SETUPDB_DIR/test_states")
    check("redact: a ratio inside an expression untouched", red("value/2") == "value/2")
    check("redact: extension-less path left alone (locations cut by key)", red("/soft/kit/models") == "/soft/kit/models")


def test_sdb(tmp):
    sdb = tmp / "data.sdb"
    write(sdb, SDB_XL)
    code, out, err = run(["sdb", str(sdb)])
    check("sdb: exit 0", code == 0, "got %r" % code)
    kept = all(tag in out for tag in ("<currentmode>", "<jobcontrolmode>", "<corners", "<tests>", "<vars>", "<parameters>"))
    check("sdb: setup children kept", kept)
    dropped = all(tag not in out for tag in ("plottingoptions", "disabledtests", "<checkpoint>"))
    check("sdb: GUI prefs and checkpoints dropped", dropped)
    check("sdb: dropped tags reported with sizes on stderr",
          "plottingoptions (" in err and "disabledtests (" in err and "history: 2 runs folded" in err, "got %r" % err)
    check("sdb: a test's copied-from options pruned", "origoptions" not in out and "T0_active" not in out)
    check("sdb: model file cut to basename", "<modelfile>main.scs</modelfile>" in out and "/proj/kit" not in out)
    check("sdb: hierarchical net in an output expression kept", 'VF("/I1/IN")' in out)
    check("sdb: history index rows carry the last segments",
          'resultsname="Interactive.1.rdb"' in out and 'psfdir="Interactive.1"' in out
          and 'runlog="Interactive.2.log"' in out and out.count("<entry ") == 2, "got %r" % out)
    check("sdb: version attribute survives", '<setupdb version="6">' in out)

    code, out, _ = run(["sdb", str(sdb), "--history"])
    check("sdb --history: checkpoints kept", code == 0 and "<checkpoint>" in out and out.count("<historyentry") == 2)
    code, out, _ = run(["sdb", str(sdb), "--keep", "plottingoptions"])
    check("sdb --keep: an extra child kept", code == 0 and "plottingmode" in out)
    code, out, _ = run(["sdb", str(sdb), "--keep-paths"])
    check("sdb --keep-paths: model path verbatim", code == 0 and "/proj/kit/models/main.scs" in out)


def test_state(tmp):
    state = tmp / "state"
    for name, text in (("analyses", ANALYSES), ("variables", VARIABLES), ("outputs", OUTPUTS),
                       ("environmentOptions", ENV), ("simulatorOptions", SIM), ("turboOptions", TURBO),
                       ("modelSetup", MODELS)):
        write(state / name, text)
    write(state / "misc", "(misc a) nil\n(misc b) \"x\"\nfree text\n")
    files = [str(state / n) for n in ("analyses", "variables", "outputs", "environmentOptions",
                                      "simulatorOptions", "turboOptions", "modelSetup", "misc")]
    code, out, _ = run(["state"] + files)
    check("state: exit 0", code == 0, "got %r" % code)
    check("state analyses: empty-valued line dropped, the rest kept",
          "analysis(ac fields dec)" not in out and "analysis(ac fields enable) (t)" in out
          and "analysis(ac options paramtype) \"yz\"" in out)
    check("state analyses: a multi-line value joins one entry",
          'analysis(ac fields sprobesListHeader) (nil choices ("Port#   Name") value nil)' in out, "got %r" % out)
    check("state outputs: first expression resolved",
          '"gain"  expression = (dB20 (mag \'VF) 20)  evalType = "point"  plot = \'t' in out, "got %r" % out)
    check("state outputs: a reused struct variable is a second row, quoted argument resolved",
          '"s12"  expression = (dB20 (spm \'sp 2 1))  plot = \'t' in out, "got %r" % out)
    check("state outputs: a saved signal is titled by its signal",
          '"/OUT"  type = \'net  save = \'t' in out, "got %r" % out)
    check("state variables: value shown, empty expression skipped",
          '"cl"  expression = "1p"' in out and '"rl"' in out and 'rl"  expression' not in out, "got %r" % out)
    check("state environmentOptions: model files cut, location-valued key cut, empty dropped",
          '(envOpts modelFiles) (("all.scs" "tt") ("all.scs" "ff"))' in out
          and '(envOpts projectDir) "run"' in out and "reltol" not in out, "got %r" % out)
    check("state simulatorOptions / turboOptions: empty dropped",
          '(opts gmin) "1e-12"' in out and "(opts temp)" not in out
          and "(turboOpts apsplus) t" in out and "mtOption" not in out)
    check("state modelSetup: sections grouped per file",
          "main.scs: tt ff" in out and "bip.scs: tt_bip" in out and "/proj/kit" not in out)
    check("state unknown file: empty key/value line dropped, free text kept",
          "(misc b) \"x\"" in out and "free text" in out and "(misc a)" not in out)
    code, out, _ = run(["state", str(state / "analyses"), "--all"])
    check("state --all: the empty-valued line kept", code == 0 and 'analysis(ac fields dec) ""' in out)
    code, _, err = run(["state", str(tmp / "nope")])
    check("state: a missing file exits 2 with a message", code == 2 and "no such component file" in err)


def test_astate(tmp):
    astate, sdb = tmp / "maestro" / "active.state", tmp / "maestro" / "maestro.sdb"
    write(astate, ASTATE)
    write(sdb, SDB_MAESTRO)
    code, out, err = run(["astate", str(astate), "--sdb", str(sdb)])
    check("astate: exit 0", code == 0, "got %r" % code)
    check("astate: the state of a removed test dropped and reported",
          'Name="TB_AC"' in out and "removed_tb" not in out and "removed_tb" in err, "got %r %r" % (out, err))
    check("astate: empty key/value line dropped inside a component",
          'analysis(ac fields start) "1"' in out and "fields dec" not in out)
    check("astate: directory path cut to its last directory", 'projectDir = "test_user/"' in out and "/proj" not in out)
    code, out, _ = run(["astate", str(astate)])
    check("astate without --sdb: every state block kept", code == 0 and "removed_tb" in out)
    code, out, _ = run(["astate", str(astate), "--keep-paths"])
    check("astate --keep-paths: path verbatim", code == 0 and "/proj/scratch/sim/test_user/" in out)


def test_view_xl(tmp):
    view = build_xl(tmp)
    code, out, err = run(["view", str(view)])
    check("view xl: exit 0", code == 0, "got %r %r" % (code, err))
    check("view xl: header names the database, its version and the lock",
          "# database data.sdb (setupdb version 6); lock: none" in out and "# disabled tests" in out and "T2" in out)
    check("view xl: the test section names its state directory",
          "## test T1 (enabled=1)" in out and "# state test_states/play/tb_amp/spectre/T1_active" in out)
    check("view xl: disabled test not read", "## test T2" not in out)
    for section in ("### ADE_state.info", "### analyses", "### variables", "### outputs",
                    "### environmentOptions", "### simulatorOptions", "### turboOptions", "### modelSetup"):
        check("view xl: section %s rendered" % section, section in out)
    check("view xl: info renderer keeps every line, location cut", "projectDir '\"test_user\"" in out and 'designInfo' in out)
    check("view xl: no raw kit path anywhere", "/proj/kit" not in out and "/proj/scratch" not in out, "got %r" % out)
    code, out, _ = run(["view", str(view), "--tests", "T2"])
    check("view xl --tests: a disabled test is forced", code == 0 and "## test T2 (enabled=0)" in out
          and "# state directory not found" in out and "## test T1" not in out)
    code, out, _ = run(["view", str(view), "--tests", "T1"])
    check("view xl --tests: the disabled note disappears", "disabled tests" not in out and "## test T1" in out)
    write(view / "data.sdb.cdslck", LOCK)
    code, out, _ = run(["view", str(view)])
    check("view xl: a lock stake is reported with its owner",
          "lock: present" in out and "HostName=node_b" in out and "ProcessIdentifier=4242" in out, "got %r" % out)
    (view / "master.tag").unlink()
    code, out, _ = run(["view", str(view)])
    check("view xl: without master.tag the known database name is used", code == 0 and "# database data.sdb" in out)


def test_view_maestro(tmp):
    view = build_maestro(tmp)
    code, out, err = run(["view", str(view)])
    check("view maestro: exit 0", code == 0, "got %r %r" % (code, err))
    check("view maestro: active.state is the test-state source",
          "## test states (active.state)" in out and 'Name="TB_AC"' in out and "<var enabled=\"1\">cl" in out)
    check("view maestro: removed test's state dropped and noted",
          "removed_tb" not in out.split("<Test ")[1].split("</Test>")[0]
          and "dropped state blocks of tests absent from the database: removed_tb" in out, "got %r" % out)


def test_exit_codes(tmp):
    empty = tmp / "empty"
    empty.mkdir()
    code, _, err = run(["view", str(empty)])
    check("no database: exit 2", code == 2 and "no setup database" in err)
    write(tmp / "bad.sdb", "this is not xml\n")
    code, _, err = run(["sdb", str(tmp / "bad.sdb")])
    check("not XML: exit 3", code == 3 and "not an ADE XML file" in err)


def test_skill_files_ascii():
    # the two scripts stay pure ASCII (they travel to remote hosts); the page
    # only has to be free of CJK scripts and fullwidth punctuation
    for name in ("ade_read_setup.py", "ade_read_setup.il"):
        text = (ADE / name).read_text(encoding="utf-8")
        check("ascii: %s" % name, all(ord(ch) < 128 for ch in text))
    page = (ADE / ".." / ".." / "ade-setup-read.md").read_text(encoding="utf-8")
    check("no CJK / fullwidth: ade-setup-read.md",
          not any(0x2E80 <= ord(ch) <= 0x9FFF or 0x3000 <= ord(ch) <= 0x303F or 0xFF00 <= ord(ch) <= 0xFFEF for ch in page))
    in_fence, indented = False, []
    for n, line in enumerate(page.splitlines(), 1):
        in_fence = in_fence != line.startswith("```")
        if not in_fence and line[:1] in (" ", "\t"):
            indented.append(n)
    check("page: one paragraph per line (no indented prose outside code fences)", not indented, "lines %r" % indented)
    il = (ADE / "ade_read_setup.il").read_text(encoding="utf-8")
    depth, in_str, i = 0, False, 0
    for line in il.splitlines():
        line = line.split(";")[0]
        i = 0
        while i < len(line):
            ch = line[i]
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
    check("skill script: parentheses balanced, strings closed", depth == 0 and not in_str, "depth %d" % depth)
    check("skill script: every probe is errset-guarded and labels its line",
          il.count("mrProbe(") >= 8 and "errset(" in il and "[ERROR]" in il)


def main(argv=None):
    del argv
    test_redaction()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        test_sdb(tmp)
        test_state(tmp)
        test_astate(tmp)
        test_view_xl(tmp)
        test_view_maestro(tmp)
        test_exit_codes(tmp)
    test_skill_files_ascii()
    if FAILURES:
        print("ade_read tests FAILED (%d)" % len(FAILURES), file=sys.stderr)
        return 1
    print("ade_read tests ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
