import { useState } from 'react'
import { statusLabel } from './skillRoadmap.js'
import { preparationFor, remainingPreparation } from './rolePreparation.js'

const agentStages = [
  { name: 'Python Programming', sources: ['apis'], skills: ['python'],
    project: 'Build a Python command-line tool that reads room bookings from JSON and flags overlapping times.' },
  { name: 'Backend Development', sources: ['apis'], omit: ['python'],
    project: 'Turn the booking checker into a FastAPI endpoint that validates requests and returns a useful error for invalid dates.' },
  { name: 'Generative AI and LLMs', sources: ['llm'],
    project: 'Build a study-note summarizer and compare two prompts on three notes, including one long enough to require chunking.' },
  { name: 'Tool Calling', sources: ['tools'],
    project: 'Connect an assistant to a room-availability lookup and validate the arguments before every call.' },
  { name: 'AI Agents and Orchestration', sources: ['workflow', 'state'],
    project: 'Build a booking workflow that checks availability, saves progress, and waits for approval before recording a request.' },
  { name: 'RAG', sources: ['rag'], specialization: true,
    project: 'Build a handbook Q&A demo that cites its sources and abstains when the handbook lacks an answer.' },
  { name: 'Testing and Deployment', sources: ['eval', 'deployment'],
    project: 'Containerize the booking assistant and verify successful requests, recovery after a timeout, and service health.' },
]

const appliedAiStages = [
  { name: 'Python Programming', sources: ['python'],
    project: 'Build a Python script that reads sample support tickets and reports which records are missing required fields.' },
  { name: 'APIs and JSON', sources: ['apis'], omit: ['error-handling'],
    project: 'Build a FastAPI endpoint that accepts a support ticket as JSON and returns a ticket ID and status.' },
  { name: 'Generative AI and LLMs', sources: ['llm'],
    project: 'Compare two prompts for summarizing support tickets. Include a long ticket and record where the summaries lose context.' },
  { name: 'AI Feature Integration', sources: ['integration'],
    project: 'Add a draft-reply feature to the ticket app. Validate the model response, handle timeouts, and let staff edit the draft.' },
  { name: 'AI Evaluation and Testing', sources: ['evaluation'],
    project: 'Build a regression set of ten synthetic tickets with a reply checklist. Compare two prompt versions for accuracy and tone.' },
  { name: 'Deployment and Monitoring', sources: ['delivery'],
    project: 'Deploy the reply service locally and log request latency and failures. Demonstrate success and simulate a model outage.' },
]

const ragStages = [
  { name: 'Python Programming', sources: ['python'],
    project: 'Build a Python command-line tool that reads a public handbook and reports unreadable files without stopping the import.' },
  { name: 'Generative AI and LLMs', sources: ['llm'],
    project: 'Compare two prompts for summarizing handbook sections and test how each behaves when the input exceeds the model’s context limit.' },
  { name: 'Document Ingestion and Chunking', sources: ['ingestion'],
    project: 'Split a public handbook into searchable chunks and verify that each chunk links back to its original section.' },
  { name: 'Embeddings and Vector Search', sources: ['retrieval'],
    project: 'Index the handbook chunks in a local vector store and check whether the correct passage appears in the top three results for five questions.' },
  { name: 'RAG and Citations', sources: ['rag'],
    project: 'Build a handbook Q&A demo that cites the retrieved passage for each answer and abstains when the source lacks an answer.' },
  { name: 'Retrieval and Answer Evaluation', sources: ['eval'],
    project: 'Use a held-out set of handbook questions to measure retrieval recall separately from answer grounding and explain one failure of each kind.' },
]

const roleStages = {
  'ai-ml:agents': agentStages,
  'ai-ml:applied-ai': appliedAiStages,
  'ai-ml:rag': ragStages,
}

export function usesCompactRoadmap(role) {
  return Object.hasOwn(roleStages, role)
}

export default function CompactRoadmap({ profile, result }) {
  const curriculum = result?.roadmap ?? profile.roadmap ?? []
  const byId = new Map(curriculum.map(stage => [stage.id, stage.skills]))
  const groups = roleStages[profile.id].map(stage => ({
    ...stage,
    topics: stage.sources.flatMap(id => (byId.get(id) ?? []).map(skill => ({ ...skill, source: id })))
      .filter(skill => stage.skills ? stage.skills.includes(skill.id) : !stage.omit?.includes(skill.id)),
  }))
  const next = result && groups.find(stage =>
    !stage.specialization && stage.topics.some(skill => skill.status !== 'applied'))
  const [open, setOpen] = useState(next?.name ?? groups[0].name)
  const learning = result && remainingPreparation(profile.id, curriculum, result.learning)
  const [title, , brief, acceptance] = preparationFor(profile.id, curriculum).final

  return <>
    <section className="match-roadmap compact-roadmap">
      <h3>Learning roadmap</h3>
      <p className="muted small">Curated preparation for {profile.label}</p>
      {learning && <p>{learning.hours} h remaining for essential work and the portfolio · {learning.weeks} weeks at 12 h/week.
        {learning.shortfall > 0 && ` ${learning.shortfall} h beyond week 16.`}</p>}
      <ol>
        {groups.map((stage, index) => {
          const complete = result && stage.topics.length > 0 && stage.topics.every(skill => skill.status === 'applied')
          const expanded = open === stage.name
          return <li key={stage.name} className={complete ? 'stage-applied' : undefined}>
            <span className="road-marker" aria-hidden="true">{complete ? '✓' : index + 1}</span>
            <button className="stage-toggle" type="button" aria-expanded={expanded}
              aria-controls={'compact-stage-' + index} onClick={() => setOpen(expanded ? null : stage.name)}>
              {stage.name}
              {stage.specialization && <small>Recommended specialization</small>}
              {next === stage && <small>Start here</small>}
            </button>
            <div id={'compact-stage-' + index} className="stage-info" hidden={!expanded}>
              <ul>
                {stage.topics.map(skill => <li key={skill.id}>
                  {skill.label}
                  {result && <span className={'skill-state ' + skill.status}>
                    {result.learning?.diagnostics?.[skill.source + '/' + skill.id] ? 'Focused diagnostic' : statusLabel[skill.status]}
                  </span>}
                </li>)}
              </ul>
              <p><b>Practice project</b> · {stage.project}</p>
            </div>
          </li>
        })}
      </ol>
    </section>
    <section className="compact-projects">
      <h3>Recommended projects</h3>
      <details className="match-sources">
        <summary>{title}</summary>
        <p>{brief}</p>
        <p><b>Ready to share when</b> · {acceptance}</p>
      </details>
    </section>
  </>
}
