import { useEffect, useState } from 'react'
import { ArrowDownRight, ArrowRight, Check, Circle, CircleCheck, CircleDot, ClipboardList, Code2, FileText, Route, Search, ShieldCheck, Target } from 'lucide-react'
import { validateFile } from './analysis.js'

import { statusLabel } from './skillRoadmap.js'
import PreparationPlanner from './PreparationPlanner.jsx'
import { roleGuides } from './roleGuides.js'
import { StatusBadge, UploadField } from './WorkspaceUi.jsx'

const hybridEnabled = import.meta.env.VITE_RESUMEX_HYBRID_ROADMAP === '1'
const roleGroups = [
  ['Software engineering', ['full-stack', 'frontend', 'backend', 'qa', 'cloud-devops']],
  ['Data & analytics', ['data-analyst', 'data-engineer', 'data-scientist']],
  ['AI & machine learning', null],
  ['Sales & business', ['sales']],
]
const evidenceStates = [
  ['Demonstrated', 'good', CircleCheck, criterion => criterion.status === 'applied'],
  ['Mentioned', 'warn', CircleDot, criterion => criterion.points > 0 && criterion.status !== 'applied'],
  ['Missing evidence', 'neutral', Circle, criterion => !criterion.points],
]

export default function MatchWorkspace({ api, profiles, profile, choose, onContextChange, children }) {
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [hybridOptIn, setHybridOptIn] = useState(false)
  useEffect(() => {
    if (profile) onContextChange?.({ roleId: profile.id, roleLabel: profile.label, file })
  }, [profile, file, onContextChange])
  function pick(next) {
    if (busy || next === undefined) return
    const problem = next ? validateFile(next) : ''
    setError(problem)
    setResult(null)
    setHybridOptIn(false)
    setFile(problem ? null : next)
  }
  async function analyze(event) {
    event.preventDefault()
    if (!file || !profile || busy) return
    setBusy(true)
    setResult(null)
    setError('')
    const body = new FormData()
    body.append('resume', file)
    if (hybridEnabled && profile.id === 'full-stack' && hybridOptIn) body.append('hybrid_opt_in', 'true')
    try {
      const response = await fetch(api + '/api/placement/skill-profiles/' + encodeURIComponent(profile.id) + '/analyze', { method: 'POST', body })
      if (!response.ok) {
        const data = await response.json().catch(() => null)
        throw new Error(typeof data?.detail === 'string' ? data.detail : 'The match could not be completed. Try again in a moment.')
      }
      const data = await response.json()
      setResult(data)
    } catch (e) {
      setError(e instanceof TypeError ? 'Could not reach the scoring service. Try again in a moment.' : e.message)
    } finally {
      setBusy(false)
    }
  }
  const criteria = result?.criteria ?? profile.criteria ?? []
  const matched = criteria.filter(c => c.points > 0).length
  const terms = query.trim().toLowerCase().split(/\s+/)
  const groups = roleGroups.map(([label, ids]) => [label, profiles.filter(p =>
    (ids ? ids.includes(p.id) : p.id.startsWith('ai-ml:')) && terms.every(term => `${p.label} ${label}`.toLowerCase().includes(term)))])
  const currentVisible = groups.some(([, items]) => items.includes(profile))
  const resultCount = groups.reduce((count, [, items]) => count + items.length, 0)
  const roleDescription = roleGuides[profile.id]?.[0].split(/(?<=\.) /)[0]
  const scoreDetails = <>
        <p className="muted small">A skill mention earns half points. A résumé statement describing how you used it earns full points. A criterion with insufficient evidence earns zero. Role-specific weights determine the score. University notice excerpts provide context.</p>
        {criteria.map(c => <div className="criterion" key={c.id}>
          <div><b>{c.label}</b><strong>{result ? c.points + ' / ' : ''}{c.weight} pts</strong></div>
          <p className="muted">{profile.campus_skills.find(skill => skill.id === c.id)?.notice_count ?? 0} related placement notices</p>
          {result && <p>{c.points ? <><StatusBadge tone={c.status === 'applied' ? 'good' : 'warn'} icon={c.status === 'applied' ? Check : CircleDot}>{c.status === 'applied' ? 'Use described' : 'Skill mentioned'}</StatusBadge>{' '}{c.evidence}</> : <StatusBadge icon={Circle}>No matching term found</StatusBadge>}</p>}
        </div>)}
  </>
  return <div className="match-columns">
    <form className="match-panel match-form" onSubmit={analyze}>
      <div className="panel-heading"><span className="section-icon"><FileText size={19}/></span><h2>Résumé and target role</h2></div>
      <div className="setup-step"><h3>Your résumé</h3><UploadField file={file} onFile={pick} disabled={busy}/></div>
      <div className="setup-step role-field">
        <label className="field">Search career roles
          <span className="search-field"><Search size={16} aria-hidden="true"/><input type="search" value={query} disabled={busy} placeholder="Search by role or category" onChange={e => setQuery(e.target.value)} /></span>
        </label>
        <label className="field">Target job role
          <select value={profile.id} disabled={busy} onChange={e => { choose(e.target.value); setQuery(''); setResult(null); setError(''); setHybridOptIn(false) }}>
          {!currentVisible && <optgroup label="Current selection"><option value={profile.id}>{profile.label}</option></optgroup>}
          {groups.filter(([, items]) => items.length).map(([group, items]) => <optgroup key={group} label={group}>
            {items.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}
          </optgroup>)}
          </select>
        </label>
        {query.trim() && <p className="muted small" role="status">{resultCount ? `${resultCount} matching ${resultCount === 1 ? 'role' : 'roles'} in the selector` : 'No roles match this search.'}</p>}
      </div>
      {hybridEnabled && profile.id === 'full-stack' && file && <label>
        <input type="checkbox" checked={hybridOptIn} disabled={busy} onChange={e => setHybridOptIn(e.target.checked)} />
        {' '}Allow the approved Full-Stack trial to send redacted project excerpts to Groq.
      </label>}
      {error && <p className="alert" role="alert">{error}</p>}
      <button className="primary" disabled={busy || !file}>{busy ? <><span className="spinner"/> Analyzing résumé…</> : <>Analyze résumé <ArrowRight size={17}/></>}</button>
      {!(hybridEnabled && hybridOptIn) && <p className="privacy"><ShieldCheck size={15} aria-hidden="true"/> This analysis runs locally.</p>}
    </form>
    <section className="match-panel match-review" aria-busy={busy}>
      {busy ? <div className="analysis-pending" role="status"><span className="spinner large"/><h2>Reading your résumé</h2><p>Checking your experience against the {profile.label} criteria.</p><div className="skeleton"/><div className="skeleton"/></div> : <>
      <div className="match-heading">
        <div className="panel-heading"><span className="section-icon"><Target size={19}/></span><span>{result ? 'Résumé analysis' : 'Selected career role'}</span></div>
        <div className="role-heading"><div><h2>{profile.label}</h2><p>{roleDescription}</p></div>
        {result && <div className="match-score"><div className="match-total"><svg viewBox="0 0 84 84" aria-hidden="true"><circle cx="42" cy="42" r="36"/><circle cx="42" cy="42" r="36" pathLength="100" strokeDasharray={`${result.score} 100`} /></svg><strong>{result.score}<small>/100</small></strong></div><p>Match score</p></div>}</div>
        {result && <div className="score-status">{evidenceStates.map(([label, tone, Icon, includes]) => <StatusBadge key={label} tone={tone} icon={Icon}>{criteria.filter(includes).length} {label.toLowerCase()}</StatusBadge>)}</div>}
      </div>
      <div className="match-body">
        {!result && <div className="result-preview">
          <h3>What you’ll get</h3>
          <div className="preview-feature"><span className="section-icon"><ClipboardList size={18}/></span><div><strong>Résumé match and evidence</strong><p>See which skills you’ve demonstrated, mentioned, or left out.</p></div></div>
          <div className="preview-feature"><span className="section-icon"><Route size={18}/></span><div><strong>Career roadmap</strong><p>Get a study plan, a portfolio project, and a schedule you can download.</p></div></div>
        </div>}
        {result && <a className="inline-action" href="#career-roadmap">View career roadmap <ArrowDownRight size={16}/></a>}
        <details className="match-sources compact-analysis">
          <summary>{result ? 'Score breakdown and résumé evidence' : 'Scoring criteria'}</summary>
          {result && <p>{matched} of {criteria.length} skill groups found in your résumé.</p>}
          {scoreDetails}
          {result && <details className="match-sources">
            <summary>Evidence by learning topic</summary>
            {(result.roadmap ?? []).map(stage => <div key={stage.id}>
              <h4>{stage.label}</h4>
              <ul>{stage.skills.map(skill => <li key={skill.id}>
                {skill.label} · {statusLabel[skill.status]}
                {skill.evidence && <blockquote className="placement-citation">{skill.evidence}</blockquote>}
              </li>)}</ul>
            </div>)}
          </details>}
        </details>
        {result ? <PreparationPlanner key={`${profile.id}:analysis`} profile={profile} result={result}/> :
          <details className="match-sources preview-roadmap"><summary><Code2 size={17}/> Preview the role’s roadmap</summary>
            <PreparationPlanner key={`${profile.id}:preview`} profile={profile}/>
          </details>}
        <details className="match-sources"><summary>Placement evidence and reading</summary>{children}</details>
      </div>
      </>}
    </section>
  </div>
}
