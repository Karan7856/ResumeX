import assert from 'node:assert/strict'
import test from 'node:test'
import { schedulePreparation } from './preparationSchedule.js'

test('gap-first schedules essential gaps but keeps demonstrated reviews and optional depth outside capacity', () => {
  const topics = ['frontend/react', 'web/javascript', 'database/sql', 'apis/error-handling'].map(id => ({ id, title: id, hours: 8, check: 'Exercise' }))
  const modules = [{ phase: 'Core', topics }, { phase: 'Portfolio', assignment: { title: 'Build', hours: 5, check: 'Publish it.' } }]
  const contextual_topics = Object.fromEntries(topics.map((topic, i) => [topic.id, {
    relationship: ['direct', 'transferable', 'unknown', 'unknown'][i],
    evidence: i < 2 ? 'Practical implementation' : null,
  }]))
  const learning = { contextual_topics, foundation_mentions: { 'database/sql': 'MySQL' } }
  const options = { gapFirst: true, supplementary: [{ title: 'Depth elective', hours: 8, topics: ['Optional'] }] }
  const plan = schedulePreparation(modules, [], {}, 1, learning, options)
  assert.deepEqual(plan.competencies.map(t => [t.action, t.hours]), [['skip', 0], ['diagnostic', 0.5], ['practice', 4], ['learn', 8]])
  assert.equal(plan.optionalHours, 8.5)
  assert.equal(plan.required, 17.5)
  assert.equal(plan.scheduled + plan.shortfall, plan.required)
  assert.equal(plan.weeks.length, 16)
  assert.ok(plan.weeks.every(week => week.tasks.every(task => task.title !== 'frontend/react')))
  const detailed = schedulePreparation(modules, [], { 'frontend/react': { kind: 'preference', value: 'learn' } }, 1, learning)
  assert.equal(detailed.competencies[0].hours, 8)
  assert.equal(detailed.optional, undefined)
  assert.equal(schedulePreparation(modules, [], {}, 1, null, options).optional, undefined)
})
