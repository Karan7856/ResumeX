import { useCallback, useEffect, useRef, useState } from 'react'
import CopilotDrawer from './CopilotDrawer.jsx'
import PlacementPicker from './PlacementPicker.jsx'
import PlacementReviewer from './PlacementReviewer.jsx'
import PlacementRoleBrowser from './PlacementRoleBrowser.jsx'
import { AlertCircle, ArrowRight, BriefcaseBusiness, CircleCheck, FileSearch, FileText, Lightbulb, RotateCcw, ShieldCheck, Sparkles, Target, X } from 'lucide-react'
import { UploadField } from './WorkspaceUi.jsx'
import {
  adviceNote, breakdownRows, evidenceDetail, evidenceSections, experienceLine, recommendationSections,
  scoreTone, skillGroups, statusLabel, validateFile, validateForm,
} from './analysis.js'

const API = (import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://127.0.0.1:8022' : '')).replace(/\/+$/, '')

async function analyzeResume({ file, role, jobDescription, signal }) {
  const body = new FormData()
  body.append('resume', file)
  body.append('role', role.trim())
  body.append('job_description', jobDescription.trim())
  const response = await fetch(`${API}/api/analyze`, { method: 'POST', body, signal })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Analysis failed (${response.status}).`)
  return data
}

export default function App() {
  const [mode, setMode] = useState(() => window.location.hash === '#jd-roles' ? 'jd-roles' : 'placement')
  const [file, setFile] = useState(null)
  const [role, setRole] = useState('')
  const [jobDescription, setJobDescription] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [copilotOpen, setCopilotOpen] = useState(false)
  const [drawerFile, setDrawerFile] = useState(null)
  const [pickerContext, setPickerContext] = useState({ roleId: 'full-stack', roleLabel: 'Full-Stack Developer', file: null })

  const activeRequest = useRef(null)
  const resultsPanel = useRef(null)
  const copilotTriggerRef = useRef(null)
  const handlePickerContext = useCallback((next) => {
    setPickerContext(prev => (
      prev.roleId === next.roleId && prev.roleLabel === next.roleLabel && prev.file === next.file
        ? prev
        : next
    ))
  }, [])
  const closeCopilot = useCallback(() => {
    setCopilotOpen(false)
    window.setTimeout(() => copilotTriggerRef.current?.focus(), 0)
  }, [])
  useEffect(() => {
    if (result && window.matchMedia('(max-width: 880px)').matches) resultsPanel.current?.focus()
  }, [result])

  function invalidate() {
    activeRequest.current?.abort()
    activeRequest.current = null
    setBusy(false)
    setResult(null)
    setError('')
  }

  if (window.location.hash === '#placement-review') return <PlacementReviewer api={API} />

  function selectMode(nextMode) {
    if (nextMode === mode) return
    invalidate()
    if (nextMode === 'jd-roles' || window.location.hash === '#jd-roles') {
      const base = window.location.pathname + window.location.search
      window.history.replaceState(null, '', nextMode === 'jd-roles' ? base + '#jd-roles' : base)
    }
    setMode(nextMode)
  }

  function choose(picked) {
    if (picked === undefined) return
    invalidate()
    if (!picked) { setFile(null); return }
    const problem = validateFile(picked)
    setError(problem)
    setFile(problem ? null : picked)
  }

  async function submit(event) {
    event.preventDefault()
    invalidate()
    const problem = validateForm({ file, role, jobDescription })
    if (problem) { setError(problem); return }
    const request = new AbortController()
    activeRequest.current = request
    setBusy(true)
    try {
      const next = await analyzeResume({ file, role, jobDescription, signal: request.signal })
      if (request.signal.aborted) return
      setResult(next)
    } catch (e) {
      if (!request.signal.aborted) setError(e.message)
    } finally {
      if (activeRequest.current === request) { activeRequest.current = null; setBusy(false) }
    }
  }

  const copilotContext = mode === 'manual'
    ? {
        mode: 'manual',
        roleId: '',
        roleLabel: role.trim() || 'Custom JD',
        file: file || drawerFile,
        customJdResult: result,
      }
    : {
        mode,
        roleId: pickerContext.roleId,
        roleLabel: pickerContext.roleLabel,
        file: mode === 'placement' ? (pickerContext.file || drawerFile) : (drawerFile || pickerContext.file),
        customJdResult: null,
      }

  return <div className="app">
    <header className="topbar">
      <div className="brand"><span className="brand-mark"><FileSearch size={21} aria-hidden="true"/></span><span>Resume<span className="brand-x">X</span></span></div>
      <div className="topbar-controls">
        <nav className="placement-mode" aria-label="ResumeX mode">
          <button type="button" className="ghost" aria-pressed={mode === 'placement'} onClick={() => selectMode('placement')}><Target size={16} aria-hidden="true"/> Resume analysis</button>
          <button type="button" className="ghost" aria-pressed={mode === 'manual'} onClick={() => selectMode('manual')}><FileText size={16} aria-hidden="true"/> Custom JD</button>
          <button type="button" className="ghost" aria-pressed={mode === 'jd-roles'} onClick={() => selectMode('jd-roles')}><BriefcaseBusiness size={16} aria-hidden="true"/> Placement insights</button>
        </nav>
        <button
          ref={copilotTriggerRef}
          type="button"
          className="ghost copilot-toggle"
          aria-expanded={copilotOpen}
          onClick={() => setCopilotOpen(open => !open)}
        >
          <Sparkles size={15} aria-hidden="true"/>
          <span>Ask Copilot</span>
        </button>
      </div>
    </header>
    <div hidden={mode !== 'placement'}><PlacementPicker api={API} onContextChange={handlePickerContext} /></div>
    {mode === 'jd-roles' && <PlacementRoleBrowser api={API} />}
    <main className="layout manual-layout" hidden={mode !== 'manual'}>
      <header className="match-intro workspace-intro"><span className="hero-eyebrow">Single-Pass Extraction · Deterministic Match</span><h1>Custom JD analysis</h1><p>Compare your resume with the requirements of a specific job posting.</p></header>
      <form className="card input-card" onSubmit={submit}>
        <div className="panel-heading"><span className="section-icon"><FileText size={19}/></span><h2>Resume and job description</h2></div>
        <UploadField file={file} onFile={choose}/>
        <label className="field">Target job role
          <input value={role} onChange={e => { invalidate(); setRole(e.target.value) }} placeholder="e.g. Backend Developer" maxLength={120} />
        </label>
        <label className="field">Job description
          <textarea value={jobDescription} onChange={e => { invalidate(); setJobDescription(e.target.value) }} rows={10} maxLength={30000}
            placeholder="Paste the full job description: responsibilities, required and preferred skills, experience and education." />
          <small className="muted">{jobDescription.trim().length.toLocaleString()} characters</small>
        </label>
        {error && <div className="alert" role="alert"><AlertCircle size={16}/><span>{error}</span><button type="button" onClick={() => setError('')} aria-label="Dismiss"><X size={14}/></button></div>}
        <button className="primary" disabled={busy}>{busy ? <><span className="spinner"/> Analyzing… this can take up to a minute</> : <>Analyze resume <ArrowRight size={16}/></>}</button>
        <p className="privacy"><ShieldCheck size={15}/> This workflow sends extracted text to Groq for analysis.</p>
      </form>
      <section className="results" aria-label="Custom JD results" aria-busy={busy} aria-live="polite" tabIndex={-1} ref={resultsPanel}>
        {result ? <Results result={result} onReset={() => setResult(null)} /> : <EmptyState busy={busy} />}
      </section>
    </main>
    <CopilotDrawer
      api={API}
      open={copilotOpen}
      onClose={closeCopilot}
      context={copilotContext}
      onAttachFile={setDrawerFile}
    />
  </div>
}

function EmptyState({ busy }) {
  return <div className="card empty">
    {busy ? <><span className="spinner large"/><h2>Analyzing your resume</h2><p className="muted">Reading the resume, extracting the job requirements once, matching evidence and preparing advice.</p></>
      : <><Target size={28}/><h2>Your results will appear here</h2><p className="muted">You’ll get an explainable match score, matched and missing skills, your resume’s strengths and specific next steps.</p></>}
  </div>
}

function Results({ result, onReset }) {
  const tone = scoreTone(result.score.overall)
  const note = adviceNote(result)
  const experience = experienceLine(result.experience)
  return <div className="result-stack">
    <div className={`card score-card ${tone}`}>
      <ScoreRing value={result.score.overall} />
      <div className="score-text">
        <span className={`pill ${tone}`}>{result.score.label}</span>
        <h2>{result.role}</h2>
        <p>{result.summary}</p>
        <button type="button" className="ghost" onClick={onReset}><RotateCcw size={14}/> New analysis</button>
      </div>
    </div>

    <div className="card">
      <h3>Score breakdown</h3>
      {breakdownRows(result.score).map(row => <div className="bar-row" key={row.key}>
        <span>{row.label}</span><div className="bar"><i style={{ width: `${row.percent}%` }} /></div><b>{row.text}</b>
      </div>)}
      {experience && <p className="muted small">{experience}</p>}
      <details><summary>How this score is calculated</summary><p>{result.score.method}</p>{result.score.explanation && result.score.explanation !== result.score.method && <p>{result.score.explanation}</p>}</details>
    </div>

    <div className="card">
      <h3>Skills match</h3>
      <div className="skill-grid">
        {skillGroups(result).map(group => <div className={`skill-group ${group.tone}`} key={group.key}>
          <h4>{group.title} <span>{group.items.length}</span></h4>
          {group.items.length ? <ul>{group.items.map(item => <li key={item.skill}>
            <b>{item.skill}</b>
            <small>{group.key === 'preferred' ? `${statusLabel(item.status)} · ` : ''}{evidenceDetail(item)}</small>
          </li>)}</ul> : <p className="muted small">{group.empty}</p>}
        </div>)}
      </div>
      <p className="muted small note">{result.notes?.[0]}</p>
    </div>

    {result.skill_gaps.length > 0 && <div className="card">
      <h3>Skill gaps to address</h3>
      <div className="gap-list">{result.skill_gaps.map(gap => <div className="gap" key={gap.skill}>
        <div className="gap-head"><b>{gap.skill}</b><span className={`pill ${gap.status === 'partial' ? 'moderate' : 'low'}`}>{statusLabel(gap.status)}</span><span className="pill neutral">{gap.importance}</span></div>
        <dl><dt>Job requires</dt><dd>{gap.job_requires}</dd><dt>Your resume shows</dt><dd>{gap.resume_shows}</dd><dt>What to do</dt><dd>{gap.recommendation}</dd></dl>
      </div>)}</div>
    </div>}

    {result.strengths.length > 0 && <div className="card">
      <h3><CircleCheck size={17}/> Strengths for this role</h3>
      <ul className="plain">{result.strengths.map(item => <li key={item}>{item}</li>)}</ul>
    </div>}

    {evidenceSections(result).length > 0 && <div className="card">
      <h3>Relevant evidence from your resume</h3>
      {evidenceSections(result).map(section => <div className="evidence" key={section.key}>
        <h4>{section.title}</h4>
        {section.items.map((item, i) => <div className="evidence-item" key={`${section.key}-${i}`}>
          <b>{item.title}</b>{item.meta && <small>{item.meta}</small>}{item.detail && <p>{item.detail}</p>}
          {item.tags.length > 0 && <div className="tags">{item.tags.map(tag => <span key={tag}>{tag}</span>)}</div>}
        </div>)}
      </div>)}
    </div>}

    {recommendationSections(result).length > 0 && <div className="card">
      <h3><Lightbulb size={17}/> Recommendations</h3>
      {note && <p className="muted small">{note}</p>}
      <div className="rec-grid">{recommendationSections(result).map(section => <div key={section.key}>
        <h4>{section.title}</h4><ol>{section.items.map(item => <li key={item}>{item}</li>)}</ol>
      </div>)}</div>
    </div>}
  </div>
}

function ScoreRing({ value }) {
  const radius = 52, circumference = 2 * Math.PI * radius
  const offset = circumference * (1 - Math.max(0, Math.min(100, value)) / 100)
  return <div className="ring" role="img" aria-label={`Match score ${value} out of 100`}>
    <svg viewBox="0 0 120 120"><circle cx="60" cy="60" r={radius} className="track"/><circle cx="60" cy="60" r={radius} className="value" strokeDasharray={circumference} strokeDashoffset={offset}/></svg>
    <div><b>{Number.isInteger(value) ? value : value.toFixed(1)}</b><small>/ 100</small></div>
  </div>
}
