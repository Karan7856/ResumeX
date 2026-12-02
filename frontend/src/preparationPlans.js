import { analystPreparation } from './analystPreparation.js'
import { ragPreparation } from './ragPreparation.js'
import { preparationFor } from './rolePreparation.js'
import { competencyCheck, competencyResource } from './competencyPractice.js'
import { adaptTechnology } from './roadmapTechnology.js'
import { fullStackPreparation } from './fullStackPreparation.js'

const curatedPlans = {
  'data-analyst': analystPreparation,
  'ai-ml:rag': ragPreparation,
}

const modelApiReferences = {
  gemini: ['Gemini API quickstart', 'https://ai.google.dev/gemini-api/docs/quickstart'],
  groq: ['Groq API quickstart', 'https://console.groq.com/docs/quickstart'],
  openai: ['OpenAI API quickstart', 'https://developers.openai.com/api/docs/quickstart'],
}

export function preparationForProfile(profile, technologyEvidence, learning) {
  if (profile.id === 'full-stack' && learning?.full_stack_preparation) return fullStackPreparation(profile, learning)
  let plan = basePreparation(profile)
  if (learning?.contextual_topics) {
    plan = { ...plan, modules: plan.modules.map(module => ({ ...module,
      topics: module.topics?.map(topic => {
        const tool = learning.contextual_topics[topic.id]?.technology
        const provider = ['llm/llm-api', 'integration/model-api'].includes(topic.id) && modelApiReferences[tool]
        const check = profile.id === 'ai-ml:rag' && learning.project
          ? topic.check.replace(/handbook questions/gi, 'questions about the project’s documents') : topic.check
        return { ...topic, check: provider ? 'Use your existing model API. ' + check : check,
          resource: provider || topic.resource }
      }),
    })) }
  }
  if (learning?.contextual_topics && learning.project?.kind === 'role') {
    plan = { ...plan, modules: plan.modules.map(module => {
      if (!module.assignment?.reuse?.role) return module
      const { assignment } = module
      const reuse = { ...assignment.reuse.role,
        check: 'Keep the existing project and its subject. Add a missing competency, show the change working on realistic inputs, and document how to reproduce it.' }
      return { ...module, assignment: { ...assignment, reuse: { ...assignment.reuse, role: reuse } } }
    }) }
  }
  const subject = profile.id === 'ai-ml:rag' && !learning?.project
    ? { finance: 'public financial guidance', retail: 'public retail operations guidance' }[learning?.project_domain]
    : null
  if (subject) {
    const bind = value => value.replace(/handbook/gi, subject)
    plan = {
      ...plan,
      portfolio: bind(plan.portfolio),
      modules: plan.modules.map(module => ({
        ...module,
        topics: module.topics?.map(topic => ({ ...topic, check: bind(topic.check) })),
        assignment: module.assignment && {
          ...module.assignment,
          title: bind(module.assignment.title),
          check: bind(module.assignment.check),
        },
      })),
    }
  }
  return adaptTechnology(plan, profile, technologyEvidence, Boolean(learning?.contextual_topics))
}

export function supplementaryLearning(profile, modules) {
  const stages = profile.roadmap ?? []
  const { hours } = preparationFor(profile.id, stages)
  const included = new Set(modules.flatMap(module => module.topics?.map(topic => topic.id) ?? []))
  return stages.filter(stage => stage.priority !== 'Essential' &&
    stage.skills.every(skill => !included.has(`${stage.id}/${skill.id}`)) && Number.isFinite(hours[stage.id]))
    .map(stage => ({ title: stage.label, hours: hours[stage.id], topics: stage.skills.map(skill => skill.label) }))
}

export function normalPreparationForProfile(profile, learning, baseline) {
  const updates = learning?.normal_roadmap
  if (!updates) return baseline
  if (profile.id === 'full-stack') {
    const scoped = updates.project_topics?.[baseline.learning?.project?.sourceId]
    if (!scoped) return baseline
    const current = baseline.learning.contextual_topics
    const topics = Object.fromEntries(Object.entries(scoped).filter(([id]) =>
      !['direct', 'partial', 'transferable'].includes(current[id]?.relationship)))
    return { ...baseline, learning: { ...baseline.learning, contextual_topics: { ...current, ...topics } } }
  }
  const normalLearning = { ...learning, contextual_topics: { ...learning.contextual_topics, ...updates.contextual_topics },
    project: updates.project ?? learning.project }
  return { ...preparationForProfile(profile, normalLearning.technologies, normalLearning), learning: normalLearning }
}

function basePreparation(profile) {
  if (Object.hasOwn(curatedPlans, profile.id)) return curatedPlans[profile.id]

  const stages = profile.roadmap ?? []
  const { hours, final } = preparationFor(profile.id, stages)
  const byId = new Map(stages.map(stage => [stage.id, stage]))
  const included = new Set()

  function include(stage) {
    if (included.has(stage.id)) return
    stage.prerequisites.forEach(id => include(byId.get(id)))
    included.add(stage.id)
  }
  stages.filter(stage => stage.priority === 'Essential').forEach(include)

  const references = profile.references ?? []
  const modules = stages.filter(stage => included.has(stage.id)).map(stage => {
    const budget = hours[stage.id]
    const count = stage.skills.length
    return {
      phase: stage.label,
      topics: stage.skills.map((skill, index) => {
        const tool = skill.options?.[0] ?? skill.label
        const campus = profile.campus_skills?.find(item => item.id === stage.criterion_id)
        const basis = campus?.evidence?.length
          ? 'Curated practice for a skill group with university notice evidence'
          : stage.criterion_id ? 'Curated role checklist' : 'Learning prerequisite or core practice'
        return {
          id: stage.id + '/' + skill.id, title: tool, tools: skill.options,
          hours: Math.floor(budget / count) + (index < budget % count ? 1 : 0),
          basis, resource: competencyResource(stage.id, skill.id),
          check: competencyCheck(skill.id, stage.id, profile.id),
        }
      }),
    }
  })
  const [title, portfolioHours, brief, acceptance] = final
  const interview = 'Give a five-minute project walkthrough. Explain one decision and one failure, and solve a practical question from a core competency that still needs work.'
  modules.push({
    phase: 'Portfolio and interview preparation',
    assignment: {
      title, hours: portfolioHours, check: brief + ' ' + acceptance,
      reuse: {
        role: {
          title: 'Improve your existing project for the portfolio',
          hours: Math.ceil(portfolioHours / 2),
          check: 'Use one unresolved roadmap check to add a missing feature, test or analysis. Document the result. ' + acceptance,
        },
      },
    },
  }, {
    phase: 'Portfolio and interview preparation',
    assignment: { title: 'Practice a role-specific interview', hours: 8, check: interview },
  })
  return {
    modules, portfolio: brief + ' ' + acceptance, interview,
    exclusions: stages.filter(stage => !included.has(stage.id))
      .map(stage => stage.label + ' · Additional depth outside the core placement plan.'),
    industry: references.map(reference => [reference.label, reference.url, (reference.skills ?? []).join(', ')]),
  }
}
