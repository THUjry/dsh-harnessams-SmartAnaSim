# pcell-cdf-call — headless PCell CDF callback invocation (dbAccess / ocean / virtuoso)

Companion page of the `smart-spectre` root skill for the PDK device-parameter face. Direction: extract CDF parameters and the callback-computed derived quantities (total width, diffusion areas and perimeters, sa/sb/sd, the WPE terms sca/scb/scc on kits that model them) without a GUI, without a CIW and without a schematic instance — the outputs fill the netlist literal-value slots of `spectre-cli.md` (cascade assembly) and pair with the instance-side writeback recipe of `virtuoso-import.md` ("Parameter writeback"). Reference scripts ship in this skill's `scripts/cdf/` folder. Recipes verified live on IC618 against a TSMC 65 nm kit.

## Entry ladder — dbAccess, then ocean, then virtuoso

| Entry | Use when | Startup |
|---|---|---|
| `dbAccess -load <script>.il` | the script stays inside db/dd/tech/cdf (+ ipc) | sub-second |
| `ocean -nograph -restore <script>.il` | the script needs application-layer SKILL, or simulation afterwards | tens of seconds |
| `virtuoso -nocdsinit -nograph -restore <script>.il` | same needs, the last resort | on the order of two minutes |

The ladder step follows the function families the script calls, not speed:

| Family | Examples | dbAccess | ocean | virtuoso |
|---|---|---|---|---|
| `db*` `dd*` `cdf*` `tech*` `ipc*` | `ddGetObj`, `cdfGetBaseCellCDF` | yes | yes | yes |
| `pc*` | `pcDefinePCell`, `pcParamClass` | partial | yes | yes |
| `art*` | `artError`, `artWarning` | no — stub it | yes | yes |
| `sch*` `le*` `ge*` `hi*` | `schCheck`, `hiOpenForm` | no | yes | yes |
| ADE / simulation | `asiRunSimulation`, `ocnSetXLMode` | no | yes | no |

