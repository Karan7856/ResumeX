const categories = {
  required: 'Mandatory requirement',
  mandatory: 'Mandatory requirement',
  preferred: 'Preferred requirement',
  bonus: 'Bonus skill',
}

export function evidenceCategory(source) {
  if (Object.hasOwn(categories, source.requirement_level)) return categories[source.requirement_level]
  const label = source.quote?.match(/^\s*(required|mandatory|preferred|bonus)(?:\s+(?:skills?|requirements?|qualifications?))?\s*:/i)?.[1]
  return label ? categories[label.toLowerCase()] : 'Employer excerpt · requirement level unspecified'
}
