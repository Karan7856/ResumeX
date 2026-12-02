export function criterionLabel(criterion) {
  return criterion.branches.map(branch => {
    const label = branch.map(option => option.label).join(' and ')
    return branch.length > 1 && criterion.branches.length > 1 ? `(${label})` : label
  }).join(' or ')
}

export function reviewLabel(status) {
  if (status === 'human_approved') return 'Human approved'
  if (status === 'awaiting_human_review') return 'Awaiting human review'
  return 'Review status unconfirmed'
}

export const evidenceSections = [
  ['required', 'Required skills'],
  ['preferred', 'Preferred skills'],
  ['mentioned', 'Mentioned in the notice'],
  ['eligibility', 'Education, experience and eligibility'],
]
