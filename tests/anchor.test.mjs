// Relative path anchoring tests: a relative tool argument resolves against
// the calling session's workspace (the project root) through the optional
// workspace registry, against the process cwd when nothing anchors it, and an
// absolute path passes through untouched — over the anchor helpers and the
// snp_read / snp_extract / post_check / spectre_pre_check tool faces with a
// registry double handed over ctx.get (the host's optional-service channel).
import test, { after } from 'node:test'
import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { anchorPath, projectAnchor } from '../src/anchor.js'
import { spectreTools } from '../src/tools/spectre.js'
import { snpTools } from '../src/tools/snp.js'
import { postTools } from '../src/tools/post.js'
import { testsWorkspace } from './helpers.mjs'

const execFileAsync = promisify(execFile)
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')
const SYNTH = path.join(ROOT, 'tests', 'synth_helper.py')
const SESSION = 'session-anchor-1'

const tmpDirs = []
const tmp = (prefix) => {
  const dir = mkdtempSync(path.join(testsWorkspace(), prefix))
  tmpDirs.push(dir)
  return dir
}
after(() => {
  for (const dir of tmpDirs) rmSync(dir, { recursive: true, force: true })
})

// The host hands the workspace registry to a plugin that does not inject it
// through ctx.get; the double exposes one workspace list that way.
function registryCtx(workspaces, agents) {
  return {
    get: (name) => (name === 'workspaceRegistry' ? { list: () => workspaces } : undefined),
    agents: agents ? { get: (id) => agents[id] } : undefined,
  }
}
const execOf = (id = SESSION) => ({ agent: { id, session: { header: { origin: undefined, isSeeded: false } } } })
const GOOD_RC = '// rc lpf\nsimulator lang=spectre\nparameters r_val=@@r_val@@ c_val=@@c_val@@\n'
  + 'V1 (vin 0) vsource dc=0 mag=1\nR1 (vin vout) resistor r=r_val\nC1 (vout 0) capacitor c=c_val\n'
  + 'save vout\nac ac start=1k stop=100M dec=50\n'
const GOOD_RC_CONFIG = { parameters: { r_val: ['1k', '2k', '5k'], c_val: ['1n', '2n', '5n'] },
  sweep_mode: 'cross_product', netlist_template: 'template.scs' }

test('anchorPath: absolute passes through, relative rides the anchor, no anchor means the process cwd', () => {
  const abs = path.resolve(tmp('anchor-abs-'), 'x.s2p')
  assert.equal(anchorPath(abs, 'D:/elsewhere'), path.resolve(abs))
  assert.equal(anchorPath('a/b.s2p', path.join(testsWorkspace(), 'ws')), path.join(testsWorkspace(), 'ws', 'a', 'b.s2p'))
  assert.equal(anchorPath('a/b.s2p', null), path.resolve('a', 'b.s2p'))
  assert.equal(anchorPath('a/b.s2p', undefined), path.join(process.cwd(), 'a', 'b.s2p'))
})

test('projectAnchor: null without a registry, a session or an account; the workspace path otherwise', () => {
  const ws = path.join(testsWorkspace(), 'ws-anchor')
  const workspaces = [{ id: 'w1', path: ws, title: 'ws', sessionIds: [SESSION] }]
  assert.equal(projectAnchor({}, execOf()), null)
  assert.equal(projectAnchor(undefined, execOf()), null)
  assert.equal(projectAnchor({ get: () => { throw new Error('not injected') } }, execOf()), null)
  assert.equal(projectAnchor({ get: (n) => (n === 'workspaceRegistry' ? {} : undefined) }, execOf()), null)
  assert.equal(projectAnchor(registryCtx(workspaces), {}), null)
  assert.equal(projectAnchor(registryCtx(workspaces), execOf('session-nobody')), null)
  assert.equal(projectAnchor(registryCtx([{ id: 'w2', path: '', sessionIds: [SESSION] }]), execOf()), null)
  assert.equal(projectAnchor(registryCtx(workspaces), execOf()), ws)
})

test('projectAnchor: a delegated subagent anchors on its top-level ancestor session', () => {
  const ws = path.join(testsWorkspace(), 'ws-anchor-parent')
  const workspaces = [{ id: 'w1', path: ws, title: 'ws', sessionIds: ['session-top'] }]
  const agents = {
    'session-top': { id: 'session-top', session: { header: { origin: undefined, isSeeded: false } } },
    'session-mid': { id: 'session-mid', session: { header: { origin: 'subagent', parentSession: 'session-top', isSeeded: true } } },
  }
  const leaf = { agent: { id: 'session-leaf', session: { header: { origin: 'subagent', parentSession: 'session-mid', isSeeded: true } } } }
  assert.equal(projectAnchor(registryCtx(workspaces, agents), leaf), ws)
})

