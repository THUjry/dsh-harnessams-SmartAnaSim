# ade-setup-read — reading an ADE setup from its files (ADE XL `adexl` / Maestro)

Companion page of the `smart-spectre` root skill for the "what does the GUI setup actually run" face. Direction: everything a Cadence ADE setup holds -- tests, analyses and their options, output expressions, design variables, corners and model sections, simulator options, engine choice, run mode and run history -- read straight from the on-disk files, with no Virtuoso session, no SKILL and no license. Use it to transplant an existing testbench's values into a command-line run directory (`spectre-cli.md`) or to audit what a GUI setup really does. Scripts ship in this skill's `scripts/ade/` folder: `ade_read_setup.py` (the reader, pure stdlib) and `ade_read_setup.il` (the fallback for an already-open window). The on-disk facts below were verified live on IC618 ADE XL setups; the Maestro layout is pinned from its documented shape only (see "Verification status").

## Rule one: files first, Virtuoso last

| Situation | Track | Cost |
|---|---|---|
| The setup was saved at least once (always true for a setup worth reading) | read the files with `ade_read_setup.py` | none: plain files -- copy the view directory off the host and read locally, or read in place |
| A window holds the view with UNSAVED edits, and those edits matter | `load()` the `.il` in the CIW that is already open | seconds, nothing is started |
| Anything else | do not start `ocean` / `virtuoso` to read a setup | a read never justifies a process, a license or an edit lock |

The files are the last save. A GUI session's unsaved edits live only inside that session; the lock stake file (below) tells when that can happen.

## What is on disk

Both ADE XL and Maestro keep one setup database plus one state store per test. The layout of a cellview directory:

```
<libPath>/<cell>/adexl/                 ADE XL view (.../maestro/ for a Maestro view)
├── master.tag            names the setup database
├── data.sdb              the setup database, XML (maestro.sdb for Maestro)
├── data.sdb.cdslck       edit-lock stake: present while a session owns the view
├── test_states/<lib>/<cell>/<sim>/<test>_active/     ADE XL: one text file per component
│                      .../<test>_state_<History.N>/  the saved states of past runs
├── active.state          Maestro: the same components packed as XML
├── results/data/<History>.rdb  .log  ...             run records (result tables)
└── states/  namedStimuli/  documents/                optional extras
```

`master.tag` is authoritative for the database file name -- ADE XL writes `data.sdb`, not `adexl.sdb`. The library path is the `DEFINE` line of the `cds.lib` in effect (`ddGetObj("LIB")~>readPath` when a CIW is open). `<sim>` is the simulator name (`spectre`). The reader resolves all of this: `master.tag` first, then the known names, then a lone `*.sdb`.

## The setup database (`*.sdb`)

Root `<setupdb version="N">` holds exactly one `<active>` block (the current setup) and one `<history>` block with one `<historyentry>` per run; every entry carries a `<checkpoint>`, a full copy of `<active>` at run time, which is why the history is about nine tenths of the file. Grep the raw file and most hits are old checkpoints, not the current setup -- read `<active>` only.

| `<active>` child | Holds | Reader default |
|---|---|---|
| `currentmode` | the run mode text (for example `Single Run, Sweeps and Corners`) | keep |
| `jobcontrolmode` | LSF / Local job control (Maestro) | keep |
| `corners` | `<corner enabled="1">NAME`; a Maestro corner nests its model files (`<models><model><modelfile>` / `<modelsection>`) and its variables | keep |
| `tests` | `<test enabled="1">NAME` with `<tool>`, `<outputs>`, `<tooloptions>`, `<prerunscript>`, `<origoptions>` | keep |
| `vars` | design variables: `<var enabled="1">NAME` + `<value>` + `<dependentTests>` (the tests that use it) | keep |
| `parameters` `specs` `parametersets` | per-instance parameter overrides, spec limits, named sweep sets (Maestro) | keep |
| `overwritehistoryname` | the name the next run will take | keep |
| `plottingoptions` `extensions` `distributeoptions` `jobpolicyname` `disabledtests` `overwritehistory` | GUI preferences and job policy | drop, reported with sizes |

