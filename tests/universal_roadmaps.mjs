import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { normalPreparationForProfile, preparationForProfile, supplementaryLearning } from '../frontend/src/preparationPlans.js'
import { schedulePreparation } from '../frontend/src/preparationSchedule.js'
import { preparationDocument } from '../frontend/src/preparationPdf.js'
import { selectAssessmentCards } from '../frontend/src/adaptiveAssessment.js'
import { recommendedPreference } from '../frontend/src/learningPreferences.js'

const pdfText = (...args) => JSON.stringify(preparationDocument(...args).content)

const { matrix, contextualMatrix, reference, recent, nlp, transfers, domain_case: domainCase } = JSON.parse(readFileSync(0, 'utf8'))
const fmt = plan => `${plan.required} h / ${plan.estimatedWeeks} wk`
const diagnostics = plan => plan.competencies.filter(topic => topic.action === 'diagnostic')
  .reduce((total, topic) => total + topic.hours, 0)
for (const [id, cases] of Object.entries(contextualMatrix)) {
  for (const [scenario, result] of Object.entries(cases)) {
    const profile = { id, label: id, roadmap: result.roadmap }
    const config = preparationForProfile(profile, result.learning.technologies, result.learning)
    const learning = config.learning ?? result.learning
    const plan = schedulePreparation(config.modules, result.roadmap, {}, 4, learning, { stages: config.stages })
    assert.equal(result.score, matrix[id][scenario].score, id)
    assert.deepEqual(result.criteria, matrix[id][scenario].criteria, id)
    assert.equal(plan.groups.reduce((sum, group) => sum + group.hours, 0), plan.required, id)
    assert.equal(plan.weeks.reduce((sum, week) => sum + week.hours, 0), plan.scheduled, id)
    assert.equal(plan.deferred.reduce((sum, task) => sum + task.hours, 0), plan.shortfall, id)
    assert.ok(plan.weeks.length <= 16, id)
    assert.match(pdfText(profile, plan, config), new RegExp(plan.required + ' hours required'), id)
    const cards = selectAssessmentCards(plan, result.roadmap, result.learning.technologies)
    assert.ok(cards.length <= 2, id)
    assert.ok(cards.flatMap(card => card.questions).every(question =>
      plan.competencies.some(topic => topic.id === question.topicId && topic.action === 'learn')), id)
    const reported = Object.fromEntries(plan.competencies.map(topic => [topic.id, { kind: 'completion' }]))
    assert.equal(schedulePreparation(config.modules, result.roadmap, reported, 4, learning, { stages: config.stages }).required, plan.required, id)
    const ids = new Set(plan.competencies.map(topic => topic.id))
    const normal = normalPreparationForProfile(profile, result.learning, config)
    const optional = supplementaryLearning(profile, normal.modules)
    const gaps = schedulePreparation(normal.modules, result.roadmap, {}, 4, normal.learning ?? learning,
      { gapFirst: true, stages: normal.stages, supplementary: optional })
    assert.deepEqual(gaps.competencies.map(topic => topic.id), [...ids], id)
    assert.equal(gaps.required, gaps.scheduled + gaps.shortfall, id)
    assert.equal(gaps.optionalHours, gaps.optional.reduce((sum, topic) => sum + topic.hours, 0), id)
    assert.ok(gaps.weeks.length <= 16, id)
    assert.ok(gaps.competencies.filter(topic => topic.optionalRevision).every(topic =>
      !topic.hours && topic.status === 'applied' && !gaps.weeks.some(week => week.tasks.some(task => task.action === 'skip'))), id)
    for (const stage of result.roadmap.filter(stage => stage.priority === 'Essential')) {
      assert.ok(stage.skills.every(skill => ids.has(`${stage.id}/${skill.id}`)), id)
    }
    for (const value of ['learn', 'practice', 'revision', 'known', 'recommended']) {
      const preferences = Object.fromEntries(plan.competencies.map(topic => [topic.id, { kind: 'preference',
        value: value === 'recommended' ? recommendedPreference(topic, result.learning.technologies) : value }]))
      const detailed = schedulePreparation(config.modules, result.roadmap, preferences, 4, learning, { stages: config.stages })
      assert.deepEqual(detailed.competencies.map(topic => topic.id), [...ids], id)
      assert.equal(detailed.scheduled + detailed.shortfall, detailed.required, id)
      assert.ok(detailed.weeks.length <= 16 && detailed.weeks.every(week => week.hours <= 4), id)
      assert.match(pdfText(profile, { ...detailed, version: 'detailed' }, config), /Detailed Personalized Roadmap/, id)
      if (value === 'known') {
        assert.ok(detailed.competencies.every(topic => topic.hours === 0), id)
        assert.ok(detailed.groups.some(group => group.tasks.some(task => task.action === 'project')), id)
      }
    }
    if (['beginner', 'listed', 'unrelated'].includes(scenario)) {
      assert.ok(!plan.project, id)
      assert.ok(!plan.competencies.filter(topic => topic.contextual)
        .some(topic => ['review', 'diagnostic', 'skip'].includes(topic.action)), id)
    }
  }
}
console.log('85 contextual fixtures passed')
const domainProfile = { id: domainCase.profile_id, label: 'RAG Engineer', roadmap: domainCase.roadmap }
const domainConfig = preparationForProfile(domainProfile, domainCase.learning.technologies, domainCase.learning)
const domainPlan = schedulePreparation(domainConfig.modules, domainCase.roadmap, {}, 12, domainCase.learning)
assert.match(pdfText(domainProfile, domainPlan, domainConfig), /public financial guidance/)
for (const [id, action] of [
  ['eval/experiment-baseline', 'diagnostic'], ['eval/retrieval-relevance', 'learn'], ['eval/groundedness', 'learn'],
]) assert.equal(domainPlan.competencies.find(topic => topic.id === id).action, action)
for (const [id, url] of [
  ['llm/llm-api', /groq.*quickstart/], ['ingestion/document-parsing', /pypdf.*extract-text/],
  ['ingestion/document-chunking', /langchain.*recursive_text_splitter/],
]) assert.match(domainPlan.competencies.find(topic => topic.id === id).resource[1], url)
for (const [id, cases] of Object.entries(matrix)) {
  const profile = { id, label: id, roadmap: cases.beginner.roadmap }
  const { modules } = preparationForProfile(profile)
  const plans = {}
  for (const [scenario, result] of Object.entries(cases)) {
    const config = preparationForProfile(profile, result.learning.technologies)
    const plan = schedulePreparation(config.modules, result.roadmap, {}, 12, result.learning)
    for (const module of config.modules) {
      const checks = (module.topics ?? []).map(topic => topic.check)
      assert.ok(checks.every(check => typeof check === 'string' && check.length > 20), id)
      assert.equal(new Set(checks).size, checks.length, id)
    }
    assert.equal(plan.required, schedulePreparation(modules, result.roadmap, {}, 12, result.learning).required, id)
    const sum = (rows, property) => rows.reduce((n, row) => n + row[property], 0)
    assert.ok(plan.required > 0 && plan.required <= 192, id)
    assert.equal(sum(plan.groups, 'hours'), plan.required, id)
    assert.equal(sum(plan.weeks, 'hours'), plan.scheduled, id)
    assert.equal(sum(plan.deferred, 'hours'), plan.shortfall, id)
    assert.match(pdfText(profile, plan, config), new RegExp(`${plan.required} hours required`), id)
    assert.match(pdfText(profile, plan, config), /Practice a role-specific interview|Revise and rehearse|Practice interviewing/, id)
    plans[scenario] = plan
  }
  assert.equal(plans.unrelated.required, plans.beginner.required, id)
  assert.ok(!plans.listed.project && !plans.listed.competencies.some(t =>
    ['review', 'skip'].includes(t.action) || t.diagnostic?.reason?.startsWith('Transferable')), id)
  assert.ok(plans.partial.required < plans.beginner.required && plans.strong.required <= plans.partial.required, id)
  assert.ok(plans.partial.project && plans.strong.project, id)
  const first = plans.beginner.competencies[0]
  const confirmed = schedulePreparation(modules, cases.beginner.roadmap, { [first.id]: 'skip' }, 1)
  assert.equal(confirmed.required, plans.beginner.required - first.hours, id)
  assert.equal(confirmed.scheduled, 16, id)
  assert.equal(confirmed.shortfall, confirmed.required - 16, id)
  const used = new Set(plans.beginner.competencies.map(t => t.id.split('/')[0]))
  for (const stage of profile.roadmap.filter(s => used.has(s.id))) {
    assert.ok(stage.prerequisites.every(key => used.has(key)), id)
  }
  const positions = new Map([...used].map((key, index) => [key, index]))
  for (const stage of profile.roadmap.filter(s => positions.has(s.id))) {
    assert.ok(stage.prerequisites.every(key => positions.get(key) < positions.get(stage.id)), id)
  }
  const differences = Object.entries(plans.strong.competencies.reduce((counts, topic) => {
    if (topic.action !== 'learn') counts[topic.action] = (counts[topic.action] ?? 0) + 1
    return counts
  }, {})).map(([action, count]) => `${count} ${action}`).join(', ')
  console.log(`|${id}|${fmt(plans.beginner)}|${fmt(plans.partial)}|${fmt(plans.strong)}|${diagnostics(plans.strong)} h diagnostics|${differences || 'project reuse only'}; project reused|`)
}
const profile = { id: 'data-analyst', label: 'Data Analyst / BI Analyst', roadmap: reference.roadmap }
const plan = schedulePreparation(preparationForProfile(profile).modules, reference.roadmap, {}, 12, reference.learning)
assert.ok(plan.required <= 78)
assert.equal(reference.score, 62.5)
const recentPlan = schedulePreparation(preparationForProfile(profile).modules, recent.roadmap, {}, 12, recent.learning)
const baseline = schedulePreparation(preparationForProfile(profile).modules, recent.roadmap, {}, 12)
assert.ok(recentPlan.required < baseline.required)
for (const group of ['Data cleaning', 'Data analysis']) {
  const tasks = recentPlan.groups.find(g => g.title === group).tasks
  const checks = tasks.filter(task => task.action === 'diagnostic')
  assert.equal(checks.length, 1, group)
  assert.match(checks[0].title, /Combined diagnostic/)
}
for (const id of ['sql/join', 'sql/group-by', 'dashboards/power-bi']) {
  assert.equal(recentPlan.competencies.find(t => t.id === id).action, 'learn', id)
}
assert.equal(recentPlan.groups.reduce((sum, group) => sum + group.hours, 0), recentPlan.required)
assert.match(pdfText(profile, recentPlan), new RegExp(`${recentPlan.required} hours required`))
console.log(`85 fixtures passed; recent Data Analyst project ${baseline.required} -> ${recentPlan.required} h`)


