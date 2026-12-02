"""Declarative shadow evidence rules for the competency coverage families."""

from dataclasses import dataclass
from functools import cached_property
import re

ACTIVITY_EQUIVALENTS = {
    "built": ("engineered", "constructed"),
    "designed": ("architected",),
    "implemented": ("enabled", "orchestrated", "streamed", "cached"),
    "generated": ("produced",),
    "used": ("leveraged",),
}
EQUIVALENT_VERBS = "|".join(verb for aliases in ACTIVITY_EQUIVALENTS.values() for verb in aliases)
_ACTION_NORMALIZATION = {alias: verb for verb, aliases in ACTIVITY_EQUIVALENTS.items() for alias in aliases}


def action_view(text):
    """Match action families without changing the source text cited as evidence."""
    text = re.sub(rf"\b(?:{EQUIVALENT_VERBS})\b",
                  lambda match: _ACTION_NORMALIZATION[match[0].casefold()], text, flags=re.I)
    # PDF extraction can glue a modifier to a relative clause or a numeral.
    # Limit repairs to grammatical boundaries used by the evidence rules.
    text = re.sub(r"\b(workflows?|pipelines?|applications?)(that|which)\b", r"\1 \2", text, flags=re.I)
    text = re.sub(r"\b(build|develop|implement)(an?)\b", r"\1 \2", text, flags=re.I)
    text = re.sub(r"\bwhile (implementing|building|developing|integrating)\b",
                  lambda match: " and " + {"implementing": "implemented", "building": "built", "developing": "developed",
                                           "integrating": "integrated"}[match[1].lower()], text, flags=re.I)
    text = re.sub(r"\bReact[\s-]+Native\b", "mobile framework", text, flags=re.I)
    return re.sub(r"\b(a)(?=\d+-)", r"\1 ", text, flags=re.I)

OPERATIONS = {
    "build": "built|created|developed|implemented|configured|designed|wrote|added|refactored",
    "run": "ran|executed|performed|used|operated|managed|applied",
    "query": "queried|wrote|executed|ran|joined|aggregated",
    "change_schema": "designed|modeled|modelled|created|migrated|added|optimized|optimised",
    "persist": "stored|saved|persisted|inserted",
    "api_integration": "integrated|connected|wired|called|consumed|fetched",
    "layout": "styled|adapted|optimized|optimised",
    "data": "cleaned|validated|deduplicated|preprocessed|transformed|filtered|handled|removed|imputed|reconciled|enforced",
    "analysis": "analyzed|analysed|computed|calculated|measured|tracked|compared|reported|evaluated|plotted|visualized|visualised",
    "verify": "tested|asserted|verified|validated|checked|ran|executed|automated|measured|evaluated",
    "test_build": "authored|wrote|created|designed|built|implemented|automated|added",
    "defect": "reported|logged|filed|documented|reproduced|isolated|debugged",
    "operate": "deployed|provisioned|configured|maintained|operated|managed|administered|monitored|hardened",
    "release": "implemented|configured|automated|built|published|pushed|released|rolled back",
    "version": "committed|merged|rebased|created|reviewed|opened|submitted|resolved|pushed|versioned|tagged",
    "learn_model": "trained|fine-tuned|fine tuned|adapted|fitted|optimized|optimised|tuned|benchmarked|compared",
    "train_model": "trained|fine-tuned|fine tuned|adapted|fitted",
    "process": "implemented|automated|encoded|normalized|normalised|tokenized|tokenised|segmented|labeled|labelled|annotated|augmented|converted|transcribed|generated|extracted|split|classified|detected|synthesized|synthesised",
    "evaluate": "evaluated|measured|computed|calculated|benchmarked|compared|analyzed|analysed",
    "engage": "called|contacted|qualified|sourced|generated|scheduled|conducted|interviewed|presented|demonstrated|delivered|negotiated|followed up|logged|tracked|advanced|updated",
    "source_leads": "sourced|generated|identified|prospected",
    "qualify_leads": "qualified|screened|assessed",
    "crm_work": "logged|tracked|updated|managed|operated|maintained|used",
}

