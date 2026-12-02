import { competencyResource } from './competencyPractice.js'

export const verifiedOn = '29 November 2026'
export const industry = [
  ['Quantrolab · AI/ML Intern (India)', 'https://quantrolab.com/jobs/ai-ml-intern.html',
    'Python, chunking, retrieval, prompt structure and evaluation.'],
  ['TASI India · AI/ML Developer Intern', 'https://tasi-india.in/media/aboutus/Careers%20Page/AI-%20ML%20Developer%20Intern_TASI%20India%20JD.pdf',
    'Python development and testing, document extraction, embeddings and RAG workflows.'],
]
const python = ['Python tutorial', 'https://docs.python.org/3/tutorial/']
const prompts = ['OpenAI prompt engineering guide', 'https://developers.openai.com/api/docs/guides/prompt-engineering']
const chroma = ['Chroma documentation', 'https://docs.trychroma.com/docs/overview/introduction']
const embeddings = ['Sentence Transformers · Semantic textual similarity', 'https://www.sbert.net/docs/sentence_transformer/usage/semantic_textual_similarity.html']
const evaluation = ['Microsoft Learn · RAG evaluation', 'https://learn.microsoft.com/en-us/azure/databricks/agents/tutorials/ai-cookbook/fundamentals-evaluation-monitoring-rag']
const topic = (id, title, hours, basis, resource, check) => ({ id, title, hours, basis, resource, check })
const assignment = (title, hours, check, rag, llmApp) => ({ title, hours, check, reuse: { rag, 'llm-app': llmApp } })

