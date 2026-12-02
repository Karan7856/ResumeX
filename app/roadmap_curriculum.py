"""Preparation curriculum. Commas separate competencies, pipes denote alternatives."""
import re

from app.skill_normalizer import aliases_for_skill

# Ordered stages. Parenthesized identifiers are actual learning dependencies.
PATHS = {
    "full-stack": "git web frontend(web) database backend(database) apis(backend,frontend) testing(apis)",
    "backend": "language databases apis(language,databases) security(apis) services(apis) testing(apis,security)",
    "frontend": "git html-css responsive(html-css) javascript frameworks(javascript) apis(javascript) debugging(javascript)",
    "sales": "prospecting pipeline(prospecting) outreach(prospecting) discovery(outreach) pitching(discovery) reporting(pipeline,pitching)",
    "qa": "test-design defects(test-design) regression(test-design) api scripting automation(scripting,test-design)",
    "data-scientist": "python prep(python) visualization(prep) stats modeling(prep,stats) evaluation(modeling)",
    "data-analyst": "spreadsheets cleaning(spreadsheets) sql analysis(cleaning,sql) dashboards(analysis) python",
    "data-engineer": "sql python warehousing(sql) pipelines(sql,python) quality(pipelines) orchestration(quality) distributed(pipelines)",
    "cloud-devops": "linux cloud(linux) containers(linux) iac(cloud) cicd(containers,iac) monitoring(cicd)",
    "ai-ml:applied-ai": "python apis(python) llm(apis) integration(llm) evaluation(integration) delivery(evaluation)",
    "ai-ml:rag": "python llm ingestion retrieval(ingestion) rag(llm,retrieval) eval(rag)",
    "ai-ml:agents": "apis llm(apis) tools(llm) rag(llm) workflow(tools) state(workflow) eval(state) deployment(eval)",
    "ai-ml:nlp": "python text(python) tasks(text) evaluation(tasks) transformers(tasks) adaptation(transformers,evaluation)",
    "ai-ml:voice": "python audio(python) asr(audio) tts evaluation(asr) realtime(evaluation,tts)",
    "ai-ml:vision": "python image-processing(python) vision-models(image-processing) detection(vision-models) evaluation(detection) delivery(evaluation)",
    "ai-ml:ml": "python stats features(python) training(features,stats) evaluation(training) delivery(evaluation)",
    "ai-ml:mlops": "linux lifecycle(linux) containers(linux) cicd(containers) delivery(cicd,lifecycle) monitoring(delivery)",
}

