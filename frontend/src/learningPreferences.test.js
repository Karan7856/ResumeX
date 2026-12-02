import assert from 'node:assert/strict'
import test from 'node:test'
import { recommendedPreference } from './learningPreferences.js'
import { schedulePreparation } from './preparationSchedule.js'

const python = { id: 'python', skills: [{ id: 'python' }], prerequisites: [] }
const api = { id: 'apis', skills: [{ id: 'http' }], prerequisites: ['python'] }
const modules = [
  { phase: 'Python', topics: [{ id: 'python/python', title: 'Python', hours: 10, check: 'Read a text file.' }] },
  { phase: 'API', topics: [{ id: 'apis/http', title: 'HTTP', hours: 8, check: 'Read a JSON response.' }] },
]
const preference = value => ({ kind: 'preference', value, overridden: true })
const learning = { contextual_topics: { 'python/python': { relationship: 'transferable', evidence: 'Built a Python app.' } } }

test('recommendations distinguish database mentions from applied SQL and unsupported RAG experience', () => {
  const stack = { MySQL: { status: 'listed' } }
  for (const [id, expectation] of [['sql/sql', 'practice'], ['sql/join', 'learn'], ['sql/group-by', 'learn'], ['retrieval/vector-search', 'learn']]) {
    assert.equal(recommendedPreference({ id, action: 'learn' }, stack), expectation)
  }
})

test('preferences change content, not résumé evidence or the normal baseline', () => {
  const run = overrides => schedulePreparation(modules, [python, api], overrides, 1, learning)
  const normal = run({})
  const full = run({ 'python/python': preference('learn'), 'apis/http': preference('learn') })
  assert.ok(full.required > normal.required)
  assert.equal(full.scheduled + full.shortfall, full.required)
  const mixed = run({ 'python/python': preference('known'), 'apis/http': preference('practice') })
  assert.deepEqual(mixed.competencies.map(topic => [topic.preference, topic.hours]), [['known', 0], ['practice', 4]])
  assert.equal(mixed.competencies[0].status, normal.competencies[0].status)
  assert.match(mixed.competencies[0].prerequisiteWarning, /Later learning depends/)
  assert.match(mixed.weeks[0].tasks[0].check, /second input or case/)
  const refresh = run({ 'python/python': preference('revision') })
  assert.match(refresh.weeks[0].tasks[0].check, /worked example/)
  assert.deepEqual(run({}), normal)
})
