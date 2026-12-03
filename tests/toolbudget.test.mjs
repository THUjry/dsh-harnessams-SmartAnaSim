// Per-tool token budgets for the model-facing definitions. The host sends each
// tool as {name, description, parameters} and the context meter prices exactly
// that JSON at ceil(chars/4), so these budgets pin the fixed per-request
// overhead a tool adds to every step of a session.
// The numbers are deliberately PINNED to the current cost, not to a slack
// ceiling: the intent is "grew = red". Adding a parameter or a sentence means
// updating its budget in the same commit.
import test from 'node:test'
import assert from 'node:assert/strict'
import { toolDefinitions } from '../src/index.js'
import { makeTool } from '../src/tool.js'

const BUDGETS = {
  spectre_pre_check: 250,
  snp_read: 180,
  snp_extract: 300,
  gen_vsch_import: 320,
  gen_vsch_export: 320,
  post_check: 210,
}

test('every tool stays within its model-facing token budget', () => {
  for (const def of toolDefinitions()) {
    const tool = makeTool(def)
    const tokens = Math.ceil(JSON.stringify({
      name: def.name,
      description: def.description,
      parameters: tool.parameters,
    }).length / 4)
    assert.ok(BUDGETS[def.name] !== undefined, `${def.name} has no budget entry`)
    assert.ok(tokens <= BUDGETS[def.name], `${def.name} costs ${tokens} tokens (budget ${BUDGETS[def.name]})`)
    assert.ok(tokens <= 600, `${def.name} exceeds the 600-token ceiling`)
  }
})
