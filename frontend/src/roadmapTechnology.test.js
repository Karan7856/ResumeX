import assert from 'node:assert/strict'
import test from 'node:test'
import { preparationForProfile } from './preparationPlans.js'
import { schedulePreparation } from './preparationSchedule.js'
import { preparationDocument } from './preparationPdf.js'

const pdfText = (...args) => JSON.stringify(preparationDocument(...args).content)

const stage = (id, label, names, prerequisites = []) => ({
  id, label, prerequisites, priority: 'Essential',
  skills: names.map(([id, ...options]) => ({ id, label: options.join(' / '), options })),
})
const profile = {
  id: 'backend', label: 'Backend Developer',
  roadmap: [
    stage('language', 'Server-side programming', [['python', 'Python', 'Java', 'JavaScript'], ['exception-handling', 'exception handling']]),
    stage('databases', 'Databases', [['sql', 'SQL'], ['joins', 'joins']]),
    stage('apis', 'REST APIs', [['rest-api', 'REST API'], ['json', 'JSON']], ['language']),
    stage('testing', 'Tests', [['unit-tests', 'unit tests']], ['apis']),
  ],
}
const signal = (applied, listed = []) => Object.fromEntries([
  ...listed.map(name => [name, { status: 'listed' }]), ...applied.map(name => [name, { status: 'applied' }]),
])
const project = { kind: 'role', evidence: 'Built an enrollment API.' }

for (const [label, evidence, expected, documentation, db, mandatory] of [
  ['Java experience', signal(['Java', 'Spring Boot', 'MySQL'], ['FastAPI']), ['Java', 'Spring Boot'], 'spring.io/guides/gs/rest-service/', 'MySQL'],
  ['Python experience', signal(['Python', 'FastAPI', 'PostgreSQL'], ['Spring Boot']), ['Python', 'FastAPI'], 'fastapi.tiangolo.com/tutorial/', 'PostgreSQL'],
  ['JavaScript experience', signal(['JavaScript', 'Express', 'Node.js']), ['JavaScript', 'Node.js', 'Express'], 'expressjs.com/en/starter/installing/', 'PostgreSQL'],
  ['no evidence', signal([]), ['Python', 'FastAPI'], 'fastapi.tiangolo.com/tutorial/', 'PostgreSQL'],
  ['one coherent stack for incompatible evidence', signal(['Python', 'Spring Boot', 'Java'], ['FastAPI']), ['Java', 'Spring Boot'], 'spring.io/guides/gs/rest-service/', 'PostgreSQL'],
  ['mandatory Spring Boot and MySQL', signal(['Python', 'FastAPI', 'PostgreSQL']), ['Java', 'Spring Boot'], 'spring.io/guides/gs/rest-service/', 'MySQL', ['Spring Boot', 'MySQL']],
  ['mentions over defaults', signal([], ['Java', 'Spring Boot', 'MySQL']), ['Java', 'Spring Boot'], 'spring.io/guides/gs/rest-service/', 'MySQL'],
]) {
  test(label + ' uses a consistent stack in checks, schedule and PDF', () => {
    const selected = { ...profile, mandatory_technologies: mandatory }
    const config = preparationForProfile(selected, evidence)
    const name = expected.join(' + ')
    assert.deepEqual(config.selection.backendStack.members, expected)
    assert.equal(config.selection.byStage.databases, db)
    assert.deepEqual(config.selection.unresolved, [])
    const learning = { project }
    const plan = schedulePreparation(config.modules, profile.roadmap, {}, 12, learning)
    const baseline = schedulePreparation(preparationForProfile(profile).modules, profile.roadmap, {}, 12, learning)
    assert.equal(plan.required, baseline.required)
    assert.equal(plan.competencies.find(topic => topic.id === 'language/python').title, name)
    assert.ok(plan.groups.flatMap(group => group.tasks).some(task => task.title === name))
    assert.ok(plan.weeks.flatMap(week => week.tasks).some(task => task.check.includes(name)))
    assert.ok(plan.competencies.filter(topic => topic.id.startsWith('databases/')).every(topic => topic.check.includes(db)))
    assert.ok(plan.weeks.flatMap(week => week.tasks).find(task => task.title.includes('existing project')).check.includes(name))
    const pdf = pdfText(selected, plan, config)
    assert.ok(pdf.includes(name) && pdf.includes(documentation))
    assert.ok(pdf.includes(db === 'MySQL' ? 'dev.mysql.com/' : 'postgresql.org/docs/'))
  })
}

test('incompatible mandatory technologies are unresolved without substituting a pair', () => {
  const selected = { ...profile, mandatory_technologies: ['Java', 'FastAPI'] }
  const config = preparationForProfile(selected, signal(['Spring Boot', 'Python']))
  assert.deepEqual(config.selection.required, ['Java', 'FastAPI'])
  assert.deepEqual(config.selection.unresolved, ['Java', 'FastAPI'])
  assert.equal(config.selection.backendStack, undefined)
})

test('Data Analyst and RAG apply valid alternatives to authored exercises and portfolio', () => {
  const analyst = preparationForProfile({ id: 'data-analyst' }, signal(['MySQL', 'Tableau']))
  assert.match(analyst.portfolio, /MySQL.*Tableau/)
  assert.doesNotMatch(analyst.portfolio, /PostgreSQL|Power BI/)
  assert.ok(analyst.modules.flatMap(module => module.topics ?? [])
    .find(topic => topic.id === 'sql/join').resource[1].includes('mysql.com'))
  assert.match(analyst.modules.find(module => module.phase === 'Tableau').assignment.check, /filter/)
  assert.ok(analyst.modules.filter(module => ['Data cleaning', 'Data analysis', 'Tableau'].includes(module.phase))
    .flatMap(module => module.topics).every(topic => !/power-bi/i.test(topic.resource[1])))

  const rag = preparationForProfile({ id: 'ai-ml:rag' }, signal(['pgvector']))
  assert.match(rag.portfolio, /PostgreSQL with pgvector/)
  assert.doesNotMatch(rag.portfolio, /Chroma/)
  assert.match(rag.modules.flatMap(module => module.topics ?? [])
    .find(topic => topic.id === 'retrieval/vector-search').resource[1], /github.com\/pgvector/)
  const embeddings = rag.modules.flatMap(module => module.topics ?? []).find(topic => topic.id === 'retrieval/embeddings')
  assert.match(embeddings.resource[1], /semantic_textual_similarity/)
  assert.doesNotMatch(embeddings.check, /pgvector/i)
})