# Shared with the source parser so a defensible action can become a validated
# activity before any competency rule looks at it.
PRACTICAL_VERBS = "|".join(sorted(
    {verb for verbs in OPERATIONS.values() for verb in verbs.split("|")},
    key=lambda verb: (-len(verb), verb),
))
ASSERTION_BREAK = re.compile(
    rf"[;!?]|\.(?=\s|$)|\s+(?:and then|and|then|but|however)\s+"
    rf"(?=(?:I\s+)?(?:{PRACTICAL_VERBS}|listed|mentioned|observed)\b)", re.I,
)


def _terms(values):
    variants = (re.escape(phrase).replace(r"\ ", r"[\s-]+").replace(r"\-", r"[\s-]+")
                for phrase in values.split("|"))
    return re.compile(r"(?<!\w)(?:" + "|".join(variants) + r")(?!\w)", re.I)


@dataclass(frozen=True)
class EvidenceRequirement:
    family: str
    topics: tuple[str, ...]
    operation: str
    artifact: str
    context: tuple[str, ...] = ()
    transfer_from: str | None = None

    @property
    def capability(self):
        return "activity:" + self.topics[0]

    @cached_property
    def artifact_pattern(self):
        return _terms(self.artifact)

    @cached_property
    def action_pattern(self):
        verbs = "|".join(OPERATIONS[group] for group in self.operation.split("|"))
        # supports() already splits sentence and assertion boundaries. Preserve
        # dots inside technology names such as Node.js in the remaining span.
        return re.compile(rf"(?<!\w)(?:{verbs})(?!\w).{{1,140}}", re.I)

    @cached_property
    def context_patterns(self):
        return tuple(map(_terms, self.context))

    def supports(self, text):
        for assertion in ASSERTION_BREAK.split(text):
            action = self.action_pattern.search(assertion)
            if (action and self.artifact_pattern.search(action[0])
                    and all(pattern.search(assertion) for pattern in self.context_patterns)):
                return True
        return False


def requirement(family, topics, operation, artifact, *context, transfer=None):
    return EvidenceRequirement(family, tuple(topics.split()), operation, artifact, context, transfer)


