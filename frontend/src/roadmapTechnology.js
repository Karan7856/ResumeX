const docs = {
  Python: 'https://docs.python.org/3/tutorial/',
  Java: 'https://dev.java/learn/',
  'Spring Boot': 'https://spring.io/guides/gs/rest-service/',
  FastAPI: 'https://fastapi.tiangolo.com/tutorial/',
  JavaScript: 'https://developer.mozilla.org/en-US/docs/Web/JavaScript',
  TypeScript: 'https://www.typescriptlang.org/docs/',
  'Node.js': 'https://nodejs.org/learn',
  Express: 'https://expressjs.com/en/starter/installing/',
  Go: 'https://go.dev/learn/',
  Django: 'https://docs.djangoproject.com/en/stable/intro/tutorial01/',
  MySQL: 'https://dev.mysql.com/doc/refman/8.4/en/tutorial.html',
  PostgreSQL: 'https://www.postgresql.org/docs/current/tutorial.html',
  React: 'https://react.dev/learn',
  Angular: 'https://angular.dev/tutorials',
  Vue: 'https://vuejs.org/guide/introduction.html',
  Excel: 'https://support.microsoft.com/en-us/excel/get-started/create-a-pivottable-to-analyze-worksheet-data',
  'Google Sheets': 'https://support.google.com/docs/topic/9054603',
  'Power BI': 'https://learn.microsoft.com/en-us/training/paths/power-bi-effective/',
  Tableau: 'https://www.tableau.com/learn/training',
  Chroma: 'https://docs.trychroma.com/docs/overview/introduction',
  FAISS: 'https://github.com/facebookresearch/faiss',
  pgvector: 'https://github.com/pgvector/pgvector',
  Qdrant: 'https://qdrant.tech/documentation/quickstart/',
  Selenium: 'https://www.selenium.dev/documentation/',
  Playwright: 'https://playwright.dev/docs/intro',
  Cypress: 'https://docs.cypress.io/app/get-started/why-cypress',
  Postman: 'https://learning.postman.com/docs/getting-started/overview/',
  'REST Assured': 'https://rest-assured.io/',
  HubSpot: 'https://developers.hubspot.com/docs',
  Salesforce: 'https://trailhead.salesforce.com/',
  Airflow: 'https://airflow.apache.org/docs/apache-airflow/stable/',
  Prefect: 'https://www.prefect.io/docs/v3/get-started',
  Dagster: 'https://dagster.io/docs',
  Matplotlib: 'https://matplotlib.org/stable/tutorials/index.html',
  Seaborn: 'https://seaborn.pydata.org/tutorial.html',
  AWS: 'https://docs.aws.amazon.com/',
  Azure: 'https://learn.microsoft.com/en-us/azure/',
  GCP: 'https://docs.cloud.google.com/docs',
  Terraform: 'https://developer.hashicorp.com/terraform/docs',
  CloudFormation: 'https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/Welcome.html',
  'GitHub Actions': 'https://docs.github.com/en/actions',
  'GitLab CI': 'https://docs.gitlab.com/ci/',
  Jenkins: 'https://www.jenkins.io/doc/',
  RabbitMQ: 'https://www.rabbitmq.com/tutorials',
  Kafka: 'https://kafka.apache.org/documentation/',
  PyTorch: 'https://docs.pytorch.org/tutorials/',
  TensorFlow: 'https://www.tensorflow.org/tutorials',
  LangGraph: 'https://docs.langchain.com/oss/python/langgraph/overview',
}

const backend = [
  { language: 'Python', server: 'FastAPI', runner: 'pytest', testing: 'https://docs.pytest.org/en/stable/' },
  { language: 'Java', server: 'Spring Boot', runner: 'Spring Boot Test', testing: 'https://docs.spring.io/spring-boot/reference/testing/index.html' },
  { language: 'JavaScript', runtime: 'Node.js', server: 'Express', runner: 'Node.js test runner', testing: 'https://nodejs.org/api/test.html' },
  { language: 'Python', server: 'Django', runner: 'Django tests', testing: 'https://docs.djangoproject.com/en/stable/topics/testing/' },
  { language: 'Go', runner: 'Go tests', testing: 'https://go.dev/doc/tutorial/add-a-test' },
].map(stack => ({ ...stack, members: [stack.language, stack.runtime, stack.server].filter(Boolean) }))

