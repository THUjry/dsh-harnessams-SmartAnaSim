// post family: the on-demand data-integrity diagnostic. post_check spawns the
// spectre_post_check.py collector (soft parse entry + strict accessor rules
// applied in collect-all mode) over a sweep run directory or a single point's
// raw directory. Pure orchestration: the JS side forwards arguments, spawns
// the script and passes the JSON report through — every check (argparse's
// exactly-one rule included) and every classification lives in the Python
// layer. Not part of the routine pipeline: the tool description carries the
// call-only-when-results-look-wrong posture. Pure tool surface: no UI.
import { runPython, sessionEnv, cliError } from '../py.js'
import { anchorPath, projectAnchor } from '../anchor.js'

export function postTools(ctx = {}) {
  return [
    {
      name: 'post_check',
      description: 'Diagnose simulation-output data integrity on demand — call it when sweep results look '
        + 'wrong, empty or incomplete, NOT as part of the routine pipeline. Input: work_dir (a sweep '
        + 'run dir with NN/ point dirs + sweep_progress.json) or raw_dir (one point\'s raw dir). It '
        + 'scans every point (bad points are reported, never skipped) and returns a classified issue '
        + 'report: coverage, per-point statuses, parse errors, missing/non-finite values, '
        + 'non-monotonic axes, parser-dropped VALUE lines (STRUCT data), errlog tails. Zero file '
        + 'artifacts. Relative paths resolve against the project root.',
      parameters: {
        work_dir: { type: 'string', description: 'Sweep run dir (NN/ + sweep_progress.json)' },
        raw_dir: { type: 'string', description: "One point's raw dir" },
      },
      async execute(args, exec) {
        const anchor = projectAnchor(ctx, exec)
        const argv = []
        if (args.work_dir != null) argv.push('--work-dir', anchorPath(args.work_dir, anchor))
        if (args.raw_dir != null) argv.push('--raw-dir', anchorPath(args.raw_dir, anchor))
        let stdout
        try {
          ;({ stdout } = await runPython('spectre/spectre_post_check.py', argv, 120_000, { env: sessionEnv(exec, ctx), signal: exec?.signal }))
        } catch (e) {
          // argparse usage errors (neither/both dirs) and IO failures land here
          throw new Error(`post_check failed: ${cliError(e)}`)
        }
        return JSON.parse(stdout)
      },
    },
  ]
}
