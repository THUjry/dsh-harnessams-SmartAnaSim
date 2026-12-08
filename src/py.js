// Python pipeline channel: every tool executes a plain script shipped under
// scripts/ in a fresh python process (no build step). The interpreter always
// comes from pythonFallback() — the suite's one resolver, further down.
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { fileURLToPath } from 'node:url'
import fs from 'node:fs'
import path from 'node:path'
import { effectiveSessionId } from './subagent.js'

const execFileAsync = promisify(execFile)

export const PKG_ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')
export const SCRIPTS_DIR = path.join(PKG_ROOT, 'scripts')

export function scriptPath(relPath) {
  const abs = path.resolve(SCRIPTS_DIR, relPath)
  if (!abs.startsWith(path.resolve(SCRIPTS_DIR) + path.sep)) {
    throw new Error(`script path escapes scripts/: ${relPath}`)
  }
  return abs
}

// ---- the one python resolver ----------------------------------------------
// Every spawn in this package — and every spawn HarnessAMS makes on the host —
// takes its interpreter from pythonFallback(); nothing else looks for a system
// python on its own. The plugin publishes it as the cordis service
// dshSmartAnaSim. Resolution order:
//   1. Config.python_path — an absolute path. A relative one, or one that does
//      not start, is an error; it never drops silently to the system python.
//   2. the system python: `python`, else `python3`.
// Each candidate is probed once (version, sys.executable, the numpy tri-state
// with this package's own assets/ as the fallback bucket); the answer is
// cached and final for the caller — command null means this host has no python.
// A caller's own explicit value (a per-call argument, a project pin) outranks
// all of this and never comes through here.
export const SERVICE_NAME = 'dshSmartAnaSim'

let configuredPath = ''
let resolution = null

// Config.python_path as apply() received it; the config hot-swap re-runs
// apply(), which drops the cached resolution with it.
export function configurePython(pythonPath) {
  configuredPath = typeof pythonPath === 'string' ? pythonPath.trim() : ''
  resolution = null
}

const PROBE_CODE = [
  'import sys',
  'print(sys.version.split()[0])',
  'print(sys.executable)',
  'try:',
  '    import numpy',
  '    print("yes")',
  'except Exception:',
  '    try:',
  '        sys.path.insert(0, sys.argv[1])',
  '        import numfallback',
  '        print("fallback")',
  '    except Exception:',
  '        print("no")',
].join('\n')

// null = the candidate does not run on this host (missing, or it cannot even
// answer the probe); a python that answers is reported as it is.
async function probe(command) {
  try {
    const { stdout } = await execFileAsync(command, ['-c', PROBE_CODE, path.join(PKG_ROOT, 'assets')], {
      timeout: 15_000, windowsHide: true, encoding: 'utf8',
      env: { ...process.env, PYTHONUTF8: '1' },
    })
    const [version, executable, numpy] = stdout.trim().split(/\r?\n/)
    if (!version || !version.trim()) return null
    return {
      version: version.trim(),
      executable: (executable ?? '').trim(),
      numpy: ['yes', 'no', 'fallback'].includes(numpy) ? numpy : null,
    }
  } catch { return null }
}

async function resolvePython() {
  if (configuredPath && !path.isAbsolute(configuredPath)) {
    throw new Error(`python_path must be an ABSOLUTE path to the python executable, not ${JSON.stringify(configuredPath)}`)
  }
  const candidates = configuredPath ? [configuredPath] : ['python', 'python3']
  for (const command of candidates) {
    const facts = await probe(command)
    if (facts) return { command, ...facts }
    if (configuredPath) {
      throw new Error(`python_path does not point to a runnable python: ${configuredPath}`)
    }
  }
  return { command: null }
}

export function pythonFallback() {
  resolution ??= resolvePython()
  return resolution
}

export async function runPython(scriptRel, args, timeoutMs = 900_000, options = {}) {
  const abs = scriptPath(scriptRel)
  if (!fs.existsSync(abs)) throw new Error(`pipeline script missing: ${abs}`)
  const { command } = await pythonFallback()
  if (!command) {
    throw new Error('no python on this host: set the SmartAnaSim python_path to an absolute python executable, or install python 3')
  }
  // options.env MERGES into the child env (callers thread per-session facts
  // like DSH_SESSION_ID through; a full env replacement would drop PATH etc.).
  // options.signal rides execFile's native AbortSignal support: the session
  // stop kills the python child at once (decisions.md §3.7 discipline; the long-running
  // tools — snp_read, snp_extract, post_check — pass their exec.signal).
  const { env: extraEnv, ...rest } = options
  const opts = {
    timeout: timeoutMs,
    maxBuffer: 32 * 1024 * 1024,
    windowsHide: true,
    encoding: 'utf8',
    // Python < 3.15 encodes piped stdout by locale (cp936 on zh-CN Windows)
    // while we decode utf-8 — force UTF-8 mode so non-ASCII paths in output
    // (e.g. "[snp] wrote <path>") survive the round trip.
    env: { ...process.env, PYTHONUTF8: '1', ...extraEnv },
    ...rest,
  }
  return execFileAsync(command, [abs, ...args], opts)
}

export function cliError(e) {
  const detail = [e?.stdout, e?.stderr].filter(Boolean).join('\n').slice(-2000)
  return detail || String(e?.message ?? e)
}

// BOM-tolerant read (aligned with common_workspace's utf-8-sig reads: a
// zh-CN Windows hand-edit must not silently vanish the summary).
export function readJsonIfExists(file) {
  try {
    const text = fs.readFileSync(file, 'utf8')
    return JSON.parse(text.charCodeAt(0) === 0xfeff ? text.slice(1) : text)
  } catch {
    return null
  }
}

// Per-session env overlay for Python workers: the calling
// session's id rides DSH_SESSION_ID and common_workspace.read_check_params
// resolves that session's confirmed check table with it. A delegated subagent
// anchors on its topmost user-visible ancestor (src/subagent.js), so the
// worker reads the user session's confirmed table. Absent identity (direct
// server-side calls, tests) returns an empty overlay — the workers then
// resolve the project-level fallback chain.
// (covered by tests/spectre.test.mjs — the sessionEnv identity mapping)
export function sessionEnv(exec, ctx) {
  const sid = effectiveSessionId(ctx, exec?.agent)
  return sid ? { DSH_SESSION_ID: sid } : {}
}
