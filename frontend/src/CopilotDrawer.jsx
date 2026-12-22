import { useEffect, useId, useRef, useState } from 'react'
import {
  AlertCircle, ArrowUpRight, Cpu, Maximize2, Minimize2, Paperclip, Send, ShieldCheck, Sparkles, Trash2, Wrench, X,
} from 'lucide-react'
import { validateFile } from './analysis.js'
import {
  MAX_MESSAGE_CHARS,
  buildCopilotFormData,
  modeBadgeLabel,
  parseMessageBlocks,
  starterPrompts,
  summarizeCustomJdResult,
  validateCopilotMessage,
} from './copilot.js'

function renderInline(text, keyPrefix) {
  const parts = String(text).split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*|<br\s*\/?>)/gi)
  return parts.map((part, index) => {
    if (/^<br\s*\/?>$/i.test(part)) {
      return <br key={`${keyPrefix}-${index}`} />
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={`${keyPrefix}-${index}`}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return <code key={`${keyPrefix}-${index}`}>{part.slice(1, -1)}</code>
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <em key={`${keyPrefix}-${index}`}>{part.slice(1, -1)}</em>
    }
    return part
  })
}

function SafeMessageBody({ text }) {
  const blocks = parseMessageBlocks(text)
  return (
    <div className="copilot-text">
      {blocks.map((block, index) => {
        if (block.type === 'table') {
          return (
            <div key={`t-${index}`} className="copilot-table-wrap">
              <table className="copilot-table">
                <thead>
                  <tr>
                    {block.headers.map((header, colIdx) => (
                      <th key={colIdx}>{renderInline(header, `th-${index}-${colIdx}`)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {block.rows.map((row, rowIdx) => (
                    <tr key={rowIdx}>
                      {row.map((cell, colIdx) => (
                        <td key={colIdx}>{renderInline(cell, `td-${index}-${rowIdx}-${colIdx}`)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
        if (block.type === 'heading') {
          return (
            <h4 key={`h-${index}`} className="copilot-heading">
              {renderInline(block.text, `h-${index}`)}
            </h4>
          )
        }
        if (block.type === 'blockquote') {
          return (
            <blockquote key={`q-${index}`} className="copilot-quote">
              {block.lines.map((line, lineIdx) => (
                <p key={lineIdx}>{renderInline(line, `q-${index}-${lineIdx}`)}</p>
              ))}
            </blockquote>
          )
        }
        if (block.type === 'hr') {
          return <hr key={`hr-${index}`} className="copilot-hr" />
        }
        if (block.type === 'list') {
          const Tag = block.ordered ? 'ol' : 'ul'
          return (
            <Tag key={`l-${index}`}>
              {block.items.map((item, itemIdx) => (
                <li key={itemIdx}>{renderInline(item, `li-${index}-${itemIdx}`)}</li>
              ))}
            </Tag>
          )
        }
        return <p key={`p-${index}`}>{renderInline(block.text, `p-${index}`)}</p>
      })}
    </div>
  )
}

export default function CopilotDrawer({ api, open, onClose, context, onAttachFile }) {
  const titleId = useId()
  const [messages, setMessages] = useState([])
  const [draft, setDraft] = useState('')
  const [useLlm, setUseLlm] = useState(true)
  const [expanded, setExpanded] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const activeRequest = useRef(null)
  const endRef = useRef(null)
  const inputRef = useRef(null)

  const hasResume = Boolean(context?.file)
  const prompts = starterPrompts({
    hasResume,
    mode: context?.mode,
    roleLabel: context?.roleLabel,
  })

  useEffect(() => {
    if (!open) {
      activeRequest.current?.abort()
      activeRequest.current = null
      setBusy(false)
      return
    }
    const focusTimer = window.setTimeout(() => inputRef.current?.focus(), 60)
    function onKeyDown(event) {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.clearTimeout(focusTimer)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [open, onClose])

  useEffect(() => {
    if (open) endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, busy, open])

  function clearChat() {
    activeRequest.current?.abort()
    activeRequest.current = null
    setBusy(false)
    setError('')
    setMessages([])
  }

  function handleAttach(event) {
    const picked = event.target.files?.[0]
    event.target.value = ''
    if (!picked) return
    const problem = validateFile(picked)
    if (problem) {
      setError(problem)
      return
    }
    setError('')
    onAttachFile?.(picked)
  }

  async function sendMessage(rawText) {
    if (busy) return
    const text = String(rawText ?? draft).trim()
    const problem = validateCopilotMessage(text)
    if (problem) {
      setError(problem)
      return
    }
    setError('')
    setDraft('')
    const userMsg = { id: `u-${Date.now()}`, role: 'user', content: text }
    const historySnapshot = messages
    setMessages(prev => [...prev, userMsg])

    const controller = new AbortController()
    activeRequest.current = controller
    setBusy(true)

    try {
      const customJdSummary = context?.mode === 'manual' ? summarizeCustomJdResult(context.customJdResult) : null
      const body = buildCopilotFormData({
        message: text,
        history: historySnapshot,
        activeRoleId: context?.roleId || '',
        file: context?.file || null,
        customJdSummary,
        useLlm,
      })
      const response = await fetch(`${api}/api/copilot/chat`, {
        method: 'POST',
        body,
        signal: controller.signal,
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        throw new Error(typeof data.detail === 'string' ? data.detail : `Copilot request failed (${response.status}).`)
      }
      if (controller.signal.aborted) return
      setMessages(prev => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: data.reply || 'No response returned.',
          mode: data.mode,
          fallbackReason: data.fallback_reason,
          toolTrace: Array.isArray(data.tool_trace) ? data.tool_trace : [],
        },
      ])
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err instanceof TypeError ? 'Could not reach the ResumeX service.' : err.message)
      }
    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null
        setBusy(false)
      }
    }
  }

  function onSubmit(event) {
    event.preventDefault()
    sendMessage(draft)
  }

  function onComposerKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      sendMessage(draft)
    }
  }

  if (!open) return null

  return <>
    <div className="copilot-backdrop" onClick={onClose} aria-hidden="true" />
    <aside className={`copilot-drawer${expanded ? ' is-expanded' : ''}`} role="complementary" aria-labelledby={titleId}>
      <header className="copilot-header">
        <div className="copilot-title">
          <span className="section-icon"><Sparkles size={18} aria-hidden="true" /></span>
          <div>
            <h2 id={titleId}>ResumeX Copilot</h2>
            <p className="small muted">Grounded career coach</p>
          </div>
        </div>
        <div className="copilot-actions">
          <button
            type="button"
            className={`ghost copilot-mode-btn${useLlm ? ' is-agent' : ''}`}
            aria-pressed={useLlm}
            onClick={() => setUseLlm(current => !current)}
            title="Switch between Groq AI Agent and 100% local deterministic tools"
          >
            {useLlm ? <Sparkles size={14} aria-hidden="true" /> : <Cpu size={14} aria-hidden="true" />}
            <span>{useLlm ? 'AI Agent' : 'Local tools'}</span>
          </button>
          <button
            type="button"
            className="ghost copilot-icon-btn copilot-expand-btn"
            aria-pressed={expanded}
            onClick={() => setExpanded(current => !current)}
            aria-label={expanded ? 'Collapse Copilot width' : 'Expand Copilot width'}
            title={expanded ? 'Standard width' : 'Wider panel'}
          >
            {expanded ? <Minimize2 size={14} aria-hidden="true" /> : <Maximize2 size={14} aria-hidden="true" />}
          </button>
          <button
            type="button"
            className="ghost copilot-icon-btn"
            onClick={clearChat}
            disabled={!messages.length && !busy}
            aria-label="Clear conversation"
            title="Clear conversation"
          >
            <Trash2 size={15} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="ghost copilot-icon-btn"
            onClick={onClose}
            aria-label="Close Copilot"
            title="Close (Esc)"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      </header>

      <div className="copilot-context">
        <div className="copilot-context-row">
          {hasResume ? (
            <span className="copilot-chip">
              <Paperclip size={13} aria-hidden="true" />
              <strong>{context.file.name}</strong>
              {context.roleLabel ? <span> · {context.roleLabel}</span> : null}
            </span>
          ) : (
            <label className="copilot-attach">
              <Paperclip size={13} aria-hidden="true" />
              <span>Attach resume (PDF/DOCX)</span>
              <input type="file" accept=".pdf,.docx" onChange={handleAttach} />
            </label>
          )}
        </div>
        <p className="privacy small">
          <ShieldCheck size={13} aria-hidden="true" />
          {useLlm
            ? 'Redacted for Groq · Deterministic Python scoring'
            : '100% local · Deterministic Python tools'}
        </p>
      </div>

      <div className="copilot-messages" aria-live="polite" aria-busy={busy}>
        {messages.length === 0 && (
          <div className="copilot-empty">
            <p className="copilot-empty-lead">
              Ask multi-step questions about your fit across all 17 roles, exact evidence citations, what-if score upgrades, study priorities, or mock interview probes.
            </p>
            <div className="copilot-starters">
              {prompts.map(prompt => (
                <button
                  key={prompt}
                  type="button"
                  className="copilot-starter"
                  onClick={() => sendMessage(prompt)}
                  disabled={busy}
                >
                  <span>{prompt}</span>
                  <ArrowUpRight size={14} className="copilot-starter-icon" aria-hidden="true" />
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map(msg => (
          <div key={msg.id} className={`copilot-bubble copilot-bubble-${msg.role}`}>
            {msg.role === 'user' ? (
              <p>{msg.content}</p>
            ) : (
              <>
                <SafeMessageBody text={msg.content} />
                {(msg.toolTrace?.length > 0 || msg.mode) && (
                  <details className="copilot-trace">
                    <summary>
                      <Wrench size={13} aria-hidden="true" />
                      <span>
                        {msg.toolTrace?.length
                          ? `Tools used (${msg.toolTrace.length})`
                          : 'Response details'}
                      </span>
                      <span className="copilot-badge">{modeBadgeLabel(msg.mode, msg.fallbackReason)}</span>
                    </summary>
                    {msg.toolTrace?.length > 0 && (
                      <ol>
                        {msg.toolTrace.map((entry, idx) => (
                          <li key={idx}>
                            <span className="copilot-trace-dot" aria-hidden="true" />
                            <div>
                              <strong>{entry.label || entry.tool}</strong>
                              <span className="muted"> — {entry.summary}</span>
                            </div>
                          </li>
                        ))}
                      </ol>
                    )}
                    {msg.fallbackReason === 'groq_unavailable' && (
                      <p className="small muted copilot-fallback-note">
                        Groq was rate-limited or temporarily unavailable for this turn, so ResumeX answered using local deterministic tools.
                      </p>
                    )}
                  </details>
                )}
              </>
            )}
          </div>
        ))}

        {busy && (
          <div className="copilot-bubble copilot-bubble-assistant copilot-thinking" role="status">
            <span className="spinner large" aria-hidden="true" />
            <span>{useLlm ? 'Reasoning with AI Agent & tools…' : 'Running deterministic tools…'}</span>
          </div>
        )}
        <div ref={endRef} />
      </div>

      {error && (
        <div className="alert copilot-error" role="alert">
          <AlertCircle size={15} aria-hidden="true" />
          <span>{error}</span>
          <button type="button" onClick={() => setError('')} aria-label="Dismiss error">
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      )}

      <form className="copilot-composer" onSubmit={onSubmit}>
        <label className="sr-only" htmlFor={`${titleId}-input`}>Ask ResumeX Copilot</label>
        <textarea
          ref={inputRef}
          id={`${titleId}-input`}
          value={draft}
          onChange={e => setDraft(e.target.value)}
          onKeyDown={onComposerKeyDown}
          maxLength={MAX_MESSAGE_CHARS}
          rows={2}
          disabled={busy}
          placeholder="Ask to compare roles, explain your score, simulate upgrades, or prep for interviews…"
        />
        <div className="copilot-composer-footer">
          <small className="muted">{draft.trim().length}/{MAX_MESSAGE_CHARS}</small>
          <button type="submit" className="primary copilot-send" disabled={busy || !draft.trim()}>
            <Send size={15} aria-hidden="true" />
            <span>Send</span>
          </button>
        </div>
      </form>
    </aside>
  </>
}