// Begin with the existing competency IDs so résumé evidence remains attributable.
export const ragModules = [
  { phase: 'Python', topics: [
    topic('python/python', 'Python basics and file reading', 10, 'Industry · Python development', python, 'Read three text files and count the records correctly.'),
    topic('python/functions', 'Functions and reusable modules', 6, 'Prerequisite · Reusable import and search code', python, 'Extract a function and test it with two inputs.'),
    topic('python/exception-handling', 'Exceptions and input validation', 6, 'Prerequisite · Reliable document processing', python, 'Handle an unreadable file and continue importing.'),
  ] },
  { phase: 'LLM fundamentals', topics: [
    topic('llm/llm-api', 'One LLM API and JSON responses', 8, 'Industry · LLM applications', competencyResource('llm', 'llm-api'), 'Make one request and handle an invalid response.'),
    topic('llm/prompt-design', 'Prompt instructions and examples', 8, 'Industry · Prompt structure', prompts, 'Compare two prompts on three handbook questions.'),
    topic('llm/context-window', 'Context limits and token budgets', 6, 'Prerequisite · Fit retrieved passages into prompts', prompts, 'Record what happens when a prompt exceeds its budget.'),
  ], assignment: assignment('Start the handbook Q&A project', 4, 'Save a runnable handbook reader and summarizer. Keep this repository for the later stages.',
    { title: 'Improve parsing in your existing RAG project', hours: 4, check: 'Use your existing repository to handle a new document sample and compare two summaries.' },
    { title: 'Add a document reader to your existing LLM application', hours: 4, check: 'Use a public or synthetic document to extend the existing workflow. Check one failed read and compare two summaries.' }) },
  { phase: 'Document ingestion', topics: [
    topic('ingestion/document-parsing', 'Document parsing', 4, 'Industry · Document extraction', competencyResource('ingestion', 'document-parsing'), 'Extract text from a PDF and handle one unreadable or empty page.'),
    topic('ingestion/document-chunking', 'Document chunking', 6, 'Industry · Chunking', competencyResource('ingestion', 'document-chunking'), 'Compare two chunk sizes on the same section.'),
    topic('ingestion/source-metadata', 'Source metadata and document IDs', 6, 'Prerequisite · Traceable citations', competencyResource('ingestion', 'document-chunking'), 'Save the document ID, page and section with each chunk before indexing. Trace three chunks back to their source.'),
  ] },
  { phase: 'Embeddings and vector search', topics: [
    topic('retrieval/embeddings', 'Embeddings and similarity', 10, 'Industry · Embeddings', embeddings, 'Compare similarities for related and unrelated passages before storing them in the search index.'),
    topic('retrieval/vector-search', 'Vector search with local Chroma', 12, 'Industry · Retrieval. Chroma is the practice tool.', chroma, 'Retrieve the correct section in the top three for representative queries.'),
  ], assignment: assignment('Add a searchable index to the handbook project', 6, 'Index the same handbook and save five retrieval examples in the project repository.',
    { title: 'Improve retrieval in your existing RAG project', hours: 6, check: 'Index the new sample and save five retrieval examples, including one failure case.' },
    { title: 'Add semantic retrieval to the existing application', hours: 6, check: 'Index the document sample and retrieve passages for five queries, including one failure case.' }) },
  { phase: 'RAG and citations', topics: [
    topic('rag/retrieval-augmented-generation', 'Retrieval-to-answer pipeline', 14, 'Industry · RAG implementation', evaluation, 'Run a question through retrieval and answer generation end to end.'),
    topic('rag/source-citations', 'Citations and abstention', 8, 'Prerequisite · Demonstrable grounding', evaluation, 'Cite the source for supported questions and abstain on two unsupported ones.'),
  ] },
  { phase: 'Evaluation', topics: [
    topic('eval/experiment-baseline', 'Evaluation baselines and error analysis', 2, 'Prerequisite · Experimental comparison', evaluation, 'Compare two outputs on the same held-out cases and classify one observed error.'),
    topic('eval/retrieval-relevance', 'Retrieval recall on held-out questions', 6, 'Industry · Evaluation', evaluation, 'Report recall@3 against hand-labeled source sections.'),
    topic('eval/groundedness', 'Answer grounding and error analysis', 8, 'Industry · Evaluation', evaluation, 'Score answer support and explain a retrieval error and a generation error.'),
  ], assignment: assignment('Benchmark the handbook Q&A pipeline', 6, 'Save a baseline metric table and one measured improvement in the project repository.',
    { title: 'Benchmark your existing RAG project', hours: 6, check: 'Save a baseline from your existing pipeline and measure one change against the same questions.' },
    { title: 'Evaluate the application with and without retrieval', hours: 6, check: 'Compare both versions on the same questions and record retrieval recall and unsupported answers.' }) },
  { phase: 'Portfolio and interview preparation',
    assignment: assignment('Publish the cited handbook Q&A portfolio project', 8, 'Expose question answering through one route in your existing stack. Test valid and invalid requests, verify a clean deployment, and publish the saved metrics, limitations and demo.',
      { title: 'Polish your existing RAG portfolio project', hours: 8, check: 'Add a reproducible setup, citation tests, evaluation results and a short failure analysis.' },
      { title: 'Publish the RAG extension to your existing LLM application', hours: 8, check: 'Demo ingestion, retrieval and cited answers. Publish evaluation results and limitations using public or synthetic examples.' }) },
  { phase: 'Portfolio and interview preparation',
    assignment: assignment('Revise and rehearse a role-specific interview', 10, 'Explain chunk-size trade-offs, debug a missing citation, and do a timed Python exercise and project walkthrough.') },
]

export const exclusions = [
  'Fine-tuning, multi-agent orchestration and advanced reranking · outside the core placement path.',
  'Additional vector stores, LLM providers and cloud platforms · one stack is enough for this project.',
]

export const ragPreparation = {
  modules: ragModules, exclusions, industry, verifiedOn,
  portfolio: 'Build cited handbook Q&A using Python, one LLM API and local Chroma. Include a reproducible setup, held-out results and a short demo.',
  interview: 'Explain chunk size and recall trade-offs, debug a missing citation, and walk through the demo. Practice a timed Python data-processing exercise.',
}
