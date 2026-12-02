// Each question assesses one outcome for one competency. Complex outcomes can
// inform the roadmap without waiving any of the authored learning.
const cards = [
  { id: 'programming', title: 'Programming foundations', prompt: 'Read the inputs and predict the output.', questions: [
    { id: 'programming-filter', topics: ['python/python', 'language/python', 'apis/python', 'scripting/python', 'web/javascript', 'javascript/javascript'],
      prompt: 'A list contains 2, 5, 8. Keep numbers greater than 4. Enter how many numbers remain, then their sum.', answer: '2 13', reduces: true },
    { id: 'programming-function', topics: ['python/functions'],
      prompt: 'A function takes n and returns n × 2 + 1. Enter the results for n = 0 and n = 3, in order.', answer: '1 7', reduces: true },
  ] },
  { id: 'sql', title: 'SQL fundamentals',
    prompt: 'Orders (customer_id, amount) are (1, 8), (1, 12), and (2, 20). Customers contains IDs 1, 2, and 3. Give counts or totals in the order requested.', questions: [
      { id: 'sql-filter', topics: ['sql/sql', 'database/sql', 'databases/sql'],
        prompt: 'WHERE amount > 10 selects how many rows? Across all orders, how many rows get the label “high” if CASE labels amounts of 20 or more as “high” and all others as “regular”?', answer: '2 1', reduces: true },
      { id: 'sql-join', topics: ['sql/join', 'databases/joins'],
        prompt: 'How many rows does a Customer-to-Order INNER JOIN return? How many does a LEFT JOIN return? Join on customer ID.', answer: '3 4' },
      { id: 'sql-group', topics: ['sql/group-by'],
        prompt: 'Group orders by customer_id and sum amount. Enter the totals for customers 1 and 2, in order.', answer: '20 20' },
    ] },
  { id: 'rest', title: 'REST APIs and errors', prompt: 'Assume a JSON resource lookup endpoint with a documented contract.', questions: [
    { id: 'rest-read', topics: ['apis/http', 'apis/rest-api'], prompt: 'What HTTP method reads an existing resource? What success status code returns its JSON body? Enter method and status.', answer: 'get 200', reduces: true },
    { id: 'rest-errors', topics: ['apis/error-handling', 'integration/error-handling'], prompt: 'Enter the usual status for a malformed request, then for a valid request for a resource that does not exist.', answer: '400 404' },
  ] },
  { id: 'data', title: 'Data cleaning and validation', prompt: 'The quantity column accepts only whole numbers of at least 1.', questions: [
    { id: 'data-validation', topics: ['cleaning/data-validation', 'quality/data-validation'],
      prompt: 'For the values missing, 0, 2, and 1.5, enter how many pass validation and how many need review.', answer: '1 3', reduces: true },
    { id: 'data-missing', topics: ['prep/missing-values', 'cleaning/missing-values'],
      prompt: 'Quantities are 2, missing, 6. What is the mean across recorded values? What would it be if missing were incorrectly filled with 1?', answer: '4 3', reduces: true },
  ] },
  { id: 'ml', title: 'Model evaluation', prompt: 'A classifier is evaluated on a held-out set.', questions: [
    { id: 'ml-metrics', topics: ['evaluation/evaluation-metrics'],
      prompt: 'Out of 20 cases, 16 are classified correctly. Four cases are actually positive and three of those are predicted positive. Enter accuracy and positive recall in whole percentages.', answer: '80 75', reduces: true },
  ] },
  { id: 'rag', title: 'Generative AI and retrieval', prompt: 'An assistant answers by retrieving passages from documents.', questions: [
    { id: 'rag-retrieval', topics: ['retrieval/embeddings'],
      prompt: 'Passages A, B and C have similarity scores 0.7, 0.2 and 0.9. Enter the two retrieved passage letters in rank order (higher score is better).', answer: 'c a', reduces: true },
    { id: 'rag-grounding', topics: ['rag/source-citations', 'eval/groundedness'],
      prompt: 'The only retrieved passages cover refunds and cancellations. A user asks for the shipping deadline. Type “answer” if the evidence is sufficient, or “abstain” if it is insufficient.', answer: 'abstain' },
  ] },
  { id: 'testing', title: 'Software testing foundations', prompt: 'A validator accepts integers from 1 through 5 inclusive.', questions: [
    { id: 'testing-boundaries', topics: ['testing/unit-tests', 'test-design/test-cases'],
      prompt: 'Count valid values in 0, 1, 5, 6. Then enter how many of the four values should be rejected.', answer: '2 2', reduces: true },
  ] },
  { id: 'git', title: 'Git foundations', prompt: 'You are working with tracked files in a local Git repository.', questions: [
    { id: 'git-flow', topics: ['git/git'],
      prompt: 'Enter the Git subcommand that stages a changed file, followed by the subcommand that records the staged changes. Omit the git prefix.', answer: 'add commit', reduces: true },
  ] },
]

const questions = new Map(cards.flatMap(card => card.questions.map(question => [question.id, question])))
const normalizeAnswer = value => String(value ?? '').trim().toLowerCase().split(/[\s,]+/).join(' ')

export function selectAssessmentCards(plan, curriculum, technologies) {
  const byId = new Map(plan.competencies.map(topic => [topic.id, topic]))
  const prerequisites = new Set(curriculum.flatMap(stage => stage.prerequisites ?? []))
  return cards.map(card => {
    const eligible = card.questions.flatMap(question => {
      const topic = question.topics.map(id => byId.get(id)).find(item => item?.action === 'learn')
      return topic ? [{ ...question, topicId: topic.id, topicTitle: topic.title, hours: topic.hours,
        priority: prerequisites.has(topic.id.split('/')[0]) ? 1 : 0 }] : []
    })
    const value = eligible.filter(question => question.reduces)
      .reduce((sum, question) => sum + Math.floor(question.hours / 2) + question.priority, 0)
    const familiarStack = card.id === 'sql' && (technologies?.MySQL || technologies?.PostgreSQL)
    return { ...card, questions: eligible, value: value && value + (familiarStack ? 2 : 0) }
  }).filter(card => card.value > 0).sort((a, b) => b.value - a.value).slice(0, 2)
}

export function resolveAssessment(topic, recommended, decision) {
  if (decision.kind === 'restore') return { action: 'learn', note: 'Student requested the authored learning.' }
  if (decision.kind === 'completion') {
    const prior = decision.assessment?.kind === 'quiz' ? resolveAssessment(topic, recommended, decision.assessment) : null
    const reported = 'Practical completion reported by the student. The exercise was not independently checked.'
    return { action: prior?.action ?? recommended, note: prior?.note ? `${prior.note} ${reported}` : reported }
  }
  const question = questions.get(decision.questionId)
  if (decision.kind !== 'quiz' || !question?.topics.includes(topic.id)) return { action: recommended }
  const answer = normalizeAnswer(decision.answer)
  const report = decision.familiarity === 'familiar' ? 'Student reports prior use. ' : ''
  if (!answer) return { action: recommended, note: report.trim() || undefined }
  if (answer !== question.answer) return { action: 'learn', note: report + 'Short assessment answer did not pass. Keep the full learning task.' }
  if (question.reduces && recommended === 'learn') {
    return { action: 'practice', note: report + 'Short assessment passed. Practice the remaining parts of this competency.' }
  }
  return { action: recommended, note: report + 'Short assessment passed. Keep the practical work for this competency.' }
}
