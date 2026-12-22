export const MAX_MESSAGE_CHARS = 1500
export const MAX_HISTORY_TURNS = 8

export function validateCopilotMessage(message) {
  const trimmed = String(message ?? '').trim()
  if (!trimmed) return 'Enter a question for ResumeX Copilot.'
  if (trimmed.length > MAX_MESSAGE_CHARS) {
    return `Message is too long (maximum ${MAX_MESSAGE_CHARS.toLocaleString()} characters).`
  }
  return ''
}

export function summarizeCustomJdResult(result) {
  if (!result || typeof result !== 'object') return null
  const skillNames = (items) =>
    Array.isArray(items)
      ? items
          .map(item => (typeof item === 'string' ? item : item?.skill))
          .filter(Boolean)
          .slice(0, 12)
      : []
  return {
    role: result.role ?? '',
    score_overall: result.score?.overall ?? null,
    matched_skills: skillNames(result.skills?.matched),
    partial_skills: skillNames(result.skills?.partially_matched),
    missing_skills: skillNames(result.skills?.missing),
    learning_priorities: Array.isArray(result.recommendations?.learning_priorities)
      ? result.recommendations.learning_priorities.slice(0, 6)
      : [],
  }
}

export function buildCopilotFormData({
  message,
  history = [],
  activeRoleId = '',
  file = null,
  customJdSummary = null,
  useLlm = true,
}) {
  const form = new FormData()
  form.append('message', String(message ?? '').trim())
  form.append('use_llm', useLlm ? 'true' : 'false')
  if (activeRoleId) form.append('active_role_id', activeRoleId)

  const recentHistory = Array.isArray(history)
    ? history
        .filter(item => item && (item.role === 'user' || item.role === 'assistant') && typeof item.content === 'string')
        .slice(-MAX_HISTORY_TURNS)
        .map(({ role, content }) => ({ role, content }))
    : []
  if (recentHistory.length) {
    form.append('history', JSON.stringify(recentHistory))
  }
  if (customJdSummary && typeof customJdSummary === 'object') {
    form.append('custom_jd_summary', JSON.stringify(customJdSummary))
  }
  if (file) {
    form.append('resume', file)
  }
  return form
}

export function starterPrompts({ hasResume = false, mode = 'placement', roleLabel = '' } = {}) {
  if (mode === 'jd-roles') {
    return [
      'How many companies came with a package above 10 LPA?',
      'How many companies came for Software Engineer / SDE roles?',
      'Which companies offered above 12 LPA for Data Analyst or Data Science?',
      'Show companies with internship stipend above 30,000 per month.',
    ]
  }
  if (!hasResume) {
    return [
      'How many companies came with a package above 10 LPA?',
      'How many companies came for Data Analyst roles?',
      'What skills carry the most weight for Backend Developer?',
      'What makes a résumé bullet earn full credit instead of half credit?',
    ]
  }
  if (mode === 'manual') {
    return [
      'Compare my résumé across all 17 built-in roles too.',
      'How can I honestly strengthen my partial skill matches?',
      'Give me mock interview questions based on my résumé and gaps.',
      'What study plan should I follow first?',
    ]
  }
  return [
    'Which of the 17 career roles fits my résumé best?',
    `Why did I get my current ${roleLabel || 'role'} score?`,
    'Simulate fixing my top 2 gaps — how much would my score jump?',
    'Give me mock interview questions grounded in my résumé projects.',
  ]
}

export function modeBadgeLabel(mode, fallbackReason) {
  if (mode === 'agent') return 'AI Agent'
  if (fallbackReason === 'groq_unavailable') return 'Local fallback'
  return 'Local tools'
}

function splitTableRow(line) {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '')
  return trimmed.split('|').map(cell => cell.trim())
}

function isTableSeparator(line) {
  const trimmed = line.trim()
  if (!trimmed.includes('|') && !/^:?-{3,}:?$/.test(trimmed)) return false
  const cells = splitTableRow(trimmed)
  return cells.length > 0 && cells.every(cell => /^:?-{2,}:?$/.test(cell))
}

function isTableRow(line) {
  const trimmed = line.trim()
  return trimmed.includes('|') && !/^[-*•]\s+/.test(trimmed)
}

export function parseMessageBlocks(text) {
  const lines = String(text ?? '').split(/\r?\n/)
  const blocks = []
  let i = 0

  while (i < lines.length) {
    const trimmed = lines[i].trim()
    if (!trimmed) {
      i += 1
      continue
    }

    // Markdown table: header row + separator row + 0+ body rows.
    if (isTableRow(trimmed) && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = splitTableRow(trimmed)
      const colCount = headers.length
      const rows = []
      i += 2
      while (i < lines.length && lines[i].trim() && isTableRow(lines[i])) {
        const raw = splitTableRow(lines[i])
        const normalized = raw.slice(0, colCount)
        while (normalized.length < colCount) normalized.push('')
        rows.push(normalized)
        i += 1
      }
      blocks.push({ type: 'table', headers, rows })
      continue
    }

    // Heading (# to ####).
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.*)$/)
    if (headingMatch) {
      blocks.push({ type: 'heading', level: headingMatch[1].length, text: headingMatch[2].trim() })
      i += 1
      continue
    }

    // Horizontal rule.
    if (/^(?:---|\*\*\*|___)\s*$/.test(trimmed)) {
      blocks.push({ type: 'hr' })
      i += 1
      continue
    }

    // Blockquote.
    if (trimmed.startsWith('>')) {
      const quoteLines = []
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ''))
        i += 1
      }
      blocks.push({ type: 'blockquote', lines: quoteLines })
      continue
    }

    // Unordered or ordered list.
    const bulletMatch = trimmed.match(/^[-*•]\s+(.*)$/)
    const orderedMatch = trimmed.match(/^\d+\.\s+(.*)$/)
    if (bulletMatch || orderedMatch) {
      const ordered = Boolean(orderedMatch)
      const items = []
      while (i < lines.length) {
        const cur = lines[i].trim()
        const match = ordered ? cur.match(/^\d+\.\s+(.*)$/) : cur.match(/^[-*•]\s+(.*)$/)
        if (!match) break
        items.push(match[1])
        i += 1
      }
      blocks.push({ type: 'list', ordered, items })
      continue
    }

    blocks.push({ type: 'paragraph', text: trimmed })
    i += 1
  }

  return blocks
}