`*WARNING* (defmethod): unknown class pcParamClass ...` on dbAccess is normal. `*Error* ... undefined function` means the script left the dbAccess face — move one step up the ladder. A grid sweep runs inside ONE process (process startup and the kit's libInit.il are paid once; every further grid point costs milliseconds). Judge ocean/virtuoso carriers by printed markers and output files, never by the exit code, and pin `CDS_LOG_VERSION=pid` so concurrent runs keep their CDS.log apart.

## Mechanism conclusions

- The derived quantities are computed by the CDF callbacks — SKILL functions the kit loads — not by the pcell (the pcell draws geometry only; `dbRecreate` does not refresh them).
- Callbacks read and write the global `cdfgData`; it is non-nil only while bound (form evaluation, or the manual binding below). At the CIW top level it is nil.
- The kit's `libInit.il` loads automatically on the first library access (`ddGetObj`) and cannot be skipped; it pulls in the compiled contexts and plaintext SKILL under `xxxxN65/../skill` (the sibling directory of the library path). Every callback call must come after that first access.
- `.cxt` (compiled) and `.ile` (encrypted) files load only inside a Cadence runtime — dbAccess, ocean or virtuoso. There is no out-of-runtime route, and no Python route, to the callbacks.

## The Base-CDF call recipe (no instance, no GUI)

Run contract: a scratch directory holding only the `cds.lib` and the scripts — never write inside the kit tree. The cds.lib defines the kit library plus the Cadence support libraries:

```
DEFINE tsmcN65 xxxxN65
DEFINE analogLib <install>/tools/dfII/etc/cdslib/artist/analogLib
DEFINE basic <install>/tools/dfII/etc/cdslib/basic
DEFINE cdsDefTechLib <install>/tools/dfII/etc/cdsDefTechLib
```

The core sequence (full scripts in this skill's `scripts/cdf/` — copy them beside the cds.lib, set the variable block at the top of each file, then run `dbAccess -load <script>.il` from that directory):

```skill
ddGetObj("<lib>")                        ; first library access -> libInit.il
cdf = cdfGetBaseCellCDF(ddGetObj("<lib>" "<cell>"))
foreach(p cdf~>parameters                 ; seed every value from its default
  when(p~>value == nil p~>value = p~>defValue))
cdfgData = cdf                            ; bind the global the callbacks use
;; set each driver, then invoke the kit callback named by the dump table
p = cdfFindParamByName(cdf "<driver>")
p~>value = "<value>"
errset(evalstring(p~>callback) t)
```

Rules:

- Invoke the kit's callbacks directly, per driven parameter, through the callback field of the dump table. The `CCSinvokeCdfCallbacks` / `CCSinvokeInstCdfCallbacks` helpers do not exist on IC618 (support-article attachments, not tool content).
- Values written into the Base CDF live in process memory only. Never call `cdfSaveCDF` on it.
- Set every driver and run its callback before reading back; the driver order is the invocation order.
- Dump first: parameter names, types and semantics vary per kit (width can be per-finger or total; the callback-enable switch is cyclic; some names are read-only mirrors). The dump table is the authority.

| Script | Purpose |
|---|---|
| `scripts/cdf/cdf_dump.il` | read-only dump of the parameter table (name, type, defValue, callback, editable, prompt) — run it first |
| `scripts/cdf/cdf_call.il` | one point: seed, bind, set the driven list, invoke, print the read-back list |
| `scripts/cdf/cdf_sweep.il` | the grid: fixed + swept lists, one process, artError stub installed, TSV output |

## Recommended flow

- dbAccess runs on the kit: fill the netlist literal slots with the formula-computable derived quantities, leave the non-formula ones empty, and compute the per-device values with single-point calls (`cdf_call.il`) late in the design, once the geometry is final. A quantity is formula-computable when the formula still matches the callback on points that did not participate in the fit — everything else is callback-only.
- dbAccess does not run on the kit: with the user's approval, build a LUT grid first (`cdf_sweep.il`) and design by table lookup — the upper ladder entries are too slow for ad-hoc per-point runs.

## Gotchas

- Out-of-range input under dbAccess aborts the callback (`artError` is artist-layer): the driver keeps the illegal value and the derived values stay stale. Install the stub (both scripts carry it) and check the `errset` return on every invocation.
- Keep grid ranges inside the kit's limits and away from the exact minimum (lmin/wmin): the callback's behavior at the minimum breaks the derived quantities.
- `-restore` is one `load()` of the file; `-replay` pastes line by line into the CIW. Use `-restore`.
- There is no reliable stdout: printf lands in the `-log` file (version-dependent, also in the redirected stream). Machine consumers read the TSV outputs.
- A missing `exit()` at the end hangs the process.
- A site wrapper script can swallow the carrier flags — call the real executable under `<install>/bin` by absolute path.
- `m` does not enter the single-device derived quantities — do not sweep it.

## Failure modes (each verified live)

- `loadContext` on the kit's `.cxt` directly, bypassing libInit: the callback functions get defined, but no CDF object exists — `cdfGetBaseCellCDF` needs `ddGetObj`, and `ddGetObj` always runs libInit.
- A callback invoked before any `ddGetObj`: `undefined function` — looks like the kit lacks it.
- `artError` missing (dbAccess without the stub) plus an out-of-range value: the callback aborts and the row silently carries stale derived values.
- The callback-enable switch (e.g. a WPE flag) left at its default off: the terms stay at their zero defaults.
- Width semantics reversed (per-finger vs total): silently wrong derived values — the dump table is the authority.
- `cdfSaveCDF` on the Base CDF: the scratch values are written back into the PDK library.
- Calling `CCSinvokeCdfCallbacks` / `CCSinvokeInstCdfCallbacks` on IC618: `undefined function`.
- Waiting on stdout: nothing arrives — read the TSV / the `-log` file.
