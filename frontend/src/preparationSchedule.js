import { resolveAssessment } from './adaptiveAssessment.js'
import { preferenceDecision, preferenceTask } from './learningPreferences.js'

export const MAX_WEEKS = 16
export const DEFAULT_WEEKLY_HOURS = 12

export function assessPreparationTopic(topic, snapshot, confirmation, learning, gapFirst = false) {
  const contextual = learning?.contextual_topics?.[topic.id]
  const compatible = !contextual?.technology || !topic.practiceTool || contextual.technology === topic.practiceTool
  const foundation = gapFirst && contextual?.relationship === 'unknown' && learning.foundation_mentions?.[topic.id]
  const status = foundation ? 'listed' : contextual ? ({ direct: 'applied', transferable: 'related', partial: 'partial',
    mentioned: 'listed', unknown: 'missing' })[compatible ? contextual.relationship : 'unknown']
    : learning?.listed_only?.includes(topic.id) ? 'listed' : snapshot?.status ?? 'missing'
  const diagnostic = contextual
    ? status === 'related' && { evidence: contextual.evidence,
      reason: 'Validated related experience supports this focused check.' }
    : status !== 'applied' && learning?.diagnostics?.[topic.id]
  const recommendation = diagnostic ? 'diagnostic' : { applied: 'review', listed: 'practice', partial: 'practice', missing: 'learn' }[status]
  const preference = preferenceDecision(confirmation)
  const assessment = !preference && confirmation && typeof confirmation === 'object'
    ? resolveAssessment(topic, recommendation, confirmation) : null
  const optionalRevision = gapFirst && status === 'applied'
  const action = optionalRevision ? 'skip' : preference?.action ?? assessment?.action ?? (typeof confirmation === 'string' ? confirmation : recommendation)
  // Use the authored workload as a coarse complexity signal for checks.
  // Revision and full learning retain their existing budgets.
  const checkHours = topic.hours >= 8 ? 0.5 : 0.25
  const hours = { learn: topic.hours, practice: Math.ceil(topic.hours / 2),
    diagnostic: checkHours, review: checkHours, skip: 0 }[action]
  const relatedDiagnostic = gapFirst && action === 'diagnostic' && !contextual && status === 'missing' && diagnostic
  return { status: relatedDiagnostic ? 'related' : status, action, diagnostic, hours,
    evidence: relatedDiagnostic ? diagnostic.evidence : foundation || (contextual ? compatible && contextual.evidence : snapshot?.evidence),
    ...(optionalRevision && { optionalRevision: checkHours }),
    ...(foundation && { foundationMention: true }),
    ...(gapFirst && action === 'diagnostic' && contextual?.check && { check: contextual.check }),
    ...(gapFirst && action === 'practice' && { check: preferenceTask(topic, 'practice') }),
    ...(preference && { ...preference, check: preferenceTask(topic, preference.preference) }),
    ...(assessment?.note && { assessmentNote: assessment.note }),
    ...(contextual && { contextual: true }) }
}

