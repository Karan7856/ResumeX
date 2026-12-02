"""Learning diagnostics from résumé evidence, independent of scored criteria."""

import re


# Each pattern must describe a practical activity. These checks offer a
# diagnostic for nearby competencies without treating them as demonstrated.
ANALYST_DIAGNOSTICS = (
    (
        r"\b(?:preprocessed|cleaned|prepared)\s+(?:(?:[\d,]+\+?|over|more than|loan|transaction)\s+){0,5}"
        r"(?:datasets?|records?|data|rows?)\b|"
        r"\b(?:performed|conducted|implemented|completed|automated|used)\b[^.;]{0,100}"
        r"\b(?:data cleaning|data preprocessing|dataset preprocessing)\b",
        ("cleaning/data-validation", "cleaning/missing-values", "cleaning/deduplication"),
    ),
    (
        r"\b(?:analy[sz]ed|compared|identified|tracked|evaluated)\b[^.;]{0,85}"
        r"(?:\b(?:temporal|regional|monthly|quarterly|year.over.year)\b[^.;]{0,35}\btrends?\b"
        r"|\btrends?\b[^.;]{0,45}\b(?:regions?|time|months?|quarters?)\b)",
        ("analysis/trend-analysis", "analysis/kpi"),
    ),
    (
        r"\b(?:built|created|designed|developed|implemented)\s+[^.;]{0,60}\bpower\s*bi\b"
        r"[^.;]{0,35}\b(?:dashboard|report)s?\b",
        ("dashboards/dashboards",),
    ),
)
ANALYST_VISUALIZATION = re.compile(
    r"\b(?:built|created|developed|designed|produced)\s+[^.;]{0,50}\b(?:visuali[sz]ations?|charts?)\b"
    r"[^.;]{0,75}\b(?:retail|sales|business|customer|analytics|analysis|reporting)\b", re.I
)

INTERACTIVE_DASHBOARD = re.compile(r"\b(?:interactive|slicers?|drill.through)\b", re.I)
LIST_OR_EXPOSURE = re.compile(
    r"^\s*(?:technical\s+)?(?:skills|tools|technologies)\s*:|"
    r"\b(?:watched|studied|observed|planning|plans?|would|could|never|not|didn.t|haven.t)\b|"
    r"\b(?:my|our) (?:colleague|teammate|instructor)\b",
    re.I,
)

# These relationships attach to competencies wherever they appear in a plan.
# A match only supports a diagnostic. It never changes the scoring evidence.
TRANSFER_CHECKS = (
    (r"Python", (
        "python/python", "python/functions", "python/exception-handling", "apis/python",
    )),
    (r"REST(?:ful)? (?:APIs?|endpoints?)|CRUD endpoints?|HTTP endpoints?", (
        "apis/http", "apis/rest-api", "apis/json", "api/status-codes",
        "integration/response-validation",
    )),
    (r"(?:text|word|sentence|document) embeddings?|word2vec|sentence.transformers?", (
        "retrieval/embeddings",
    )),
    (r"(?:held.out|unseen) (?:reviews|data|examples|test set)|cross.validation|precision and recall|F1.score", (
        "eval/experiment-baseline", "evaluation/prompt-regression-tests",
    )),
    (r"data cleaning|data preprocessing|duplicate rows|null values|missing values", (
        "prep/data-cleaning", "prep/missing-values", "prep/duplicate-records",
        "cleaning/data-validation", "cleaning/missing-values", "cleaning/deduplication",
        "quality/data-validation", "quality/null-checks",
    )),
)
TRANSFER_EXCLUSIONS = re.compile(
    r"^\s*(?:example|sample answer|job description|assignment prompt|requirements)\s*:|"
    r"\b(?:followed|copied|read about|currently learning|familiar with|planned|tutorial walkthrough)\b",
    re.I,
)
# Technical project summaries can name the implementation language after
# the artifact instead of putting a work verb immediately before the tool.
PYTHON_PROJECT = re.compile(
    r"\bPython was the (?:primary )?implementation language for\s+"
    r"(?:my |our |the |a )?(?:[\w-]+\s+){0,5}"
    r"(?:classifier|model|pipeline|service|application|script)\b",
    re.I,
)

