import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  MAX_HISTORY_TURNS,
  MAX_MESSAGE_CHARS,
  buildCopilotFormData,
  modeBadgeLabel,
  parseMessageBlocks,
  starterPrompts,
  summarizeCustomJdResult,
  validateCopilotMessage,
} from './copilot.js'

test('validateCopilotMessage rejects empty and oversized messages', () => {
  assert.equal(validateCopilotMessage('   '), 'Enter a question for ResumeX Copilot.')
  assert.match(validateCopilotMessage('x'.repeat(MAX_MESSAGE_CHARS + 1)), /too long/)
  assert.equal(validateCopilotMessage('Which role fits my résumé best?'), '')
})

test('summarizeCustomJdResult keeps compact fields only', () => {
  const summary = summarizeCustomJdResult({
    role: 'Backend Developer',
    score: { overall: 71.5 },
    skills: {
      matched: [{ skill: 'Python' }],
      partially_matched: [{ skill: 'Docker' }],
      missing: [{ skill: 'Kubernetes' }],
    },
    recommendations: { learning_priorities: ['Learn Kubernetes'] },
    extra_large_field: 'ignored',
  })
  assert.deepEqual(summary, {
    role: 'Backend Developer',
    score_overall: 71.5,
    matched_skills: ['Python'],
    partial_skills: ['Docker'],
    missing_skills: ['Kubernetes'],
    learning_priorities: ['Learn Kubernetes'],
  })
  assert.equal(summarizeCustomJdResult(null), null)
})

test('buildCopilotFormData caps history and attaches fields safely', () => {
  const longHistory = Array.from({ length: 12 }, (_, idx) => ({
    role: idx % 2 === 0 ? 'user' : 'assistant',
    content: `msg-${idx}`,
    toolTrace: [{ tool: 'compare_all_roles' }],
  }))
  const fakeFile = new Blob(['%PDF-1.4 sample'], { type: 'application/pdf' })
  const form = buildCopilotFormData({
    message: '  Compare roles  ',
    history: longHistory,
    activeRoleId: 'backend',
    file: fakeFile,
    customJdSummary: { role: 'Backend' },
    useLlm: false,
  })
  assert.equal(form.get('message'), 'Compare roles')
  assert.equal(form.get('use_llm'), 'false')
  assert.equal(form.get('active_role_id'), 'backend')
  assert.equal(form.get('resume') instanceof Blob, true)
  const parsedHistory = JSON.parse(form.get('history'))
  assert.equal(parsedHistory.length, MAX_HISTORY_TURNS)
  assert.equal(parsedHistory[0].content, 'msg-4')
  assert.equal('toolTrace' in parsedHistory[0], false)
  assert.deepEqual(JSON.parse(form.get('custom_jd_summary')), { role: 'Backend' })
})

test('starterPrompts and modeBadgeLabel adapt to context', () => {
  assert.equal(starterPrompts({ hasResume: false }).length, 4)
  assert.match(starterPrompts({ hasResume: false })[0], /above 10 LPA/)
  assert.match(starterPrompts({ mode: 'jd-roles' })[1], /Software Engineer/)
  assert.match(starterPrompts({ hasResume: true, roleLabel: 'Data Engineer' })[1], /Data Engineer/)
  assert.match(starterPrompts({ hasResume: true, mode: 'manual' })[1], /partial skill matches/)

  assert.equal(modeBadgeLabel('agent', null), 'AI Agent')
  assert.equal(modeBadgeLabel('local_fallback', 'groq_unavailable'), 'Local fallback')
  assert.equal(modeBadgeLabel('local_fallback', 'local_mode'), 'Local tools')
})

test('parseMessageBlocks parses tables, headings, quotes, lists, hr, and paragraphs', () => {
  const input = [
    '### Role Fit Summary',
    '',
    '| Role | Score | Top Gap |',
    '| --- | ---: | :--- |',
    '| **Data Analyst** (`data-analyst`) | 72.5 | Python |',
    '| Backend Developer | 35.0 |',
    '',
    '> Evidence comes from your uploaded PDF.',
    '',
    '- First action',
    '- Second action',
    '',
    '---',
    '',
    '1. Step one',
    '2. Step two',
    '',
    'Final note.',
  ].join('\n')

  const blocks = parseMessageBlocks(input)
  assert.deepEqual(blocks, [
    { type: 'heading', level: 3, text: 'Role Fit Summary' },
    {
      type: 'table',
      headers: ['Role', 'Score', 'Top Gap'],
      rows: [
        ['**Data Analyst** (`data-analyst`)', '72.5', 'Python'],
        ['Backend Developer', '35.0', ''],
      ],
    },
    { type: 'blockquote', lines: ['Evidence comes from your uploaded PDF.'] },
    { type: 'list', ordered: false, items: ['First action', 'Second action'] },
    { type: 'hr' },
    { type: 'list', ordered: true, items: ['Step one', 'Step two'] },
    { type: 'paragraph', text: 'Final note.' },
  ])
})
