![HarnessAMS: the engineer rides in the carriage while the robot drives, and two horses — LLM and EDA TOOLS — pull the load](docs/images/cover.png)

# HarnessAMS-SmartAnaSim

[Chinese](README-zh.md) | **English**

<!-- The intro is the plugin locale's meta.description (`src/locale/en.json`) verbatim; change the locale first, then this line. -->
**Intro**: SmartAnaSim implements the CLI-ification of EDA tools and provides direct computation on data formats such as sNp. Its main functions: gate netlists before a run, handle S-parameters, assemble schematic round-trip commands, diagnose run data on demand — plus a directly runnable sweep worker and parsing scripts, and the bundled configuration skill. Pure tools, usable standalone.

## Related documents

| Document | Contents |
|---|---|
| [HarnessAMS repo README](https://github.com/THUjry/HarnessAMS/blob/main/README.md) | The top-level plugin: the four install steps, design philosophy, the plugin split at a glance, security boundaries |
| [HarnessAMS `docs/dependenciesIntro.md`](https://github.com/THUjry/HarnessAMS/blob/main/docs/dependenciesIntro.md) | Dependency components: the DSH host, the dsh-ssh remote channel, Windows workspace permissions, and this repo's place in the chain |
| Skill `skills/smart-spectre/` | A root page plus six companion pages, its own scripts and `result_examples/` |
| Scripts `scripts/{common,spectre,snp}/` | The sweep worker, the psfascii parser, S-parameter computation, the common sweep engine and the pure-stdlib fallback |
| Tests `tests/` | Self-tests and fixtures; the function-to-test mapping is the Test map table in `src/AGENTS.md` |
| `PUBLISH.md` / `CHANGELOG.md` / `SECURITY.md` | Release runbook, change log, security policy |

## 1. Design philosophy

**Pure tools, runnable on their own.** The 6 tools register independently, each with its own description; the parsing and diagnostic scripts are plain Python and run on any host that has Python. This repo covers four things — "is the netlist right, how is the data read, how does the schematic round-trip, is the result broken" — while submission, monitoring and retrieval of a sweep belong to the top-level plugin.

**The netlist is the interface.** The only contract of a run directory is `template*.scs` + `sweep_config.json`: the template uses `@@P@@` placeholders and references parameters by name, while the config describes the parameter grid, the sweep mode, the Spectre command and arguments, the output format, the template file, the timeout and the parallelism. The contract itself is readable text — the format is public and all state lives in files.

**Data stays out of the context.** Raw psfascii can be large, and pushing it into the model context is both expensive and lossy; parsing and metric computation are scripts that run on the host holding the data, and the model only sees the condensed conclusion. The tool surface keeps only what genuinely needs a tool shape.

**Checks come first, artifacts are zero.** The pre-check finishes before submission, so a bad netlist is stopped before it reaches the simulator (released explicitly after a human review when needed); `gen_vsch_*` outputs runnable command and SKILL text and leaves the writing to the human; `post_check` outputs a diagnostic report and leaves the data untouched.

## 2. Install and requirements

### Requirements

- **Python 3**: the sweep worker, psfascii parsing, S-parameter computation and data diagnostics are all plain Python scripts, so `python` on PATH must work.
- **Spectre**: to run a sweep, the machine executing it needs Spectre and its license. The 6 tools themselves are pure file operations — the pre-check runs in JS, the S-parameter tools read existing data, the round-trip tools assemble text — so they work as soon as they are installed.
- **PDK**: the pre-check reads only the netlist and its include lines; model-library files stay where they are.

### Install

Once DSH is installed, add this plugin through the plugins page's "Add plugin" plus the GitHub link.

Start DSH (`dsh --profile web`), click "Add plugin" in the top-right corner of the plugins page, paste the link below into the input box and confirm:

```
https://github.com/THUjry/dsh-harnessams-SmartAnaSim
```

Installation pulls this repo as an npm package, writes it into the current profile and activates it; when it finishes, the plugins page gains a HarnessAMS-SmartAnaSim row — confirm it is enabled and restart DSH once so the new member takes effect. To use the top-level HarnessAMS sweep channel and reports, add dsh-ssh and HarnessAMS the same way; on its own, this plugin is self-sufficient.

## 3. The tool surface

### 3.1 Feature overview

| Area | What it does | Tools / skills |
|---|---|---|
| Netlist pre-check | Pure JS checking, nothing executed and nothing written: format, sweep parameters, ideal R/C/L value ranges, multiplier gates, reserved words and identifiers, the template size gate | `spectre_pre_check` |
| S-parameters | Convert first, then extract: Touchstone / psfascii / params CSV → a per-frequency S/Z/Y curve CSV plus a summary; from that CSV, extract transformer, inductor, transmission-line and coupled-line parameters | `snp_read`, `snp_extract` |
| Virtuoso round trip | Only assembles runnable command / SKILL text, never executes and never writes files; on failure, paste the text into an already-open CIW as the fallback | `gen_vsch_import`, `gen_vsch_export` |
| Post-run diagnostics | Collect-style data-integrity scan, classified into a report; it never repairs data | `post_check` |
| Script face | The sweep worker and the psfascii parser run as plain Python; the data is never moved into the context | `scripts/spectre/*.py` |
| Configuration skill | A root page plus six companion pages: CLI usage, syntax and reserved words, import/export recipes, PCell CDF invocation, reading an ADE setup | skill `smart-spectre` |

Result parsing is a **script face**; `post_check` is the only one of them that takes a tool shape — when results are empty or incomplete, it is a diagnostic action rather than a pipeline step.

### 3.2 Netlist pre-check: five families plus the size gate

- **Format**: `simulator lang=spectre`, SPICE directives rejected, LF/ASCII, no scientific notation (SI suffixes or plain decimals only), bare geometry numbers interpreted as metres;
- **Sweep parameters**: `@@P@@` and the parameters in `sweep_config.json` must correspond in both directions; `@@temperature@@` is exempt on a simulatorOptions line (an undeclared one is only a warning, and the worker fills 27 °C), every other undeclared placeholder is an error; an include-only sweep needs no parameters statement;
- **Value ranges**: ideal R/C/L accept only literals or bare parameter names (expressions rejected), with R 0.1 Ω–1 MΩ, C 1 fF–1 µF, L 0.1 pH–10 nH; `r/c/l=0` counts as a legal degenerate element; `nf` a positive integer 1–128, with a warning at or above `nf_warn` (default 50); `m` rejected by default (including `m=1`), released by a same-line `// m-release` and then 1–1000;
- **Reserved words**: a collision with the merged official tables on an instance / subckt / model / net / parameter name slot is an error (`in` / `out` / `input` / `output` / `invisible` / `unprotect` / `visible` stay legal as net names; `m` belongs to the multiplier gate);
- **Identifiers**: `^[A-Za-z_][A-Za-z0-9_]*$`; net names may additionally be pure integers or carry `!`; backslash escapes are banned outright;
- **Size**: a template above 10 KB warns and above 100 KB is rejected (split large definitions into included files).

Every family judges logical lines: a trailing `//` comment and a backslash continuation are folded first, so the value / notation / parameter / placeholder checks read the code half and the `m-release` release reads the comment half. Check parameters are the built-in defaults, with the optional `check_params` argument merged over them per key (an off-spec key keeps the default and warns); a managed sweep flow passes the session's confirmed table this way, a direct caller may hand-write one — the format is the smart-spectre skill's. The finding list caps at 50 entries with a `(+N more …)` tail, while the counts keep the full number.

### 3.3 Worker and parsing

The worker is a plain Python script. For each parameter point it writes `NN/netlist.scs`, runs Spectre and collects `NN/netlist.scs.raw/` (psfascii), `NN/spectre.out` and `NN/point_meta.json`; it records the toolchain it measured itself (interpreter, resolved Spectre, hostname) into `sweep_progress.json`, and the top-level repo's self-check can pin those values into the project configuration. The default command arguments after deduplication are `+lqtimeout 900`, `-maxw 5`, `-maxn 5`, `++aps` (`+preset aps` triggers SPECTRE-132), `+mt`, `+logstatus`; the `csh -c` launch path quotes every token. Sweep values are written back with SI suffixes, and a cross grid above 2000 combinations is refused as a configuration error. Besides succeeded and failed, a point has a third outcome, `partial` (non-zero exit with raw output present), and the three sum to `completed`. Before its first point the worker writes a start frame to `sweep_progress.json` (`running`, 0 of N) and then refreshes it every 30 s; it never reads the `*.info` files of a raw directory — the per-point `signals_available` lists the swept files, and `signals_from: psf_info` is the one opt-in that reads them.

The parser turns psfascii (`ac.ac`, `dc*.dc`, `tran*.tran`, `*.info`) into per-point JSON (Re/Im pairs plus an index), optionally with long CSV curves. The entry is soft: each point's failure folds into the result object (`success|partial|failure|error`), so batch processing never stops on a bad point; the accessors are hard: `scalar` / `vector` / `axis` / `frequency_hz` raise when a rule is violated. Non-swept VALUE lines flatten one level of STRUCT into `M1:gm`, `M1:gds`; a line that fits no shape becomes a warning instead of being silently dropped. `--raw-dir` may also point straight at a standalone `.sp` file.

### 3.4 S-parameters

The chain is strictly convert-then-extract: `snp_read` accepts Touchstone v1 (`.s1p`–`.sNp`), Spectre psfascii `sp.sp` (S/Y/Z) or a params CSV, and writes a per-frequency S/Z/Y curve CSV (lossless `%.17g` round trip) plus a summary (header information, band statistics, a reciprocity diagnostic); `snp_extract` accepts only that params CSV, and raw `.sNp` / `sp.sp` inputs exit 2 with a convert-first hint. All math runs on Z parameters, with the port reference impedances taken into account.

`snp_extract` by type: transformer (2–6 ports, L1/L2, Q1/Q2, k, two SRFs, Gmax), inductor (1–3 ports, L/Q/SRF), tl (2 or 4 ports differential, Zc/γl/θ, `--length-m` adds εeff and per-unit-length loss), coupled_tl (4 or 8 ports differential, even/odd mode Z0e/Z0o/θ/k and `theory_ok`, gate default 5.0e-2, calibrated at 4× a validated reference coupler, overridable with `--theory-gate`). The port model supports `coil` / `coil1` / `coil2` / `ct` mapping and `--se` grounding; an unphysical result triggers a port-plan adjustment and echoes `port_plan`, while still exiting 1. The numeric backend prefers numpy and falls back automatically to the bundled pure-stdlib implementation when it is missing (`SNP_FORCE_FALLBACK=1` forces it); a test guarantees the two agree.

### 3.5 The Virtuoso round trip

The two tools only assemble text, they never execute:

- `gen_vsch_import`: `param` (a spiceIn `-param` parameter file, `+PLACE_ONLY` label connectivity by default), `cli` (standalone spiceIn flags, full place and route), `plain_skill` (self-contained SKILL text: conn2Sch + symbol + `<cell>_tb`, pasteable into an open CIW);
- `gen_vsch_export`: `si` (`si -batch -command nl`, needs a one-time CIW-generated si.env), `ocean` (headless, per-run CDS.log isolation, no si.env), `cdlout` (CDL/LVS vocabulary on a SKILL carrier), `plain_skill` (OCEAN/SKILL text, zero startup).

`netlist_file` / `devmap_file` / `run_dir` / `si_env` are **Virtuoso host paths**, deliberately not anchored to the session workspace (they name files on the machine that runs the schematic tools). When a headless carrier fails, `plain_skill` is the F1 fallback: paste the text into the CIW the user already has open and copy the echo back. The recipes and pitfalls (devmap construction, termOrder matching, the place_only ladder, generating si.env, CDS.log isolation, the CDF parameter write-back steps) are in the skill pages `virtuoso-import.md` / `virtuoso-export.md`.

> **Wording rule**: in this repo, "SKILL language" / "SKILL script" always means the Cadence SKILL language (the language itself, not necessarily a file on disk); lowercase `skill` or the bare word means a DSH plugin skill such as `smart-spectre`.

### 3.6 Post-run integrity diagnostics

`post_check` is the collect-style inversion of the parser's strict rules: every point is scanned (bad points are reported, never skipped), every violation is caught and enumerated (no raising at the first bad point), and the result is one classified JSON report — an issue list with severity / check / point / file / key, per-check counts, per-point records, a capped issue list, coverage against `sweep_progress.json` and errlog tails; zero file artifacts. The input is `work_dir` (a sweep run directory) or `raw_dir` (one point's raw directory), exactly one of the two. The checks cover: coverage and status arithmetic (`completed == succeeded + failed + partial`), exactly one `*.raw` per point, parseability through the soft entry, the axis rules (real, strictly increasing, violations enumerated exhaustively), per-signal vector rules (NaN gap counts), the `point_meta.signals` scalar rules and VALUE lines the parser dropped. The JS side is pure orchestration; every check lives in `scripts/spectre/spectre_post_check.py`. The Python child runs under a 300 s budget, and a stdout that is not JSON comes back as a readable error carrying the last five lines instead of a parse failure.

### 3.7 The smart-spectre configuration skill

The skill is a root page plus six companion pages: `spectre-cli` (direct runs, the run-directory contract, the worker and `sweep_config.json`, the PSF parsing script, `post_check`, load pull, cascade assembly), `spectre-grammar` (template syntax, the three-tier `m` semantics, reserved words and identifiers, a section per analysis type), `virtuoso-import`, `virtuoso-export`, `pcell-cdf-call` (headless PCell CDF callback invocation) and `ade-setup-read` (reading an ADE XL / Maestro setup from disk without starting Virtuoso). The root page must name every companion page — the loader does not enumerate the directory. The skill ships its own `scripts/` (cdf and ade reference scripts, sweep / loadpull / cascade templates, and `spectre_grammar_checks.py`, the runnable companion of the grammar page) and `result_examples/` (real-run data for tran / dc / ac / sp and a swept PSS, each with a standalone pure-stdlib parser).

### 3.8 Tool family switches

Each family registers unless its DSH plugin-config switch is explicitly set to `false` (all default to `true`, i.e. the full 6-tool surface); after a config change cordis hot-reloads the plugin, so no restart is needed.

```json
{ "spectre": true, "snp": true, "vsch": true, "post": true }
```

This package ships no browser half, so these switches do not appear on the plugin manager's settings page — change them through the profile config layer.

### 3.9 Running the scripts without the plugin

Both the worker and the parser run without the plugin: any host with Python will do (the worker needs Spectre on that host). Put this repo or the npm package in any directory; `<pkg>` is that directory:

```bash
python <pkg>/scripts/spectre/spectre_sweep_worker.py --work-dir <run dir> [--max-parallel 8] [--spectre-cmd spectre]
python <pkg>/scripts/spectre/spectre_psf_parse.py  --work-dir <run dir> [--format csv]
```

## 4. Security boundaries

- **Only plain Python scripts are spawned.** The plugin starts the scripts under `scripts/` through the system `python`; they write only their own artifacts inside the run directory they were given, every other file on the host stays as it was, and credentials are held by dsh-ssh.
- **The artifacts are static HTML.** This plugin hands reports to the top-level plugin's report viewer; add an authentication layer before exposing reports to an untrusted network.
- **Credentials and SSH connections belong to dsh-ssh.** Hosts, passwords and connection state all live in dsh-ssh's configuration.
- **Hard PDK isolation.** The pre-check reads only the netlist and its include lines; model-library files stay where they are, and model sections and simulator setup come only from simulation logs the user provides.
- **The execution surface is kept to the necessary minimum.** `spectre_pre_check` is pure JS; `gen_vsch_import` / `gen_vsch_export` only assemble text; `post_check` only reports. The worker and the parser write only their own artifacts inside the run directory.
- **Data stays on the data host.** Parsing and diagnostics run where the data sits; what comes back into the context is the condensed conclusion, not the raw psfascii.
- **Deletion and the recycle bin belong to the top-level plugin.** This package is read-only with respect to data.

### Supported versions

| Version | Supported |
|---|---|
| 0.1.x (preview) | yes |

Please report vulnerabilities through this repo's GitHub private reporting (Security ▸ Report a vulnerability).

License: [MIT](LICENSE)