const qa = [
  ['Python', 'Selenium', 'Postman'], ['Python', 'Playwright', 'Postman'],
  ['Java', 'Selenium', 'Postman'], ['Java', 'Playwright', 'Postman'],
  ['Java', 'Selenium', 'REST Assured'], ['Java', 'Playwright', 'REST Assured'],
  ['JavaScript', 'Selenium', 'Postman'], ['JavaScript', 'Playwright', 'Postman'],
  ['JavaScript', 'Cypress', 'Postman'],
].map(([language, automation, api]) => ({ language, automation, api, members: [language, automation, api] }))

const cloud = [
  ['AWS', 'Terraform'], ['AWS', 'CloudFormation'], ['Azure', 'Terraform'], ['GCP', 'Terraform'],
].map(([provider, infrastructure]) => ({ provider, infrastructure, members: [provider, infrastructure] }))

const relational = ['PostgreSQL', 'MySQL']
const alternatives = {
  'full-stack': { database: relational, frontend: ['React', 'Vue', 'Angular'], web: ['JavaScript', 'TypeScript'] },
  sales: { pipeline: ['HubSpot', 'Salesforce'], reporting: ['Excel', 'Google Sheets'] },
  backend: { databases: relational, services: ['RabbitMQ', 'Kafka'] },
  'data-scientist': { visualization: ['Matplotlib', 'Seaborn', 'Tableau'] },
  'data-analyst': { sql: relational, spreadsheets: ['Excel', 'Google Sheets'], dashboards: ['Power BI', 'Tableau'] },
  'data-engineer': { sql: relational, orchestration: ['Airflow', 'Prefect', 'Dagster'] },
  'cloud-devops': { cicd: ['GitHub Actions', 'GitLab CI', 'Jenkins'] },
  frontend: { frameworks: ['React', 'Vue', 'Angular'], javascript: ['JavaScript', 'TypeScript'] },
  'ai-ml:rag': { retrieval: ['Chroma', 'pgvector', 'Qdrant', 'FAISS'] },
  'ai-ml:agents': { workflow: ['LangGraph'] },
  'ai-ml:vision': { 'vision-models': ['PyTorch', 'TensorFlow'] },
  'ai-ml:mlops': { cicd: ['GitHub Actions', 'GitLab CI', 'Jenkins'] },
}

const alternateNames = {
  postgres: 'PostgreSQL', nodejs: 'Node.js', 'express.js': 'Express',
  golang: 'Go', powerbi: 'Power BI', 'vue.js': 'Vue',
}

function canonical(value) {
  const key = String(value).trim().toLowerCase()
  return Object.keys(docs).find(name => name.toLowerCase() === key) ?? (Object.hasOwn(alternateNames, key) ? alternateNames[key] : undefined)
}

function ranked(candidates, evidence) {
  const count = (candidate, status) => candidate.members.filter(name => evidence[name]?.status === status).length
  return [...candidates].sort((a, b) =>
    Number(b.members.some(name => evidence[name]?.project_scoped)) - Number(a.members.some(name => evidence[name]?.project_scoped))
    || count(b, 'applied') - count(a, 'applied') || count(b, 'listed') - count(a, 'listed'))[0]
}

