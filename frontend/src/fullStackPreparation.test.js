import assert from 'node:assert/strict'
import test from 'node:test'
import { fullStackPreparation, selectFullStack } from './fullStackPreparation.js'
import { schedulePreparation } from './preparationSchedule.js'

const profile = { id: 'full-stack', roadmap: [] }
const project = (title, names, backendProof = false) => ({ title, evidence: 'Built an inventory application.', backendProof,
  tools: Object.fromEntries(names.map(name => [name, 2])) })
const learning = projects => ({ contextual_topics: {}, full_stack_preparation: { projects, topics: {}, languages: {} } })

test('a coherent MongoDB project wins over unrelated stacks and retains the document track', () => {
  const result = fullStackPreparation({ ...profile, mandatory_technologies: ['SQL'] }, learning([
    project('Inventory', ['react', 'typescript', 'express', 'mongodb']),
    project('Unrelated tools', ['java', 'spring boot', 'mysql'], true),
  ]))
  const topics = result.modules.flatMap(m => m.topics ?? [])
  assert.deepEqual(result.selection.tools, ['React', 'TypeScript', 'Node.js', 'Express', 'MongoDB'])
  assert.equal(result.learning.project.title, 'Inventory')
  assert.match(topics.find(t => t.id === 'backend/fastapi').check, /TypeScript/)
  assert.match(topics.find(t => t.id === 'database/document-queries').resource[1], /mongodb/)
  assert.match(topics.find(t => t.id === 'database/sql').check, /Keep the project on MongoDB/)
  assert.match(topics.find(t => t.id === 'web/html').resource[1], /Web\/HTML/)
  assert.match(topics.find(t => t.id === 'web/css').resource[1], /Web\/CSS/)
})

test('React with FastAPI and Spring Boot can each drive a project without merging technologies', () => {
  for (const [framework, language, database] of [['fastapi', 'Python', 'PostgreSQL'], ['spring boot', 'Java', 'MySQL']]) {
    const choice = selectFullStack(profile, { projects: [project('Source', ['react', framework, database.toLowerCase()])] })
    assert.equal(choice.project.title, 'Source')
    assert.equal(choice.stack.language, language)
    assert.equal(choice.stack.database, database)
    assert.deepEqual(selectFullStack({ ...profile, mandatory_technologies: [framework] }, { projects: [] }).unresolved, [])
  }
})

test('novice plan schedules a single setup, shared work and separate preferences with explicit overflow', () => {
  const config = fullStackPreparation(profile, learning([]))
  const options = { gapFirst: true, stages: config.stages }
  const normal = schedulePreparation(config.modules, [], {}, 2, config.learning, options)
  assert.deepEqual(config.selection.tools, ['React', 'JavaScript', 'Node.js', 'Express', 'PostgreSQL'])
  assert.equal(config.learning.project, null)
  for (const id of ['security/authentication', 'deploy/release', 'testing/browser-workflow']) {
    assert.equal(normal.competencies.find(t => t.id === id).action, 'learn')
  }
  const tasks = normal.groups.flatMap(g => g.tasks)
  assert.equal(tasks.filter(task => task.title === 'Set up the task tracker once').length, 1)
  const testTasks = normal.groups.find(g => g.title === 'Testing').tasks
  assert.equal(testTasks.length, 1)
  assert.match(testTasks[0].check, /Unit tests:.*API and persistence integration tests:.*Browser workflow/)
  assert.equal(testTasks[0].hours, 10)
  assert.equal(tasks.filter(task => task.action === 'project').reduce((n,t) => n + t.hours, 0), 5)
  assert.equal(normal.required, normal.competencies.reduce((n,t) => n + t.hours, 5))
  assert.equal(normal.scheduled + normal.shortfall, normal.required)
  assert.equal(normal.weeks.length, 16)
  const detailed = schedulePreparation(config.modules, [], { 'security/authentication': { kind: 'preference', value: 'known' } }, 2, config.learning, { stages: config.stages })
  assert.equal(detailed.competencies.find(t => t.id === 'security/authentication').hours, 0)
  assert.equal(normal.competencies.find(t => t.id === 'security/authentication').hours, 4)
})

test('hybrid practice only affects eligible Normal Roadmap tasks for the selected project', () => {
  const evidence = learning([{ ...project('Source', ['react', 'fastapi'], true), sourceId: 'b1' }])
  const config = fullStackPreparation(profile, { ...evidence, hybrid: {
    status: 'validated', project_id: 'b1', practice_ids: ['integration/client-api'],
  } })
  const run = (current, options) => schedulePreparation(config.modules, [], {}, 2, current, options)
  const options = { gapFirst: true, stages: config.stages }
  const baseline = run(config.learning, options)
  const hybrid = run(config.learning, { ...options, hybrid: true })
  const topic = (plan, id) => plan.competencies.find(t => t.id === id)
  assert.equal(topic(baseline, 'integration/client-api').action, 'learn')
  assert.equal(topic(hybrid, 'integration/client-api').action, 'practice')
  assert.equal(topic(hybrid, 'security/authentication').action, 'learn')
  assert.equal(hybrid.required, baseline.required - 2)
  assert.equal(hybrid.scheduled + hybrid.shortfall, hybrid.required)
  const wrongProject = { ...config.learning, hybrid: { ...config.learning.hybrid, project_id: 'b2' } }
  assert.deepEqual(run(wrongProject, { ...options, hybrid: true }), baseline)
  assert.deepEqual(run(config.learning, { hybrid: true }), run(config.learning, {}))
})
