// gen_vsch_import / gen_vsch_export assembly contracts: pure text output
// (no file artifacts), scheme listing vs single-scheme selection, and the
// verbatim recipe fragments the schemes must embed.
import test from 'node:test'
import assert from 'node:assert/strict'
import { toolDefinitions } from '../src/index.js'
import { makeTool } from '../src/tool.js'

const defs = toolDefinitions()
const importTool = makeTool(defs.find((d) => d.name === 'gen_vsch_import'))
const exportTool = makeTool(defs.find((d) => d.name === 'gen_vsch_export'))
const run = (tool, args) => tool.execute(args, {})

function shellOf(scheme) {
  const b = scheme.blocks.find((x) => x.kind === 'shell')
  assert.ok(b, `scheme ${scheme.name} needs a shell block`)
  return b.text
}

function skillOf(scheme) {
  const b = scheme.blocks.find((x) => x.kind === 'skill')
  assert.ok(b, `scheme ${scheme.name} needs a skill block`)
  return b.text
}

test('every scheme keeps the text-first shape (blocks only, no file artifacts)', async () => {
  for (const result of [await run(exportTool, { lib: 'lib0', cell: 'amp' }),
    await run(importTool, { netlist_file: 'amp.scs' })]) {
    assert.equal(result.ok, true)
    for (const scheme of result.schemes) {
      assert.ok(Array.isArray(scheme.blocks) && scheme.blocks.length > 0)
      assert.ok(!('files' in scheme), 'no files field — output is text blocks only')
      for (const block of scheme.blocks) {
        assert.ok(['shell', 'skill'].includes(block.kind))
        assert.equal(typeof block.text, 'string')
        assert.ok(block.text.length > 0)
      }
      assert.ok(Array.isArray(scheme.prerequisites) && scheme.prerequisites.length > 0)
      assert.ok(Array.isArray(scheme.caveats) && scheme.caveats.length > 0)
      assert.equal(typeof scheme.fallback, 'string')
    }
  }
})

test('argument values are escaped, and a control character is refused', async () => {
  // a quote in a lib name must not close the SKILL string literal
  const quotes = await run(exportTool, { lib: 'lib"x', cell: 'amp', scheme: 'plain_skill' })
  assert.equal(quotes.ok, true)
  assert.ok(skillOf(quotes.schemes[0]).includes('lib\\"x'), skillOf(quotes.schemes[0]))
  // a shell-hostile run dir is single-quoted in the shell block
  const spaced = await run(exportTool, { lib: 'l', cell: 'c', run_dir: '/tmp/a b', scheme: 'cdlout' })
  assert.equal(spaced.ok, true)
  assert.ok(shellOf(spaced.schemes[0]).includes(`mkdir -p '/tmp/a b'`), shellOf(spaced.schemes[0]))
  // a newline would break out of the heredoc: refused outright (fail-loud)
  await assert.rejects(
    run(importTool, { netlist_file: 'a.scs\nEOF\necho pwned' }),
    /single-line/,
  )
})

test('export without scheme lists all four routes in order', async () => {
  const result = await run(exportTool, { lib: 'lib0', cell: 'amp' })
  assert.equal(result.operation, 'export')
  assert.equal(result.scheme, 'listing')
  assert.deepEqual(result.schemes.map((s) => s.name), ['si', 'ocean', 'cdlout', 'plain_skill'])
})