TOPICS = {
    "git":"Git,branching|branches,pull request|pull requests",
    "web":"HTML,CSS,JavaScript|TypeScript", "frontend":"React|Vue|Angular,component state|useState",
    "database":"SQL|MongoDB,schema design|database design", "backend":"FastAPI|Express|Django|Spring Boot,request validation",
    "apis":"HTTP|REST,JSON,error handling", "testing":"unit tests|unit testing,integration tests|integration testing",
    "language":"Python|Java|Go|JavaScript,exception handling", "databases":"SQL,joins|JOIN,indexing|database indexes",
    "security":"authentication,authorization", "services":"message queues|RabbitMQ|Kafka,idempotency|idempotent",
    "html-css":"semantic HTML,CSS Grid|Flexbox", "responsive":"media queries,keyboard navigation",
    "javascript":"JavaScript|TypeScript,DOM events|event listeners", "frameworks":"React|Angular|Vue,components,props",
    "debugging":"breakpoints|browser devtools,regression tests|regression testing",
    "prospecting":"lead generation,lead qualification", "outreach":"cold calling|email outreach,follow-up|follow up",
    "discovery":"discovery calls|discovery interviews,customer needs|client requirements",
    "pitching":"product demos|sales presentations,negotiation|objection handling", "pipeline":"CRM|HubSpot|Salesforce,opportunity stages|sales pipeline",
    "reporting":"Excel|Google Sheets,conversion rates|funnel analysis",
    "test-design":"test cases,boundary value analysis|boundary testing", "defects":"bug reports|defect reporting,reproduction steps|steps to reproduce",
    "regression":"regression testing,test suites", "api":"Postman|REST Assured,status codes,response assertions",
    "scripting":"Python|JavaScript|Java,parameterized tests|parameterized testing", "automation":"Selenium|Playwright|Cypress,locators|selectors",
    "python":"Python,functions,exception handling|error handling", "prep":"data cleaning,missing values,duplicate records|deduplication",
    "visualization":"Matplotlib|Tableau|Seaborn,axis labels|data visualization", "stats":"probability,hypothesis testing|confidence intervals",
    "modeling":"feature engineering,classification|regression", "evaluation":"cross-validation|holdout validation,evaluation metrics|precision|recall",
    "spreadsheets":"Excel|Google Sheets,pivot tables|PivotTables", "cleaning":"data validation,missing values,deduplication|duplicate records",
    "sql":"SQL,JOIN|joins,GROUP BY|aggregation", "analysis":"KPI|KPIs,trend analysis|variance analysis",
    "dashboards":"Power BI|Tableau|Looker,dashboards,filters|slicers", "warehousing":"fact tables,dimension tables|dimensions",
    "pipelines":"ETL|ELT,data ingestion,idempotency|incremental loads", "quality":"data validation,null checks|uniqueness checks",
    "distributed":"PySpark|Spark,partitioning", "orchestration":"Airflow|Prefect|Dagster,scheduling,retries",
    "linux":"Linux,Bash|shell scripting", "cloud":"AWS|Azure|GCP,cloud networking|VPC|virtual networks",
    "containers":"Docker,container images|Dockerfile", "iac":"Terraform|CloudFormation,infrastructure as code",
    "cicd":"GitHub Actions|GitLab CI|Jenkins,CI/CD|continuous delivery", "monitoring":"logging,alerts|alerting,metrics",
    "llm":"LLM API|language model API,prompt design|prompt engineering,context window|token limit",
    "integration":"model API|inference endpoint,response validation,error handling", "delivery":"model serving|inference endpoints,model deployment",
    "ingestion":"document chunking|chunking,source metadata", "retrieval":"embeddings,vector search|semantic search",
    "rag":"retrieval augmented generation|RAG,source citations|grounding", "eval":"test cases|evaluation dataset,error analysis",
    "tools":"function calling|tool calling,JSON Schema,argument validation|input validation",
    "deployment":"Docker,health checks,structured logs",
    "workflow":"agent planning|agent loops,tool orchestration|multi-step workflows", "state":"checkpoints|workflow persistence,retries,human approval|human-in-the-loop",
    "text":"tokenization,text normalization|text cleaning", "tasks":"text classification|entity extraction|summarization,labeled data|labelled data",
    "transformers":"Hugging Face|transformers,attention|tokenizers", "adaptation":"fine-tuning|LoRA,held-out evaluation|validation set",
    "audio":"audio segmentation,speaker diarization", "asr":"speech recognition|Whisper,word error rate|WER",
    "tts":"speech synthesis|text-to-speech,pronunciation", "realtime":"WebRTC|WebSockets,latency",
    "image-processing":"OpenCV,image augmentation|image preprocessing", "vision-models":"PyTorch|TensorFlow,image classification",
    "detection":"object detection,bounding boxes", "features":"feature engineering,data leakage",
    "training":"baseline model,model training,hyperparameter tuning", "lifecycle":"experiment tracking,model registry,model versioning",
}

OVERRIDES = {
    ("backend","language"): "Python|Java|Go|JavaScript|FastAPI|Spring Boot,exception handling",
    ("backend","apis"): "REST API|REST APIs|REST endpoints|CRUD endpoints|HTTP,JSON,error handling",
    ("ai-ml:agents","apis"): "Python,FastAPI,REST API|REST APIs,JSON,response validation",
    ("ai-ml:agents","state"): "checkpoints|workflow persistence,retries,session memory,human approval|human-in-the-loop",
    ("ai-ml:agents","eval"): "tool-call traces|tracing,task success rate|agent evaluation",
    ("ai-ml:rag","eval"): "retrieval relevance|retrieval evaluation,groundedness|answer faithfulness",
    ("ai-ml:vision","evaluation"): "mean average precision|mAP,inference latency|inference speed",
    ("ai-ml:voice","evaluation"): "word error rate|WER,transcription errors|substitution errors",
    ("ai-ml:applied-ai","evaluation"): "prompt regression tests|evals,output quality|human evaluation",
    ("ai-ml:mlops","monitoring"): "model drift|data drift,alerting|alerts",
    ("ai-ml:mlops","delivery"): "deployment pipeline|model deployment,rollback|canary release",
}
RECOMMENDED = {
    ("ai-ml:agents", "rag"), ("data-analyst", "python"), ("data-engineer", "distributed"),
    ("backend", "services"), ("ai-ml:vision", "delivery"), ("ai-ml:ml", "delivery"),
}
CORE_PRACTICE = {("ai-ml:agents", "deployment"), ("ai-ml:voice", "evaluation")}
ROLE_PREREQUISITES = {("ai-ml:nlp", "evaluation"), ("ai-ml:mlops", "cicd")}
SOURCES = {"Curated role checklist", "Learning prerequisite", "Supplementary recommendation"}