export function technologyChoices(profile, topics, evidence = {}) {
  const required = [...new Set((profile.mandatory_technologies ?? []).map(name => canonical(name) ?? name))]
  const remaining = new Set(required)
  const unavailable = []
  const select = (candidates, available = candidates) => {
    const family = new Set(candidates.flatMap(item => item.members))
    const requirements = required.filter(name => family.has(name))
    requirements.forEach(name => remaining.delete(name))
    const eligible = available.filter(item => requirements.every(name => item.members.includes(name)))
    if (!eligible.length) {
      unavailable.push(...requirements)
      return undefined
    }
    return ranked(eligible, evidence)
  }

  const role = profile.id
  const hasStage = name => topics.some(topic => topic.id.startsWith(name + '/'))
  const backendStack = role === 'backend' || role === 'full-stack'
    ? select(backend, backend.filter(stack => role === 'backend' || stack.server)) : null
  const qaStack = role === 'qa' ? select(qa) : null
  const cloudStack = role === 'cloud-devops' ? select(cloud) : null
  const byStage = {}
  for (const [stage, tools] of Object.entries(alternatives[role] ?? {})) {
    if (!hasStage(stage)) continue
    if ((stage === 'workflow' || stage === 'pipeline') &&
        !tools.some(tool => evidence[tool] || required.includes(tool))) continue
    const tool = select(tools.map(name => ({ members: [name] })))?.members[0]
    if (tool) byStage[stage] = tool
  }
  if (role === 'frontend' && byStage.frameworks === 'Angular' && !required.includes('JavaScript')) {
    byStage.javascript = 'TypeScript'
  }

  // Single-technology stages remain fixed. Existing skill options and selected
  // tools account for structured requirements without interpreting notice prose.
  const known = new Set(topics.flatMap(topic => [...(topic.tools ?? []),
    ...(topic.id.startsWith('python/') ? ['Python'] : []),
  ]).map(canonical).filter(Boolean))
  for (const name of remaining) if (known.has(name)) remaining.delete(name)

  return { backendStack, qaStack, cloudStack, byStage, required,
    unresolved: [...new Set([...remaining, ...unavailable])] }
}

export const resourceFor = tool => docs[tool] ? [tool + ' documentation', docs[tool]] : null
const escapePattern = word => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

function replaceTerms(text, substitutions) {
  const terms = Object.keys(substitutions).sort((a, b) => b.length - a.length)
  return terms.length ? text.replace(new RegExp('(?<![\\w])(?:' + terms.map(escapePattern).join('|') + ')(?![\\w])', 'gi'),
    match => substitutions[terms.find(term => term.toLowerCase() === match.toLowerCase())]) : text
}

