// result_examples parsers: the bundled real-run psfascii datasets and the
// five standalone teaching parsers stay green -- physics anchors for all
// five analyses are pinned in the python self-test.
import test from 'node:test'
import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const execFileAsync = promisify(execFile)
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')

test('result_examples: the five parsers pass their python self-test', async () => {
  const { stdout } = await execFileAsync('python',
    ['-B', path.join(ROOT, 'tests', 'result_example_test.py')],
    { timeout: 300_000, cwd: ROOT })
  assert.match(stdout, /result_example tests ok/)
})
