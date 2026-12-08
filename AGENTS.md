# AGENTS.md - HarnessAMS-SmartAnaSim

> Rules for AI agents and human maintainers working in this repo. Read this file before changing anything here. This repo keeps English-only, self-contained content (no references to files outside the repo, the development-history pointer excepted).

## What this package is

- Package `dsh-harnessams-smart-ana-sim` / row id `harnessams-smart-ana-sim`, version 0.1.0; `engines.dsh` locks the verified DSH version. The plugin has no runtime `@deepseek-ai/dsh-*` dependency - tool definitions are built by the local schema compiler in `src/tool.js` - and its sole runtime dependency is `@deepseek-ai/schemastery` for the Config family toggles (installed bundles do not get devDependencies and schemastery is not a host-provided peer, so peer+dev would fail to resolve in installed form; `tests/entry.test.mjs` guards the placement).
- **Positioning**: a PURE TOOL SET, usable on its own - no other plugin required, and no reference to any other plugin's tools in tool descriptions, file headers or skill text. The spectre side is netlist pre-check for hand-written run directories; sweep execution and routine result parsing are script-face (data processing is not tool-shaped), the single sanctioned exception being `post_check`, whose on-demand data-integrity diagnosis is tool-shaped (collect-style, report-only, zero file artifacts). The managed scan flow (submission, monitoring, result retrieval) lives in the HarnessAMS suite's batch channel, which drives this package's workers through the workspace `sim_scripts_dir`.

## Where the details live

| Topic | File |
|---|---|
| module map and implementation contracts (tool schema, family toggles, python resolution, pre-check engine, anchoring, post_check, subagent policy, skill registration) | `src/AGENTS.md` |
| netlist grammar and the published pre-check rule set | `skills/smart-spectre/spectre-grammar.md` |
| operational spectre recipes (runs, run-directory contract, sweep worker and config schema, psf analysis, load pull, cascade) | `skills/smart-spectre/spectre-cli.md` |
| function-to-test map | `README.md` "Test map" |
| publish checklist and tarball content rules | `PUBLISH.md` |
| development history, decision evolution | the root project's stage chronicle and the HarnessAMS repo's `docs/decisions.md` (this repo records no per-wave history) |

## Tool surface (6)

| Tool | Purpose | Face |
|---|---|---|
| `spectre_pre_check` | validate a hand-written run directory (pure-JS engine, no python on the check path) | `src/tools/spectre.js` |
| `snp_read` | convert S-parameter data (Touchstone, psfascii) to a params CSV | `src/tools/snp.js` |
| `snp_extract` | extract passive-device parameters from a params CSV | `src/tools/snp.js` |
| `gen_vsch_import` | assemble ready-to-run text for the netlist -> OpenAccess round trip | `src/tools/vsch.js` |
| `gen_vsch_export` | assemble ready-to-run text for the OpenAccess -> netlist round trip | `src/tools/vsch.js` |
| `post_check` | on-demand collect-style data-integrity diagnostics over a sweep run | `src/tools/post.js` |

The vsch family assembles TEXT only - it never executes anything and never writes files (execution belongs to the caller); each call returns structured schemes plus `plain_skill`, self-contained Cadence SKILL text pasteable into an open CIW as the headless-carrier fallback. Behaviour and recipes: README §3.5 and the skill pages `virtuoso-import.md` / `virtuoso-export.md`.

## Bundled skill

`skills/smart-spectre/` - root `SKILL.md` (scope: pure command-line simulation and parameter sweeps, the index, the Virtuoso round-trip pointer) plus six companion pages: `spectre-cli.md` (the operational page; snp_* tools are out of its scope), `spectre-grammar.md` (netlist syntax with a section per analysis type), `virtuoso-import.md`, `virtuoso-export.md`, `pcell-cdf-call.md` (headless PCell CDF callback invocation) and `ade-setup-read.md` (reading an existing ADE XL / Maestro setup from its on-disk files with no Virtuoso session). The skill's own `scripts/` folder carries the cdf/ade reference scripts, the sweep / loadpull / cascade templates and `spectre_grammar_checks.py`.

## Layout and script layer