# Stack labels commonly follow project bullets in PDF text. Keep the stack
# attached to the preceding block and never turn it into scoring evidence.
PROJECT_STACK = re.compile(r"^\s*(?:tools\s*(?:&|and)\s*technologies|tech(?:nology)?\s+(?:used|stack))\s*:\s*(.+)$", re.I)
SECTION_BREAK = re.compile(
    r"^\s*(?:technical skills|skills|projects|training|education|certificates?|certifications?|"
    r"work experience|internships?|achievements|activities)\s*:?\s*$", re.I,
)
PROJECT_ACTION = re.compile(
    r"^(?:[^\w\s]\s*)?(?:I\s+)?(?:built|developed|implemented|integrated|trained|"
    r"validated|evaluated|analy[sz]ed|preprocessed|designed|wrote|performed)\s+\S+", re.I,
)
PROJECT_TRANSFERS = (
    (r"\bPython\b", r"\b(?:classifier|model|system|application|service|pipeline|script|dataset)\b",
     TRANSFER_CHECKS[0][1]),
    (r"\b(?:FastAPI|Flask|Django|Express|Spring Boot)\b", r"\b(?:API|backend|endpoint|structured|requests?)\b",
     TRANSFER_CHECKS[1][1]),
    (r"\b(?:Groq|OpenAI|Gemini|Anthropic|LLM API)\b", r"\b(?:LLM|language model)\b",
     ("llm/llm-api", "integration/model-api")),
    (r"\bPydantic\b", r"\b(?:API|backend|structured|schema|validat\w+)\b",
     ("python/exception-handling", "backend/request-validation", "apis/response-validation")),
    (r"\b(?:pypdf|PyMuPDF|pdfplumber)\b", r"\b(?:extraction|extract\w+|pars\w+)\b",
     ("ingestion/document-parsing",)),
)

EVALUATION_WORK = re.compile(
    r"\b(?:evaluated|compared|benchmarked|measured|trained|integrated|computed|plotted|analy[sz]ed)\b"
    r"[^.;]{0,160}\b(?:confusion matr(?:ix|ices)|classification metrics|error analysis|"
    r"model performance|held.out (?:data|examples|samples)|evaluation metrics|"
    r"(?:models?|classifiers?)\b[^.;]{0,100}\b(?:accuracy|using|against|baseline))\b", re.I,
)
PROJECT_DOMAINS = (
    ("finance", re.compile(r"\b(?:loan (?:approval|prediction|records?|dataset)|banking|credit risk)\b", re.I)),
    ("retail", re.compile(r"\b(?:retail sales|retail transactions|inventory data|order fulfillment)\b", re.I)),
)


def project_blocks(text):
    """Return actual implementation bullets paired with their trailing stack."""
    blocks = []
    lines = []
    for line in text.splitlines():
        stack = PROJECT_STACK.match(line)
        if stack:
            actions = [item for item in lines if PROJECT_ACTION.match(item)
                       and not LIST_OR_EXPOSURE.search(item) and not TRANSFER_EXCLUSIONS.search(item)]
            if actions:
                blocks.append((actions, stack[1]))
        if stack or SECTION_BREAK.match(line) or re.search(r"\|\s*(?:GitHub|Link|Live)\b", line, re.I):
            lines.clear()
        elif line.strip():
            stripped = line.strip()
            if lines and PROJECT_ACTION.match(lines[-1]) and not PROJECT_ACTION.match(stripped):
                if stripped[0].islower() or stripped[0].isdigit():
                    lines[-1] += " " + stripped
                    continue
            lines.append(stripped)
            lines = lines[-20:]
    return blocks


# Use a role-specific artifact before suggesting that students reuse a project.
# The matcher also requires practical action near the artifact, as it does for skills.
ROLE_ARTIFACTS = {
    "full-stack": r"full.stack (?:app|application|portal)|web (?:app|application|portal)",
    "backend": r"backend (?:app|application|service)|rest(?:ful)? api|api service",
    "frontend": r"web interface|react (?:app|application)|responsive (?:web )?(?:site|interface)",
    "sales": r"sales campaign|sales pipeline|outreach campaign",
    "qa": r"automated test suite|regression suite|test automation (?:suite|framework)",
    "data-scientist": r"predictive model|forecasting model|classification model",
    "data-analyst": r"(?:power\s*bi|tableau) (?:dashboard|report)|reporting dashboard",
    "data-engineer": r"etl pipeline|data pipeline|data warehouse",
    "cloud-devops": r"deployment pipeline|ci/cd pipeline|containerized service",
    "ai-ml:applied-ai": r"llm.powered (?:app|application|feature)|ai.powered (?:app|application|feature)",
    "ai-ml:rag": r"(?:rag|retrieval.augmented generation) (?:pipeline|workflow|system|application)",
    "ai-ml:agents": r"agent (?:workflow|assistant)|tool.calling assistant",
    "ai-ml:nlp": r"text classifier|sentiment classifier|entity extraction (?:model|pipeline)",
    "ai-ml:voice": r"voice assistant|transcription (?:system|pipeline)|speech recognition (?:model|system)",
    "ai-ml:vision": r"object detector|image classifier|computer vision pipeline",
    "ai-ml:ml": r"(?:machine learning|forecasting|classification) model",
    "ai-ml:mlops": r"model deployment pipeline|model registry|model monitoring service",
}

