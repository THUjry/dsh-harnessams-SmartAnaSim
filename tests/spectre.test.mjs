// Spectre local channel tests: PSF ASCII parsing and the sweep worker mechanics
// (fake process layer; no Spectre installation required).
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { mkdtempSync, rmSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { configurePython, pythonFallback, runPython } from '../src/py.js'
import { testsWorkspace } from './helpers.mjs'

const execFileAsync = promisify(execFile)
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')

async function runPy(rel) {
  const { stdout } = await execFileAsync('python', ['-B', path.join(ROOT, rel)],
    { timeout: 300_000, cwd: ROOT })
  return stdout
}

test('spectre: PSF ASCII parser handles swept/delta/complex and info scalars', async () => {
  const stdout = await runPy('tests/psf_parse_test.py')
  assert.match(stdout, /psf parser tests ok/)
})

test('spectre: sweep worker statuses, smart timeout, markers and progress', async () => {
  const stdout = await runPy('tests/spectre_worker_test.py')
  assert.match(stdout, /spectre worker tests ok/)
})

test('spectre: netlist checks — @@ placement, RCL/mult ranges, geometry suffix rules', async () => {
  const stdout = await runPy('tests/spectre_checks_test.py')
  assert.match(stdout, /spectre checks tests ok/)
})

// The one python resolver: a configured absolute path is the answer (probed
// once, then cached), a relative one is refused, and a host without python
// resolves to null — which makes runPython fail loud instead of hunting for a
// system python of its own.
test('spectre: pythonFallback resolves, refuses and gives up without hunting for python', async () => {
  const { stdout } = await execFileAsync('python', ['-c', 'import sys; print(sys.executable)'])
  const real = stdout.trim()
  configurePython(real)
  const pinned = await pythonFallback()
  assert.equal(pinned.command, real)
  assert.match(pinned.version, /^\d+\.\d+/)
  assert.equal(pinned.executable, real)
  assert.ok(['yes', 'no', 'fallback'].includes(pinned.numpy))
  assert.equal(pythonFallback(), pythonFallback(), 'one probe per configuration')

  configurePython('python3')
  await assert.rejects(pythonFallback(), /python_path must be an ABSOLUTE path/)

  // no python at all: an empty PATH hides both system candidates
  const saved = process.env.PATH
  const empty = mkdtempSync(path.join(testsWorkspace(), 'sas-nopy-'))
  process.env.PATH = empty
  try {
    configurePython('')
    assert.deepEqual(await pythonFallback(), { command: null })
    await assert.rejects(runPython('snp/snp_read.py', ['--file', 'x.s2p']), /no python on this host/)
  } finally {
    process.env.PATH = saved
    rmSync(empty, { recursive: true, force: true })
    configurePython('')
  }
  assert.equal(typeof (await pythonFallback()).command, 'string')
})
