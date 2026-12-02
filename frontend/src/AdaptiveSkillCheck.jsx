import { useState } from 'react'

export default function AdaptiveSkillCheck({ cards, selected, onApply, onCancel }) {
  const [answers, setAnswers] = useState(selected ?? {})
  const [skipped, setSkipped] = useState({})

  function update(question, patch) {
    setAnswers(current => ({ ...current, [question.topicId]: {
      kind: 'quiz', questionId: question.id, ...current[question.topicId], ...patch,
    } }))
  }

  function apply(event) {
    event.preventDefault()
    const next = { ...answers }
    for (const card of cards.filter(card => skipped[card.id])) {
      for (const question of card.questions) delete next[question.topicId]
    }
    onApply(next)
  }

  return <form className="match-sources" aria-label="Personalize your roadmap" onSubmit={apply}>
    <h3>Personalize your roadmap</h3>
    <p>Allow about 3–5 minutes. Answers can adjust your study plan. Your résumé score stays the same.</p>
    {cards.map(card => <fieldset key={card.id} className="match-sources">
      <legend>{card.title}</legend>
      {!skipped[card.id] && <>
        <p>{card.prompt}</p>
        {card.questions.map(question => {
          const response = answers[question.topicId]
          return <div key={question.id}>
            <label className="field">Experience with {question.topicTitle}
              <select value={response?.familiarity ?? ''} onChange={event => update(question, {
                familiarity: event.target.value, ...(event.target.value === 'unsure' && { answer: '' }),
              })}>
                <option value="">Choose if you wish</option>
                <option value="familiar">I have used this</option>
                <option value="new">New to me</option>
                <option value="unsure">Not Sure</option>
              </select>
            </label>
            <label className="field">{question.prompt}
              <input type="text" maxLength="50" autoComplete="off" spellCheck="false"
                value={response?.answer ?? ''} disabled={response?.familiarity === 'unsure'}
                onChange={event => update(question, { answer: event.target.value })} />
            </label>
          </div>
        })}
      </>}
      <button type="button" className="ghost" onClick={() => setSkipped(current => ({ ...current, [card.id]: !current[card.id] }))}>
        {skipped[card.id] ? `Answer ${card.title}` : `Skip ${card.title}`}
      </button>
    </fieldset>)}
    <button className="primary" type="submit">Apply assessment</button>{' '}
    <button className="ghost" type="button" onClick={onCancel}>Cancel</button>
  </form>
}
