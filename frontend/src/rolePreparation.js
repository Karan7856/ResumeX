import { assessPreparationTopic, DEFAULT_WEEKLY_HOURS, MAX_WEEKS } from './preparationSchedule.js'

const plans = {
  'full-stack': {
    hours: { git: 4, web: 14, frontend: 16, database: 12, backend: 18, apis: 14, testing: 12 },
    final: ['Equipment booking portal', 24, 'Connect a responsive booking form to a documented API and PostgreSQL. Block double bookings and handle failed requests.', 'Demo the booking and conflict flows from a clean install. Include a schema diagram and passing UI and API tests.'],
  },
  backend: {
    hours: { language: 18, databases: 16, apis: 16, security: 14, services: 14, testing: 12 },
    final: ['Inventory reservation API', 22, 'Build validated REST endpoints over PostgreSQL with role checks and atomic stock reservations. Add a background notification worker if you take the services stage.', 'Publish OpenAPI docs and a test suite covering invalid requests, denied access and two concurrent reservation attempts.'],
  },
  frontend: {
    hours: { git: 4, 'html-css': 12, responsive: 10, javascript: 18, frameworks: 20, apis: 12, debugging: 10 },
    final: ['Accessible placement search', 18, 'Build a React search interface with filters, keyboard navigation and loading, empty and error states backed by a mock API.', 'Run keyboard and narrow-screen checks, add component and browser tests, and record the main search journey.'],
  },
  sales: {
    hours: { prospecting: 6, pipeline: 5, outreach: 6, discovery: 8, pitching: 8, reporting: 5 },
    final: ['Simulated B2B sales cycle', 10, 'Research a buyer segment, qualify five fictional accounts, run a mock discovery call and demo, and track follow-ups in a CRM.', 'Provide one pipeline export and a funnel summary. Have a peer verify that the final pitch addresses the buyer’s stated need.'],
  },
  qa: {
    hours: { 'test-design': 8, defects: 5, regression: 8, api: 12, scripting: 14, automation: 18 },
    final: ['Release test pack for a booking app', 15, 'Create a risk-based test plan, reproduce defects, and run API and Playwright regression suites against seeded data.', 'Show a known bug failing and passing after a fix. Document how to rerun the tests and which release risks remain.'],
  },
  'data-scientist': {
    hours: { python: 14, prep: 14, visualization: 8, stats: 18, modeling: 22, evaluation: 16 },
    final: ['Demand forecast for a food pantry', 22, 'Clean weekly records, visualize uncertainty, compare a simple seasonal baseline with a model, and inspect cases with large errors.', 'Publish a reproducible notebook with a chronological holdout, leakage checks, a metric table and a recommendation for the pantry.'],
  },
  'data-analyst': {
    hours: { spreadsheets: 9, cleaning: 10, sql: 16, analysis: 12, dashboards: 15, python: 14 },
    final: ['Retail performance dashboard and decision brief', 15, 'Clean sample transactions, define KPIs, use SQL to investigate a sales change and build a dashboard with actionable filters.', 'Reconcile dashboard totals with the raw records and publish a one-page brief that explains the finding and one decision.'],
  },
  'data-engineer': {
    hours: { sql: 14, python: 14, warehousing: 16, pipelines: 22, quality: 12, orchestration: 16, distributed: 20 },
    final: ['Daily sales warehouse pipeline', 24, 'Ingest daily files into dimensional tables, handle late records, validate loads and schedule retries with Airflow.', 'Demonstrate two identical reruns, a failed quality check and a successful backfill. Publish lineage and instructions to run locally.'],
  },
  'cloud-devops': {
    hours: { linux: 12, cloud: 16, containers: 16, iac: 18, cicd: 14, monitoring: 14 },
    final: ['Repeatable deployment for a small service', 22, 'Use Terraform, Docker and CI to deploy a sample app. Add health monitoring and run a rollback drill.', 'Show a blocked build, successful deployment and alert. Include a recovery runbook and record how you cleaned up resources.'],
  },
  'ai-ml:applied-ai': {
    hours: { python: 14, apis: 10, llm: 14, integration: 18, evaluation: 16, delivery: 14 },
    final: ['Human-reviewed support reply assistant', 22, 'Integrate a model endpoint into a support workflow, validate the response and provide an edit-and-approve step.', 'Compare baseline and revised prompts on synthetic tickets. Demonstrate safe timeout behavior and report quality, latency and cost.'],
  },
  'ai-ml:rag': {
    hours: { python: 14, llm: 14, ingestion: 12, retrieval: 18, rag: 22, eval: 18 },
    final: ['Cited handbook question answering', 24, 'Index a public handbook with source metadata, retrieve passages, and answer with citations or abstain when evidence is missing.', 'Report retrieval recall and answer grounding on held-out questions. Include a failed case, its diagnosis and a repeatable run command.'],
  },
  'ai-ml:agents': {
    hours: { apis: 18, llm: 14, tools: 16, rag: 20, workflow: 20, state: 18, eval: 18, deployment: 14 },
    final: ['Student services workflow assistant', 24, 'Build a FastAPI assistant that checks booking availability and drafts a request for human approval. Add cited handbook retrieval if you take the specialization.', 'Ship a runnable container, tool traces and a test suite covering invalid arguments, timeout recovery, duplicate requests and approval.'],
  },
  'ai-ml:nlp': {
    hours: { python: 14, text: 12, tasks: 15, transformers: 20, adaptation: 22, evaluation: 12 },
    final: ['Multilingual student-query classifier', 22, 'Label public or synthetic queries, compare a vocabulary baseline with a transformer, and analyze errors by language and intent.', 'Publish label guidelines, held-out metrics, a confusion matrix and an inference demo with a low-confidence fallback.'],
  },
  'ai-ml:voice': {
    hours: { python: 12, audio: 16, asr: 18, tts: 16, evaluation: 12, realtime: 22 },
    final: ['Real-time voice practice coach', 24, 'Stream consented or synthetic audio, transcribe prompts, synthesize responses and handle interruptions.', 'Report word error rate and end-to-end latency under clean and noisy conditions. Demo recovery from an interrupted exchange.'],
  },
  'ai-ml:vision': {
    hours: { python: 12, 'image-processing': 16, 'vision-models': 22, detection: 24, evaluation: 16, delivery: 14 },
    final: ['Recycling item detector', 24, 'Preprocess labeled photos, train an object detector and compare precision and latency under different lighting conditions.', 'Deliver a reproducible demo and error gallery with false positives and misses. Document dataset splits and operating limits.'],
  },
  'ai-ml:ml': {
    hours: { python: 15, stats: 16, features: 18, training: 22, evaluation: 18, delivery: 16 },
    final: ['Weekly inventory demand model', 24, 'Build leakage-safe features, compare models against a seasonal baseline and package a batch inference command.', 'Reproduce training from configuration, report held-out metrics and document prediction failures and data assumptions.'],
  },
  'ai-ml:mlops': {
    hours: { linux: 10, lifecycle: 18, containers: 18, delivery: 22, monitoring: 20, cicd: 12 },
    final: ['Tested model release and rollback', 24, 'Track versions in MLflow, containerize inference, validate releases and monitor schema changes and drift.', 'Demonstrate reproducible prediction, a drift alert and rollback to a previously validated version. Publish the operational runbook.'],
  },
}

