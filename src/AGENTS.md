# AGENTS.md - HarnessAMS-SmartAnaSim `src/`

> Module map and implementation contracts for the plugin source. The repo-root `AGENTS.md` carries the repo rules and the tool surface; this file carries what a change inside `src/` must respect. Current state only - development history lives in the root project's chronicle, decision rationale in the HarnessAMS repo's `docs/decisions.md`, host-level pitfalls in the root project's `AGENTS.md`. This file is a development aid and is excluded from the npm tarball (`package.json` `files[]` negation).

## Modules

| File | Role |
|---|---|
| `index.js` | plugin entry (plain JS, no build chain): the schemastery `Config` family toggles, `toolDefinitions(ctx, config)`, tool and skill registration, and the `apply` that publishes the python resolver as the `dshSmartAnaSim` cordis service |
| `tool.js` | compiles the author-facing parameter DSL into the object-rooted JSON Schema the registry projects to the model; `required` may only be `true` (omit it for optional) |
| `py.js` | the suite's one python resolver `pythonFallback()` plus `runPython`: every tool spawns a plain script from `scripts/` in a fresh process under the resolved interpreter |
| `precheck.js` | the pure-JS Spectre netlist pre-check engine (no python on the check path) |
| `anchor.js` | resolves a relative tool argument against the calling session's project root through the optional workspace-registry channel |
| `subagent.js` | subagent identity and per-session state policy; the source of truth for the byte-identical copy the HarnessAMS package mirrors |
| `skills.js` | registers `skills/<name>/SKILL.md` into the host `ctx.skills` catalog (name + description only, bodies load on demand), `resourceBase` = the skill directory |
| `tools/spectre.js` | `spectre_pre_check` face |
| `tools/snp.js` | `snp_read`, `snp_extract` faces (both always declared) |
| `tools/vsch.js` | `gen_vsch_import`, `gen_vsch_export`: pure text assembly, never executes and never writes |
| `tools/post.js` | `post_check` face: pure orchestration over the python collector |
| `locale/en.json`, `locale/zh.json` | plugin-manager display metadata, exported at `./locale/*.json` |

## Contracts

1. **Tool schema**: `tool.js` is a local compiler because a dev-mount loads the plugin by absolute path and `@deepseek-ai/dsh-tools` may not resolve; the raw DSL must never reach the registry. `tests/entry.test.mjs` asserts every tool's schema, required list, enum and output shape.
2. **Family toggles**: `Config` carries `spectre` / `snp` / `vsch` / `post` booleans (default `true`) and `python_path` (a string, empty = the system python); changing the config hot-swaps the plugin. `toolDefinitions` trims a family only on an explicit `false` (`!== false`, so `undefined` never trims), and the `~standard` validate hook must stay a real schemastery schema because cordis `resolveConfig` calls it directly. This package ships no browser half, so the toggles are edited through the profile config layer.
3. **Python resolution**: `pythonFallback()` takes the configured `python_path` (absolute; a relative or non-startable value is an error, never a silent fallback to the system python), else the system `python`, then `python3`; candidates are probed once (version, `sys.executable`, numpy presence) and cached, and `command: null` means this host has no python. `runPython` uses nothing else, and no other module in either plugin looks for a system python on its own.
4. **Pre-check engine**: five independent families (language format, sweep-parameter presence, value gates, reserved words, identifiers) run over the template named by `sweep_config.netlist_template`, which must resolve inside the run directory. Check parameters are the built-in defaults with the caller's optional `check_params` object merged over them per key, fail-open (an off-spec key keeps the default and is reported as a `check_params:` warning); the engine reads nothing beyond the run directory, and a managed-flow caller passes the session's confirmed table explicitly. Every family judges logical lines: a trailing `//` comment and a backslash continuation are folded first, so the code half and the comment half are read separately. Findings cap at 50 entries with a `(+N more ...)` tail while `checks[]` keeps the original count. The detailed rule set (placement, name discipline, value form, ranges, the tiered `m` semantics, the template size gates) is the bundled skill's `spectre-grammar.md` - that page is the single published statement of the rules.
5. **Anchoring**: only the read / check tool faces anchor relative arguments; the vsch host paths (`netlist_file`, `devmap_file`, `run_dir`, `si_env`) name files on the machine that runs the schematic tools and are deliberately left unanchored.
6. **post_check**: argparse owns the exactly-one-input rule and every check lives in `scripts/spectre/spectre_post_check.py`; the child runs under a 300 s budget and a non-JSON stdout comes back as a readable error carrying the last five lines, never a bare parse failure. The report rides in the tool result and leaves zero file artifacts.
7. **Subagent policy**: edits to `subagent.js` land here first and are mirrored byte-identical into the HarnessAMS package; on divergence this copy wins, and a test guards the byte identity.
8. **Skill registration**: the `skill` tool renders a body with a base-directory hint but never enumerates the directory, so the root `SKILL.md` must name every companion page explicitly (`tests/entry.test.mjs` pins the gate).
