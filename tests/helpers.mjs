// Shared test scaffolding for the SmartAnaSim suite: the scratch-directory
// root. Run: bare `node --test` from the repo root.
import fs from 'node:fs'
import { fileURLToPath } from 'node:url'

// Every directory a test creates is born under the git-ignored tests_workspace/
// at the repo root, never in the system temp directory (which the project does
// not write). mkdtemp under it keeps one directory per use; a run leaves its
// directories behind inside this one folder, which can be deleted at any time.
const TESTS_WORKSPACE = fileURLToPath(new URL('../tests_workspace/', import.meta.url))

export function testsWorkspace() {
  fs.mkdirSync(TESTS_WORKSPACE, { recursive: true })
  return TESTS_WORKSPACE
}
