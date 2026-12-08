// spectre family: the netlist pre-check face. The recommended workflow
// hand-writes the run directory (template*.scs + sweep_config.json — see the
// bundled smart-spectre skill for the contract); this tool is the validator
// for one: language format (simulator lang=spectre, no SPICE directives,
// LF/ASCII, @@P@@ placeholders on the parameters statement and on include
// statements (path/section text sweeps), no scientific notation — SI suffixes
// only, template size gates — warn above 10 KB, reject above 100 KB),
// sweep-parameter presence (an undeclared @@temperature@@ is a warning:
// the worker fills 27 degC), the value gates (ideal R/C/L ranges on
// literals and parameter names — expressions at R/C/L value positions are
// rejected, the nf range with its warning threshold, m rejected by default
// with a same-line // m-release comment as the release, geometry unit
// suffixes), and the name gates (reserved-word collisions from the merged
// official tables — all errors — and identifier name forms: C identifiers
// everywhere, integer and bang nets only, the backslash escape banned). The
// check parameters behind those gates are the built-in defaults with the
// caller's optional `check_params` table merged over them per key: a managed
// sweep flow passes the session's confirmed table this way, a direct caller
// may hand-write one. Pure JS checks — nothing executes, nothing is written.
// A managed sweep flow stages run directories only after running this same
// check automatically, so a direct call is a re-run, not a required pipeline
// step. Pure tool surface: no UI, no scheduling channel — this package is
// usable on its own.
import { runPreCheck } from '../precheck.js'
import { anchorPath, projectAnchor } from '../anchor.js'

export function spectreTools(ctx = {}) {
  return [
    {
      name: 'spectre_pre_check',
      description: 'Validate a hand-written Spectre run directory (template*.scs + sweep_config.json): netlist '
        + 'grammar, @@P@@ placeholder/sweep-parameter consistency, ideal R/C/L value ranges, nf and m '
        + 'multiplier gates, reserved-name and identifier rules, template size gates. Check parameters: '
        + 'built-in defaults, or the check_params table merged per key (format: the smart-spectre skill). Pure '
        + 'checks — nothing executes; a managed sweep flow runs this same check before staging with the '
        + 'session\'s confirmed table, so a direct call is a re-run, not a required pipeline step. Full rule set '
        + 'and the sweep_config.json schema: the smart-spectre skill.',
      parameters: {
        run_dir: { type: 'string', required: true, description: 'Run dir holding template*.scs + sweep_config.json; relative paths resolve against the project root' },
        check_params: { type: 'object', description: 'Optional check table (rcl / mult ranges, nf_warn, unit_check) merged per key over the built-in defaults' },
      },
      async execute(args, exec) {
        // The run dir anchors on the calling session's project root; a
        // managed-flow caller passes an absolute path (a nested tool call's
        // exec does not reliably carry the original agent id) and the
        // session's table explicitly. A subagent caller anchors on its
        // topmost user-visible ancestor (src/subagent.js).
        return runPreCheck(anchorPath(args.run_dir, projectAnchor(ctx, exec)), args.check_params)
      },
    },
  ]
}