REQUIREMENTS = (
    # SQL and data modelling
    requirement("sql", "database/sql databases/sql sql/sql", "query", "SQL|SELECT|SQL queries|SQL query",
                "query|queries|records|SELECT|tables|database|orders|transactions"),
    requirement("sql", "databases/joins sql/join", "query", "JOIN|joins|joined tables|table joins",
                "SQL|SELECT|tables|foreign keys"),
    requirement("sql", "sql/group-by", "query", "GROUP BY|grouped aggregates",
                "SQL|SELECT|rows|query|queries"),
    requirement("sql", "database/schema-design", "change_schema", "database schema|relational schema|table schema|schema",
                "database|tables|primary key|foreign key|relationships"),
    requirement("sql", "databases/indexing", "change_schema", "database index|database indexes|SQL indexes|B-tree index|composite index|query indexes",
                "database|SQL|query|queries|table|tables"),
    requirement("sql", "warehousing/fact-tables", "change_schema", "fact table|fact tables", "warehouse|measures|grain|star schema"),
    requirement("sql", "warehousing/dimension-tables", "change_schema", "dimension table|dimension tables",
                "warehouse|attributes|star schema|surrogate keys"),
    # API failure, identity and async reliability
    requirement("api_reliability", "apis/error-handling integration/error-handling", "build",
                "error handling|error responses|exception handlers|fallback responses", "API|endpoint|service|HTTP|request|response"),
    requirement("api_reliability", "security/authentication", "build", "authentication|login|sign-in|token validation|identity verification",
                "credentials|JWT|OAuth|sessions|password|tokens|OTP"),
    requirement("api_reliability", "security/authorization", "build", "authorization|authorisation|access control|permission checks|RBAC",
                "role|roles|permissions|scope|scopes|resources"),
    requirement("api_reliability", "services/message-queues", "build", "message queues|message queue|RabbitMQ|Kafka",
                "consumer|producer|publish|subscription|asynchronous|worker|workers|messages"),
    requirement("api_reliability", "services/idempotency pipelines/idempotency", "build",
                "idempotency|idempotent writes|idempotency keys|idempotent processing",
                "replay|retry|retries|duplicate|duplicates|repeated"),
    # Verification, defects and test automation
    requirement("verification", "testing/unit-tests", "test_build", "unit tests|unit testing",
                "function|functions|method|methods|class|module|assertions|mocks|edge cases"),
    requirement("verification", "testing/integration-tests", "test_build", "integration tests|integration testing",
                "API|database|queue|service|services|components|persistence"),
    requirement("verification", "test-design/test-cases", "test_build", "test cases|test scenarios",
                "expected results|expected result|assertions|acceptance criteria|inputs|preconditions"),
    requirement("verification", "test-design/boundary-value-analysis", "test_build",
                "boundary tests|boundary value analysis|boundary cases|boundary value tests",
                "limits|minimum|maximum|threshold|thresholds|edges"),
    requirement("verification", "defects/bug-reports", "defect", "bug reports|bug report|defect reports|defects",
                "expected|observed|steps|severity|actual"),
    requirement("verification", "defects/reproduction-steps", "defect", "reproduction steps|steps to reproduce|reproduced a bug|reproduced the defect|bug reproduction",
                "inputs|steps|environment|error|failure|observed"),
    requirement("verification", "regression/regression-testing debugging/regression-tests", "verify",
                "regression tests|regression testing|regression suite", "after|fix|fixes|release|changes|existing"),
    requirement("verification", "regression/test-suites", "test_build", "test suites|test suite",
                "cases|assertions|features|tests|coverage"),
    requirement("verification", "api/postman", "verify", "Postman|REST Assured", "API|endpoints|HTTP|requests",
                "assertions|asserted|assert|status codes|expected|responses"),
    requirement("verification", "api/status-codes", "verify", "status codes|status code|HTTP status|HTTP statuses",
                "HTTP|API|endpoint|endpoints|request"),
    requirement("verification", "api/response-assertions", "verify", "response assertions|response fields|response schema|response body",
                "API|HTTP|request|expected|assertions"),
    requirement("verification", "scripting/parameterized-tests", "test_build",
                "parameterized tests|parameterised tests|data-driven tests",
                "datasets|inputs|cases|table|parameters"),
    requirement("verification", "automation/selenium", "test_build", "Selenium|Playwright|Cypress",
                "tests|test suite|UI tests|browser tests|regression",
                "assertions|asserted|expected|verified|checks|validated"),
    requirement("verification", "automation/locators", "test_build",
                "element locators|test locators|locators|CSS selectors|test selectors",
                "browser tests|UI tests|Selenium|Playwright|Cypress"),
    requirement("verification", "debugging/breakpoints", "defect", "breakpoints|browser devtools",
                "runtime|JavaScript|state|browser|variable|error"),
    requirement("verification", "evaluation/prompt-regression-tests", "test_build",
                "prompt regression tests|prompt regression suite|prompt regression testing",
                "expected outputs|golden cases|baseline|prompt changes|assertions"),
    # Data preparation, pipelines and analysis
    requirement("data_quality", "prep/data-cleaning", "data", "dataset|datasets|records|rows|data cleaning",
                "missing values|null values|duplicates|outliers|normalization|cleaned|preprocessed"),
    requirement("data_quality", "prep/missing-values cleaning/missing-values", "data", "missing values|null values|missing data|NA values",
                "dataset|data|records|rows|columns|imputed|imputation"),
    requirement("data_quality", "prep/duplicate-records cleaning/deduplication", "data", "duplicate records|duplicate rows|duplicates|deduplication",
                "dataset|rows|records|transactions|keys|data"),
    requirement("data_quality", "cleaning/data-validation quality/data-validation", "data", "validation rules|data validation|schema constraints|validation checks",
                "data|dataset|rows|records|schema|pipeline"),
    requirement("data_quality", "quality/null-checks", "data", "null checks|uniqueness checks|null constraints|unique constraints",
                "dataset|data|rows|records|keys|columns"),
    requirement("data_pipeline", "pipelines/etl", "build", "ETL|ELT|data pipeline",
                "extracted|ingested|read|extract|ingest", "transformed|transform|cleaned", "loaded|load|warehouse"),
    requirement("data_pipeline", "pipelines/data-ingestion", "build", "data ingestion|ingestion pipelines|ingestion pipeline|ingestion jobs",
                "source|sources|events|files|API|stream|database"),
    requirement("data_pipeline", "orchestration/airflow", "build", "Airflow|Prefect|Dagster",
                "data pipeline|DAG|DAGs|tasks|workflow|workflows"),
    requirement("data_pipeline", "orchestration/scheduling", "build", "schedules|scheduling|cron|scheduled runs",
                "data pipeline|ETL|DAG|data jobs|batch jobs|Airflow|Prefect|Dagster"),
    requirement("data_pipeline", "orchestration/retries", "build", "retries|retry policies|retry policy|backoff",
                "data pipeline|ETL|DAG|data jobs|batch jobs|Airflow|Prefect|Dagster"),
    requirement("data_pipeline", "distributed/pyspark", "build", "PySpark|Spark",
                "distributed|DataFrames|Spark jobs|partitions|transformations|Spark pipeline"),
    requirement("data_pipeline", "distributed/partitioning", "build", "partitioning|partitions|partition keys",
                "distributed|Spark|PySpark|shuffle|parallel|repartition"),
    requirement("analysis", "visualization/matplotlib", "analysis|build", "Matplotlib|Tableau|Seaborn",
                "visualized|visualised|chart|charts|plot|plots|visualizations|visualisations"),
    requirement("analysis", "stats/hypothesis-testing", "evaluate", "hypothesis tests|hypothesis testing|confidence intervals|t-test|chi-square",
                "significance|p-value|sample|samples|hypothesis|effect"),
    requirement("analysis", "spreadsheets/excel reporting/excel", "analysis|build", "Excel|Google Sheets",
                "spreadsheet|workbook|formulas|report|dashboard|pivot table|pivots"),
    requirement("analysis", "spreadsheets/pivot-tables", "analysis|build", "pivot tables|pivot table|PivotTables",
                "Excel|Google Sheets|spreadsheet|workbook|rows"),
    requirement("analysis", "analysis/kpi", "analysis|build", "KPIs|KPI|key performance indicators",
                "measured|tracked|reported|calculated|defined|dashboard|report|business"),
    requirement("analysis", "analysis/trend-analysis", "analysis", "trend analysis|trends|variance analysis|variances",
                "monthly|weekly|quarterly|yearly|weekly|regional|period|periods|segments"),
    requirement("analysis", "dashboards/power-bi", "build", "Power BI|Tableau|Looker",
                "dashboard|dashboards|reports|report|visualizations|visualisations"),
    requirement("analysis", "dashboards/dashboards", "build", "dashboard|dashboards",
                "KPI|KPIs|metrics|reporting|analysis|charts|data"),
    requirement("analysis", "dashboards/filters", "build", "filters|slicers|drill-down filters",
                "dashboard|dashboards|report|Power BI|Tableau|Looker", transfer="activity:dashboards/dashboards"),
    # Infrastructure, operations and version control
    requirement("infrastructure", "linux/linux", "operate", "Linux|Ubuntu|Debian|RHEL",
                "server|servers|service|services|permissions|processes|systemd"),
    requirement("infrastructure", "linux/bash", "build", "Bash scripts|shell scripts|Bash script|shell script|shell scripting",
                "automation|deploy|deployment|process|jobs|backup|monitor|monitoring|files|permissions"),
    requirement("infrastructure", "cloud/aws", "operate", "AWS|Azure|GCP|Amazon Web Services|Google Cloud",
                "EC2|S3|Lambda|VPC|instances|cluster|virtual machines|cloud resources|services"),
    requirement("infrastructure", "cloud/cloud-networking", "operate", "VPC|virtual network|cloud networking|virtual networks",
                "subnets|routing|routes|firewalls|security groups|network ACLs"),
    requirement("infrastructure", "containers/container-images", "build|release", "container images|container image|Docker image|Docker images|Dockerfile",
                "built|created|published|pushed|registry|image build|build stage|layers"),
    requirement("infrastructure", "iac/terraform", "build|operate", "Terraform|CloudFormation",
                "infrastructure|modules|resources|VPC|instances|cloud stacks|infrastructure templates"),
    requirement("infrastructure", "iac/infrastructure-as-code", "build|operate", "infrastructure as code|IaC|infrastructure templates",
                "provisioned|resources|cloud|environments|Terraform|CloudFormation"),
    requirement("infrastructure", "monitoring/logging", "build|operate", "logging|service logs|application logs",
                "application|service|errors|production|requests|observability"),
    requirement("infrastructure", "monitoring/alerts monitoring/alerting", "build|operate", "alerts|alerting|alarms",
                "monitoring|threshold|thresholds|incidents|notifications|on-call"),
    requirement("infrastructure", "monitoring/metrics", "analysis|build", "operational metrics|service metrics|metrics|telemetry",
                "service|production|observability|Prometheus|Grafana|monitoring|latency|error rate"),
    requirement("infrastructure", "delivery/model-serving", "operate|build", "model serving|inference endpoint|inference endpoints|prediction endpoint",
                "model|predictions|inference|serving|requests"),
    requirement("infrastructure", "deployment/health-checks", "build", "health checks|health probes|readiness probes|liveness probes",
                "service|deployment|endpoint|container|Kubernetes"),
    requirement("infrastructure", "deployment/structured-logs", "build", "structured logs|structured logging|JSON logs",
                "request ID|correlation ID|log fields|JSON|log levels|service"),
    requirement("infrastructure", "lifecycle/experiment-tracking", "build|run", "experiment tracking|MLflow|Weights & Biases",
                "runs|parameters|metrics|experiments|artifacts"),
    requirement("infrastructure", "lifecycle/model-registry", "build|operate", "model registry|registered models",
                "versions|version|promoted|promotion|staging|production|registered"),
    requirement("infrastructure", "lifecycle/model-versioning", "version", "model versions|model artifacts|model checkpoints|model weights",
                "tagged|versioned|registered|registry|reproducible|versions"),
    requirement("infrastructure", "delivery/deployment-pipeline", "build|release", "deployment pipelines|deployment pipeline|release pipeline",
                "deploy|release|staging|production", "build|test|approval|artifact|rollback"),
    requirement("infrastructure", "delivery/rollback", "release", "rollback|rolled back|reverted a release|canary release",
                "deployment|production|release|version|traffic"),
    requirement("infrastructure", "monitoring/model-drift", "analysis|build", "model drift|data drift",
                "distribution|baseline|production|predictions|feature distributions"),
    requirement("version_release", "git/git", "version", "Git|commits|pull requests|branches",
                "repository|repositories|changes|code|merge|commits|branches"),
    requirement("version_release", "git/branching", "version", "branches|branch|feature branch",
                "Git|merge|merged|rebased|branching strategy|conflicts"),
    requirement("version_release", "git/pull-request", "version", "pull request|pull requests|merge request|merge requests",
                "review|reviewed|feedback|merged|code changes"),
    requirement("version_release", "cicd/github-actions", "build|release", "GitHub Actions|GitLab CI|Jenkins",
                "workflow|job|pipeline", "build|tests|test|deploy|release"),
    requirement("version_release", "cicd/ci-cd", "build|release", "CI/CD|continuous delivery|continuous integration|build and deployment pipeline",
                "build|builds", "tests|test|testing", "deploy|deployed|deployment|release|releases"),
    # Web UI and accessibility
    requirement("web_ui", "web/html", "build", "HTML", "page|pages|forms|form|web interface|markup"),
    requirement("web_ui", "web/css", "build", "CSS", "stylesheet|stylesheets|layouts|layout|styles|responsive"),
    requirement("web_ui", "html-css/semantic-html", "build", "semantic HTML|semantic markup|landmark elements",
                "landmarks|headings|main|navigation|forms|accessibility|structure"),
    requirement("web_ui", "html-css/css-grid", "build", "CSS Grid|Flexbox", "layout|grid|columns|responsive"),
    requirement("web_ui", "responsive/media-queries", "build", "media queries|CSS breakpoints",
                "responsive|viewport|mobile|screen sizes|tablet"),
    requirement("web_ui", "responsive/keyboard-navigation", "verify|build", "keyboard navigation|tab order|focus order|focus management",
                "keyboard|tab|focus|accessibility|accessible", "component|components|dialog|form|menu|interface|page"),
    requirement("web_ui", "javascript/dom-events", "build", "DOM events|event listeners|event handlers",
                "DOM|browser|click|submit|keyboard|JavaScript|interaction"),
    requirement("web_ui", "frontend/react frameworks/react", "build", "React|Vue|Angular",
                "frontend|interface|components|UI|app|application|workspace|views|dashboard"),
    requirement("web_ui", "frameworks/components", "build", "reusable components|UI components|React components|Vue components|Angular components",
                "UI|frontend|interface|React|Vue|Angular|views",
                transfer="activity:frontend/react"),
    requirement("web_ui", "frontend/component-state", "build", "component state|state management|useState",
                "components|component|React|Vue|Angular|UI|user interactions"),
    requirement("web_ui", "frameworks/props", "build", "component props|props|component inputs",
                "component|components|React|Vue|Angular|parent|child"),
    # Sales workflows and outcomes
    requirement("sales", "prospecting/lead-generation", "source_leads", "sales leads|qualified leads|prospects|lead lists",
                "accounts|customers|buyers|outreach|campaign"),
    requirement("sales", "prospecting/lead-qualification", "qualify_leads", "leads|prospects|opportunities",
                "qualified|qualification|qualification criteria|BANT", "budget|authority|fit|timing|criteria"),
    requirement("sales", "pipeline/crm", "crm_work", "CRM|HubSpot|Salesforce",
                "leads|opportunities|sales pipeline|contacts|accounts|follow-ups"),
    requirement("sales", "pipeline/opportunity-stages", "engage", "opportunity stages|sales pipeline stages|deal stages",
                "opportunities|deals|CRM|HubSpot|Salesforce|pipeline", transfer="activity:pipeline/crm"),
    requirement("sales", "outreach/cold-calling", "engage", "cold calls|cold calling|cold outreach|email outreach|outbound calls",
                "prospects|leads|accounts|prospective customers|buyers"),
    requirement("sales", "outreach/follow-up", "engage", "follow-up|follow-ups|followed up|follow-up sequences",
                "prospect|prospects|lead|leads|customers|accounts|opportunities", transfer="activity:pipeline/crm"),
    requirement("sales", "discovery/discovery-calls", "engage", "discovery calls|discovery call|discovery interviews",
                "customers|clients|prospects|buying team|requirements"),
    requirement("sales", "pitching/product-demos", "engage", "product demos|product demo|sales presentations|sales presentation",
                "customers|prospects|buyers|accounts|sales team"),
    requirement("sales", "reporting/conversion-rates", "analysis", "conversion rates|conversion rate|sales funnel analysis",
                "lead|leads|prospects|pipeline|deals|sales funnel"),
    # LLM prompts, provenance and agent execution
    requirement("llm_context", "llm/prompt-design", "build", "prompts|prompt templates|prompt instructions|prompt engineering",
                "LLM|LLMs|language model|few-shot|system prompt|outputs", transfer="model_api"),
    requirement("llm_context", "llm/context-window", "build", "context window|token limits|token budget|context budgeting",
                "LLM|language model|truncated|truncation|tokens|prompt|context"),
    requirement("provenance", "ingestion/source-metadata", "build|process", "source metadata|document IDs|page offsets|source identifiers",
                "documents|document|chunks|passages|ingestion|retrieval"),
    requirement("provenance", "rag/source-citations", "build|process", "source citations|cited answers|source-linked answers|grounded citations|inline citations",
                "answers|answer|responses|passages|documents|retrieved|sources"),
    requirement("agents", "tools/function-calling", "build", "function calling|tool calling|tool calls",
                "agent|assistant|LLM|model", "registered|invoked|arguments|functions|executed|calls"),
    requirement("agents", "tools/json-schema", "build", "JSON Schema|tool schemas|function schemas",
                "tool|tools|functions|arguments|parameters|agent"),
    requirement("agents", "tools/argument-validation", "build|verify", "argument validation|tool arguments|function arguments|input validation",
                "tool|tools|function|agent", "invalid|schemas|schema|rejected|validated|constraints"),
    requirement("agents", "workflow/agent-planning", "build", "agent plans|multi-step plans|task decomposition|agent loops",
                "agent|LLM|planner", "executed|steps|tasks|tool calls|replanning|replanned", transfer="executed_tool_workflow"),
    requirement("agents", "workflow/tool-orchestration", "build", "tool orchestration|multi-step workflows|tool sequences",
                "agent|tools|tool calls", "sequence|routing|executed|dependencies|conditional"),
    requirement("agents", "state/checkpoints", "build", "checkpoints|workflow persistence|state snapshots",
                "agent|LLM|tool execution|LangGraph", "resumed|restored|recovery|persisted"),
    requirement("agents", "state/retries", "build", "retries|backoff|retry policies|retry policy",
                "agent|LLM|tool calls|tool execution|failed tool|LangGraph"),
    requirement("agents", "state/session-memory", "build", "session memory|conversation memory|session state",
                "sessions|session|history|messages|cross-turn|conversation|agent"),
    requirement("agents", "state/human-approval", "build", "human approval|human-in-the-loop|approval gates",
                "agent|LLM|tool calls|tool execution", "approval|approved|paused|blocked|review"),
    requirement("agents", "eval/tool-call-traces", "build|evaluate", "tool-call traces|tool traces|tool call tracing",
                "agent|tool calls|tool executions|arguments|observability"),
    requirement("agents", "eval/task-success-rate", "evaluate", "task success rate|agent evaluation",
                "agent|tool calls|agent tasks|agent workflows", "success|completed tasks|task success|ground truth"),
    # Specialized model and modality work
    requirement("modeling", "modeling/feature-engineering features/feature-engineering", "build|process",
                "feature engineering|features|derived features", "model|training|classifier|prediction|dataset"),
    requirement("modeling", "modeling/classification", "train_model", "classifier|classification model|regression model",
                "labels|predictions|dataset|training data|targets|classification|regression"),
    requirement("modeling", "features/data-leakage", "verify|build", "data leakage|target leakage|train-test leakage",
                "train|training|test split|validation|holdout|split"),
    requirement("modeling", "training/model-training", "train_model", "model|models|classifier|neural network",
                "dataset|training data|labels|training set|loss|epochs"),
    requirement("modeling", "training/baseline-model", "train_model|build", "baseline model|baseline classifier|baseline models",
                "comparison|metrics|reference|compared|benchmark|benchmarking", transfer="model_metrics"),
    requirement("modeling", "training/hyperparameter-tuning", "learn_model", "hyperparameters|hyperparameter tuning|grid search|random search",
                "validation|cross-validation|performance|search space|validation set"),
    requirement("modeling", "text/tokenization", "process|build", "tokenization|tokenisation|tokenized text|tokenised text|tokenizer|tokeniser|tokenized|tokenised",
                "text|sentences|reviews|documents|corpus|tokens"),
    requirement("modeling", "text/text-normalization", "process|data", "text normalization|text normalisation|text cleaning|normalized text|normalised text",
                "text|corpus|documents|reviews|lowercasing|punctuation"),
    requirement("modeling", "tasks/text-classification", "learn_model|process", "text classifier|text classification|sentiment classifier|entity extraction|summarization",
                "text|reviews|documents|entities|labels|corpus|summaries"),
    requirement("modeling", "tasks/labeled-data", "process", "labeled data|labelled data|labeled examples|labelled examples|annotations|labels",
                "text|corpus|documents|reviews|entities|sentences"),
    requirement("modeling", "transformers/hugging-face", "learn_model|build|run", "Hugging Face|Transformers",
                "NLP|tokenizer|pretrained model|text classifier|text model|language model"),
    requirement("modeling", "adaptation/fine-tuning", "train_model", "fine-tuning|fine tuning|LoRA|fine-tuned|fine tuned",
                "pretrained|pre-trained|weights|adapters", "model|transformer|language model"),
    requirement("modeling", "adaptation/held-out-evaluation", "evaluate", "held-out evaluation|held-out set|held-out split|held-out examples|validation set",
                "model|classifier|predictions|accuracy|F1|metrics"),
    requirement("modeling", "audio/audio-segmentation", "process", "audio segmentation|segmented audio|audio clips|speech segments",
                "audio|speech|recordings|segments|timestamps"),
    requirement("modeling", "audio/speaker-diarization", "process|build", "speaker diarization|speaker diarisation|speaker turns|speaker attribution",
                "speaker labels|speaker IDs|segments|timestamps|multi-speaker"),
    requirement("modeling", "asr/speech-recognition", "process|build", "speech recognition|Whisper|transcribed audio|speech-to-text|ASR",
                "audio|speech|transcripts|recordings|transcription"),
    requirement("modeling", "asr/word-error-rate evaluation/word-error-rate", "evaluate", "word error rate|WER",
                "transcripts|transcription|speech|ASR|reference transcripts"),
    requirement("modeling", "tts/speech-synthesis", "process|build", "speech synthesis|text-to-speech|synthetic speech",
                "speech|audio|voice|text|utterances"),
    requirement("modeling", "evaluation/transcription-errors", "evaluate", "transcription errors|substitution errors|word substitutions",
                "transcripts|reference transcript|reference transcripts|ASR|speech"),
    requirement("modeling", "realtime/webrtc", "build", "WebRTC|WebSockets",
                "audio|voice|speech", "streaming|real-time|realtime|low latency"),
    requirement("modeling", "realtime/latency", "evaluate", "latency|round-trip time",
                "voice|audio|speech|transcription", "streaming|real-time|realtime|end-to-end"),
    requirement("modeling", "image-processing/opencv", "process|build", "OpenCV",
                "images|frames|image processing|computer vision|video"),
    requirement("modeling", "image-processing/image-augmentation", "process|build", "image augmentation|image preprocessing|augmented images",
                "images|training images|crops|rotations|flips"),
    requirement("modeling", "vision-models/pytorch", "learn_model|build", "PyTorch|TensorFlow",
                "vision|image|images|CNN|object detection|image classifier"),
    requirement("modeling", "vision-models/image-classification", "learn_model|process", "image classifier|image classification|classified images",
                "images|image datasets|labels|classes|training data"),
    requirement("modeling", "detection/object-detection", "learn_model|process|build", "object detection|object detector|detected objects",
                "images|video|bounding boxes|detections|image dataset"),
    requirement("modeling", "detection/bounding-boxes", "process|build", "bounding boxes|bounding box annotations",
                "images|objects|image dataset|coordinates|detections"),
    requirement("modeling", "evaluation/mean-average-precision", "evaluate", "mean average precision|mAP",
                "objects|detections|object detection|bounding boxes|vision"),
    requirement("modeling", "evaluation/inference-latency", "evaluate", "inference latency|inference speed|model latency",
                "model|inference|predictions|batch|device|requests"),
)

