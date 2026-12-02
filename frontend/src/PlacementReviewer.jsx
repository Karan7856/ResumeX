import { useEffect, useState } from 'react'

export default function PlacementReviewer({ api }) {
  const [secret, setSecret] = useState('')
  const [token, setToken] = useState('')
  const [families, setFamilies] = useState([])
  const [selection, setSelection] = useState({ family: '', role: '' })
  const [role, setRole] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    fetch(`${api}/api/placement/roles`, { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error()
        return response.json()
      })
      .then(data => setFamilies(data.families))
      .catch(() => { if (!controller.signal.aborted) setError('Placement roles are unavailable.') })
    return () => controller.abort()
  }, [api])

  const roleUrl = `${api}/api/placement/review/roles/${encodeURIComponent(selection.role)}`
  useEffect(() => {
    if (!token || !selection.role) return
    const controller = new AbortController()
    setLoading(true)
    setError('')
    fetch(roleUrl, { signal: controller.signal, headers: { Authorization: `Bearer ${token}` } })
      .then(response => {
        if (!response.ok) throw new Error()
        return response.json()
      })
      .then(data => { if (!controller.signal.aborted) setRole(data) })
      .catch(() => { if (!controller.signal.aborted) setError('Review access is unavailable. Check local mode and your reviewer token.') })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [roleUrl, token, selection.role, refresh])

  async function save(item, payload) {
    const response = await fetch(`${roleUrl}/evidence/${item.evidence_id}`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, publication_id: role.publication_id }),
    })
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(typeof body.detail === 'string' ? body.detail : 'The decision could not be saved.')
    }
    setRefresh(value => value + 1)
  }

  const family = families.find(item => item.id === selection.family)
  const visibleRole = role?.role_id === selection.role ? role : null
  return <main className="layout placement-layout">
    <section className="card input-card">
      <a href={window.location.pathname}>Back to ResumeX</a>
      <h1>Placement evidence review</h1>
      <form onSubmit={event => {
        event.preventDefault()
        setRole(null)
        setToken(secret.trim())
        setSecret('')
        setRefresh(value => value + 1)
      }}>
        <label className="field">Local reviewer token
          <input type="password" value={secret} required autoComplete="off" onChange={event => setSecret(event.target.value)} />
        </label>
        <button className="primary" type="submit">Use reviewer token</button>
      </form>
      <label className="field">Role family
        <select value={selection.family} onChange={event => setSelection({ family: event.target.value, role: '' })}>
          <option value="">Choose a family</option>
          {families.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>
      {family && <label className="field">Company and original title
        <select value={selection.role} onChange={event => setSelection({ ...selection, role: event.target.value })}>
          <option value="">Choose a posting</option>
          {family.roles.map(item => <option key={item.role_id} value={item.role_id}>{item.company} · {item.original_title}</option>)}
        </select>
      </label>}
      {error && <p role="alert">{error}</p>}
      {loading && selection.role && <p role="status">Loading review evidence…</p>}
    </section>
    <section className="result-stack">
      {visibleRole && <>
        <div className="card">
          <h2>{visibleRole.original_title}</h2>
          <p>{visibleRole.company} · Reviewer {visibleRole.reviewer}</p>
          <p>Pending {visibleRole.counts.not_yet_reviewed} · Approved {visibleRole.counts.approved} · Rejected {visibleRole.counts.rejected} · Needs clarification {visibleRole.counts.needs_clarification}</p>
          <p>Held {visibleRole.counts.held}</p>
          <p>Stale decisions retained: {visibleRole.stale_history.length}</p>
          {!!visibleRole.stale_history.length && <details><summary>Previous publication history</summary>
            <ul>{visibleRole.stale_history.map(event => <li key={event.revision}>
              {event.normalized_skill || event.original_wording} · {event.decision} · {event.reviewer} · {event.reviewed_at} · {event.reason}
            </li>)}</ul>
          </details>}
          <button type="button" className="ghost" onClick={() => setRefresh(value => value + 1)}>Refresh decisions</button>
        </div>
        {visibleRole.items.map(item => <ReviewItem key={`${item.evidence_id}:${item.history.at(-1)?.revision ?? 0}`}
          item={item} onSave={save} />)}
      </>}
    </section>
  </main>
}

function ReviewItem({ item, onSave }) {
  const [decision, setDecision] = useState('')
  const [strength, setStrength] = useState(item.original_strength)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const canApprove = item.ownership === 'explicit' && item.interpretation === 'provisional'
    && item.use === 'competency' && Boolean(item.normalized_skill) && !item.structure_hold
  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await onSave(item, { decision, approved_strength: decision === 'approved' ? strength : null,
        reason, expected_revision: item.history.at(-1)?.revision ?? null })
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }
  return <article className="card">
    <h3>{item.normalized_skill || item.original_wording}</h3>
    <p>{item.original_wording}</p>
    <p>Original strength: {item.original_strength} · {item.status.replaceAll('_', ' ')}</p>
    <p>Ownership: {item.ownership} · Interpretation: {item.interpretation} · {item.use}</p>
    {item.approval_hold && <p role="status">Held for clarification: {item.approval_hold.replaceAll('_', ' ')}.</p>}
    <p>Logical criterion: <code title={item.criterion_id}>{item.criterion_id.slice(0, 12)}</code></p>
    {item.alternative_group && <p>OR group: {item.alternative_group} · Branch {item.alternative_branch || 'unspecified'}</p>}
    {item.citations.map(cite => <blockquote className="placement-citation" key={`${cite.start_line}:${cite.end_line}`}>
      <p>{cite.quote}</p><footer>{cite.source_filename} · Lines {cite.start_line}–{cite.end_line}</footer>
    </blockquote>)}
    <details><summary>Review history ({item.history.length})</summary>
      <ul>{item.history.map(event => <li key={event.revision}>
        {event.reviewed_at} · {event.reviewer} · {event.decision}{event.approved_strength && ` · ${event.approved_strength}`} · {event.reason}
        {event.stale && ' · Previous publication'}
        {event.strength_support_quote && <blockquote>{event.strength_support_quote}</blockquote>}
      </li>)}</ul>
    </details>
    <form onSubmit={submit}>
      <label className="field">Decision
        <select required value={decision} onChange={event => setDecision(event.target.value)}>
          <option value="">Choose a decision</option>
          <option value="approved" disabled={!canApprove}>Approve</option>
          <option value="rejected">Reject</option>
          <option value="needs_clarification">Needs clarification</option>
        </select>
      </label>
      {decision === 'approved' && <label className="field">Approved strength
        <select value={strength} onChange={event => setStrength(event.target.value)}>
          <option value="required">Required</option><option value="preferred">Preferred</option><option value="mentioned">Mentioned</option>
        </select>
      </label>}
      <label className="field">Reason
        <textarea required maxLength={2000} value={reason} onChange={event => setReason(event.target.value)} />
      </label>
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy || !decision || !reason.trim()}>Save decision</button>
    </form>
  </article>
}
