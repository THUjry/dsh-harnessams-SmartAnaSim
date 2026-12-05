# tests/data/psf — hand-written psfascii fixtures

Small hand-written Spectre psfascii (PSF ASCII) fixtures used by `tests/psf_parse_test.py` and `tests/spectre_worker_test.py`.

| Path | What it exercises |
|---|---|
| `point_ac/netlist.scs.raw/ac.ac` | Swept AC data: a complex `VOUT`, three frequency points, and a delta-compressed middle step that carries no `VOUT` value — the parser must back-fill NaN between snapshots. |
| `point_ac/netlist.scs.raw/dcOp.info` | Non-swept operating-point scalars, fed to `signals_from=psf_info`. |
| `bad/netlist.scs.raw/notes.txt` | No parseable PSF data — the error-path fixture. |
