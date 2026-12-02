import { useRef } from 'react'
import { ArrowRight, RotateCcw } from 'lucide-react'
import { preferenceLabels, recommendationReason } from './learningPreferences.js'

function Choices({ bulk = false }) {
  return <>
    {bulk && <option value="" disabled>Mixed preferences</option>}
    {Object.entries(preferenceLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
  </>
}

export default function LearningPreferenceForm({ role, topics, recommendations, draft, setDraft, estimate, technologies, onGenerate, onCancel }) {
  const sections = useRef(new Map())
  const groups = Map.groupBy(topics, topic => topic.phase)
  const reviewed = Object.keys(draft.overrides).length
  const valid = Number.isInteger(Number(draft.hours)) && Number(draft.hours) >= 1 && Number(draft.hours) <= 40

  function choose(topics, preference) {
    setDraft(current => ({ ...current, overrides: { ...current.overrides,
      ...Object.fromEntries(topics.map(topic => [topic.id, preference])) } }))
  }

  function reset(module) {
    setDraft(current => ({ ...current, overrides: module
      ? Object.fromEntries(Object.entries(current.overrides).filter(([id]) => !module.some(topic => topic.id === id)))
      : {} }))
  }

  return <form className="learning-preferences" aria-label="Learning preferences" onSubmit={event => { event.preventDefault(); if (valid) onGenerate() }}>
    <h3>Learning preferences</h3>
    <p className="muted small">{role}</p>
    <p>Start with the résumé-based recommendations or adjust any topic. Your choices change preparation hours and leave your résumé score unchanged.</p>
    <div className="plan-progress"><label htmlFor="preference-progress">Preferences customized <span>{reviewed}/{topics.length} topics</span></label><progress id="preference-progress" max={topics.length || 1} value={reviewed}/></div>
    <div className="preferences-controls">
      <label className="field">Available study hours per week
        <input type="number" min="1" max="40" step="1" required value={draft.hours}
          onChange={event => setDraft(current => ({ ...current, hours: event.target.value }))} />
      </label>
      <div className="estimate" role="status"><span>Estimated preparation</span><strong>{estimate.required} hours</strong></div>
    </div>
    <div className="preferences-controls">
      <label className="field">Jump to stage<select value="" onChange={event => {
        const section = sections.current.get(event.target.value)
        section.open = true
        section.querySelector('summary').focus()
      }}><option value="" disabled>Choose a stage</option>{[...groups.keys()].map(phase => <option key={phase}>{phase}</option>)}</select></label>
      <button className="ghost" type="button" onClick={() => reset()} disabled={!reviewed}><RotateCcw size={15}/> Reset all</button>
    </div>
    {Array.from(groups, ([phase, group]) => {
      const values = new Set(group.map(topic => draft.overrides[topic.id] ?? recommendations[topic.id]))
      return <details key={phase} className="match-sources preference-stage" ref={section => {
        if (section) sections.current.set(phase, section)
        else sections.current.delete(phase)
      }}>
        <summary>{phase} · {group.length} topics</summary>
        <div className="roadmap-actions">
          <label className="field">Set all topics in {phase}
            <select value={values.size === 1 ? [...values][0] : ''} onChange={event => choose(group, event.target.value)} aria-label={`Set all topics in ${phase}`}>
              <Choices bulk />
            </select>
          </label>
          <button className="ghost" type="button" onClick={() => reset(group)}>Reset {phase}</button>
        </div>
        {group.map(topic => <label className="field preference-topic" key={topic.id}>
          {topic.title}
          <span className="muted small">Recommended · {preferenceLabels[recommendations[topic.id]]}. {recommendationReason(topic, technologies)}</span>
          {topic.evidence && <span className="muted small">Résumé evidence · {topic.evidence}</span>}
          <select aria-label={`Preference for ${topic.title}`} value={draft.overrides[topic.id] ?? recommendations[topic.id]}
            onChange={event => choose([topic], event.target.value)}><Choices /></select>
          <span className="muted small">{Object.hasOwn(draft.overrides, topic.id) ? 'Selected by you' : 'Using the recommendation'}</span>
        </label>)}
      </details>
    })}
    <div className="roadmap-actions preference-footer">
      <button className="primary" type="submit" disabled={!valid}>Generate Detailed Personalized Roadmap <ArrowRight size={16}/></button>
      <button className="ghost" type="button" onClick={onCancel}>Cancel</button>
    </div>
  </form>
}