const nlpProfile = { id: 'ai-ml:nlp', label: 'NLP Engineer', roadmap: nlp.roadmap,
  references: [{ label: 'Hugging Face', url: 'https://huggingface.co/learn/llm-course/en/chapter7/2' }] }
const nlpConfig = preparationForProfile(nlpProfile, nlp.learning.technologies)
const nlpPlan = schedulePreparation(nlpConfig.modules, nlp.roadmap, {}, 12, nlp.learning)
const topicById = Object.fromEntries(nlpPlan.competencies.map(topic => [topic.id, topic]))
assert.equal(topicById['text/tokenization'].action, 'review')
assert.equal(topicById['tasks/text-classification'].action, 'review')
assert.equal(topicById['python/functions'].action, 'diagnostic')
assert.equal(topicById['python/exception-handling'].action, 'diagnostic')
assert.match(topicById['python/functions'].resource[1], /docs.python.org.*defining-functions/)
assert.match(topicById['python/exception-handling'].resource[1], /docs.python.org.*handling-exceptions/)
assert.notEqual(topicById['python/functions'].check, topicById['python/exception-handling'].check)
assert.equal(topicById['adaptation/fine-tuning'].action, 'learn')
assert.equal(topicById['transformers/attention'].action, 'learn')
assert.match(pdfText(nlpProfile, nlpPlan, nlpConfig), /Suggested upgrade: fine-tuning/)
assert.match(pdfText(nlpProfile, nlpPlan, nlpConfig), new RegExp(`${nlpPlan.required} hours required`))
console.log(`NLP sample: ${nlp.score}/100 and ${fmt(nlpPlan)}`)