test('si scheme: nl command, si.env mint block, mint pitfall', async () => {
  const result = await run(exportTool, { lib: 'lib0', cell: 'amp', scheme: 'si' })
  assert.deepEqual(result.schemes.map((s) => s.name), ['si'])
  assert.match(shellOf(result.schemes[0]), /si -batch -cdslib .* -command nl/)
  assert.match(shellOf(result.schemes[0]), /OSSHNL-510/)
  const mint = skillOf(result.schemes[0])
  assert.match(mint, /simInitEnvWithArgs\(/)
  assert.match(mint, /"spectre"/)
})

test('ocean scheme: heredoc .ocn + inlined log isolation in one shell block', async () => {
  const result = await run(exportTool, { lib: 'lib0', cell: 'amp', scheme: 'ocean' })
  const shell = shellOf(result.schemes[0])
  // one self-sufficient paste: the .ocn heredoc and the invocation share a block
  assert.match(shell, /cat > export\.ocn <<'EOF'/)
  assert.match(shell, /createNetlist\(\?recreateAll t\)/)
  assert.match(shell, /exit\(\)/)
  assert.match(shell, /CDS_LOG_VERSION=pid/)
  assert.match(shell, /CDS_LOG_PATH="\$PWD"/)
  assert.match(shell, /-log "\$PWD\/CDS\.log"/)
  assert.match(shell, /timeout -s KILL 600s/)
  assert.match(shell, /-restore/)
  assert.doesNotMatch(shell, /-replay/)
  // verified self-heal pre-check for freshly imported cells (OSSHNL-109 -> 514)
  assert.match(shell, /PRECHECK_DONE/)
  assert.match(shell, /schCheck\(cv\)/)
  assert.ok(result.schemes[0].caveats.some((c) => c.includes('OSSHNL-109')))
  assert.ok(result.schemes[0].caveats.some((c) => c.includes('NOT land in the cwd')))
})

test('cdlout scheme: si batch with a hand-built auCdl si.env; "cdl" trap flagged', async () => {
  const result = await run(exportTool, { lib: 'lib0', cell: 'amp', scheme: 'cdlout' })
  const scheme = result.schemes[0]
  const shell = shellOf(scheme)
  // verified live: si -command netlist with simulator auCdl, si.env heredoc in the same block
  assert.match(shell, /cat > si\.env <<'EOF'/)
  assert.match(shell, /simLibName = "lib0"/)
  assert.match(shell, /simCellName = "amp"/)
  assert.match(shell, /simSimulator = "auCdl"/)
  assert.doesNotMatch(shell, /simSimulator = "cdl"/)
  assert.match(shell, /si -batch -cdslib <cds\.lib> -command netlist/)
  // the hollow-netlist trap and the GUI-only SKILL function ride along as caveats
  assert.ok(scheme.caveats.some((c) => c.includes('OSSHNL-117') && c.includes('auCdl')))
  assert.ok(scheme.caveats.some((c) => c.includes('NOT defined in a bare headless')))
})

test('no scheme references the nonexistent virtuoso -execute flag', async () => {
  for (const result of [await run(exportTool, { lib: 'lib0', cell: 'amp' }),
    await run(importTool, { netlist_file: 'amp.scs' })]) {
    assert.doesNotMatch(JSON.stringify(result), /virtuoso -nograph -execute/)
  }
})

test('ocean and plain_skill render modelFile lines from model_includes', async () => {
  const ocean = (await run(exportTool, {
    lib: 'lib0', cell: 'amp', scheme: 'ocean',
    model_includes: ['models.scs tt_cap', 'models.scs tt_res'],
  })).schemes[0]
  assert.match(shellOf(ocean), /modelFile\(list\("models\.scs" "tt_cap"\)\)/)
  assert.match(shellOf(ocean), /modelFile\(list\("models\.scs" "tt_res"\)\)/)
  const plain = (await run(exportTool, {
    lib: 'lib0', cell: 'amp', scheme: 'plain_skill',
    model_includes: ['models.scs tt_cap'],
  })).schemes[0]
  assert.match(skillOf(plain), /modelFile\(list\("models\.scs" "tt_cap"\)\)/)
})

test('deck_mode without model_includes points at the sim-log-only source', async () => {
  for (const schemeName of ['ocean', 'plain_skill']) {
    const result = await run(exportTool, { lib: 'lib0', cell: 'amp', scheme: schemeName, deck_mode: true })
    assert.ok(result.schemes[0].caveats.some((c) => c.includes('input.scs') && c.includes('never browse')),
      `${schemeName} deck_mode caveat`)
  }
})

test('import default: place_only param-file scheme first, battle-tested cli second', async () => {
  const result = await run(importTool, { netlist_file: 'amp.scs' })
  assert.equal(result.scheme, 'listing')
  assert.deepEqual(result.schemes.map((s) => s.name), ['param', 'cli', 'plain_skill'])
  const shell = shellOf(result.schemes[0])
  // parameter file and invocation share one paste block
  assert.match(shell, /cat > spiceIn\.il <<'EOF'/)
  assert.match(shell, /spiceIn -param spiceIn\.il/)
  assert.match(shell, /conn2schArgs\s+"-asg \+PLACE_ONLY -NOSQUARE -MIN_CROSSOVERS -FAST_LABELS \+NOXTRSCH -VERBOSE"/)
  // camelCase field spellings (IC618-verified) — the lowercase variants are wrong
  assert.match(shell, /'refLibList\s+"/)
  assert.match(shell, /'devMapFile\s+"/)
  assert.doesNotMatch(shell, /'reflibList/)
  assert.doesNotMatch(shell, /'devmapFile/)
  // the system() ban and the no-place-only-CLI-flag caveat ride along
  assert.ok(result.schemes[0].caveats.some((c) => c.includes('system()')))
  assert.ok(result.schemes[0].caveats.some((c) => c.includes('NO place-only flag')))
  const cli = shellOf(result.schemes[1])
  assert.match(cli, /spiceIn -netlistFile amp\.scs -outputLib <lib> -language Spectre/)
  assert.match(cli, /-reflibList/)
  assert.match(cli, /-devmapFile/)
})

test('import place_mode=full drops +PLACE_ONLY from conn2schArgs', async () => {
  const result = await run(importTool, { netlist_file: 'amp.scs', place_mode: 'full' })
  const shell = shellOf(result.schemes[0])
  assert.doesNotMatch(shell, /\+PLACE_ONLY/)
  assert.match(shell, /conn2schArgs\s+"-asg -NOSQUARE/)
})

test('plain_skill import block: conn2Sch + symbol pair + tb, and gen_symbol_tb=false trims it', async () => {
  const full = (await run(importTool, { netlist_file: 'amp.scs', output_lib: 'lib0' })).schemes[2]
  const text = skillOf(full)
  assert.match(text, /conn2Sch\(lib cell nlv/)
  // verified signature shapes (IC618): 3 string args / 4-arg symbol build / 5-arg dbCreateInst
  assert.match(text, /schSchemToPinList\(lib cell "schematic"\)/)
  assert.match(text, /schPinListToSymbol\(lib cell "symbol" pinl\)/)
  assert.match(text, /schGetPinOrder\(dbOpenCellViewByType\(lib cell "symbol" "" "r"\)\)/)
  assert.match(text, /dbCreateInst\(tbcv master "DUT" list\(0 0\) "R0"\)/)
  assert.match(text, /amp_tb/)
  assert.match(text, /errset\(progn\(/)
  assert.doesNotMatch(text, /errset\(begin/)
  assert.match(text, /IMPORT_DONE/)
  // a CIW paste must not close the user's session: no exit call of its own
  // (the header comment may mention the word, so anchor to a line-leading call)
  assert.doesNotMatch(text, /\n\s*exit\(/)
  const trimmed = (await run(importTool, { netlist_file: 'amp.scs', gen_symbol_tb: false })).schemes[2]
  assert.doesNotMatch(skillOf(trimmed), /schPinListToSymbol/)
  assert.match(skillOf(trimmed), /conn2Sch\(lib cell nlv/)
})

test('unknown schemes are rejected by the enum at validation time', async () => {
  await assert.rejects(() => run(importTool, { netlist_file: 'amp.scs', scheme: 'si' }),
    /"scheme" must be one of param, cli, plain_skill/)
  await assert.rejects(() => run(exportTool, { lib: 'lib0', cell: 'amp', scheme: 'param' }),
    /"scheme" must be one of si, ocean, cdlout, plain_skill/)
})