# A recognized artifact may suggest a check in an adjacent stage. Match only
# the named target competency, and retain its regular learning fallback.
PROJECT_RELATIONSHIPS = {
    "full-stack": ("apis/http", "apis/json"),
    "sales": ("prospecting/lead-qualification", "outreach/follow-up"),
    "backend": ("apis/rest-api", "apis/json"),
    "qa": ("regression/regression-testing", "regression/test-suites"),
    "data-scientist": ("prep/data-cleaning", "modeling/feature-engineering"),
    "data-analyst": ("dashboards/dashboards",),
    "data-engineer": ("pipelines/etl", "pipelines/data-ingestion"),
    "cloud-devops": ("cicd/ci-cd",),
    "frontend": ("frameworks/components", "javascript/dom-events"),
    "ai-ml:applied-ai": ("llm/llm-api", "integration/model-api"),
    "ai-ml:rag": ("rag/retrieval-augmented-generation",),
    "ai-ml:agents": ("workflow/agent-planning", "workflow/tool-orchestration"),
    "ai-ml:nlp": ("tasks/text-classification", "tasks/labeled-data"),
    "ai-ml:voice": ("asr/speech-recognition",),
    "ai-ml:vision": ("image-processing/opencv",),
    "ai-ml:ml": ("features/feature-engineering", "training/model-training"),
    "ai-ml:mlops": ("delivery/deployment-pipeline",),
}

# Applied evidence for a parent can motivate adjacent checks. Keep sensitive or
# independent capabilities such as advanced SQL, auth and deployment separate.
PARENT_SUBSKILLS = {
    "python": ("python", "functions", "exception-handling"),
    "text": ("tokenization", "text-normalization"),
    "adaptation": ("held-out-evaluation",),
    "web": ("html", "css"),
    "frontend": ("react", "component-state"),
    "frameworks": ("react", "components"),
    "test-design": ("test-cases", "boundary-value-analysis"),
    "regression": ("regression-testing", "test-suites"),
    "testing": ("unit-tests",),
    "prep": ("data-cleaning", "missing-values", "duplicate-records"),
    "cleaning": ("data-validation", "missing-values", "deduplication"),
    "analysis": ("kpi", "trend-analysis"),
    "pipelines": ("etl", "data-ingestion"),
    "containers": ("docker", "container-images"),
    "pitching": ("product-demos", "negotiation"),
    "integration": ("model-api", "response-validation"),
    "ingestion": ("document-chunking", "source-metadata"),
    "workflow": ("agent-planning", "tool-orchestration"),
    "tasks": ("text-classification", "labeled-data"),
    "training": ("model-training", "baseline-model"),
    "evaluation": ("cross-validation", "evaluation-metrics"),
    "lifecycle": ("experiment-tracking", "model-versioning"),
}


