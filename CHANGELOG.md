# Changelog

A stage-level summary of what changed, newest stage last. Both stages belong to the 0.1.x preview line: stage 1 is the released `0.1.0` baseline (2026-11-10) as frozen on 2026-11-27, stage 2 is unreleased. Each bullet is one user-visible change; implementation detail lives in the code and in the `smart-spectre` skill pages.

## Preview stage 1 — the simulator tool set (2026-10-25 → 2026-11-27)

- The plugin ships as a pure, standalone tool set: no dependency on the top-level plugin, no reference to its tools anywhere in the surface, and scripts that run with plain system Python.
- The recommended workflow became a hand-written run directory (`template*.scs` + `sweep_config.json`); the earlier netlist-assembly tool was retired and replaced by `spectre_pre_check`, a pure-JS gate that validates format, sweep-parameter presence and value ranges before anything is submitted.
- The sweep worker and its shared engine landed as plain scripts: `@@PARAM@@` substitution, cross-product and zip grids, per-point directories with `point_meta.json`, a 30 s progress cadence, start/done markers, and smart timeouts that extend once for a license wait and once for new raw output.
- The PSF parser was rebuilt around a two-layer contract: a soft entry that folds every point's failure into a result object (the batch CLI never stops on a bad point) and hard accessors that raise on rule violations for fail-loud consumers. Non-swept STRUCT payloads flatten to `M1:gm`-style keys, and lines that fit no shape become warnings instead of silent loss.
- `post_check` joined the tool surface as the one sanctioned tool-shaped exception to the script-face ruling: a collect-style data-integrity diagnostic that scans every point, enumerates every violation and returns one classified report with zero file artifacts.
- S-parameter tools as a strict convert-then-extract chain: `snp_read` (Touchstone v1, Spectre psfascii `sp.sp`, params CSV) writes a lossless curve CSV, and `snp_extract` derives transformer, inductor, transmission-line and coupled-line parameters from it, with an auto-adjusted port plan echoed for confirmation and a pure-stdlib numeric fallback when numpy is missing.
- `gen_vsch_import` / `gen_vsch_export` assemble ready-to-run command and Cadence SKILL text for the netlist ↔ OpenAccess round trip without executing anything or writing files; `plain_skill` doubles as the paste-into-CIW fallback.
- The bundled `smart-spectre` skill documents the configuration surface as a root page plus companion pages (CLI, grammar, Virtuoso import and export), with the grammar tables kept as the single source for the netlist rules.
- Check parameters resolve through a chain — built-in defaults ← project `check_params.json` ← the calling session's confirmed table — and the retired bias and include-existence checks took their config keys with them.
- Tool families can be switched off individually through a schemastery config (`spectre` / `snp` / `vsch` / `post`), and a change hot-swaps the plugin.
- The repository is English-only with a local pre-commit content gate, and the test suite covers tool metadata and schemas, the pre-check engine, script naming, PSF parsing, worker mechanics and the S-parameter regressions.

## Preview stage 2 — preview feature set (2026-11-27 → 2026-12-04, unreleased)

- The pre-check gained its current rule set: `@@P@@` placeholders on `include` statements (path or `section=` sweeps), an `nf` warning threshold, `m` rejected by default and released per line by `// m-release`, reserved-word and identifier name gates, and template size gates (10 KB warn / 100 KB reject).
- Every pre-check family now judges logical lines — a trailing comment and a backslash continuation are folded first — `netlist_template` must resolve inside the run directory, and the finding list caps at 50 entries while the counts stay complete.
- The `smart-spectre` skill grew to six companion pages: port usage, PSS and HB, load pull, the headless PCell CDF callback page, and a page for reading an existing ADE XL / Maestro setup from disk with no Virtuoso session.
- The skill now ships its own scripts (cdf and ade reference scripts, sweep / load-pull / cascade templates, and the grammar page's runnable companion `spectre_grammar_checks.py`) plus `result_examples`: real-run psfascii for tran, dc, ac, sp and a swept PSS entry, each with a standalone parser and a physics-anchor self-test.
- The deferred-loading gate and its guide tool were removed after the 0.2.3 host silently dropped the registration option; both `snp_*` tools are now always declared, and `snp_extract`'s description was compressed to fit the per-tool token budget.
- Tool descriptions and parameter schemas were compressed across the board, with a regression test pinning the per-tool budget and the long recipes moved into the skill pages.
- Host upgrade to DSH `0.2.3-alpha.3` with `engines.dsh` re-pinned; relative tool paths now anchor to the calling session's workspace instead of the host process's working directory.
- Script-layer hardening: the `csh -c` launch quotes every token, the progress file carries the `partial` per-point outcome, sweep values are written back with SI suffixes, grids above 2000 combinations are refused, params CSVs tolerate a BOM, and a non-positive reference impedance raises instead of producing infinite curves.
- `post_check`'s Python budget went to 300 s, a non-JSON stdout returns a readable error, and the audited status arithmetic is `completed == succeeded + failed + partial`.
- Cross-plugin references were scrubbed from every non-historical surface into "a managed sweep flow" wording, and the Python-side check defaults now exist once.
- A `python_path` config field (an absolute python executable; empty keeps the system python) and one resolver behind every spawn, published as the `dshSmartAnaSim` service for HarnessAMS. An invalid configured path is an error, never a silent drop to `PATH`.
- Test baseline is 86 node tests (76 under `python -m pytest`); a Chinese `README-zh.md` now sits beside the English one.
- The sweep worker no longer reads `*.info` files: its per-point `signals_available` lists the swept files only (`signals_from: psf_info` stays the one path that reads them), which removes the bulk of a raw directory from every point's post-processing; the `smart-spectre` skill now says not to generate `.info` files by default and how to read one when it is the only place a result lives.
- The worker writes a start frame (`running`, 0 of N) before its first point, so a poll that reads the batch directory early sees this run's own state.
