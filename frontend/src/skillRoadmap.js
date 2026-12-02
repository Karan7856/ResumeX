export const statusLabel = { applied: 'Demonstrated', listed: 'Mentioned', missing: 'Not found',
  related: 'Related experience', partial: 'Partially demonstrated' }

export function planFor(stages) {
  const byId = new Map(stages.map(stage => [stage.id, stage]))
  const complete = stage => stage.skills.every(skill => skill.status === 'applied')
  const done = new Set(stages.filter(complete).map(stage => stage.id))
  const pending = stages.filter(stage => !done.has(stage.id))
  // Simulate finishing each recommended milestone before unlocking its dependents.
  const priorities = []
  while (priorities.length < 3) {
    const eligible = pending.filter(stage => !done.has(stage.id) && stage.prerequisites.every(id => done.has(id)))
    const next = ['Essential', 'Recommended', 'Optional'].map(p => eligible.find(s => s.priority === p)).find(Boolean)
    if (!next) break
    priorities.push(next)
    done.add(next.id)
  }
  return { priorities, byId, foundations: pending.filter(s => !s.prerequisites.length && s.priority !== 'Optional') }
}
