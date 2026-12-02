import assert from 'node:assert/strict'
import test from 'node:test'
import { criterionLabel, evidenceSections, reviewLabel } from './placement.js'

test('formats OR branches without flattening grouped technologies', () => {
  assert.equal(criterionLabel({ branches: [
    [{ label: 'Flutter' }, { label: 'Dart' }],
    [{ label: 'Swift' }],
  ] }), '(Flutter and Dart) or Swift')
})

test('keeps review labels and strength sections distinct', () => {
  assert.equal(reviewLabel('awaiting_human_review'), 'Awaiting human review')
  assert.equal(reviewLabel('human_approved'), 'Human approved')
  assert.equal(reviewLabel('accepted'), 'Review status unconfirmed')
  assert.deepEqual(evidenceSections.map(([key]) => key), ['required', 'preferred', 'mentioned', 'eligibility'])
})
