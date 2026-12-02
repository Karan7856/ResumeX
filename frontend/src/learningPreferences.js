export const preferenceLabels = {
  learn: 'New to me', practice: 'Need practice', revision: 'Need revision', known: 'Already know',
}
export const roadmapLabels = { normal: 'Normal Roadmap', detailed: 'Detailed Personalized Roadmap' }

const actions = { learn: 'learn', practice: 'practice', revision: 'review', known: 'skip' }
const introductorySql = new Set(['sql/sql', 'database/sql', 'databases/sql'])
const hasRelationalMention = (topic, technologies) => introductorySql.has(topic.id) && Boolean(technologies?.MySQL || technologies?.PostgreSQL)

export function recommendedPreference(topic, technologies) {
  if (topic.action === 'review' || topic.action === 'diagnostic') return 'revision'
  if (topic.action === 'practice') return 'practice'
  if (hasRelationalMention(topic, technologies)) return 'practice'
  return 'learn'
}

export function recommendationReason(topic, technologies) {
  if (topic.action === 'learn' && hasRelationalMention(topic, technologies)) {
    return 'Your résumé names a relational database. Practice introductory queries. Joins and aggregation need their own evidence.'
  }
  if (topic.action === 'review') return 'Your résumé describes practical use. Refresh this topic with a short review.'
  if (topic.action === 'diagnostic') return 'Related résumé experience supports a focused refresher.'
  if (topic.status === 'partial') return 'The résumé covers part of this topic. Practice the remaining work.'
  if (topic.action === 'practice') return 'Your résumé mentions this topic. Practice using it.'
  return 'Your résumé gives insufficient evidence for this topic. Start with the fundamentals or choose your preferred depth.'
}

export function preferenceDecision(decision) {
  if (decision?.kind !== 'preference' || !Object.hasOwn(actions, decision.value)) return null
  return { action: actions[decision.value], preference: decision.value, preferenceSource: decision.overridden ? 'selected' : 'recommended' }
}

export function preferenceTask(topic, preference) {
  switch (preference) {
    case 'learn': return `Study the core concepts and a worked example of ${topic.title}. Then complete the learning exercise. ${topic.check}`
    case 'practice': return `Refresh only the steps you need for this exercise. ${topic.check} Try a second input or case and check the result.`
    case 'revision': return `Recall the key steps or syntax for ${topic.title}. Compare one worked example with the reference and note a common mistake. Example to review: ${topic.check}`
    case 'known': return 'No compulsory learning is scheduled. Refer to the resource when needed.'
    default: return topic.check
  }
}

export function preferenceResourceLabel(topic) {
  return ({ learn: 'Learning guide', practice: 'Exercise reference', revision: 'Revision reference', known: 'Optional reference' })[topic.preference]
}

export function preferenceSourceLabel(topic) {
  if (topic.preference === 'known') return 'Already know · Self-reported knowledge'
  return `${preferenceLabels[topic.preference]} · ${topic.preferenceSource === 'selected' ? 'Student preference' : 'Accepted recommendation'}`
}
