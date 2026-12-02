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
// everywhere, integer and bang nets only, the backslash escape banned)
// resolved through the workspace check-parameter chain
// (project check_params.json / the calling session's confirmed table). Pure JS
// checks — nothing executes, nothing is written. A managed sweep flow stages
// run directories only after running this same check automatically, so a
// direct call is a re-run of the same check, not a required pipeline step.
// Pure tool surface: no UI, no scheduling channel — this package is usable on
// its own.
import { runPreCheck } from '../precheck.js'
import { effectiveSessionId } from '../subagent.js'
import { anchorPath, projectAnchor } from '../anchor.js'

export function spectreTools(ctx = {}) {
  return [
    {
      name: 'spectre_pre_check',
      description: 'Validate a hand-written Spectre run directory (template*.scs + sweep_config.json): netlist '
        + 'grammar, @@P@@ placeholder/sweep-parameter consistency, ideal R/C/L value ranges, nf and m '
        + 'multiplier gates, reserved-name and identifier rules, template size gates. Check parameters '
        + 'resolve per session: built-in defaults <- project check_params.json <- the session\'s confirmed '
        + 'table. Pure checks — nothing executes; a managed sweep flow runs this same check automatically '
        + 'before staging, so a direct call is a re-run, not a required pipeline step. Full rule set and '
        + 'the sweep_config.json schema: the smart-spectre skill.',
      parameters: {
        run_dir: { type: 'string', required: true, description: 'Run dir holding template*.scs + sweep_config.json; relative paths resolve against the project root' },
        session_id: { type: 'string', description: 'Session whose confirmed table applies (default: the calling session)' },
      },
      async execute(args, exec) {
        // The session layer resolves through the caller's identity; a
        // managed-flow caller passes it explicitly because a nested tool
        // call's exec does not reliably carry the original agent id. A
        // subagent caller anchors on
        // its topmost user-visible ancestor (src/subagent.js).
        const sid = typeof args.session_id === 'string' && args.session_id
          ? args.session_id
          : effectiveSessionId(ctx, exec?.agent)
        return runPreCheck(anchorPath(args.run_dir, projectAnchor(ctx, exec)), sid)
      },
    },
  ]
}
