# result_examples -- real-run psfascii datasets and standalone parsers

Five analysis types (tran, dc, ac, sp, pss), one RC low-pass family, one self-contained parser per analysis. Every raw file below is genuine Spectre psfascii output from a real run of the netlist beside it -- nothing is synthesized, so the formats, headers, trace names and value shapes are exactly what a live run writes. The parsers are teaching versions: standalone (no imports from the operational scripts tree), pure standard library, copyable as seeds for project-side result handling.

The family: `r_val=1k`, `c_val=1n` (tau = r*c = 1 us, fc = 1/(2*pi*r*c) = 159.155 kHz). tran/dc/ac/sp drive the plain RC low-pass; pss adds one ideal diode ahead of the same RC (an envelope detector), because a purely linear circuit has no harmonics for a periodic steady state to show.

| dir | analysis | deck shape | raw files | parser | anchor checks |
|---|---|---|---|---|---|
| `tran/` | transient step response | vsource pulse 0->1 V, stop=6u | `netlist.scs.raw/tran.tran.tran` | `parse_tran.py` | plateau 0.9516 at 3 us, t63 1.08 us vs tau 1 us |
| `dc/` | DC input sweep | vsource dc=vin_dc, 0->1 step 0.05 | `netlist.scs.raw/dc.dc` | `parse_dc.py` | vout == vin_dc exactly (the cap is an open at DC) |
| `ac/` | small-signal sweep | vsource dc=0 mag=1, 1k..100M dec=50 | `netlist.scs.raw/ac.ac` | `parse_ac.py` | -3 dB corner ~159 kHz, -20 dB/decade slope |
| `sp/` | two-port S-parameters | port r=50 both sides, 1k..100M dec=20 | `netlist.scs.raw/sp.sp` | `parse_sp.py` | S21(1k) = 100/1100, S11(1k) = 1000/1100, reciprocal |
| `pss/` | swept periodic steady state | 10 dBm sine -> diode -> RC, sweeppss sweeps fin 50k..500k | `netlist.scs.raw/sweeppss-000..009_pss.{fd,td}.pss` | `parse_pss.py` | detected DC rises 0.32->0.58 V, fundamental falls, td period = 1/fin |

## Running the parsers

Plain python, from anywhere -- each parser defaults `--file`/`--raw-dir` to the bundled data beside it:

    python parse_tran.py
    python parse_dc.py
    python parse_ac.py
    python parse_sp.py
    python parse_pss.py
    python parse_pss.py --point 9

Add `--json` for a machine-readable summary (the shape the self-test pins: `tests/result_example_test.py`, mounted by `tests/result_example_test.mjs`). Exit codes follow the house convention: 0 = data parsed, 1 = nothing parsed, 2 = usage/IO error.

## The two psfascii shapes

Every shipped file is swept psfascii: a HEADER of key/values, a TYPE block, a SWEEP section naming the axis, a TRACE list, and a VALUE section holding one block per point (the axis line first, then the traces present at that step). tran/dc/td values are plain reals; ac/sp/fd values are complex phasors, `"name" (re im)`. Spectre may delta-compress (a step carries only the changed signals) -- every parser carries the last seen value forward. The pss fd files sweep `"freq"` over the DC + harmonic blocks of one period; the td files sweep `"time"` over exactly one period, with the first and last samples coinciding (periodic closure).

## The pss entry

`sweeppss sweep param=fin` wraps one `pss` analysis -- a single sweep level in a single spectre call, per the grid-shaping guidance. The port carries the 10 dBm drive (`dbm=pin`, `pin=10`); fin sweeps 50k..500k in 10 linear points, so the grid straddles the family's 3 dB corner (fc ~ 159 kHz sits between the 150 kHz and 200 kHz points). Each point writes its own file pair: `sweeppss-XXX_pss.fd.pss` (harmonic phasors; the point's fundamental rides in the header as `"fundamental"`) and `sweeppss-XXX_pss.td.pss` (one strobed period). The port power column follows the Load-pull chapter's V-I contract `P = 0.5*Re(V*conj(I))`; at this driven INPUT port it reads negative -- the magnitude is the power the port delivers into the network.

## Provenance and regeneration

All data comes from real spectre runs on 2026-12-01 (the bare version string `21.1.0.949.isr25` and the run date ride in each psfascii header; the `"design"` lines are the decks' own comment lines). Host-identifying material lives only in the per-run `spectre.out` logs, which are not shipped. Command line per deck:

    <spectre_bin> -64 netlist.scs +escchars +log spectre.out -format psfascii -raw netlist.scs.raw

The decks are ideal-component, no-PDK netlists, so they regenerate anywhere a Spectre executable exists: copy the `netlist.scs` into a scratch dir and run the line above (the headers then carry the new date/version; the numbers match the anchors to solver tolerance). Two known benign artifacts of the pss run: the idealized diode model (`is=10f`, `rs=100`) triggers two CMI junction-current-density warnings at the lowest sweep point, and the td strobing writes 17 samples per period. A live raw directory additionally holds `logFile` (the psf file index), `sweeppss-XXX_pss.fi.pss` (the large-tone variant) and `sweeppss_pss_{fd,fi,td}.sweep` (sweep-parent stubs) -- omitted here; only the files the parsers read are shipped.
