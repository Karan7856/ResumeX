import assert from 'node:assert/strict'
import test from 'node:test'
import { normalPreparationForProfile, preparationForProfile } from './preparationPlans.js'
import { preparationDocument } from './preparationPdf.js'
import { schedulePreparation } from './preparationSchedule.js'

test('Normal project evidence changes the schedule and PDF while Detailed stays on original evidence', () => {
  const profile = { id: 'data-analyst', label: 'Data Analyst', roadmap: [] }
  const learning = {
    contextual_topics: { 'cleaning/data-validation': { relationship: 'unknown' } },
    normal_roadmap: { contextual_topics: { 'cleaning/data-validation': {
      relationship: 'transferable', evidence: 'Encoded features in a sales dataset.', check: 'Verify one category.',
    } } },
  }
  const baseline = preparationForProfile(profile, undefined, learning)
  const updated = normalPreparationForProfile(profile, learning, baseline)
  const detailed = schedulePreparation(baseline.modules, [], {}, 2, learning)
  const normal = schedulePreparation(updated.modules, [], {}, 2, updated.learning, { gapFirst: true })
  assert.equal(detailed.competencies.find(topic => topic.id === 'cleaning/data-validation').action, 'learn')
  const topic = normal.competencies.find(topic => topic.id === 'cleaning/data-validation')
  assert.equal(topic.action, 'diagnostic')
  assert.equal(topic.status, 'related')
  assert.equal(topic.check, 'Verify one category.')
  assert.equal(normal.scheduled, 32)
  assert.equal(normal.shortfall, normal.required - 32)
  const pdf = JSON.stringify(preparationDocument(profile, normal, updated).content)
  assert.match(pdf, /Verify one category/)
  assert.match(pdf, /Encoded features in a sales dataset/)
  assert.match(pdf, /32 hours scheduled/)
})

test('Full-Stack accepts Normal project evidence only for the selected project', () => {
  const profile = { id: 'full-stack' }
  const baseline = { learning: { project: { sourceId: 'chosen' },
    contextual_topics: { 'apis/json': { relationship: 'direct' } } } }
  const other = { 'frontend/component-state': { relationship: 'transferable' } }
  const learning = { normal_roadmap: { project_topics: { other } } }
  assert.equal(normalPreparationForProfile(profile, learning, baseline), baseline)
  learning.normal_roadmap.project_topics.chosen = {
    ...other, 'apis/json': { relationship: 'transferable' },
  }
  const normal = normalPreparationForProfile(profile, learning, baseline)
  assert.equal(normal.learning.contextual_topics['apis/json'].relationship, 'direct')
  assert.equal(normal.learning.contextual_topics['frontend/component-state'].relationship, 'transferable')
  assert.equal(baseline.learning.contextual_topics['frontend/component-state'], undefined)
})

test('Normal displays the related evidence for a diagnostic on an authored topic', () => {
  const profile = { id: 'ai-ml:rag', label: 'RAG Engineer', roadmap: [] }
  const evidence = 'Compared classifiers using the same evaluation metrics.'
  const learning = { contextual_topics: {}, diagnostics: { 'eval/experiment-baseline': {
    evidence, reason: 'Related evaluation work.',
  } } }
  const { modules } = preparationForProfile(profile, undefined, learning)
  const topic = gapFirst => schedulePreparation(modules, [], {}, 12, learning, { gapFirst })
    .competencies.find(item => item.id === 'eval/experiment-baseline')
  assert.equal(topic(false).status, 'missing')
  assert.equal(topic(true).status, 'related')
  assert.equal(topic(true).action, 'diagnostic')
  assert.equal(topic(true).hours, topic(false).hours)
  assert.equal(topic(true).evidence, evidence)
})
