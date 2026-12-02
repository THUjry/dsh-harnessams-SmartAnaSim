// sNp family: S-parameter file reading and device extraction (tools only, no UI).
//
// Both tools are always declared. The former guide-gated deferred loading
// (deferLoading + a `when` predicate over an in-process set of agent ids)
// rode rc.5-era register options that the 0.2.3 host silently drops — a
// single-arg ctx.tools.register with no deferLoading handling — so the gate
// stopped holding and the guide tool was removed with it. Re-implement the
// gate once the 0.2.3 line stabilizes (design note in the root repo's
// dev/todo).
import path from 'node:path'
import { anchorPath, projectAnchor } from '../anchor.js'
import { cliError, readJsonIfExists, runPython, sessionEnv } from '../py.js'

// The Python side is the single owner of output naming: both scripts print
// "[snp] wrote <abs path>" for every file they produce. Parsing those lines
// replaced the old local stem re-derivation, which disagreed with the Python
// suffix stripping (_params_X / _extract_*): a params-CSV input silently lost
// its summary (readJsonIfExists -> null) with no error anywhere.
function wrotePaths(stdout) {
  return String(stdout ?? '').split(/\r?\n/)
    .filter((l) => l.startsWith('[snp] wrote '))
    .map((l) => l.slice('[snp] wrote '.length).trim())
    .filter(Boolean)
}

function fallbackStem(file) {
  return path.basename(String(file)).replace(/\.[^.]+$/, '')
}

// snp_extract's declared parameters, hoisted so execute() can reject unknown
// keys against the very same list: the argv-passthrough loop used to forward
// ANY key as an invented CLI flag (validateArgs only checks declared
// properties), and the python side failed on a flag it never declared.
const EXTRACT_PARAMS = {
  file: { type: 'string', required: true },
  type: { type: 'string', required: true, enum: ['tl', 'coupled_tl', 'transformer', 'inductor'] },
  freq_hz: { type: 'number', description: 'default: band midpoint' },
  coil1: { type: 'string' },
  coil2: { type: 'string' },
  coil3: { type: 'string' },
  coil4: { type: 'string' },
  coil: { type: 'string' },
  ct1: { type: 'number', description: 'primary tap' },
  ct2: { type: 'number', description: 'secondary tap' },
  ct: { type: 'number' },
  se: { type: 'string' },
  length_m: { type: 'number' },
  theory_gate: { type: 'number', description: 'theory_ok gate' },
  out_dir: { type: 'string', description: 'default: beside input' },
}

export function snpTools(ctx = {}) {
  return [
    {
      name: 'snp_read',
      description: 'Read an S-parameter file (Touchstone .s1p..sNp, Spectre psfascii sp.sp, or a snp_read '
        + 'params CSV) and dump per-frequency S/Z/Y matrices to CSV, with header info, band '
        + 'statistics, a reciprocity diagnostic and max |Sij|. Passive-device parameter extraction '
        + 'is snp_extract. Relative paths resolve against the project root.',
      parameters: {
        file: { type: 'string', required: true, description: 'Input file path (.sNp / sp.sp / params CSV)' },
        param: { type: 'string', enum: ['S', 'Z', 'Y'], description: 'Matrix kind to dump (default S)' },
        out_dir: { type: 'string', description: 'Output directory (default: beside the input file)' },
      },
      async execute(args, exec) {
        const anchor = projectAnchor(ctx, exec)
        const file = anchorPath(args.file, anchor)
        const outDir = args.out_dir ? anchorPath(args.out_dir, anchor) : null
        const argv = ['--file', file]
        if (args.param) argv.push('--param', String(args.param))
        if (outDir) argv.push('--out-dir', outDir)
        const { stdout } = await runPython('snp/snp_read.py', argv, 180_000, { env: sessionEnv(exec, ctx), signal: exec?.signal })
          .catch((e) => { throw new Error(`snp_read failed: ${cliError(e)}`) })
        const jsonPath = wrotePaths(stdout).find((p) => p.endsWith('_read.json'))
          ?? path.join(outDir ?? path.dirname(file), `${fallbackStem(file)}_read.json`)
        return {
          ok: true,
          output: stdout.trim(),
          summary: readJsonIfExists(jsonPath),
        }
      },
    },
    {
      name: 'snp_extract',
      description: 'Extract passive-device parameters from a snp_read params CSV (raw .sNp/sp.sp '
        + 'rejected). Outputs: transformer L/Q/k/SRFs/Gmax, inductor L/Q/SRF, tl Zc/theta '
        + '(eps_eff/alpha via length_m), coupled_tl Z0e/Z0o/theta/k + theory_ok. coil/coilN name '
        + 'one side\'s ports (1 single-ended, 2 differential); ct/ctN: center taps; se: ports to '
        + 'ground. Unphysical results return ok=false with summary/port_plan — read it before '
        + 'retrying.',
      parameters: EXTRACT_PARAMS,
      async execute(args, exec) {
        const unknown = Object.keys(args).filter((k) => !(k in EXTRACT_PARAMS))
        if (unknown.length) {
          throw new Error(`snp_extract: unknown parameter(s): ${unknown.join(', ')} — valid keys: ${Object.keys(EXTRACT_PARAMS).join(', ')}`)
        }
        const anchor = projectAnchor(ctx, exec)
        const file = anchorPath(args.file, anchor)
        const outDir = args.out_dir ? anchorPath(args.out_dir, anchor) : null
        const argv = ['--file', file, '--type', String(args.type)]
        for (const [k, v] of Object.entries(args)) {
          if (['file', 'type', 'out_dir'].includes(k) || v === undefined || v === null || v === '') continue
          argv.push(`--${k.replace(/_/g, '-')}`, String(v))
        }
        if (outDir) argv.push('--out-dir', outDir)
        // Exit 1 is a CONTRACT of snp_extract.py's main: "unphysical, but the
        // JSON with summary/port_plan is still written" — the structured
        // result IS the diagnosis. Only rethrow when no JSON landed (usage /
        // IO errors exit 2 without writing anything).
        let stdout = ''
        let failed = null
        try {
          ;({ stdout } = await runPython('snp/snp_extract.py', argv, 300_000, { env: sessionEnv(exec, ctx), signal: exec?.signal }))
        } catch (e) {
          stdout = typeof e?.stdout === 'string' ? e.stdout : ''
          failed = e
        }
        const jsonPath = wrotePaths(stdout).find((p) => p.endsWith(`_extract_${args.type}.json`))
          ?? path.join(outDir ?? path.dirname(file), `${fallbackStem(file)}_extract_${args.type}.json`)
        const json = readJsonIfExists(jsonPath)
        if (failed && !json) {
          throw new Error(`snp_extract failed: ${cliError(failed)}`)
        }
        return {
          ok: !failed,
          output: failed
            ? [stdout.trim(), String(failed?.stderr ?? '').trim()].filter(Boolean).join('\n')
            : stdout.trim(),
          summary: json?.summary ?? null,
          port_plan: json?.port_plan ?? null,
        }
      },
    },
  ]
}
