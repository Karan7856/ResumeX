// Display rules for the analysis form and results. Free of React so they can be
// unit-tested with `node --test`.

export const MAX_FILE_BYTES = 10 * 1024 * 1024
export const MIN_JD_CHARS = 80

export function validateFile(file) {
  if (!file) return 'Choose your résumé (PDF or DOCX).'
  if (!/\.(pdf|docx)$/i.test(file.name || '')) return 'Choose a PDF or DOCX file.'
  if (file.size > MAX_FILE_BYTES) return 'The file must be 10 MB or smaller.'
  if (file.size === 0) return 'The selected file is empty.'
  return ''
}

export function validateForm({ file, role, jobDescription }) {
  const fileError = validateFile(file)
  if (fileError) return fileError
  if (!role || role.trim().length < 2) return 'Enter the target job role.'
  if (!jobDescription || jobDescription.trim().length < MIN_JD_CHARS) return 'Paste the complete job description (at least a few sentences).'
  return ''
}

export function scoreTone(overall) {
  if (overall >= 75) return 'strong'
  if (overall >= 50) return 'moderate'
  if (overall >= 25) return 'limited'
  return 'low'
}

const number = value => (Number.isInteger(value) ? String(value) : value.toFixed(1))

export function breakdownRows(score) {
  return (score?.breakdown || []).map(group => ({
    key: group.category,
    label: group.label,
    text: `${number(group.earned)} of ${number(group.possible)}`,
    percent: group.possible ? Math.round((group.earned / group.possible) * 100) : 0,
  }))
}

export function statusLabel(status) {
  return { matched: 'Matched', partial: 'Partial evidence', not_found: 'Not found in résumé', met: 'Met', below_requirement: 'Below requirement' }[status] || status
}

export function evidenceDetail(entry) {
  if (entry.status === 'matched') return entry.evidence ? `Listed: ${entry.evidence}` : 'Listed in résumé'
  if (entry.status === 'partial') return entry.evidence ? `Only mentioned in a description: ${entry.evidence}` : 'Only mentioned in a description'
  return 'No evidence found in the résumé text'
}

// The four skill groups shown side by side; empty groups say so explicitly.
export function skillGroups(result) {
  const skills = result?.skills || {}
  return [
    { key: 'matched', title: 'Matched skills', tone: 'good', empty: 'No required skills listed with direct evidence.', items: skills.matched || [] },
    { key: 'partially_matched', title: 'Partially matched', tone: 'warn', empty: 'None.', items: skills.partially_matched || [] },
    { key: 'missing', title: 'Not found in résumé', tone: 'gap', empty: 'Every required skill has some evidence.', items: skills.missing || [] },
    { key: 'preferred', title: 'Preferred skills', tone: 'neutral', empty: 'The job lists no preferred skills.', items: skills.preferred || [] },
  ]
}

export function experienceLine(experience) {
  if (!experience || experience.required_years == null) return ''
  const resume = experience.resume_years == null ? 'not stated in the résumé' : `${number(experience.resume_years)} years in the résumé`
  return `Requires ${number(experience.required_years)}+ years · ${resume} · ${statusLabel(experience.status)}`
}

export function recommendationSections(result) {
  const rec = result?.recommendations || {}
  return [
    { key: 'learning_priorities', title: 'Learn first', items: rec.learning_priorities || [] },
    { key: 'project_suggestions', title: 'Projects that would strengthen your résumé', items: rec.project_suggestions || [] },
    { key: 'resume_section_improvements', title: 'Résumé sections to improve', items: rec.resume_section_improvements || [] },
    { key: 'experience_to_clarify', title: 'Explain more clearly', items: rec.experience_to_clarify || [] },
  ].filter(section => section.items.length)
}

export function evidenceSections(result) {
  const join = list => (list && list.length ? list.join(', ') : '')
  return [
    { key: 'experience', title: 'Relevant experience', items: (result?.relevant_experience || []).map(x => ({
      title: [x.role, x.company].filter(Boolean).join(' · ') || 'Experience', meta: x.duration || '', detail: x.description || '', tags: x.related_skills || [] })) },
    { key: 'education', title: 'Education', items: (result?.education || []).map(x => ({
      title: x.entry, meta: x.matches_requirement ? 'Matches the requirement' : '', detail: '', tags: [] })) },
    { key: 'projects', title: 'Relevant projects', items: (result?.projects || []).map(x => ({ title: x.project, meta: '', detail: '', tags: x.related_skills || [] })) },
    { key: 'certifications', title: 'Certifications', items: (result?.certifications || []).map(x => ({ title: x.certification, meta: join(x.related_skills), detail: '', tags: [] })) },
  ].filter(section => section.items.length)
}

export function adviceNote(result) {
  return result?.advice_source === 'fallback'
    ? 'AI advice was unavailable, so these recommendations come from ResumeX’s built-in rules. The score is unaffected.'
    : ''
}