export function preparationFor(role, stages) {
  const plan = plans[role]
  const essential = stages.filter(stage => stage.priority === 'Essential')
  const essentialHours = essential.reduce((sum, stage) => sum + plan.hours[stage.id], plan.final[1])
  return { ...plan, essentialHours }
}

export function remainingPreparation(role, stages, learning) {
  const plan = preparationFor(role, stages)
  const stageHours = Object.fromEntries(stages.map(stage => {
    const budget = plan.hours[stage.id]
    const count = stage.skills.length
    const hours = stage.skills.reduce((total, skill, index) => {
      const share = Math.floor(budget / count) + (index < budget % count ? 1 : 0)
      return total + assessPreparationTopic({ id: stage.id + '/' + skill.id, hours: share },
        skill, undefined, learning).hours
    }, 0)
    return [stage.id, hours]
  }))
  const hours = stages.filter(stage => stage.priority === 'Essential')
    .reduce((total, stage) => total + stageHours[stage.id], plan.final[1])
  return { stageHours, hours, weeks: Math.ceil(hours / DEFAULT_WEEKLY_HOURS),
    shortfall: Math.max(0, hours - MAX_WEEKS * DEFAULT_WEEKLY_HOURS) }
}

export function estimate(hours) {
  return `${Math.ceil(hours * 0.75)}–${Math.ceil(hours * 1.25)} hours`
}

export function weeklyPace(hours, weeklyHours) {
  return `${Math.ceil(hours * 0.75 / weeklyHours)}–${Math.ceil(hours * 1.25 / weeklyHours)} weeks`
}