test('snp_read: a relative file and out_dir land inside the session workspace', async () => {
  const ws = tmp('anchor-ws-')
  mkdirSync(path.join(ws, 'data'))
  writeFileSync(path.join(ws, 'data', 'one.s1p'), '! one port\n# Hz S RI R 50\n1e9 0.1 0.05\n2e9 0.1 0.05\n3e9 0.1 0.05\n')
  const res = await snpTools(registryCtx([{ id: 'w1', path: ws, sessionIds: [SESSION] }]))
    .find((d) => d.name === 'snp_read').execute({ file: 'data/one.s1p', out_dir: 'out' }, execOf())
  assert.equal(res.ok, true)
  assert.match(res.output, /format: touchstone v1/)
  assert.match(res.output, /points=3/)
  const wrote = res.output.split(/\r?\n/).filter((l) => l.startsWith('[snp] wrote '))
  assert.ok(wrote.length >= 2, res.output)
  for (const line of wrote) assert.ok(line.slice('[snp] wrote '.length).startsWith(ws), line)
  assert.ok(readFileSync(path.join(ws, 'out', 'one_read.json'), 'utf8').length > 0)
  assert.ok(readFileSync(path.join(ws, 'out', 'one_params_S.csv'), 'utf8').length > 0)
})

test('snp_extract: a relative params CSV anchors the same way', async () => {
  const ws = tmp('anchor-ws-')
  mkdirSync(path.join(ws, 'data'))
  const { stdout } = await execFileAsync('python', ['-B', SYNTH, 'tl2', path.join(ws, 'data', 'tl2.s2p')], { timeout: 120_000 })
  assert.equal(JSON.parse(stdout).kind ?? 'tl2', 'tl2')
  const ctx = registryCtx([{ id: 'w1', path: ws, sessionIds: [SESSION] }])
  const read = await snpTools(ctx).find((d) => d.name === 'snp_read').execute({ file: 'data/tl2.s2p' }, execOf())
  assert.equal(read.ok, true, read.output)
  const res = await snpTools(ctx).find((d) => d.name === 'snp_extract')
    .execute({ file: 'data/tl2_params_S.csv', type: 'tl', freq_hz: 2e9 }, execOf())
  assert.equal(res.ok, true, res.output)
  assert.ok(res.summary && res.summary.Zc_ohm?.re > 70, JSON.stringify(res.summary))
  // the Python side owns output naming; every file it wrote sits in the workspace
  const wrote = res.output.split(/\r?\n/).filter((l) => l.startsWith('[snp] wrote '))
  assert.ok(wrote.some((l) => l.endsWith('_extract_tl.json')), res.output)
  for (const line of wrote) assert.ok(line.slice('[snp] wrote '.length).startsWith(ws), line)
})

test('post_check: a relative work_dir resolves into the workspace', async () => {
  const ws = tmp('anchor-ws-')
  mkdirSync(path.join(ws, 'run'))
  writeFileSync(path.join(ws, 'run', 'sweep_progress.json'),
    JSON.stringify({ status: 'completed', total_points: 1, completed: 1, succeeded: 1, failed: 0, points: [{ index: 0, status: 'success' }] }) + '\n')
  const report = await postTools(registryCtx([{ id: 'w1', path: ws, sessionIds: [SESSION] }]))
    .find((d) => d.name === 'post_check').execute({ work_dir: 'run' }, execOf())
  assert.equal(report.target, path.join(ws, 'run'))
  assert.equal(report.points.expected, 1)
})

test('spectre_pre_check: a relative run_dir resolves into the workspace', async () => {
  const ws = tmp('anchor-ws-')
  mkdirSync(path.join(ws, 'run'))
  writeFileSync(path.join(ws, 'run', 'template.scs'), GOOD_RC)
  writeFileSync(path.join(ws, 'run', 'sweep_config.json'), JSON.stringify(GOOD_RC_CONFIG))
  const tool = spectreTools(registryCtx([{ id: 'w1', path: ws, sessionIds: [SESSION] }]))
    .find((d) => d.name === 'spectre_pre_check')
  const ok = await tool.execute({ run_dir: 'run' }, execOf())
  assert.equal(ok.ok, true, JSON.stringify(ok.errors))
  const missing = await tool.execute({ run_dir: 'nowhere' }, execOf())
  assert.equal(missing.ok, false)
  assert.deepEqual(missing.errors, [`input: run directory does not exist: ${path.join(ws, 'nowhere')}`])
})

test('no registry: relative arguments keep resolving against the process cwd', async () => {
  const missing = await spectreTools({}).find((d) => d.name === 'spectre_pre_check').execute({ run_dir: 'nowhere' }, execOf())
  assert.deepEqual(missing.errors, [`input: run directory does not exist: ${path.join(process.cwd(), 'nowhere')}`])
  await assert.rejects(
    () => postTools({}).find((d) => d.name === 'post_check').execute({ work_dir: 'nowhere' }, execOf()),
    // the report rides JSON-escaped inside the error message
    (e) => String(e.message).includes(JSON.stringify(path.join(process.cwd(), 'nowhere')).slice(1, -1)),
  )
})