// Input stages are already in prerequisite order. Keep unfinished hours visible
// when the student's weekly availability cannot fit the entire plan.
export function schedulePreparation(modules, curriculum, confirmations, weeklyHours, learning = null, options = null) {
  const gapFirst = Boolean(options?.gapFirst && learning?.contextual_topics)
  const hybrid = learning?.hybrid
  const hybridTopics = new Set(gapFirst && options?.hybrid && hybrid?.status === 'validated'
    && hybrid.project_id && hybrid.project_id === learning.project?.sourceId ? hybrid.practice_ids : [])
  const evidence = new Map(curriculum.flatMap(stage =>
    stage.skills.map(skill => [stage.id + '/' + skill.id, skill])))
  const weeks = []
  const competencies = []
  const groups = new Map()
  let required = 0
  let scheduled = 0
  const personalized = Object.values(confirmations).some(decision => preferenceDecision(decision))
  const topicIds = personalized ? new Set(modules.flatMap(module => module.topics?.map(topic => topic.id) ?? [])) : null
  const stages = options?.stages ?? curriculum
  const prerequisites = personalized ? new Set(stages.flatMap(stage =>
    (stage.topicIds ?? stage.skills.map(skill => `${stage.id}/${skill.id}`)).some(id =>
      topicIds.has(id) && confirmations[id]?.value !== 'known') ? stage.prerequisites ?? [] : [])) : null
  function allocate(task) {
    let remaining = task.hours
    required += remaining
    while (remaining && scheduled < MAX_WEEKS * weeklyHours) {
      const index = Math.floor(scheduled / weeklyHours)
      const hours = Math.min(remaining, weeklyHours - scheduled % weeklyHours)
      const week = weeks[index] ??= { number: index + 1, hours: 0, tasks: [] }
      remaining -= hours
      scheduled += hours
      week.hours += hours
      week.tasks.push({ ...task, hours, finish: !remaining })
    }
    return remaining
  }

  const deferred = []
  function add(task) {
    const hours = allocate(task)
    const group = groups.get(task.phase) ?? { title: task.phase, hours: 0, deferred: 0, tasks: [] }
    group.hours += task.hours
    group.deferred += hours
    group.tasks.push(task)
    groups.set(task.phase, group)
    if (hours) deferred.push({ ...task, hours })
  }

  for (const module of modules) {
    if ((personalized || gapFirst) && module.topics?.length && !groups.has(module.phase)) {
      groups.set(module.phase, { title: module.phase, hours: 0, deferred: 0, tasks: [] })
    }
    let diagnosticTask
    let sharedTask
    function flushShared() {
      if (sharedTask) add(sharedTask)
      sharedTask = null
    }
    function flushDiagnostic() {
      if (diagnosticTask) add(diagnosticTask)
      diagnosticTask = null
    }

    for (const topic of module.topics ?? []) {
      const assessment = assessPreparationTopic(topic, evidence.get(topic.id), confirmations[topic.id], learning, gapFirst)
      if (assessment.action === 'learn' && hybridTopics.has(topic.id)) {
        assessment.action = 'practice'
        assessment.hours = Math.ceil(topic.hours / 2)
        assessment.check = preferenceTask(topic, 'practice')
      }
      const task = { title: topic.title, action: assessment.action, hours: assessment.hours,
        phase: module.phase, check: assessment.check ?? topic.check }

      if (assessment.action === 'diagnostic') {
        flushShared()
        const source = assessment.diagnostic?.evidence
        if (diagnosticTask && source && diagnosticTask.source === source) {
          // Share setup and inputs. Budget 15 minutes per additional outcome.
          task.hours = 0.25
          diagnosticTask.hours += task.hours
          diagnosticTask.title = module.phase + ' · Combined diagnostic'
          diagnosticTask.check += ' ' + task.check
        } else {
          flushDiagnostic()
          diagnosticTask = { ...task, source }
        }
      } else if (task.hours) {
        flushDiagnostic()
        if (module.activity) {
          if (sharedTask?.action === task.action) {
            sharedTask.hours += task.hours
            sharedTask.check += ` ${task.title}: ${task.check}`
          } else {
            flushShared()
            sharedTask = { ...task, title: `${module.activity} · ${task.title}`, check: `${task.title}: ${task.check}` }
          }
        } else add(task)
      }
      const prerequisiteWarning = assessment.preference === 'known' && prerequisites.has(options?.stages ? module.phase : topic.id.split('/')[0])
        ? 'Later learning depends on this topic. Review the reference if you need a refresher.' : null
      competencies.push({ ...topic, phase: module.phase, ...assessment, hours: task.hours,
        ...(prerequisiteWarning && { prerequisiteWarning }) })
    }
    flushDiagnostic()
    flushShared()
    if (module.assignment) {
      const reuse = module.assignment.reuse?.[learning?.project?.kind]
      const actionable = topic => ['learn', 'practice', 'diagnostic'].includes(topic.action) || (personalized && topic.action === 'review')
      const contextualGaps = reuse && learning.project.extension_topics
      const contextualGap = contextualGaps && competencies.find(topic => contextualGaps.includes(topic.id) && actionable(topic))
      const gap = contextualGap || (reuse && learning.project.kind === 'role' ? competencies.findLast(actionable) : null)
      const assignment = reuse ?? module.assignment
      const priorWork = personalized && module.topics?.length && module.topics.every(topic => confirmations[topic.id]?.value === 'known')
      const check = gapFirst && reuse && learning.project.kind === 'role'
        ? learning.project.upgrade_check ?? ('Keep the project’s existing stack. Reuse the work from your learning exercises to demonstrate the upgrade. Use a separate example for a requirement the project cannot demonstrate.' +
          (gap ? ' Suggested upgrade: ' + gap.title + '. ' + gap.check : ' Document one implemented feature and show it working on realistic inputs.'))
        : gap ? assignment.check + ' Suggested upgrade: ' + gap.title + '. ' + gap.check
        : personalized && reuse && learning.project.kind === 'role'
          ? 'Publish and explain a role-relevant outcome from your existing project. Include reproducible evidence and a short walkthrough.'
          : priorWork ? 'Use an existing example if you have one. This milestone contributes to the portfolio. ' + assignment.check
            : assignment.check
      add({ ...assignment, check, phase: module.phase, action: 'project' })
    }
  }
  const optional = gapFirst ? [...competencies.filter(topic => topic.optionalRevision).map(topic => ({
    title: topic.title, hours: topic.optionalRevision, check: preferenceTask(topic, 'revision'), resource: topic.resource,
  })), ...(options.supplementary ?? [])] : null
  return { weeks, project: learning?.project, groups: [...groups.values()], competencies, required, scheduled, deferred, shortfall: required - scheduled,
    estimatedWeeks: Math.ceil(required / weeklyHours), weeklyHours, ...(optional && { optional,
      optionalHours: optional.reduce((total, topic) => total + topic.hours, 0) }) }
}

export const actionLabels = {
  diagnostic: 'Focused diagnostic', learn: 'Learn', practice: 'Targeted practice', review: 'Competency check', skip: 'Skip after self-check',
  project: 'Assignment',
}

export const assessmentReasons = {
  learn: 'No confirmed evidence for this topic. Try the check and adjust if you already know it.',
  practice: 'The résumé mentions the skill. Practice it in a practical example.',
  diagnostic: 'Related experience suggests familiarity. Use the check to identify any remaining gaps.',
  review: 'Practical evidence or your adjustment supports a short check.',
  skip: 'The student confirmed the check.',
}

export function preparationReason(topic) {
  if (topic.optionalRevision) return 'The résumé describes practical use. Revision is optional.'
  if (topic.foundationMention) return 'The résumé names a related tool or skill. Practice the fundamentals in a hands-on exercise.'
  if (topic.preference) return topic.preference === 'known'
    ? 'Knowledge reported by the student. No compulsory learning is scheduled.'
    : 'Learning depth follows the student’s preparation preference.'
  if (topic.assessmentNote) return topic.assessmentNote
  if (topic.diagnostic && topic.action === 'learn') {
    return 'You added learning after the diagnostic. Complete the exercise before moving on.'
  }
  if (topic.status === 'partial' && topic.action === 'practice') {
    return 'The résumé supports part of this topic. Practice the remaining part in the check below.'
  }
  return assessmentReasons[topic.action]
}
