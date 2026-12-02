import { resourceFor } from './roadmapTechnology.js'

const frontends = ['React', 'Vue', 'Angular']
const databases = ['PostgreSQL', 'MySQL', 'MongoDB']
const backends = [
  ['JavaScript', 'Express', 'Node.js', ['Node.js test runner', 'https://nodejs.org/api/test.html']],
  ['TypeScript', 'Express', 'Node.js', ['Node.js test runner', 'https://nodejs.org/api/test.html']],
  ['Python', 'FastAPI', null, ['pytest', 'https://docs.pytest.org/en/stable/']],
  ['Python', 'Django', null, ['Django testing', 'https://docs.djangoproject.com/en/stable/topics/testing/']],
  ['Java', 'Spring Boot', null, ['Spring Boot Test', 'https://docs.spring.io/spring-boot/reference/testing/index.html']],
]
const stacks = backends.flatMap(([language, backend, runtime, tests]) => {
  const webLanguages = runtime ? [language] : ['JavaScript', 'TypeScript']
  return frontends.flatMap(frontend => databases.flatMap(database => webLanguages.map(web => ({
    language, backend, frontend, database, tests, web,
    tools: [...new Set([frontend, web, language, runtime, backend, database].filter(Boolean))],
  }))))
})
const lower = value => value.toLowerCase()

export function selectFullStack(profile, evidence, technologies) {
  const required = [...new Set(profile.mandatory_technologies ?? [])]
  const constraints = required.map(lower).filter(tool => tool !== 'sql')
  const eligible = stacks.filter(stack => constraints.every(tool => stack.tools.map(lower).includes(tool)))
  const opportunities = []
  for (const project of evidence.projects ?? []) {
    for (const stack of eligible) {
      const [ui, server, db, language] = [stack.frontend, stack.backend, stack.database, stack.language].map(tool => project.tools[lower(tool)] ?? 0)
      const conflicts = [[frontends, ui], [backends.map(spec => spec[1]), server], [databases, db]]
      if (conflicts.some(([family, present]) => !present && family.some(tool => project.tools[lower(tool)]))) continue
      if (stack.backend === 'Express' && (stack.language === 'TypeScript' ? !language && !constraints.includes('typescript')
        : project.tools.typescript && !constraints.includes('javascript'))) continue
      if (stack.backend !== 'Express' && stack.web === 'TypeScript' && !project.tools.typescript && !constraints.includes('typescript')) continue
      // A named framework in a stack alone is insufficient for allocating a project.
      if (!(ui && server || server && db && project.backendProof || ui && db && Math.max(ui, db) === 2)) continue
      opportunities.push({ project, stack, surfaces: Number(Boolean(ui)) + Number(Boolean(server)) + Number(Boolean(db)),
        strength: ui + server + db, language: language + (project.tools[lower(stack.web)] ?? 0) })
    }
  }
  const knownDatabase = stack => Number(Boolean(technologies?.[stack.database]))
  opportunities.sort((a, b) => b.surfaces - a.surfaces || Number(b.project.backendProof) - Number(a.project.backendProof)
    || (b.project.implementationCoverage ?? 0) - (a.project.implementationCoverage ?? 0)
    || b.strength - a.strength || b.language - a.language || knownDatabase(b.stack) - knownDatabase(a.stack))
  if (opportunities.length) return { ...opportunities[0], required, unresolved: [] }
  const fallback = [...eligible].sort((a, b) => {
    const familiarity = stack => Number(Boolean(evidence.languages?.[lower(stack.language)])) * 2 +
      Number(stack.database !== 'MongoDB' && Boolean(technologies?.[stack.database]))
    return familiarity(b) - familiarity(a)
  })[0]
  return { stack: fallback ?? stacks[0], required, unresolved: fallback ? [] : required }
}

const curated = 'Curated Full-Stack preparation · learning only'
const references = {
  git: ['Pro Git', 'https://git-scm.com/book/en/v2'],
  html: ['MDN HTML', 'https://developer.mozilla.org/en-US/docs/Web/HTML'],
  css: ['MDN CSS', 'https://developer.mozilla.org/en-US/docs/Web/CSS'],
  http: ['MDN HTTP', 'https://developer.mozilla.org/en-US/docs/Web/HTTP'],
  json: ['MDN JSON', 'https://developer.mozilla.org/en-US/docs/Glossary/JSON'],
  fetch: ['MDN Fetch API', 'https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API'],
  accessibility: ['W3C accessibility introduction', 'https://www.w3.org/WAI/fundamentals/accessibility-intro/'],
  passwords: ['OWASP Password Storage Cheat Sheet', 'https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html'],
  auth: ['OWASP Authentication Cheat Sheet', 'https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html'],
  authorization: ['OWASP Authorization Cheat Sheet', 'https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html'],
  mongo: ['MongoDB CRUD guide', 'https://www.mongodb.com/docs/manual/crud/'],
  mongoModel: ['MongoDB data modeling', 'https://www.mongodb.com/docs/manual/data-modeling/'],
}

