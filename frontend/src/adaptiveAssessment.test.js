import assert from 'node:assert/strict'
import test from 'node:test'
import { resolveAssessment, selectAssessmentCards } from './adaptiveAssessment.js'
import { schedulePreparation } from './preparationSchedule.js'

const topic = (id, hours = 10) => ({ id, title: id, hours, check: 'Run the authored competency exercise.' })
const quiz = (questionId, answer, familiarity) => ({ kind: 'quiz', questionId, answer, familiarity })

test('a correct foundational SQL answer changes only that topic and keeps overflow explicit', () => {
  const modules = [{ phase: 'SQL', topics: ['sql/sql', 'sql/join', 'sql/group-by'].map(id => topic(id)) }]
  const quick = schedulePreparation(modules, [], {}, 1)
  const cards = selectAssessmentCards(quick, [], { MySQL: { status: 'listed' } })
  assert.deepEqual(cards.map(card => card.id), ['sql'])
  const adjusted = schedulePreparation(modules, [], {
    'sql/sql': quiz('sql-filter', '2, 1', 'familiar'),
    'sql/join': quiz('sql-join', '3 4'),
    'sql/group-by': quiz('sql-group', '20 20'),
  }, 1)
  assert.deepEqual(adjusted.competencies.map(t => t.action), ['practice', 'learn', 'learn'])
  assert.equal(adjusted.required, quick.required - 5)
  assert.equal(adjusted.weeks.length, 16)
  assert.equal(adjusted.scheduled + adjusted.shortfall, adjusted.required)
  assert.match(adjusted.competencies[0].assessmentNote, /Student reports prior use.*Short assessment passed/)
})

test('unsupported adjustments, unfamiliarity and unverified completion cannot remove advanced work', () => {
  const grounding = topic('eval/groundedness')
  for (const decision of [quiz('rag-grounding', 'abstain'), quiz('sql-filter', '2 1'), { kind: 'completion' }, { kind: 'skip' }]) {
    assert.equal(resolveAssessment(grounding, 'learn', decision).action, 'learn')
  }
  assert.equal(resolveAssessment(topic('sql/sql'), 'learn', quiz('sql-filter', '', 'unsure')).action, 'learn')
  assert.equal(resolveAssessment(topic('sql/sql'), 'diagnostic', quiz('sql-filter', '1 1')).action, 'learn')
  assert.equal(resolveAssessment(topic('sql/sql'), 'learn', quiz('sql-filter', '', 'familiar')).action, 'learn')
  assert.equal(resolveAssessment(grounding, 'diagnostic', { kind: 'restore' }).action, 'learn')
})

test('selection skips short Python diagnostics and returns at most two cards', () => {
  const competencies = [
    { ...topic('python/python', 0.5), action: 'diagnostic' },
    ...['sql/sql', 'retrieval/embeddings', 'apis/rest-api', 'git/git'].map(id => ({ ...topic(id), action: 'learn' })),
  ]
  const selected = selectAssessmentCards({ competencies }, [], {})
  assert.equal(selected.length, 2)
  assert.ok(!selected.some(card => card.id === 'programming'))
  assert.deepEqual(selectAssessmentCards({ competencies: [{ ...topic('custom/no-template'), action: 'learn' }] }, [], {}), [])
})
