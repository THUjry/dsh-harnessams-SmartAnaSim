---
name: smart-spectre
description: >
  Pure command-line Spectre runs and parameter sweeps — the spectre-cli page
  (direct runs, the write/pre-check layer, the sweep worker and sweep_config
  schema, psf analysis, cascade assembly), the spectre-grammar page for
  netlist syntax and per-analysis particularities (AC, sp with
  paramtype=yz, PSS and HB), two Virtuoso round-trip pages, plus a
  pcell-cdf-call page for headless PDK CDF callbacks. Trigger on spectre
  netlist format, sweeps, command-line simulation, or PDK CDF parameters.
---

# smart-spectre — pure command-line Spectre simulation & parameter sweeps

This package is a pure tool set, usable on its own: `spectre_pre_check` validates hand-written run directories, the `snp_*` tools read S-parameters, `post_check` diagnoses run-directory data integrity on demand (when results look wrong, not as routine pipeline), and the sweep worker plus the analysis scripts under `scripts/` (a sibling of this skill's directory — resolve `../scripts/...` against this skill's base directory) run directly with plain `python`. This skill's own `scripts/` subfolder ships the copyable reference and example scripts the pages name: CDF callback invocation under `scripts/cdf/`, an example run directory under `scripts/sweep/`, and load-pull / cascade templates under `scripts/loadpull/` and `scripts/cascade/`. Its `result_examples/` subfolder ships real-run psfascii datasets with one standalone parser per analysis — tran, dc, ac, sp and a 10 dBm swept-PSS entry with both fd and td files — under one RC low-pass family. The skill's scope is the command-line side: **how to run simulations without a GUI and how to sweep parameters**. Two content pages carry it, plus the Virtuoso round-trip pair and the headless CDF-call page:

- `spectre-cli.md` — the operational entry page: running spectre headlessly, the write layer (hand-written run directories and the `spectre_pre_check` contract — netlist format rules, SI-suffix values, the temperature default), the run-directory contract, the sweep worker CLI and the full sweep_config.json schema, the psf analysis script, the post_check diagnostics, the load-pull (`lphb`) recipes, and the netlist-level cascade assembly (the `snp_*` tools carry their own descriptions and are out of scope)
- `spectre-grammar.md` — spectre syntax essentials with a section per analysis type: `@@PARAM@@` template rules, the Spectre-vs-SPICE rules, reserved words and name forms, and units, the instance-multiplier `m` tiered semantics (rejected by default, `// m-release`), AC excitation, S-parameter `paramtype=yz` matrix output and result organization, the PSS and HB sections, and the Port usage chapter (large signal, small signal, PAC)
- `virtuoso-import.md` — netlist -> OA: the round-trip charter and tool surface, spiceIn recipes (devmap six constructs, termOrder, place_only ladder), symbol + `<cell>_tb` generation, the CDF parameter-writeback five-step, F2 re-import
- `virtuoso-export.md` — .oa -> netlist: si / ocean / cdlOut / plain-SKILL routes, the tune-writeback-diff round trip, ocean batching with per-run CDS.log isolation
- `pcell-cdf-call.md` — headless PCell CDF callback invocation: the dbAccess -> ocean -> virtuoso entry ladder with its capability boundary, the Base-CDF route (no instance, no GUI), the reference scripts in this skill's `scripts/cdf/`, the artError stub, and the formula-fill vs LUT flow

## Virtuoso schematic round-trip (pointer)

Schematic-level round-trip work (netlist <-> OpenAccess via the `gen_vsch_import` / `gen_vsch_export` tools) is outside the command-line scope and lives in the two companion pages above: `virtuoso-import.md` (netlist -> OA, the workflow charter, the tool surface and the fallback ladder) and `virtuoso-export.md` (OA -> netlist routes). The `gen_vsch_*` tools assemble ready-to-run text and never execute anything — every scheme also carries a `plain_skill` variant pasteable into an open CIW.

## Beyond this skill (external reference)

Runtime simulator knowledge that this skill deliberately does not duplicate lives in the open-source virtuoso-bridge-lite project's spectre skill (`https://github.com/Arcadia-1/virtuoso-bridge-lite/tree/main/skills/spectre`): simulation-mode / precision presets and their measured accuracy ordering (`spectre`/`aps`/`cx`/`ax`/`mx`/`lx`/`vx`), output-size control (save lists, strobing, output format), transient-noise (`tranNoise`) configuration, and Verilog-A-for-speedup experience rules. Reach for it the same way on any other option word or analysis type this skill does not cover; the runtime gotchas from the same source are already inlined in `spectre-cli.md`.