export function fullStackPreparation(profile, learning) {
  const evidence = learning.full_stack_preparation
  const choice = selectFullStack(profile, evidence, learning.technologies)
  const { stack, project } = choice
  const { frontend, web, language, backend, database, tests } = stack
  const document = database === 'MongoDB'
  const db = document ? references.mongo : resourceFor(database)
  const api = resourceFor(backend)
  const ui = resourceFor(frontend)
  const current = { ...learning.contextual_topics, ...evidence.topics }
  const scope = project?.tools ?? {}

  function promote(id, name) {
    const prior = current[id]
    if (scope[lower(name)] && (prior?.relationship !== 'direct' || prior.technology && prior.technology !== lower(name))) {
      current[id] = { relationship: 'transferable', technology: lower(name), evidence: project.toolEvidence?.[lower(name)] ?? project.evidence }
    }
  }

  promote('frontend/react', frontend)
  promote('backend/fastapi', backend)
  if (evidence.languages?.[lower(language)]) current['language/backend-fundamentals'] = evidence.languages[lower(language)]
  const old = new Set(profile.roadmap.flatMap(stage => stage.skills.map(skill => `${stage.id}/${skill.id}`)))
  const topic = (id, title, hours, check, resource = null, tool = null) => {
    current[id] ??= { relationship: 'unknown' }
    return { id, title, hours, check, resource, basis: old.has(id) ? 'Curated role checklist · see placement evidence' : curated,
      ...(tool && { practiceTool: lower(tool) }) }
  }
  const module = (phase, activity, topics) => ({ phase, activity, topics })
  const modules = [
    { phase: 'Foundations', assignment: project
      ? { title: 'Reproduce the existing project baseline', hours: 1, check: 'Run the existing app, save one test record, and choose one feature to improve.' }
      : { title: 'Set up the task tracker once', hours: 3, check: `Create one repository and run ${frontend}, ${backend} with ${language}, and a disposable ${database} database locally. Save one sample record for all exercises.` } },
    module('Foundations', 'Prepare the feature branch and form', [
      topic('git/git', 'Git fundamentals', 2, 'Commit the feature baseline and inspect the diff.', references.git),
      topic('git/branching', 'Branching', 1, 'Create a feature branch and resolve a small merge conflict.', references.git),
      topic('git/pull-request', 'Pull requests', 1, 'Write a review description and evidence-based test plan.', references.git),
      topic('web/html', 'Semantic HTML', 3, 'Use landmarks, heading order and a labelled form.', references.html),
      topic('web/css', 'Responsive CSS', 3, 'Use one responsive layout and check two viewport widths.', references.css),
      topic('web/javascript', `${web} in the browser`, 4, 'Connect form events to functions and update the displayed records.', resourceFor(web), web),
      topic('language/backend-fundamentals', `${language} backend fundamentals`, language === web ? 2 : 4,
        language === web ? 'Reuse the language foundations from the form and handle a server-side exception on sample input.'
          : 'Transform a collection, validate an input, and handle an exception in the chosen backend language.', resourceFor(language), language),
      topic('web/async', 'Asynchronous application flows', 3, `Trace a pending ${web} request, success and failure. Handle the backend’s asynchronous or blocking work model.`, references.fetch),
    ]),
    module('Frontend development', `Build the feature screen in ${frontend}`, [
      topic('frontend/react', `${frontend} components`, 4, 'Render the feature list and form as reusable components.', ui, frontend),
      topic('frontend/component-state', 'State and forms', 5, 'Keep editable fields in state; reset and display field errors after submission.', ui),
      topic('frontend/routing', 'Client routing', 3, 'Link list and edit views and verify direct navigation.', ui),
      topic('frontend/accessibility', 'Accessible controls', 2, 'Complete the form by keyboard and verify focus and error labels.', references.accessibility),
    ]),
    module('HTTP and API fundamentals', 'Describe one CRUD exchange', [
      topic('apis/http', 'HTTP and REST', 4, 'Map CRUD to HTTP methods, status codes, headers, and request and response structure.', references.http),
      topic('apis/json', 'JSON payloads', 2, 'Round-trip one record and document a JSON success and error payload.', references.json),
    ]),
    module('Backend development', `Implement and verify one ${backend} endpoint`, [
      topic('backend/fastapi', `${backend} routing`, 5, `Add read and write routes in ${backend} using ${language}.` +
        (language === 'TypeScript' ? ' Type the route inputs and responses and run the type checker.' : ''), api, backend),
      topic('backend/middleware', 'Request lifecycle', 3, 'Use middleware, a dependency, or an interceptor for one shared request concern.', api),
      topic('backend/request-validation', 'Request validation', 4, 'Reject one malformed payload with a field-specific error.', api),
      topic('apis/error-handling', 'API error handling', 3, 'Return stable JSON for missing records and unexpected failures; keep internals out of the response.', api),
    ]),
    module('Database and persistence', `Persist the same feature in ${database}`, [
      ...(document ? [topic('database/document-queries', 'Document collections and CRUD', 5, 'Insert, filter, update and delete sample documents in one collection.', db)]
        : [topic('database/sql', 'SQL queries and CRUD', 5, 'Insert, filter, update and delete sample rows with parameterized queries.', db, database)]),
      topic(document ? 'database/document-model' : 'database/schema-design', document ? 'Embedding and referencing' : 'Relational schema and relationships', 4,
        document ? 'Compare embedding and referencing for two related records. Justify a document structure.' : 'Model two related entities and verify primary and foreign key constraints.', document ? references.mongoModel : db, database),
      topic('database/indexing', 'Index fundamentals', 3, 'Index one frequently queried field and inspect the query plan.', db),
      topic('database/persistence', 'Application persistence', 4, 'Connect the existing handlers to storage and verify records survive a server restart.', db, database),
      ...(document && choice.required.some(name => lower(name) === 'sql') ? [topic('database/sql', 'Separate SQL requirement', 5,
        'Use a small relational fixture to practice query, join and update work. Keep the project on MongoDB.', resourceFor('PostgreSQL'))] : []),
    ]),
    module('Full-stack integration', 'Connect the form to the existing API', [
      topic('integration/client-api', 'Browser-to-API communication', 4, 'Submit the form, use the API response to refresh the list and inspect the exchange.', references.fetch),
      topic('integration/ui-states', 'Loading, empty, success and error states', 4, 'Exercise all four UI states against the same endpoint and sample records.', ui),
    ]),
    module('Authentication and security', 'Protect the existing feature', [
      topic('security/authentication', 'Authentication with the selected stack', 4, 'Use one framework-supported authentication flow and verify sign-in and sign-out.', references.auth),
      topic('security/password-handling', 'Password handling', 3, 'Use an established library or framework password facility. Confirm plaintext credentials never enter storage or logs.', references.passwords),
      topic('security/authorization', 'Server-side authorization and protected routes', 4, 'Verify an unauthenticated request and a request from the wrong record owner are rejected by the server.', references.authorization),
      topic('security/configuration', 'Environment variables and secrets', 2, 'Separate public and server-only configuration. Provide a sample environment file without credentials.', api),
    ]),
    module('Testing', 'Verify the same feature at three levels', [
      topic('testing/unit-tests', 'Unit tests', 3, 'Test one validation function with valid and invalid inputs.', tests),
      topic('testing/integration-tests', 'API and persistence integration tests', 4, 'Test the endpoint against a disposable database and assert the stored record.', tests),
      topic('testing/browser-workflow', 'Browser workflow verification', 3, 'Verify sign-in, form submission, loading feedback and failure recovery in a browser.', resourceFor('Playwright')),
    ]),
    module('Deployment', 'Publish a reproducible demo', [
      topic('deploy/logging', 'Application logging', 2, 'Record a request outcome and error without logging secrets or credentials.', api),
      topic('deploy/release', 'Deployment and smoke check', 4, 'Deploy the feature with its database and environment configuration. Verify the protected workflow from a clean browser.', api),
    ]),
    { phase: 'Deployment', assignment: { title: 'Document and hand off the portfolio feature', hours: 2,
      check: 'Reuse the finished feature, tests and deployment from the modules. Publish the README, setup steps and verification evidence.' } },
    module('Interview preparation', 'Rehearse with the completed feature', [
      topic('interview/language', 'Language and debugging drill', 1, `Solve a short ${language} task and debug one edge case.`, resourceFor(language)),
      topic('interview/feature', 'Frontend, backend, database and API questions', 2, 'Trace a request through the UI, handler and storage. Explain one validation and database trade-off.'),
      topic('interview/walkthrough', 'Project walkthrough and decisions', 1, 'Demonstrate the feature in five minutes and discuss a failure, a fix and one next step.'),
    ]),
  ]
  const stages = modules.filter(item => item.topics).map((item, index, ordered) => ({
    id: item.phase, topicIds: item.topics.map(t => t.id), skills: [], prerequisites: index ? [ordered[index - 1].phase] : [],
  }))
  const selection = { ...choice, tools: stack.tools,
    reason: project ? 'Uses compatible technologies evidenced within the selected project.'
      : evidence.languages?.[lower(language)] ? 'Uses a familiar backend language with one frontend, server and database.'
        : 'Uses one established frontend, server and database for an achievable beginner feature.' }
  const projectDescription = project ? { kind: 'role', title: project.title, evidence: project.evidence, sourceId: project.sourceId } : null
  return { modules, stages, selection, portfolio: 'Build a small task tracker with one protected CRUD feature and a deployed demo.',
    interview: 'Rehearse language, debugging, architecture and data-flow questions on the completed feature.',
    exclusions: ['Advanced concurrency and distributed-system extensions are optional.'],
    industry: (profile.references ?? []).map(ref => [ref.label, ref.url, ref.skills.join(', ')]),
    learning: { ...learning, contextual_topics: current, project: projectDescription } }
}