- Plugin source under `src/` (entry `src/index.js`, plain JS, no build chain), the bundled skill under `skills/smart-spectre/`, runtime Python under `scripts/{common,spectre,snp}/`, the numpy-fallback backend under `assets/`, tests under `tests/` (bare `node --test` from the repo root; a directory argument fails on Node 24). Every script filename carries its family prefix (`common_*`, `spectre_*`, `snp_*`) even inside subdirectories, and the basenames stay unique so a flat remote upload cannot collide.
- Scripts are plain files spawned by the Node channel under the interpreter `pythonFallback` resolves. Cross-directory imports insert `scripts/` into `sys.path` and use `from common.common_sweep_engine import ...`; there is no `__init__.py` (PEP 420 namespace packages). Worker and adjudication logic lives in the script layer, the netlist pre-check is pure JS, and the grammar page's tables and unit helpers have exactly one runnable form inside the skill - `skills/smart-spectre/scripts/spectre_grammar_checks.py`, self-contained and pure stdlib, which no tool path runs. The runtime `scripts/` tree stays 8 files (common 2 / spectre 3 / snp 3) plus `assets/numfallback.py`.
- **Shared sweep engine** (`scripts/common/common_sweep_engine.py`) owns the data contract every sweep worker must keep: `@@PARAM@@` substitution (an undeclared `@@temperature@@` resolves to 27 degC and lands in `point_meta.defaulted_params` - a warning, never a failed point; other unknown placeholders stay in place and are recorded as unresolved), cross-product / zip combinations (above 2000 is a config error), point directories `00`, `01`, ... (plain decimal from 100), SI-suffix values, atomic `point_meta.json`, `sweep_progress.json` on a 30 s cadence whose succeeded / failed / `partial` counters sum to `completed`, the `.worker_started` / `.compute_node` / `.simulator` markers, and `shlex.quote` on every token of the `csh -c` launch. Simulator-specific execution and parsing stay in each worker; README §3.3 describes the worker and parser surface.
- **snp_***: `snp_extract` takes the params CSV only (raw `.sNp` / `sp.sp` exit 2 with a convert-first hint) and `snp_read` is the converter whose round trip is bit-exact (`%.17g`); numpy is primary with the automatic pure-stdlib `assets/numfallback.py` fallback (`SNP_FORCE_FALLBACK=1` forces it) and both backends must agree (test-asserted); a params CSV is read as `utf-8-sig` with `errors="replace"` and a reference impedance `z0 <= 0` raises `SnpError`. Touchstone v1 ordering is S11, S21, S12, S22 for 2-port files and row-major beyond. The coupled_tl theory gate (default 5.0e-2) is calibrated at 4x the validated reference coupler's off-block residual, and the physicality checks (Re(Z0) resistive-dominant, theta monotonic, theta_e ~= theta_o) must stay - a through-pair grouping can block-diagonalize perfectly and still yield non-physical modal impedances or split thetas. Details: README §3.4.
- **Hard PDK isolation**: PDK paths live only in netlist / assembly-layer configuration, never in agent context; the format, dimension, ideal-value-range and multiplier checks reject at `spectre_pre_check`, before anything is submitted. The netlist layer is the only code path that touches PDK files.
- **Workspace convention (decisions.md §2.1)**: configuration lives per project at `<project>/.harnessams/workspace_config.json` and nothing reads `harnessams.json`. This package's config faces are `python_path` (an absolute python executable; empty keeps the system python) and `spectre_cmd`, resolved as the `--spectre-cmd` argument, then the run's `sweep_config.json` `spectre_cmd`, then `PATH`. The project's `workspace.sim_scripts_dir` points at this package's `scripts/` tree.
- **Language rule** (suite-wide): in-plugin functionality is JS single-implementation by default; Python is confined to four classes - code that must run where the data is, S-parameter numerics that need numpy, assets bundled with a skill, and development/test helpers under `tests/`. Assembly scripts a project writes for itself are user code outside these classes. This package owns the suite's one python resolver, published as the `dshSmartAnaSim` service, and no spawn in either plugin looks for a system python on its own.
- **Tests and validation**: `node --test` from the repo root (91 tests) plus the python self-tests, which also collect under `python -m pytest tests` (77 passed); python self-tests run as plain scripts under `python -B` so they never write `__pycache__` into the repo. `tests/manual/compare_spectre_runs.py` is the node1 foreground-versus-batch acceptance helper (not shipped). Runtime artifacts (netlists, simulation outputs, report intermediates) are written into the project's run directories, never committed, and scripts take explicit paths from the tool arguments to survive CWD drift.

## Repo rules

- **Wording rule**: "SKILL language" / "SKILL script" always means the Cadence SKILL language - the language itself, never necessarily a file on disk; lowercase `skill` or the bare word means a DSH plugin skill (like the bundled `smart-spectre`). Applies to README, docs, tool descriptions and skill text.
- **Markdown style rule**: every `.md` file keeps one paragraph per line - no manual hard-wrapping inside a paragraph (repo-wide, bundled skill pages included). Exempt from merging: YAML frontmatter, fenced code blocks, tables, list-marker lines, and intentionally indented command blocks.
- **No per-wave development history**: this file and README describe current state only - never wave, retirement or migration history.
- **Content gates** - a local pre-commit hook under `.git/hooks/` (untracked; recreate it after a fresh clone) scans the staged index and refuses the commit when a scanner itself fails. (1) Fixture hygiene: tests and docs never carry real cluster account tokens, private-net IPs, local drive paths or the dev machine name - use the neutral placeholders (`op`, `test_user`, documentation-range `192.0.2.x` IPs, `D:/proj/...`). (2) English-only content: no CJK scripts or fullwidth punctuation anywhere in the staged tree and no non-ASCII file names. The gate's built-in exceptions are the bilingual face: `README-zh.md`, `src/locale/zh.json` and the `'key': 'text',` zh dictionary lines of a `src/client.js` / `src/client/noUI.js`, which this package does not ship; write any other such character as a `\uXXXX` escape.
- **Commits**: local commits are at the agent's discretion (no per-commit approval needed); pushing is always manual - automated flows must never push. Messages in English (`<verb> <scope>: <summary>`), one topic per commit.