LANGUAGES = {
    "python": "Python", "web": "HTML, CSS, JavaScript or TypeScript", "sql": "SQL",
    "database": "SQL where applicable", "databases": "SQL", "warehousing": "SQL",
    "pipelines": "Python and SQL", "distributed": "Python or Scala", "linux": "Bash",
    "javascript": "JavaScript or TypeScript", "frontend": "JavaScript or TypeScript",
    "frameworks": "JavaScript or TypeScript", "scripting": "Python, Java or JavaScript",
    "language": "Python, Java, Go or JavaScript", "backend": "Python, Java or JavaScript",
    "image-processing": "Python", "vision-models": "Python", "training": "Python",
}


def curriculum(role, definitions):
    labels = {key: label for key, label, _ in definitions}
    stages = []
    seen = set()
    for number, token in enumerate(PATHS[role].split(), 1):
        key, _, parents = token.partition("(")
        dependencies = parents.rstrip(")").split(",") if parents else []
        if key in seen or not set(dependencies) <= seen:
            raise ValueError(f"Duplicate stage or invalid prerequisite: {role}/{key}")
        seen.add(key)
        source = "Curated role checklist" if key in labels else (
            "Learning prerequisite" if key in {"python","stats","linux","apis","llm"}
            or (role, key) in ROLE_PREREQUISITES
            else "Supplementary recommendation")
        topics = OVERRIDES.get((role,key), TOPICS[key]).split(",")
        skills = []
        for topic in topics:
            options = topic.split("|")
            skill_id = re.sub(r"[^a-z0-9]+", "-", options[0].lower()).strip("-")
            skills.append(dict(id=skill_id, label=" / ".join(options), options=options))
        if len({s["id"] for s in skills}) != len(skills) or source not in SOURCES:
            raise ValueError(f"Invalid curriculum: {role}/{key}")
        heading = "Python, FastAPI and backend development" if (role, key) == ("ai-ml:agents", "apis") else labels.get(key, {
            "deployment":"Deploying a tested assistant",
            "apis":"HTTP and JSON basics","llm":"Language model APIs","rag":"Document retrieval for agents",
            "stats":"Statistical foundations","python":"Python fundamentals","linux":"Linux fundamentals",
            "evaluation":"Evaluating predictions","delivery":"Serving a model","cicd":"Automated release checks",
        }.get(key,key))
        priority = "Essential"
        if (role, key) in RECOMMENDED:
            priority = "Recommended"
        elif source == "Supplementary recommendation" and (role, key) not in CORE_PRACTICE:
            priority = "Optional"
        stages.append(dict(id=key, number=number, label=heading, prerequisites=dependencies, skills=skills, source=source,
            languages=LANGUAGES.get(key),
            priority=priority,
            difficulty="Foundation" if not dependencies else "Applied", criterion_id=key if key in labels else None))
    if not labels.keys() <= seen:
        raise ValueError(f"Missing scored stage: {role}")
    return stages


def assess(stages, clauses, match_evidence):
    for stage in stages:
        for skill in stage["skills"]:
            terms = {alias for option in skill["options"] for alias in (option, *aliases_for_skill(option))}
            pattern = re.compile(r"(?<!\w)(?:"+"|".join(re.escape(t) for t in terms)+r")(?!\w)", re.I)
            skill["status"], skill["evidence"] = match_evidence(pattern, clauses)
    return stages
