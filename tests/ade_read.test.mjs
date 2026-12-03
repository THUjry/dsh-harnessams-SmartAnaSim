// ade_read_setup reader: synthetic ADE XL and Maestro view directories pin
// the on-disk reading contract (kept database children, folded history, path
// redaction, component renderers, tombstones, exit codes) plus the ASCII and
// balance guards of the skill's ade files.
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const execFileAsync = promisify(execFile)
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')

test('ade_read_setup: the reader passes its python self-test', async () => {
  const { stdout } = await execFileAsync('python',
    ['-B', path.join(ROOT, 'tests', 'ade_read_test.py')],
    { timeout: 120_000, cwd: ROOT })
  assert.match(stdout, /ade_read tests ok/)
})