for (const [id, { current, prior }] of Object.entries(transfers)) {
  const profile = { id, label: id, roadmap: current.roadmap }
  const config = preparationForProfile(profile, current.learning.technologies)
  const planWith = (result, confirmations = {}) =>
    schedulePreparation(config.modules, result.roadmap, confirmations, 12, result.learning)
  const baseline = planWith(prior)
  const plan = planWith(current)
  assert.ok(plan.required < baseline.required, id)
  const diagnostic = plan.competencies.find(topic => topic.diagnostic?.reason?.startsWith('Transferable'))
  assert.ok(diagnostic, id)
  assert.ok(planWith(current, { [diagnostic.id]: 'learn' }).required > plan.required, id)
  assert.ok(planWith(current, { [diagnostic.id]: 'skip' }).required < plan.required, id)
  assert.match(pdfText(profile, plan, config), new RegExp(`${plan.required} hours required`), id)
  if (id === 'ai-ml:rag') {
    assert.equal(plan.competencies.find(topic => topic.id === 'rag/source-citations').action, 'learn')
    assert.equal(plan.competencies.find(topic => topic.id === 'retrieval/vector-search').action, 'learn')
    assert.equal(plan.competencies.find(topic => topic.id === 'eval/groundedness').action, 'learn')
    const pythonHours = value => value.groups.find(group => group.title === 'Python').hours
    assert.ok(pythonHours(plan) < pythonHours(baseline))
    assert.equal(plan.groups.find(group => group.title === 'Python').tasks.length, 1)
    console.log(`Python: ${pythonHours(baseline)} -> ${pythonHours(plan)} h`)
  }
  console.log(`${id} transfer: ${baseline.required} -> ${plan.required} h (${diagnostics(plan)} h diagnostics)`)
}
