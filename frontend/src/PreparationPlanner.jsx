import { useLayoutEffect, useRef, useState } from 'react'
import { CalendarDays, Check, Circle, CircleDot, Download, FolderKanban, GitBranch, ListChecks, Route } from 'lucide-react'
import { actionLabels, DEFAULT_WEEKLY_HOURS, MAX_WEEKS, preparationReason, schedulePreparation } from './preparationSchedule.js'
import { normalPreparationForProfile, preparationForProfile, supplementaryLearning } from './preparationPlans.js'
import { downloadPreparation } from './preparationPdf.js'
import { statusLabel } from './skillRoadmap.js'
import LearningPreferenceForm from './LearningPreferenceForm.jsx'
import { StatusBadge } from './WorkspaceUi.jsx'
import { preferenceLabels, preferenceResourceLabel, preferenceSourceLabel, recommendedPreference, roadmapLabels } from './learningPreferences.js'

const preferencesEnabled = import.meta.env.VITE_RESUMEX_DUAL_ROADMAP === '1'
const validHours = value => Number.isInteger(Number(value)) && Number(value) >= 1 && Number(value) <= 40

const evidenceStyles = { applied: ['good', Check], listed: ['warn', CircleDot], missing: ['neutral', Circle], related: ['brand', GitBranch], partial: ['brand', CircleDot] }

function TopicEvidence({ status }) {
  const [tone, Icon] = evidenceStyles[status] ?? evidenceStyles.missing
  return <StatusBadge tone={tone} icon={Icon}>{statusLabel[status] ?? statusLabel.missing}</StatusBadge>
}

function RoadmapComparison({ normal, detailed }) {
  const difference = detailed.required - normal.required
  const counts = Object.keys(preferenceLabels).map(value => detailed.competencies.filter(topic => topic.preference === value).length)
  return <details className="match-sources">
    <summary>Compare roadmap versions</summary>
    <div className="roadmap-comparison">
      {[normal, detailed].map(plan => <section key={plan.version}>
        <strong>{roadmapLabels[plan.version]}</strong>
        <p>{plan.required} h · {plan.estimatedWeeks} weeks at {plan.weeklyHours} h/week</p>
        <p>{plan.scheduled} h scheduled · {plan.shortfall} h beyond week {MAX_WEEKS}</p>
        <p>{plan.project ? 'Extends an existing project' : 'Includes a role-specific portfolio project'}</p>
      </section>)}
    </div>
    <p>{difference === 0 ? 'Both versions have the same preparation hours.'
      : `${Math.abs(difference)} ${difference > 0 ? 'more' : 'fewer'} hours in the personalized plan.`}</p>
    <p>Personalized topics · {Object.values(preferenceLabels).map((label, index) => `${label} (${counts[index]})`).join(' · ')}</p>
    <p className="muted small">The difference reflects your chosen learning depth. Portfolio work stays in the plan.</p>
  </details>
}