- `<test><tooloptions>` is the pointer to the per-test state: the `state` option names the state directory, `lib` / `cell` / `sim` build its path and `path` is `$AXL_SETUPDB_DIR/test_states` (`$AXL_SETUPDB_DIR` = the view directory). The directory name comes from this option, not from the test name: a test may point at a state named after another one, and hierarchical tests carry `:<n>` suffixes.
- `<origoptions>` records the state a test was copied from; the reader prunes it.
- `enabled` is `1` or `0`; an absent attribute means not declared. Disabled tests are listed by the reader, not read; `--tests` forces them.
- `<disabledtests>` was seen holding both live and removed test names -- never treat it as the test list.
- A `<historyentry>` keeps the run's `timestamp`, `resultsname` (the `.rdb`), `psfdir`, `simdir`, `runlog`, `test` and the attributes `assemblerOrExplorer` / `roOrView`; result locations may be absolute paths into a scratch area (the simulation directory is redirectable), the reader cuts them to their last segment.

## Per-test state: where the real numbers are

ADE XL spreads the state of one test over text files in `test_states/<lib>/<cell>/<sim>/<state>/`; Maestro packs the same component set into `active.state` as `<statedb><Test Name="..."><component Name="...">`. The database is only the skeleton -- analysis options, output expressions, model sections and every simulator option live here.

| Component | Line grammar | Holds |
|---|---|---|
| `ADE_state.info` (ADE XL) | `key = value` | `designInfo = '("lib" "cell" "view" "sim")`, the project directory |
| `analyses` | `analysis(<ana> fields <key>) <value>` and `analysis(<ana> options <key>) <value>` | the analysis form: `enable`, `start` / `stop` / `step` with `rangeType` and `stepTypeLin`, or `dec` with `stepTypeLog`, the swept variable (`sweep`, `designVar`); the `options` lines are simulator options of that analysis (`paramtype`, `annotate`) |
| `environmentOptions` | `(envOpts <key>) <value>` | model files as `(("file" "section") ...)`, the view lists (`switchViewList` / `stopViewList`), `definitionFiles`, DSPF, noise refactor switches |
| `simulatorOptions` | `(opts <key>) <value>` | netlist-level options: `temp`, `tnom`, `reltol`, `gmin`, `scale`, `scalem`, `pivrel` ... |
| `turboOptions` | `(turboOpts <key>) <value>` | the engine choice: `uniMode` (APS / Spectre X / ...), `spectreXPreset`, `spectreXAccuracyScale`, the threading options |
| `variables` | SKILL struct statements | the per-test variable overrides |
| `outputs` | SKILL struct statements | `->name`, `->expression`, `->signal` / `->type` for saved nets, `->plot`, `->save`, `->evalType` |
| `modelSetup` | a SKILL list `(("file" "section") ...)` | the model sections of the test |
| `rfstim` `convergence` `opPoints` `simulationFiles` `subckts` `paramSetup` `relxOptions` ... | mostly key / value | populated only when the feature is used |

- Empty values (`""` and `nil`) are most of the lines: they are defaults. Read the non-empty lines only (`state --all` keeps the rest).
- Output expressions are stored as an assignment-form `let` tree (`tmp1 = 'dB20 ... list(tmp1 tmp2)`), not as the expression you typed. The reader resolves the temporaries, drops the quote from a call head and spells the quoted-argument idiom back as `'x`, so `(dB20 (spm 'sp 2 1))` comes out; the raw form is readable by eye but is around 40 lines per output.
- Analysis form fields are GUI field names, not netlist keywords: `start` / `stop` / `step` + `stepTypeLin` maps to `start=` / `stop=` / `step=`, `dec` + `stepTypeLog` to `dec=` on the analysis statement of `spectre-grammar.md`.
- Maestro keeps a `<Test>` block in `active.state` for every test ever configured, including removed ones; the database's `<tests>` is the truth (`astate --sdb` drops the rest).

## The reader: `scripts/ade/ade_read_setup.py`

