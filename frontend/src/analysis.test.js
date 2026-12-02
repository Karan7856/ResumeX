import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  adviceNote, breakdownRows, evidenceDetail, evidenceSections, experienceLine, recommendationSections,
  scoreTone, skillGroups, statusLabel, validateFile, validateForm,
} from './analysis.js'

const file = (name, size = 2048) => ({ name, size })
const longJd = 'We need a backend developer with Python, SQL and Docker experience to build and run reliable APIs.'

const result = {
  role: 'Backend Developer',
  summary: 'Summary text',
  score: { overall: 62.5, label: 'Moderate match', method: 'Method', explanation: 'Explanation', breakdown: [
    { category: 'required_skills', label: 'Required skills', earned: 2.5, possible: 4 },
    { category: 'experience', label: 'Experience', earned: 1, possible: 1 },
  ] },
  skills: {
    matched: [{ skill: 'Python', status: 'matched', evidence: 'Python' }],
    partially_matched: [{ skill: 'Docker', status: 'partial', evidence: 'Docker' }],
    missing: [{ skill: 'Kubernetes', status: 'not_found', evidence: null }],
    preferred: [{ skill: 'AWS', status: 'not_found', evidence: null }],
  },
  experience: { required_years: 2, resume_years: 3, status: 'met' },
  relevant_experience: [{ role: 'Developer', company: 'Acme', duration: '2021–2024', description: 'Built APIs', related_skills: ['Python'] }],
  education: [{ entry: 'B.Sc. Computer Science', matches_requirement: true }],
  projects: [], certifications: [],
  recommendations: { learning_priorities: ['Learn Kubernetes'], project_suggestions: [], resume_section_improvements: ['Add skills'], experience_to_clarify: [] },
  advice_source: 'ai',
}

test('file and form validation', () => {
  assert.equal(validateFile(null), 'Choose your résumé (PDF or DOCX).')
  assert.equal(validateFile(file('cv.png')), 'Choose a PDF or DOCX file.')
  assert.equal(validateFile(file('cv.pdf', 11 * 1024 * 1024)), 'The file must be 10 MB or smaller.')
  assert.equal(validateFile(file('cv.docx', 0)), 'The selected file is empty.')
  assert.equal(validateFile(file('CV.PDF')), '')
  assert.equal(validateForm({ file: file('cv.pdf'), role: ' ', jobDescription: longJd }), 'Enter the target job role.')
  assert.match(validateForm({ file: file('cv.pdf'), role: 'Dev', jobDescription: 'short' }), /complete job description/)
  assert.equal(validateForm({ file: file('cv.pdf'), role: 'Dev', jobDescription: longJd }), '')
})

test('score tone thresholds', () => {
  assert.deepEqual([80, 75, 60, 30, 10].map(scoreTone), ['strong', 'strong', 'moderate', 'limited', 'low'])
})

test('breakdown rows show earned of possible with a percentage', () => {
  assert.deepEqual(breakdownRows(result.score), [
    { key: 'required_skills', label: 'Required skills', text: '2.5 of 4', percent: 63 },
    { key: 'experience', label: 'Experience', text: '1 of 1', percent: 100 },
  ])
  assert.deepEqual(breakdownRows(undefined), [])
})

test('skill groups distinguish matched, partial, not found and preferred', () => {
  const groups = skillGroups(result)
  assert.deepEqual(groups.map(g => [g.key, g.items.length]), [['matched', 1], ['partially_matched', 1], ['missing', 1], ['preferred', 1]])
  assert.equal(groups[2].title, 'Not found in résumé')
  assert.equal(evidenceDetail(result.skills.partially_matched[0]), 'Only mentioned in a description: Docker')
  assert.equal(evidenceDetail(result.skills.missing[0]), 'No evidence found in the résumé text')
  assert.equal(statusLabel('not_found'), 'Not found in résumé')
  assert.equal(skillGroups({ skills: {} })[0].items.length, 0)
})

test('experience line, evidence and recommendation sections', () => {
  assert.equal(experienceLine(result.experience), 'Requires 2+ years · 3 years in the résumé · Met')
  assert.equal(experienceLine({ required_years: null }), '')
  assert.equal(experienceLine({ required_years: 3, resume_years: null, status: 'not_found' }), 'Requires 3+ years · not stated in the résumé · Not found in résumé')
  assert.deepEqual(evidenceSections(result).map(s => s.key), ['experience', 'education'])
  assert.equal(evidenceSections(result)[1].items[0].meta, 'Matches the requirement')
  assert.deepEqual(recommendationSections(result).map(s => s.key), ['learning_priorities', 'resume_section_improvements'])
})

test('fallback advice is labelled; AI advice is not', () => {
  assert.equal(adviceNote(result), '')
  assert.match(adviceNote({ ...result, advice_source: 'fallback' }), /built-in rules/)
})
