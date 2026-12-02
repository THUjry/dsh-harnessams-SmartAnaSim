// Relative path anchoring for tool arguments. A relative path the model
// passes means "inside my project": it resolves against the calling
// session's DSH workspace (the project root) whenever the workspace registry
// is reachable through the optional ctx.get channel. The registry is not an
// injected dependency — without it (standalone / headless / tests) a relative
// path keeps resolving against the process cwd, so the tool surface stays
// usable on its own. A session not accounted in any workspace anchors the
// same way. Absolute paths pass through untouched.
// (covered by tests/anchor.test.mjs — the anchor resolution and the
// snp/post/spectre tool faces over relative arguments)
import path from 'node:path'
import { effectiveSessionId } from './subagent.js'

// The project root of the calling session, or null when nothing anchors it.
export function projectAnchor(ctx, exec) {
  let registry
  try {
    registry = typeof ctx?.get === 'function' ? ctx.get('workspaceRegistry') : undefined
  } catch {
    registry = undefined
  }
  if (!registry || typeof registry.list !== 'function') return null
  const sid = effectiveSessionId(ctx, exec?.agent)
  if (!sid) return null
  for (const ws of registry.list()) {
    if ((ws?.sessionIds ?? []).includes(sid)) {
      return typeof ws?.path === 'string' && ws.path ? ws.path : null
    }
  }
  return null
}

// Resolve one path argument: absolute as-is, relative against the anchor
// (the process cwd when there is none).
export function anchorPath(value, anchor) {
  const s = String(value)
  if (path.isAbsolute(s) || !anchor) return path.resolve(s)
  return path.resolve(anchor, s)
}
