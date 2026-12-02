import { useState } from 'react'
import { planFor, statusLabel } from './skillRoadmap.js'
import { goalFor } from './skillGoals.js'
import { exerciseFor } from './skillExercises.js'
import { practiceFor } from './skillPractice.js'
import { estimate, preparationFor, remainingPreparation, weeklyPace } from './rolePreparation.js'

export default function CareerRoadmap({ profile, result }) {
  const stages = result?.roadmap ?? profile.roadmap ?? []
  const { priorities, foundations, byId } = planFor(stages)
  const first = result && priorities[0]
  const [open, setOpen] = useState(first?.id ?? stages[0]?.id)
  const plan = preparationFor(profile.id, stages)
  const learning = result && remainingPreparation(profile.id, stages, result.learning)
  const [project, projectHours, brief, acceptance] = plan.final
  const skills = stages.flatMap(s => s.skills)
  const unmet = stage => stage.skills.filter(s => s.status !== 'applied')
  const focus = stage => unmet(stage).map(s => s.label).join(', ')
  return <>
    <section className="match-roadmap"><h3>Your skill roadmap</h3>
      {learning ? <p>Essential stages and portfolio project · {learning.hours} h remaining · {learning.weeks} weeks at 12 h/week.{learning.shortfall > 0 && ` ${learning.shortfall} h beyond week 16.`}</p> : <p>Essential stages and portfolio project · {estimate(plan.essentialHours)} · {weeklyPace(plan.essentialHours, 5)} at 5 hours/week or {weeklyPace(plan.essentialHours, 10)} at 10 hours/week.</p>}
      <p className="muted small">Curated practice plan. Estimates include building and testing. Essential stages form the core path, recommended stages extend it, and optional stages add depth. University notices are in Placement evidence and reading.</p>
      <p className="muted small">Green · demonstrated in context. Amber · mentioned. Gray · no matching résumé evidence.</p>
      {result && <p>{skills.filter(s => s.status === 'applied').length} of {skills.length} learning competencies demonstrated.</p>}
      <ol>{stages.map(stage => {
        const remaining = unmet(stage)
        const status = !remaining.length ? 'applied' : stage.skills.some(s => ['listed','applied'].includes(s.status)) ? 'listed' : 'missing'
        const [tools] = practiceFor(profile.id, stage.id)
        const exercise = exerciseFor(profile.id, stage.id)
        const boundary = exercise.indexOf('. ')
        const build = boundary === -1 ? exercise : exercise.slice(0, boundary + 1)
        const check = boundary === -1 ? 'Save a reproducible example and ask a peer to verify the stated outcome.' : exercise.slice(boundary + 2)
        const practiceSkill = remaining[0]?.label ?? stage.skills[0]?.label
        return <li key={stage.id} className={'stage-' + status}>
          <span className="road-marker" aria-hidden="true">{status === 'applied' ? '✓' : ''}</span>
          <button type="button" className="stage-toggle" aria-expanded={open === stage.id} onClick={() => setOpen(open === stage.id ? null : stage.id)}>
            {stage.number}. {stage.label}<small>{stage.priority} · {stage.difficulty} · {learning ? `${learning.stageHours[stage.id]} h remaining` : estimate(plan.hours[stage.id])}{result && ' · ' + (stage.skills.length - remaining.length) + '/' + stage.skills.length + ' demonstrated'}{first?.id === stage.id && ' · Start here'}</small>
          </button>
          {open === stage.id && <div className="stage-info">
            <p>{goalFor(profile.id, stage.id)}</p>
            <p><b>Prerequisites</b> · {stage.prerequisites.map(id => byId.get(id).label).join(', ') || 'Can start independently'}</p>
            {stage.languages && <p><b>Languages</b> · {stage.languages}</p>}
            <p><b>Practice tools and methods</b> · {tools}</p>
            <ul>{stage.skills.map(skill => <li key={skill.id}><b>{skill.label}</b>{result && <span className={'skill-state ' + skill.status}>{statusLabel[skill.status]}</span>}
              {result?.learning?.diagnostics?.[stage.id + '/' + skill.id] &&
                <span className="muted small"> · Focused diagnostic</span>}
              {skill.evidence && <blockquote className="placement-citation">{skill.evidence}</blockquote>}</li>)}</ul>
            {result && <p><b>Your practice focus</b> · {remaining.length
              ? remaining.some(skill => skill.status === 'listed')
                ? 'Turn mentioned skills into a working example. Use the remaining topics shown above as your checklist.'
                : 'Start with the topics that have no résumé evidence. Use the mini-project to demonstrate them.'
              : 'Try the completion check using your existing work. Advance if you can reproduce the result.'}</p>}
            <p><b>Practice exercise</b> · Use {practiceSkill} in one small example. Predict the result, run or rehearse it, then record one input or condition that changes the outcome.</p>
            <p><b>Mini-project</b> · {build}</p>
            <p><b>Move forward when you can verify the result</b> · {check}</p>
            <p className="small">{stage.source}. Individual learning topics are suggested practice. {stage.criterion_id ? 'The broader criterion contributes to the curated role score.' : 'This stage has no weight of its own. A skill shared with a scored criterion can earn points there. See the score breakdown.'}</p>
          </div>}
        </li>
      })}</ol>
    </section>
    {result && <section className="match-priorities"><h3>Your Next Steps</h3>
      {first ? <><ol>{priorities.map(s => <li key={s.id}><b>{s.label}</b> · {focus(s)}. {s.skills.some(k => k.status === 'listed') ? 'Strengthen listed skills with an example of your own work.' : 'Build an example you can explain.'}</li>)}</ol>
        <p><b>Why start here?</b> {first.label} is the highest-priority available stage with incomplete evidence and no outstanding prerequisite.</p>
        {foundations.length > 0 && <p><b>Foundations to strengthen</b> · {foundations.map(s => s.label).join(', ')}</p>}
        <p><b>Mini-project</b> · {exerciseFor(profile.id, first.id)}</p></> : <p>All learning competencies have supporting examples. Reproduce one project and document a case where it failed.</p>}
      <p><b>Résumé update</b> · Once the work is complete, describe your contribution, the tool you used, and how you checked the result.</p>
    </section>}
  </>
}