def learning_context(role_id, stages, criteria, clauses, match_evidence, text=""):
    topics = {
        f"{stage['id']}/{skill['id']}": skill
        for stage in stages for skill in stage["skills"]
    }
    diagnostics = {}
    project = None
    if role_id == "ai-ml:rag":
        topics["ingestion/document-parsing"] = {"status": "missing"}
        topics["eval/experiment-baseline"] = {"status": "missing"}
    practical = [clause for clause in clauses if not LIST_OR_EXPOSURE.search(clause)]

    def suggest(topic_ids, evidence, reason):
        for topic_id in topic_ids:
            if topic_id in topics and topics[topic_id]["status"] != "applied":
                diagnostics.setdefault(topic_id, {"evidence": evidence[:240], "reason": reason})

    if role_id == "data-analyst":
        for pattern, topic_ids in ANALYST_DIAGNOSTICS:
            snippet = next((clause for clause in practical if re.search(pattern, clause, re.I)), None)
            if snippet:
                suggest(topic_ids, snippet, "Related project work warrants a diagnostic.")
            if snippet and topic_ids == ("dashboards/dashboards",):
                project = {"kind": "dashboard", "evidence": snippet[:240]}
                if INTERACTIVE_DASHBOARD.search(snippet):
                    suggest(("dashboards/filters",), snippet, "An interactive report warrants a filter diagnostic.")
        visualization = next((clause for clause in practical if ANALYST_VISUALIZATION.search(clause)), None)
        if visualization:
            suggest(("dashboards/dashboards",), visualization, "Applied visualization warrants a reporting design check.")
            if project is None:
                project = {"kind": "analysis", "evidence": visualization[:240]}
        status, database = match_evidence(re.compile(r"\b(?:MySQL|PostgreSQL)\b", re.I), clauses)
        if status != "missing":
            suggest(("sql/sql",), database, "Relational database evidence supports checking SQL basics.")
    elif role_id == "ai-ml:rag":
        for pattern, topic_id in [
            (r"\b(?:llm (?:api|endpoint)|model endpoint|language model api)s?\b", "llm/llm-api"),
            (r"\brag (?:pipeline|workflow|system|application)s?\b", "rag/retrieval-augmented-generation"),
        ]:
            status, snippet = match_evidence(re.compile(pattern, re.I), practical)
            if status == "applied":
                suggest((topic_id,), snippet, "Related implementation warrants a diagnostic.")
                if topic_id.startswith("rag/"):
                    project = {"kind": "rag", "evidence": snippet}

    artifact = ROLE_ARTIFACTS[role_id]
    artifact_status, artifact_evidence = match_evidence(
        re.compile(rf"(?<!\w)(?:{artifact})(?!\w)", re.I), practical)
    if artifact_status == "applied":
        suggest(PROJECT_RELATIONSHIPS.get(role_id, ()), artifact_evidence,
                "A related project warrants a check of this competency.")
        if project is None:
            kind = {"data-analyst": "dashboard", "ai-ml:rag": "rag"}.get(role_id, "role")
            project = {"kind": kind, "evidence": artifact_evidence}

    # Prefer direct topic evidence as an anchor when a broad criterion's
    # vocabulary misses a relevant competency. Candidates still must do checks.
    by_criterion = {row["id"]: row for row in criteria}
    for stage in stages:
        parent = by_criterion.get(stage["criterion_id"])
        anchor = parent if parent and parent["status"] == "applied" else next(
            (skill for skill in stage["skills"] if skill["status"] == "applied"
             and not LIST_OR_EXPOSURE.search(skill["evidence"])), None)
        if anchor and not LIST_OR_EXPOSURE.search(anchor["evidence"]):
            targets = PARENT_SUBSKILLS.get(stage["id"], (stage["skills"][0]["id"],))
            suggest(tuple(f"{stage['id']}/{target}" for target in targets), anchor["evidence"],
                    "Practical evidence in this skill group supports a related check.")

    transferable = [clause for clause in practical if not TRANSFER_EXCLUSIONS.search(clause)]
    for vocabulary, targets in TRANSFER_CHECKS:
        applicable = topics.keys() & set(targets)
        if not applicable:
            continue
        status, snippet = match_evidence(re.compile(rf"(?<!\w)(?:{vocabulary})(?!\w)", re.I), transferable)
        if vocabulary == "Python" and status != "applied":
            snippet = next((clause for clause in transferable if PYTHON_PROJECT.search(clause)), None)
            if snippet:
                status = "applied"
        if status == "applied":
            suggest(applicable, snippet, "Transferable practical experience supports a focused check of this skill.")
    blocks = project_blocks(text)
    project_actions = [action for actions, _ in blocks for action in actions]
    evaluation = next((action for action in (*project_actions, *transferable)
                       if EVALUATION_WORK.search(action)), None)
    if evaluation:
        suggest(("eval/experiment-baseline", "evaluation/prompt-regression-tests",
                 "evaluation/evaluation-metrics"), evaluation,
                "Practical evaluation supports checking experimental baselines and error analysis.")
    for actions, stack in blocks:
        activity = " ".join(actions)
        for tools, evidence_pattern, targets in PROJECT_TRANSFERS:
            evidence = next((action for action in actions if re.search(evidence_pattern, action, re.I)), None)
            if evidence and re.search(tools, stack, re.I):
                suggest(targets, f"Project stack: {stack[:100]}. {evidence}",
                        "Related implementation and its project stack support a focused check.")
        if re.search(r"\bembedding layers?\b", activity, re.I):
            suggest(("retrieval/embeddings",), next(action for action in actions
                    if re.search(r"\bembedding layers?\b", action, re.I)),
                    "Model embeddings support checking similarity concepts.")
        llm_work = next((action for action in actions if re.search(
            r"\b(?:integrated|implemented|built|developed)\b.{0,55}\b(?:LLM|language model|AI.powered)\b", action, re.I)), None)
        if (role_id == "ai-ml:rag" and project is None and llm_work
                and re.search(r"\b(?:LLM API|Groq|OpenAI|Gemini|Anthropic)\b", stack, re.I)):
            project = {"kind": "llm-app", "evidence": llm_work[:240]}
    context = {"diagnostics": diagnostics, "project": project}
    if project is None:
        domain = next((name for name, pattern in PROJECT_DOMAINS
                       if any(PROJECT_ACTION.match(action) and pattern.search(action)
                              for action in (*project_actions, *transferable))), None)
        if domain:
            context["project_domain"] = domain
    # Some skill names contain a verb, such as "automated test suite".
    # Keep scoring intact and treat an explicit inventory as mention-only.
    listed_only = [key for key, skill in topics.items() if skill["status"] == "applied"
                   and LIST_OR_EXPOSURE.search(skill["evidence"])]
    if listed_only:
        context["listed_only"] = listed_only
    return context
