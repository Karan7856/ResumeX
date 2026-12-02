import assert from 'node:assert/strict'
import test from 'node:test'
import { schedulePreparation } from './preparationSchedule.js'
import { ragModules } from './ragPreparation.js'
import { preparationDocument } from './preparationPdf.js'

const pdfText = (...args) => JSON.stringify(preparationDocument(...args).content)

const topics = ragModules.flatMap(module => module.topics ?? [])
function curriculumFor(statusFor) {
  const groups = Map.groupBy(topics, topic => topic.id.split('/')[0])
  return [...groups].map(([id, items]) => ({
    id, skills: items.map(topic => ({
      id: topic.id.split('/')[1], status: statusFor(id, topic), evidence: '<test evidence>',
    })),
  }))
}

test('beginner and experienced schedules fit, shorten and retain the portfolio', () => {
  const beginner = schedulePreparation(ragModules, curriculumFor(() => 'missing'), {}, 12)
  const programmer = schedulePreparation(ragModules, curriculumFor(id => id === 'python' ? 'applied' : 'missing'), {}, 12)
  const ragStudent = schedulePreparation(ragModules, curriculumFor(() => 'applied'), {}, 12)
  assert.ok(beginner.required <= 192 && beginner.required > programmer.required && programmer.required > ragStudent.required)
  for (const plan of [beginner, programmer, ragStudent]) {
    assert.equal(plan.required, plan.weeks.reduce((total, week) => total + week.hours, 0))
    assert.ok(plan.weeks.every(week => week.hours <= 12))
    assert.ok(plan.weeks.flatMap(week => week.tasks).some(task => task.title.includes('portfolio')))
    assert.equal(plan.shortfall, 0)
  }
})

test('targeted practice, self-confirmation and shortfall account for every hour', () => {
  const plan = schedulePreparation(ragModules, curriculumFor(() => 'listed'), { [topics[0].id]: 'skip' }, 3)
  assert.equal(plan.weeks.length, 16)
  assert.equal(plan.competencies[0].hours, 0)
  assert.equal(plan.competencies[1].hours, Math.ceil(topics[1].hours / 2))
  assert.equal(plan.scheduled, 48)
  assert.equal(plan.required, 48 + plan.deferred.reduce((sum, task) => sum + task.hours, 0))
  const order = plan.weeks.flatMap(week => week.tasks).map(task => task.title)
  assert.ok(order.indexOf('Functions and reusable modules') < order.indexOf('One LLM API and JSON responses'))
  const pdf = pdfText({ id: 'ai-ml:rag', label: 'RAG' }, plan)
  assert.match(pdf, /Time shortfall/)
  assert.match(pdf, /Student confirmed completion check/)
  assert.match(pdf, /Study capacity at this pace is 48 hours/)
  assert.equal((pdf.match(/<test evidence>/g) ?? []).length, 1)
  assert.match(pdf, /Résumé evidence · see R1/)
})
import { analystPreparation } from './analystPreparation.js'

test('Data Analyst plan prioritizes core reporting and uses role-specific export content', () => {
  const role = { id: 'data-analyst', label: 'Data Analyst / BI Analyst' }
  const { modules } = analystPreparation
  const novice = schedulePreparation(modules, [], {}, 12)
  const known = Object.fromEntries(novice.competencies.filter(item => item.id.startsWith('sql/'))
    .map(item => [item.id, 'review']))
  const experienced = schedulePreparation(modules, [], known, 12)
  assert.equal(novice.shortfall, 0)
  assert.ok(novice.required <= 192 && experienced.required < novice.required)
  const ordered = novice.weeks.flatMap(week => week.tasks).map(task => task.title)
  assert.ok(ordered.indexOf('Duplicate records and safe deduplication') < ordered.indexOf('SQL joins and row counts'))
  assert.ok(ordered.indexOf('SQL joins and row counts') < ordered.indexOf('Power BI Desktop, relationships and DAX measures'))
  assert.ok(!novice.competencies.some(topic => topic.id.startsWith('python/')))
  const pdf = pdfText(role, experienced)
  assert.match(pdf, /retail performance report/)
  assert.match(pdf, /Python automation/)
  assert.doesNotMatch(pdf, /cited handbook/)
})