export default function PreparationPlanner({ profile, result }) {
  const [availability, setAvailability] = useState(String(DEFAULT_WEEKLY_HOURS))
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState(false)
  const [saved, setSaved] = useState(null)
  const [draft, setDraft] = useState(null)
  const [version, setVersion] = useState('normal')
  const [completed, setCompleted] = useState({ normal: {}, detailed: {} })
  const [useHybrid, setUseHybrid] = useState(true)
  const downloadRequest = useRef(null)
  useLayoutEffect(() => {
    if (downloadRequest.current?.signal.aborted) {
      downloadRequest.current = null
      setDownloading(false)
    }
    return () => downloadRequest.current?.abort()
  }, [profile.id, result, version, availability, saved, draft, completed, useHybrid])
  const valid = validHours(availability)
  const detailedConfig = preparationForProfile(profile, result?.learning?.technologies, result?.learning)
  const learning = detailedConfig.learning ?? result?.learning
  const normalConfig = normalPreparationForProfile(profile, result?.learning, detailedConfig)
  const curriculum = result?.roadmap ?? profile.roadmap
  const canPersonalize = preferencesEnabled && Boolean(result)
  const weekly = valid ? Number(availability) : DEFAULT_WEEKLY_HOURS
  const hybrid = learning?.hybrid
  const hasHybrid = hybrid?.status === 'validated' && hybrid.project_id === learning.project?.sourceId
    && hybrid.practice_ids.length > 0
  const baseline = canPersonalize ? schedulePreparation(detailedConfig.modules, curriculum, {}, weekly, learning, { stages: detailedConfig.stages }) : null
  const normal = { ...schedulePreparation(normalConfig.modules, curriculum, {}, weekly,
    normalConfig.learning ?? learning, { gapFirst: true, hybrid: hasHybrid && useHybrid, stages: normalConfig.stages,
      supplementary: supplementaryLearning(profile, normalConfig.modules) }), version: 'normal' }
  const recommendations = canPersonalize ? Object.fromEntries(baseline.competencies.map(topic =>
    [topic.id, recommendedPreference(topic, result.learning?.technologies)])) : {}
  function personalize(settings) {
    const preferences = Object.fromEntries(Object.entries(recommendations).map(([id, value]) => [id, {
      kind: 'preference', value: settings.overrides[id] ?? value, overridden: Object.hasOwn(settings.overrides, id),
    }]))
    return { ...schedulePreparation(detailedConfig.modules, curriculum, preferences,
      validHours(settings.hours) ? Number(settings.hours) : DEFAULT_WEEKLY_HOURS, learning, { stages: detailedConfig.stages }), version: 'detailed' }
  }
  const detailed = saved && personalize(saved)
  const selected = version === 'detailed' && detailed ? detailed : normal
  const config = selected === detailed ? detailedConfig : normalConfig
  const plan = { ...selected, completedTopics: selected.competencies.filter(topic => topic.hours && completed[selected.version][topic.id]).map(topic => topic.id) }

  const competencyHours = plan.competencies.reduce((total, topic) => total + topic.hours, 0)
  const learningHours = plan.competencies.filter(topic => topic.action === 'learn').reduce((sum, topic) => sum + topic.hours, 0)
  const plannedTopics = plan.competencies.filter(topic => topic.hours)
  const finishedTopics = new Set(plan.completedTopics)
  const topicByTask = new Map(plannedTopics.map(topic => [topic.phase + '/' + topic.title, topic]))
  const assignments = plan.groups.flatMap(group => group.tasks.filter(task => task.action === 'project'))

  async function download() {
    const request = new AbortController()
    downloadRequest.current = request
    setDownloading(true)
    setDownloadError(false)
    try {
      await downloadPreparation(profile, plan, config, request.signal)
    } catch {
      if (!request.signal.aborted) setDownloadError(true)
    } finally {
      if (downloadRequest.current === request && !request.signal.aborted) {
        downloadRequest.current = null
        setDownloading(false)
      }
    }
  }

  if (config.selection.unresolved.length) {
    return <section className="personalized-roadmap" id={result ? 'career-roadmap' : undefined}>
      <p role="alert">The planner needs a supported configuration for these mandatory technologies · {config.selection.unresolved.join(', ')}.</p>
    </section>
  }

  return <section className="personalized-roadmap" id={result ? 'career-roadmap' : undefined} tabIndex={result ? -1 : undefined}>
    <div className="panel-heading roadmap-kicker"><span className="section-icon"><Route size={19}/></span>{result ? 'Career roadmap' : 'Preparation preview'}</div>
    {canPersonalize && <div className="roadmap-actions roadmap-versions" role="group" aria-label="Roadmap version">
      <button className="ghost" type="button" aria-pressed={!draft && version === 'normal'} onClick={() => { setDraft(null); setVersion('normal') }}>Normal Roadmap</button>
      <button className="ghost" type="button" aria-pressed={!draft && version === 'detailed'} onClick={() => {
        if (saved) { setDraft(null); setVersion('detailed') }
        else setDraft({ hours: String(normal.weeklyHours), overrides: {} })
      }}>Detailed Personalized Roadmap</button>
      {saved && !draft && <button className="ghost" type="button" onClick={() => setDraft(saved)}>Edit Learning Preferences</button>}
    </div>}
    {draft ? <LearningPreferenceForm role={profile.label} topics={baseline.competencies} recommendations={recommendations}
      draft={draft} setDraft={setDraft} estimate={personalize(draft)} technologies={result.learning?.technologies}
      onCancel={() => { setDraft(null); setVersion('normal') }}
      onGenerate={() => { setSaved(draft); setDraft(null); setVersion('detailed'); setCompleted(current => ({ ...current, detailed: {} })) }} /> : <>
    <div className="roadmap-heading"><div><h3>{result ? roadmapLabels[plan.version] : 'Roadmap preview'}</h3><p className="muted small">{profile.label}</p></div>
      {result && <button className="ghost download-roadmap" type="button" onClick={download} disabled={downloading}>
        {downloading ? <><span className="spinner large"/> Preparing PDF…</> : <><Download size={16}/> {plan.version === 'normal' ? 'Download Normal Roadmap PDF' : 'Download Detailed Roadmap PDF'}</>}
      </button>}
    </div>
    {downloadError && <p className="alert" role="alert">Could not download the roadmap. Try the download again.</p>}
    {plan.version === 'normal' && hasHybrid && <label>
      <input type="checkbox" checked={useHybrid} onChange={event => setUseHybrid(event.target.checked)} />
      {' '}Use the pilot’s focused-practice recommendations
    </label>}
    {plan.version === 'normal' && hybrid && !hasHybrid && <p className="muted small">
      The pilot left your Normal Roadmap unchanged.
    </p>}
    {plan.version === 'normal' && <label className="field">Study hours per week
      <input type="number" min="1" max="40" step="1" value={availability}
        aria-invalid={!valid} onChange={event => setAvailability(event.target.value)} />
    </label>}
    {!valid && plan.version === 'normal' ? <p role="alert">Enter 1 to 40 whole hours per week.</p> : <>
      <dl className="roadmap-metrics" aria-live="polite">
        <div><dt>Compulsory preparation</dt><dd><strong>{plan.required} hours</strong></dd></div>
        <div><dt>Estimated duration</dt><dd>{plan.estimatedWeeks} weeks</dd><small>{plan.weeklyHours} h/week</small></div>
        {plan.optional && <div><dt>Optional revision &amp; practice</dt><dd>{plan.optionalHours} h</dd></div>}
      </dl>
      {result && <div className="plan-progress"><label htmlFor={`progress-${plan.version}`}>Learning progress <span>{plan.completedTopics.length}/{plannedTopics.length} topics checked</span></label><progress id={`progress-${plan.version}`} max={plannedTopics.length || 1} value={plan.completedTopics.length}/></div>}
      {plan.optional && <p className="muted small">{learningHours} h essential learning · {competencyHours - learningHours} h focused practice and checks · {plan.required - competencyHours} h assignments and interview preparation</p>}
      {detailed && <RoadmapComparison normal={normal} detailed={detailed} />}
      {plan.shortfall > 0 && <p className="alert" role="status">
        The workload exceeds {MAX_WEEKS} weeks at this pace. {plan.scheduled} hours fit, and {plan.shortfall} hours remain beyond the window.
      </p>}
      {config.selection.tools.length > 0 && <p className="muted small">Practice stack · {config.selection.tools.join(', ')}</p>}
      {config.selection.reason && <p className="muted small">{config.selection.reason}</p>}
      {config.selection.required.length > 0 && <p className="muted small">Mandatory technologies · {config.selection.required.join(', ')}</p>}
      <div className="match-roadmap compact-roadmap">
        <h3>Learning roadmap</h3>
        <ol>{plan.groups.map((group, index) => {
          const topics = plan.competencies.filter(topic => topic.phase === group.title)
          const planned = topics.filter(topic => topic.hours)
          const checked = planned.filter(topic => finishedTopics.has(topic.id)).length
          return <li key={group.title}>
          <span className="road-marker" aria-hidden="true">{index + 1}</span>
          <details>
            <summary><span>{group.title}{result && planned.length > 0 && <small>{checked}/{planned.length} topics checked</small>}</span><span className="stage-hours">{group.hours} h</span></summary>
            <div className="stage-info">
              {group.tasks.length > 0 && <ul>{group.tasks.map(task => <li key={task.title}><strong>{task.title}</strong> · {actionLabels[task.action]} · {task.hours} h<p>{task.check}</p></li>)}</ul>}
              {topics.length > 0 && <details className="stage-topics"><summary>Competencies and resources</summary><ul>{topics.map(topic => <li key={topic.id}>
                <strong>{topic.title}</strong> {result && <TopicEvidence status={topic.status}/>}
                {topic.resource && <p><a href={topic.resource[1]} target="_blank" rel="noreferrer">{topic.resource[0]}</a></p>}
              </li>)}</ul></details>}
              {group.deferred > 0 && <p>{group.deferred} h beyond week {MAX_WEEKS}</p>}
            </div>
          </details>
        </li>})}</ol>
      </div>
      {plan.optional?.length > 0 && <details className="match-sources">
        <summary>Optional improvements · {plan.optionalHours} h outside the compulsory schedule</summary>
        <ul>{plan.optional.map(item => <li key={item.title}>{item.title} · {item.hours} h
          <p>{item.check ?? item.topics.join(', ')}</p>
          {item.resource && <a href={item.resource[1]} target="_blank" rel="noreferrer">{item.resource[0]}</a>}
        </li>)}</ul>
      </details>}
      <section className="project-brief">
        <div className="panel-heading"><span className="section-icon"><FolderKanban size={18}/></span><h4>Portfolio project</h4></div>
        <StatusBadge tone="brand">{plan.project ? 'Extend an existing project' : 'New project'}</StatusBadge>
        {plan.project ? <><p><strong>{plan.project.title ?? 'Reuse your existing project'}</strong></p><p>{plan.project.evidence}</p></> : <p>{config.portfolio}</p>}
        {config.selection.tools.length > 0 && <p className="muted small">Practice stack · {config.selection.tools.join(', ')}</p>}
        <details className="match-sources">
          <summary>Assignments and milestones</summary>
          <ul>{assignments.map(task => <li key={task.title}>
            <strong>{task.title} · {task.hours} h</strong><p>{task.check}</p>
          </li>)}</ul>
        </details>
      </section>
        <details className="match-sources">
          <summary><ListChecks size={17}/> Competency checklist and resources</summary>
          <p className="muted small">{plan.completedTopics.length} of {plannedTopics.length} planned topics marked complete. The preparation estimate stays fixed.</p>
          {plan.competencies.map(topic => <div key={topic.id} className="competency-row">
            <div className="field">
              {topic.title} · {topic.hours} h{!topic.preference && ` · ${topic.optionalRevision ? 'Demonstrated · optional revision' : actionLabels[topic.action]}`}
              {result && <span><TopicEvidence status={topic.status}/></span>}
              {topic.evidence && <span className="muted small">{topic.evidence}</span>}
              {topic.preference && <span className="muted small">{preferenceSourceLabel(topic)}</span>}
              {topic.prerequisiteWarning && <span className="muted small">{topic.prerequisiteWarning}</span>}
              <span className="muted small">{preparationReason(topic)}</span>
              <span className="muted small">{topic.check}</span>
              {topic.resource && <a className="small" href={topic.resource[1]} target="_blank" rel="noreferrer">{topic.preference ? `${preferenceResourceLabel(topic)} · ` : ''}{topic.resource[0]}</a>}
              {topic.hours > 0 && <label className="roadmap-completion">
                <input type="checkbox" checked={Boolean(completed[plan.version][topic.id])}
                  onChange={event => {
                    const checked = event.target.checked
                    setCompleted(current => ({ ...current, [plan.version]: { ...current[plan.version], [topic.id]: checked } }))
                  }} /> Mark {topic.title} complete
              </label>}
            </div>
          </div>)}
        </details>
        <details className="match-sources">
          <summary><CalendarDays size={17}/> Weekly schedule · {plan.scheduled} hours</summary>
          {plan.weeks.map(week => {
            const tracked = week.tasks.filter(task => task.finish && topicByTask.has(task.phase + '/' + task.title))
            const checked = tracked.filter(task => finishedTopics.has(topicByTask.get(task.phase + '/' + task.title).id)).length
            return <details className="week-row" key={week.number}>
              <summary><h4>Week {week.number} · {week.hours} h</h4>{result && tracked.length > 0 && <span className="muted small">{checked}/{tracked.length} checklist topics checked</span>}</summary>
              <p>{[...new Set(week.tasks.map(task => task.phase))].join(' · ')}</p>
              <ul>{week.tasks.map(task => <li key={task.title}>{task.hours} h · {actionLabels[task.action]} · {task.title}
                {task.finish && <div className="muted small">{task.check}</div>}</li>)}</ul>
            </details>})}
          {plan.deferred.length > 0 && <><h4>After week {MAX_WEEKS}</h4>
            <ul>{plan.deferred.map(task => <li key={task.title}>{task.hours} h · {task.title}</li>)}</ul></>}
        </details>
    </>}
    </>}
  </section>
}