Pure standard library, Python 3; run it wherever a Python exists -- on a copy pulled off the EDA host (nothing runs there) or in place. The variable block is the command line; exit codes 0 = read, 2 = usage / I/O, 3 = not an ADE file; diagnostics go to stderr.

```sh
python ade_read_setup.py view   <view_dir>        # everything: database, history, every enabled test
python ade_read_setup.py view   <view_dir> --tests TRAN,AC --keep specs --history
python ade_read_setup.py sdb    <db.sdb>          # the skeleton alone (kept <active> children + history index)
python ade_read_setup.py state  <file>...         # one or more component files (--all keeps empty values)
python ade_read_setup.py astate <active.state> --sdb <db.sdb>   # Maestro's state store
```

`view` is the entry point. Its report, with placeholders standing in for a real setup:

```
# view /path/to/tb_amp/adexl
# database data.sdb (setupdb version 6); lock: none -- the files are the truth
# dropped from <active>: extensions (155 bytes), plottingoptions (675 bytes), disabledtests (215 bytes)
# history: 10 runs folded into the index (109453 bytes of checkpoints not shown; --history keeps them)
## setup
<setupdb version="6">
  <active>Active Setup
    <currentmode>Single Run, Sweeps and Corners</currentmode>
    ...
## test TRAN (enabled=1)
# state test_states/play/tb_amp/spectre/TRAN_active
### analyses
analysis(tran fields enable) (t)
analysis(tran fields stop) "60n"
### outputs
"vmax"  expression = (ymax (v "/OUT" ?result "tran"))  plot = 't
### environmentOptions
(envOpts modelFiles) (("kit.scs" "tt"))
### modelSetup
kit.scs: tt ff
```

On a real ADE XL view the 119 KB database reads as 13 KB and the full `view` of five tests as 37 KB. The contract:

- **Keep-list** = the `SDB_KEEP` tuple at the top of the script; every dropped `<active>` child is reported with its size, so an unknown tag is added with `--keep TAG` (or by editing the tuple) without opening the raw file.
- **History** is folded into one `<entry>` row per run (number, timestamp, result / psf / log names, attributes); `--history` keeps the checkpoints.
- **Path redaction** is on by default: an absolute or home-relative token with at least two slashes loses its head when it ends in a directory slash or a short file extension, and any value of a location-named key (`...Dir`, `...path`, `...file(s)`) is cut to its last segment; hierarchical net names such as `/I1/IN` never qualify. Model file directories are install-specific and belong to the netlist / assembly layer, not to a setup reading -- the section names are what a corner needs. `--keep-paths` prints everything verbatim.
- **Lock stake**: `<db>.cdslck` is read when present (owner host, process, time); the header then says that disk is the last save.
- **Renderers** follow the component file names (`analyses` key / value with the empty lines dropped, `outputs` resolved expressions, `modelSetup` sections grouped per file); an unknown file is rendered by its shape.

## Fallback for an open window: `scripts/ade/ade_read_setup.il`

Load it in the CIW that is already running -- `load("/abs/path/ade_read_setup.il")` -- when the lock stake is present, the window title carries the unsaved marker and the unsaved edits are what you need. `mrMode` `"focus"` (default) probes the session bound to the current window and opens and closes nothing; `"bg"` opens `mrLib` / `mrCell` / `mrView` as a background session, probes it and closes it (it takes the edit lock while open, and refuses to run when the view is not on disk, because `maeOpenSetup` would create it). The report is one `[probe] value` line per probe in raw `%L` form plus one `[ERROR] probe message` line per failed probe; a failed probe never stops the dump. Model file paths are printed as basenames.

