import test from 'node:test'
import assert from 'node:assert/strict'
import {planFor} from './skillRoadmap.js'

test('choose ready prerequisites before dependents and optional work', () => {
  const stage = (id, prerequisites, priority, status) => ({id, prerequisites, priority, skills:[{status}]})
  const stages = [stage('extra', [], 'Optional','missing'),stage('base', [], 'Essential','listed'),stage('deliver',['base'],'Essential','missing')]
  assert.deepEqual(planFor(stages).priorities.map(s=>s.id), ['base','deliver','extra'])
  stages[1].skills[0].status='applied'
  assert.deepEqual(planFor(stages).priorities.map(s=>s.id), ['deliver','extra'])
})