export function adaptTechnology(config, profile, evidence, contextual = false) {
  const topics = config.modules.flatMap(module => module.topics ?? [])
  const selection = technologyChoices(profile, topics, evidence)
  const { backendStack, qaStack, cloudStack, byStage } = selection
  const role = profile.id
  const substitutions = {}
  const sql = byStage.sql ?? byStage.database ?? byStage.databases
  const frontend = byStage.frontend ?? byStage.frameworks
  if (sql) substitutions.PostgreSQL = sql
  if (frontend) substitutions.React = frontend
  if (role === 'frontend' && byStage.javascript) substitutions.JavaScript = byStage.javascript
  if (byStage.reporting || byStage.spreadsheets) substitutions.Excel = byStage.reporting ?? byStage.spreadsheets
  if (byStage.dashboards === 'Tableau') Object.assign(substitutions, {
    'Power BI Desktop': 'Tableau', 'Power BI': 'Tableau', 'DAX measures': 'calculated fields',
    'DAX measure': 'calculated field', 'filtered DAX metric': 'filtered calculated metric',
    'Power Query': byStage.spreadsheets ?? 'your spreadsheet tool', slicers: 'filters', slicer: 'filter',
  })
  if (byStage.retrieval) substitutions['local Chroma'] = byStage.retrieval === 'pgvector'
    ? 'PostgreSQL with pgvector' : byStage.retrieval === 'Chroma' ? 'local Chroma' : byStage.retrieval
  if (byStage.orchestration) substitutions.Airflow = byStage.orchestration
  if (qaStack) {
    substitutions.Playwright = qaStack.automation
    substitutions.Postman = qaStack.api
  }
  if (cloudStack) substitutions.Terraform = cloudStack.infrastructure

  const backendName = backendStack?.members.join(' + ')
  const tools = [...new Set([
    ...(backendStack?.members ?? []), ...(qaStack?.members ?? []), ...(cloudStack?.members ?? []), ...Object.values(byStage),
    ...(role === 'frontend' && frontend === 'Angular' ? ['TypeScript'] : []),
  ])]
  const projectStack = backendName
    ? [backendName, ...Object.values(byStage)].join(' with ')
    : tools.join(', ')
  const bind = text => replaceTerms(text, substitutions)
  const adaptTask = task => task && { ...task, title: bind(task.title), check: bind(task.check) }
  const portfolioTask = task => {
    const adapted = adaptTask(task)
    return projectStack && !/interview/i.test(adapted.title)
      ? { ...adapted, check: 'Use ' + projectStack + '. ' + adapted.check } : adapted
  }
  const modules = config.modules.map(module => {
    const final = module.phase === 'Portfolio and interview preparation'
    const assignment = module.assignment && (final ? portfolioTask(module.assignment) : adaptTask(module.assignment))
    if (assignment?.reuse) {
      assignment.reuse = Object.fromEntries(Object.entries(assignment.reuse).map(([kind, task]) =>
        [kind, task ? (final ? portfolioTask(task) : adaptTask(task)) : task]))
    }
    return { ...module, phase: bind(module.phase), assignment, topics: module.topics?.map(topic => {
      const [stage, skill] = topic.id.split('/')
      const firstTechnology = topic.tools?.find(tool => canonical(tool))
      let tool = topic.id === 'retrieval/embeddings' ? undefined : byStage[stage] ?? canonical(firstTechnology)
      let title = bind(topic.title)
      let check = bind(topic.check)
      if (backendStack && ['language', 'backend', 'apis', 'testing'].includes(stage)) {
        tool = stage === 'language' ? backendStack.language : backendStack.server ?? backendStack.language
        if (['language/python', 'backend/fastapi'].includes(topic.id)) title = backendName
        check = 'Use ' + (stage === 'testing' && backendStack.runner ? backendStack.runner : backendName) +
          '. ' + bind(topic.exercise ?? topic.check)
      } else if (sql && ['sql', 'database', 'databases'].includes(stage)) {
        if (/^SQL\b/.test(title)) title = title.replace(/^SQL\b/, sql + ' SQL')
        check = 'Use ' + sql + '. ' + bind(topic.exercise ?? topic.check)
      } else if (qaStack && ['automation', 'scripting', 'api'].includes(stage)) {
        tool = { automation: qaStack.automation, scripting: qaStack.language, api: qaStack.api }[stage]
        if (['selenium', 'python', 'postman'].includes(skill)) title = tool
        check = 'Use ' + tool + '. ' + bind(topic.exercise ?? topic.check)
      } else if (cloudStack && ['cloud', 'iac'].includes(stage)) {
        tool = stage === 'cloud' ? cloudStack.provider : cloudStack.infrastructure
        if (['aws', 'terraform'].includes(skill)) title = tool
        check = 'Use ' + tool + '. ' + bind(topic.exercise ?? topic.check)
      } else if (byStage[stage]) {
        if (title === topic.title && firstTechnology && topic.title === firstTechnology) title = tool
        if (tool !== canonical(firstTechnology)) check = 'Use ' + tool + '. ' + bind(topic.exercise ?? topic.check)
      }
      const testing = backendStack && stage === 'testing' && backendStack.testing
      const tableau = byStage.dashboards === 'Tableau' && ['cleaning', 'analysis'].includes(stage)
      const reference = tableau ? resourceFor(stage === 'cleaning' ? byStage.spreadsheets : 'Tableau')
        : topic.id === 'retrieval/embeddings' || (topic.id === 'apis/json' && !qaStack) ? topic.resource
          : resourceFor(tool) ?? topic.resource
      return { ...topic, title, check, ...(contextual && tool && { practiceTool: tool.toLowerCase() }),
        resource: testing ? [backendStack.runner + ' documentation', testing]
        : reference }
    }) }
  })

  return { ...config, modules, selection: { ...selection, tools },
    portfolio: (projectStack ? 'Use ' + projectStack + '. ' : '') + bind(config.portfolio),
    interview: bind(config.interview),
    exclusions: config.exclusions.map(item => role === 'data-analyst' && item.startsWith('Tableau') &&
      byStage.dashboards === 'Tableau' ? 'Power BI and additional BI tools · Keep the portfolio in the selected reporting tool.' : item),
  }
}