| Probe | SKILL | Returns |
|---|---|---|
| sessions | `maeGetSessions()` | the list of session strings |
| window -> session | `axlGetWindowSession(w)`, else `w~>davSession` | the session string |
| tests, corners, variables, parameters | `maeGetSetup(?session s)`, `maeGetSetup(?session s ?typeName "corners")` ... | name lists |
| design variables | `asiGetDesignVarList(asiGetCurrentSession())` | `(("name" "value") ...)`, sweeps as `"start:step:stop"` |
| enabled analyses | `maeGetEnabledAnalysis(test ?session s)` | `("ac" "tran")` |
| analysis options | `maeGetAnalysis(test "ac" ?session s)` | the non-default options only |
| outputs | `maeGetTestOutputs(test ?session s)` | output structs (`->name`, `->expression`, `->plot`, `->save`) |
| environment / simulator options | `maeGetEnvOption(test ?session s)`, `maeGetSimOption(test ?session s)` | option alists |
| run mode, job control | `maeGetCurrentRunMode(?session s)`, `maeGetJobControlMode(?session s)` | strings |
| engine | `asiGetHighPerformanceOptionVal(maeGetTestSession(test ?session s) 'uniMode)` | `"APS"`, `"Spectre X"`, ... |

- `?session` is a string: `?session "fnxSession4"`.
- `maeGetSetup(?typeName "globalVar")` is not a supported type on every release (IC23.1 ISR16 accepts `tests`, `corners`, `variables`, `parameters`); `asiGetDesignVarList` is the portable design-variable read.
- `maeGetAnalysis` returns the non-default options only; the state file's `analyses` is the complete form. When both disagree, the window has unsaved edits or the file is stale -- check the lock stake.
- The `mae*` family exists from IC618 on; on an older install the files are the only complete track.
- SKILL facts the fallback relies on (confirmed under `dbAccess` on IC618): `errset` takes at most two arguments (`errset(expr nil)` traps quietly and leaves the message in `errset.errset`); `return` works only inside `prog`, so `mrMain` is a `prog`; output records are disembodied property lists and are read with `->` (the `~>` form fails on them); a `lambda(() ...)` thunk sees the caller's `let` / `foreach` variables (dynamic scope), which is how one probe helper serves every probe.

## From a setup to a run directory

| Setup concept | Home in a command-line run |
|---|---|
| test (design `lib` / `cell` / `view`) | the netlist exported per `virtuoso-export.md`, or one you already have |
| analysis form fields | the analysis statement of the template (`spectre-grammar.md`) |
| design variables and their sweep | `@@PARAM@@` placeholders plus `sweep_config.json` (`spectre-cli.md`) |
| corners (model sections, per-corner variables) | `@@P@@` on the `include ... section=` line plus per-point variables |
| outputs (expressions) and saved signals | the `save` statements of the template and the post-run expressions of the analysis script |
| simulator options, engine | the `simulatorOptions` line of the template; the `++aps` / preset command options |

Values lifted from `simulatorOptions` arrive in exponent form (`1e-12`); rewrite them with SI suffixes (`1f`) before they enter a run directory -- `spectre_pre_check` rejects scientific notation.

## Gotchas

- The files are the last save; a present lock stake plus the unsaved marker in the window title means the on-disk read may lag behind the GUI.
- `master.tag` names the database; ADE XL's is `data.sdb`.
- The history checkpoints repeat `<active>` and dominate the file -- never grep the whole database for a current value.
- The state directory is `tooloptions.state`, not the test name; hierarchical tests carry `:<n>` suffixes and a `lib:cell:` prefix.
- Empty-valued lines are defaults; `(x fields k)` lines are form fields, `(x options k)` lines are simulator options.
- Result locations in the history may point into a redirected scratch simulation directory, not under the cellview.
- A `.cdslck` left by a crashed session is cleared by its owner only; it does not block reading the files.
- Maestro `active.state` keeps the state of removed tests; filter by the database's test list.
- Reading never needs the model files themselves: the section names and the file basenames are all a corner reproduction needs.

## Verification status

- ADE XL: the on-disk layout, the line grammars and the reader were verified live on IC618 against real `adexl` views (read-only copies; nothing was opened in a Cadence session).
- Maestro: the `maestro.sdb` + `active.state` layout and the component packing are pinned by synthetic fixtures in the reader's self-test only -- not inspected on a live install.
- The SKILL fallback: its syntax and control flow were exercised under `dbAccess` against stub functions; the live `mae*` calls were not exercised in this wave -- treat an `[ERROR]` line on a first live run as a probe to fix, not a setup fault.