COMPETENCY_ALIASES = {
    key: rule.capability for rule in REQUIREMENTS for key in rule.topics
}

# These outcomes also serve planner-only topics. They do not define scoring criteria.
PREPARATION_REQUIREMENTS = (
    requirement("application_storage", "database/persistence", "persist",
                "records|invoices|documents|data|orders|entries|rows|profiles",
                "database|MongoDB|PostgreSQL|MySQL|SQLite|DynamoDB"),
    requirement("application_storage", "database/persistence", "api_integration",
                "database|MongoDB|PostgreSQL|MySQL|SQLite|DynamoDB",
                "for storing|for saving|to store|to persist|to save"),
    requirement("application_storage", "database/document-model", "change_schema|build",
                "document schema|document model|collection schema|schema design|embedding and referencing",
                "MongoDB|DynamoDB|document database|collections"),
    requirement("web_ui", "web/responsive-layout", "build|verify|data|layout",
                "responsive UI|responsive interface|responsive layout|responsive layouts|responsive frontend|responsiveness",
                "CSS|Tailwind|breakpoints|viewport|screen sizes|tablet"),
    requirement("web_ui", "integration/client-api", "api_integration",
                "REST API|REST APIs|backend endpoints|API requests|HTTP requests|backend services",
                "browser|web frontend|web UI|React|Vue|Angular|web interface"),
)
REQUIREMENTS_BY_CAPABILITY = {rule.capability: rule for rule in REQUIREMENTS}

# These rule families need evidence of quality or intent beyond the available
# activity and technology relationships. Leave them unknown for manual review.
MANUAL_ASSESSMENT = {
    "visualization/axis-labels": "Review the chart itself for labels, units, and the correct axes.",
    "stats/probability": "Review a worked probability calculation and its assumptions.",
    "pitching/negotiation": "Review the candidate's contribution, trade-offs, and outcome rather than a deal claim.",
    "discovery/customer-needs": "Review how discovery evidence was translated into validated customer needs.",
    "transformers/attention": "Review implementation details distinguishing attention, masking, and model use.",
    "tts/pronunciation": "Review audio or phoneme-level changes and their pronunciation assessment.",
}