test('Data Analyst competency mix keeps each view in sync', () => {
  const { modules } = analystPreparation
  const fixture = [
    { id: 'spreadsheets', skills: [{ id: 'excel', status: 'listed' }] },
    { id: 'cleaning', skills: [{ id: 'data-validation', status: 'listed' }, { id: 'missing-values', status: 'listed' }] },
    { id: 'sql', skills: [{ id: 'sql', status: 'listed' }] },
    { id: 'analysis', skills: [{ id: 'kpi', status: 'applied' }] },
  ]
  const base = schedulePreparation(modules, fixture, {}, 12)
  assert.equal(base.required, 137.5)
  assert.equal(base.estimatedWeeks, 12)
  assert.equal(base.competencies.reduce((sum, topic) => sum + topic.hours, 0), 91.5)
  const confirmed = schedulePreparation(modules, fixture, { 'sql/join': 'skip' }, 6)
  assert.equal(confirmed.required, 125.5)
  assert.equal(confirmed.scheduled, 96)
  assert.equal(confirmed.shortfall, 29.5)
  assert.equal(confirmed.groups.reduce((sum, group) => sum + group.hours, 0), confirmed.required)
  assert.equal(confirmed.groups.reduce((sum, group) => sum + group.deferred, 0), confirmed.shortfall)
  assert.equal(confirmed.weeks.reduce((sum, week) => sum + week.hours, 0), confirmed.scheduled)
  assert.ok(!confirmed.groups.flatMap(group => group.tasks).some(task => task.title === 'SQL joins and row counts'))
  assert.match(pdfText({ id: 'data-analyst', label: 'Data Analyst' }, confirmed), /125\.5 hours required/)
})

test('related projects use bounded diagnostics and reuse assignments without removing unproven gaps', () => {
  const { modules } = analystPreparation
  const curriculum = [
    { id: 'analysis', skills: [{ id: 'kpi', status: 'applied' }] },
    { id: 'dashboards', skills: [{ id: 'power-bi', status: 'applied' }] },
  ]
  const evidence = 'Built an interactive Power BI dashboard.'
  const diagnostics = Object.fromEntries([
    'cleaning/data-validation', 'cleaning/missing-values', 'cleaning/deduplication',
    'analysis/trend-analysis', 'dashboards/dashboards', 'dashboards/filters', 'sql/sql',
  ].map(id => [id, { evidence, reason: 'Try a focused check.' }]))
  const learning = { diagnostics, project: { kind: 'dashboard', evidence } }
  const before = schedulePreparation(modules, curriculum, {}, 12)
  const after = schedulePreparation(modules, curriculum, {}, 12, learning)
  const confirmed = schedulePreparation(modules, curriculum, { 'sql/group-by': 'skip' }, 12, learning)
  assert.equal(before.required, 141)
  assert.equal(after.required, 61.5)
  assert.equal(confirmed.required, 51.5)
  assert.equal(after.competencies.find(t => t.id === 'sql/join').action, 'learn')
  assert.equal(confirmed.groups.reduce((sum, group) => sum + group.hours, 0), 51.5)
  assert.equal(confirmed.weeks.reduce((sum, week) => sum + week.hours, 0), 51.5)
  const pdf = pdfText({ id: 'data-analyst', label: 'Data Analyst' }, confirmed)
  assert.match(pdf, /51\.5 hours required/)
  assert.match(pdf, /Polish your existing dashboard/)
  assert.match(pdf, /Focused diagnostic/)
})
test('contextual checks override legacy guesses and recover authored work after a failed check', () => {
  const modules = [{ phase: 'Core', topics: [
    { id: 'core/one', title: 'Python task', hours: 8, check: 'Test a file reader.' },
    { id: 'core/two', title: 'Response validation', hours: 6, check: 'Reject invalid output.' },
    { id: 'core/three', title: 'Citations and abstention', hours: 8, check: 'Check abstention.' },
    { id: 'core/four', title: 'Java test', hours: 4, check: 'Test the Java handler.', practiceTool: 'java' },
  ] }]
  const snapshot = [{ id: 'core', skills: [{ id: 'two', status: 'applied', evidence: 'Generic API work' }] }]
  const learning = { contextual_topics: {
    'core/one': { relationship: 'transferable', evidence: 'Built an application in Python' },
    'core/two': { relationship: 'unknown' },
    'core/three': { relationship: 'partial', evidence: 'Cited sources' },
    'core/four': { relationship: 'direct', technology: 'python', evidence: 'Tested Python' },
  } }
  const plan = schedulePreparation(modules, snapshot, {}, 1, learning)
  assert.deepEqual(plan.competencies.map(topic => topic.action), ['diagnostic', 'learn', 'practice', 'learn'])
  const failed = schedulePreparation(modules, snapshot, { 'core/one': 'learn' }, 1, learning)
  assert.equal(failed.required - plan.required, 7.5)
  assert.equal(failed.scheduled, 16)
  assert.equal(failed.deferred.reduce((total, task) => total + task.hours, 0), failed.shortfall)
  assert.match(pdfText({ id: 'ai-ml:rag', label: 'RAG Engineer' }, failed), /You added learning after the diagnostic/)
})
