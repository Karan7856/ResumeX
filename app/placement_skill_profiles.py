"""Ten résumé target roles with placement evidence and primary online references."""

import re

from app.placement_ai_specialties import SPECIALTIES, specialty_sources
from app.placement_role_families import top_role_families


PROFILES = (
    (
        "ai-ml", "AI / ML Engineer", "ai-ml", None,
        (
            ("python", "Python", r"python"),
            ("model-training", "Machine learning and model training", r"machine learning algorithms?|model training|train(?:ing)? (?:ml |ai )?models?|train and evaluate"),
            ("deep-learning", "Deep learning frameworks", r"pytorch|tensorflow|keras|deep learning"),
            ("llm", "LLM integration and retrieval", r"large language models?|llms?|retrieval.augmented generation|rag|langchain"),
            ("evaluation", "Model evaluation", r"model evaluation|evaluate models?|evaluation metrics|cross.validation"),
            ("deployment", "Model serving and deployment", r"mlops|model deployment|deploy(?:ing)? (?:ai |ml )?models?|model serving"),
        ),
        (
            ("Microsoft Learn · AI app and agent development",
             "https://learn.microsoft.com/en-us/credentials/certifications/resources/study-guides/AI-103",
             ("Integrating AI models into applications", "Building AI agents and retrieval workflows", "Evaluating output quality, relevance, and safety")),
        ),
    ),
    (
        "full-stack", "Full-Stack Developer", "full-stack", None,
        (
            ("web", "HTML, CSS, and JavaScript or TypeScript", r"html|css|javascript|typescript"),
            ("frontend", "Frontend frameworks", r"react(?:\.js)?|angular|vue(?:\.js)?|next\.js"),
            ("backend", "Server-side application development", r"node(?:\.js)?|express(?:\.js)?|django|fastapi|spring boot"),
            ("apis", "API design and integration", r"restful|rest apis?|api integration|graphql"),
            ("database", "Databases and persistence", r"postgresql|mysql|mongodb|sql|nosql"),
            ("testing", "Application testing and debugging", r"unit test\w*|integration test\w*|debugging"),
            ("git", "Git and version control", r"git|version control"),
        ),
        (
            ("University of Helsinki · Full Stack Open",
             "https://fullstackopen.com/en/",
             ("Building component-based user interfaces", "Connecting frontend applications to REST services", "Working with Node.js, MongoDB, and TypeScript")),
        ),
    ),
    (
        "sales", "Sales & Business Development Associate", "sales", None,
        (
            ("prospecting", "Prospecting, lead generation, and qualification", r"prospecting|lead generation|qualif\w+ leads?|identify\w* (?:potential )?(?:clients|prospects|customers)"),
            ("outreach", "Outbound communication and follow-up", r"cold call\w*|outbound|follow.up|email outreach"),
            ("discovery", "Customer discovery and relationship building", r"client requirements|customer needs|client needs|relationship management|discovery calls?"),
            ("pipeline", "CRM and pipeline tracking", r"crm|salesforce|hubspot|sales (?:funnel|pipeline)|lead tracking"),
            ("pitching", "Pitching, negotiation, and closing", r"pitch\w*|negotiat\w*|clos(?:e|ing) (?:sales|deals)|product demos?"),
            ("reporting", "Sales reporting and spreadsheet tracking", r"excel|google sheets|sales reports?|conversion rates?"),
        ),
        (
            ("Salesforce Trailhead · Sales opportunity management",
             "https://trailhead.salesforce.com/content/learn/modules/leads_opportunities_lightning_experience/work-your-opportunities",
             ("Qualifying leads and running discovery conversations", "Tracking opportunities through CRM stages", "Preparing proposals, negotiating, and closing")),
        ),
    ),
    (
        "backend", "Backend Developer", "backend", None,
        (
            ("language", "Server-side languages and frameworks", r"spring boot|node\.js|django|fastapi|golang|java|python"),
            ("apis", "HTTP and REST API development", r"rest(?:ful)? apis?|http|api endpoints?|graphql"),
            ("databases", "Database design and querying", r"sql|postgresql|mysql|mongodb|database (?:design|schema|management)"),
            ("services", "Microservices and asynchronous processing", r"microservices?|message queues?|kafka|rabbitmq"),
            ("security", "Authentication and authorization", r"authenticat\w*|authoriz\w*|oauth|jwt"),
            ("testing", "Unit and integration testing", r"unit test\w*|integration test\w*|pytest|junit"),
        ),
        (
            ("Express · Routing",
             "https://expressjs.com/en/guide/routing/",
             ("Handling HTTP methods and request parameters", "Organizing routes and middleware", "Managing request and response lifecycles")),
        ),
    ),
    (
        "qa", "QA & Software Test Engineer", "qa", None,
        (
            ("test-design", "Test case design and execution", r"test cases?|test plans?|test scenarios?"),
            ("regression", "Functional and regression testing", r"regression test\w*|functional test\w*|manual test\w*"),
            ("defects", "Defect reporting and tracking", r"defect\w*|bug report\w*|bug track\w*|jira"),
            ("automation", "Test automation", r"test automation|automation test\w*|selenium|playwright|cypress|appium"),
            ("api", "API testing", r"api test\w*|postman|rest assured"),
            ("scripting", "Programming or scripting for tests", r"(?:test\w*|selenium|playwright|cypress).{0,60}\b(?:python|javascript|typescript|java)\b|(?:python|javascript|typescript|java).{0,60}\b(?:test\w*|selenium|playwright|cypress)\b"),
        ),
        (
            ("ISTQB · Certified Tester Foundation Level",
             "https://www.istqb.org/wp-content/uploads/2024/11/ISTQB_CTFL_Syllabus_v4.0.1.pdf",
             ("Test design techniques", "Risk-based test planning", "Clear defect reports")),
            ("Playwright · Testing best practices",
             "https://playwright.dev/docs/best-practices",
             ("Testing user-visible behavior", "Isolating browser tests and using reliable locators")),
        ),
    ),
    (
        "data-scientist", "Data Scientist", "data-science", "science",
        (
            ("python", "Python and numerical libraries", r"python|pandas|numpy"),
            ("stats", "Statistics and experimental reasoning", r"statistic\w*|hypothesis test\w*|a/b test\w*|probability"),
            ("prep", "Data cleaning and exploratory analysis", r"data (?:cleaning|preprocessing|wrangling)|exploratory data analysis|eda"),
            ("modeling", "Predictive modeling and feature engineering", r"predictive model\w*|feature engineer\w*|classification|regression|machine learning"),
            ("evaluation", "Model evaluation and validation", r"model (?:validation|evaluation)|cross.validation|evaluate models?|evaluation metrics"),
            ("visualization", "Data visualization and interpretation", r"visuali[sz]ation|matplotlib|seaborn|tableau"),
        ),
        (
            ("scikit-learn · User Guide",
             "https://scikit-learn.org/stable/user_guide.html",
             ("Preprocessing and feature extraction", "Supervised and unsupervised learning", "Cross-validation, model metrics, and tuning")),
        ),
    ),
    (
        "data-analyst", "Data Analyst / BI Analyst", "data-science", "analytics",
        (
            ("sql", "SQL querying", r"sql|postgresql|mysql"),
            ("spreadsheets", "Excel or Google Sheets", r"excel|google sheets|spreadsheets?"),
            ("cleaning", "Cleaning and validating data", r"data clean\w*|data quality|preprocess\w*|data validation"),
            ("dashboards", "Dashboards and data visualization", r"dashboards?|power\s*bi|tableau|looker|visuali[sz]ation"),
            ("analysis", "Reporting and extracting insights", r"reports?|reporting|insights|kpis?"),
            ("python", "Python for analysis", r"python|pandas|numpy"),
        ),
        (
            ("Microsoft Learn · Power BI Data Analyst",
             "https://learn.microsoft.com/en-us/certifications/resources/study-guides/PL-300",
             ("Preparing and transforming data with Power Query", "Designing data models and DAX measures", "Building reports and communicating insights")),
        ),
    ),
    (
        "data-engineer", "Data Engineer", "data-science", "engineering",
        (
            ("sql", "SQL and relational databases", r"sql|postgresql|mysql"),
            ("python", "Python programming", r"python"),
            ("pipelines", "ETL/ELT and data pipelines", r"etl|elt|data pipelines?|data ingestion|data transformation"),
            ("warehousing", "Data modeling and warehousing", r"data modell?ing|data warehouse\w*|lakehouse|snowflake|bigquery"),
            ("distributed", "Distributed data processing", r"pyspark|apache spark|spark|kafka|databricks"),
            ("orchestration", "Orchestration and scheduling", r"airflow|orchestrat\w*|scheduling"),
            ("quality", "Data validation and quality", r"data quality|data validation|data integrity"),
        ),
        (
            ("Microsoft Learn · Fabric Data Engineer",
             "https://learn.microsoft.com/en-us/credentials/certifications/exams/dp-700/",
             ("Batch and real-time data ingestion", "SQL and PySpark transformations", "Orchestration, monitoring, and optimization")),
        ),
    ),
    (
        "cloud-devops", "Cloud / DevOps Engineer", "cloud-devops", None,
        (
            ("linux", "Linux and scripting", r"linux|bash|shell script\w*"),
            ("cloud", "Cloud platform fundamentals", r"aws|azure|gcp|google cloud"),
            ("containers", "Containers and orchestration", r"docker|kubernetes|containeri[sz]\w*"),
            ("cicd", "CI/CD pipelines", r"ci\s*/?\s*cd|jenkins|github actions|gitlab ci"),
            ("iac", "Infrastructure as code", r"terraform|cloudformation|infrastructure as code|ansible"),
            ("monitoring", "Monitoring and logging", r"monitor\w*|observability|logging|grafana|prometheus"),
        ),
        (
            ("AWS · DevOps Engineer Exam Guide",
             "https://d1.awsstatic.com/training-and-certification/docs-devops-pro/AWS-Certified-DevOps-Engineer-Professional_Exam-Guide.pdf",
             ("Automating CI/CD and deployments", "Managing infrastructure as code", "Monitoring, logging, and incident response")),
        ),
    ),
    (
        "frontend", "Frontend Developer", "frontend", None,
        (
            ("html-css", "HTML and CSS", r"html(?:5)?|css(?:3)?"),
            ("javascript", "JavaScript and TypeScript", r"javascript|typescript"),
            ("frameworks", "Frontend frameworks and components", r"react(?:\.js)?|angular|vue(?:\.js)?|next\.js|component.based"),
            ("responsive", "Responsive and accessible UI", r"responsive|accessib\w*|a11y"),
            ("apis", "API consumption", r"restful|rest apis?|api integration|graphql"),
            ("git", "Git and version control", r"git|version control"),
            ("debugging", "UI debugging and testing", r"debug\w*|jest|vitest|testing library|browser devtools"),
        ),
        (
            ("MDN · Frontend Developer Curriculum",
             "https://developer.mozilla.org/en-US/curriculum/",
             ("Semantic HTML, CSS layout, and JavaScript", "Accessibility and responsive interfaces", "Git and collaborative version control")),
        ),
    ),
)


def _campus_skills(definitions, roles):
    skills = []
    for skill_id, label, terms in definitions:
        pattern = re.compile(r"(?<!\w)(?:" + terms + r")(?!\w)", re.I)
        matches = {}
        for role in roles:
            for source in role["sources"]:
                notice_id = source["drive_code"] or source["filename"]
                if notice_id in matches:
                    continue
                for line in [*source["skills"], *source["profile"].splitlines()]:
                    line = line.lstrip("*• ")
                    match = pattern.search(line)
                    if not match:
                        continue
                    start = max(0, match.start() - 65)
                    end = min(len(line), match.end() + 140)
                    quote = ("…" if start else "") + line[start:end].strip() + ("…" if end < len(line) else "")
                    matches[notice_id] = {
                        "title": role["label"], "company": source["company"],
                        "filename": source["filename"], "drive_code": source["drive_code"],
                        "quote": quote,
                    }
                    break
        if matches:
            skills.append({
                "id": skill_id, "label": label, "notice_count": len(matches),
                "evidence": list(matches.values())[:2],
            })
    return skills


def target_skill_profiles(roles):
    """Build unweighted profiles using only evidence attributed to a matching title."""
    families = {entry["id"]: entry for entry in top_role_families(roles.values())}
    profiles = []
    for profile_id, label, family_id, specialty_id, definitions, references in PROFILES:
        scope = families[family_id]
        if specialty_id:
            scope = next(entry for entry in scope["specialties"] if entry["id"] == specialty_id)
        matching_roles = [roles[role_id] for role_id in scope["role_ids"]]
        profile = {
            "id": profile_id,
            "label": label,
            "title_count": len(matching_roles),
            "campus_skills": _campus_skills(definitions, matching_roles),
            "references": [
                {"label": label, "url": url, "skills": list(skills)}
                for label, url, skills in references
            ],
        }
        if profile_id == "ai-ml":
            profile["specialties"] = _ai_specialties(roles, set(scope["role_ids"]))
        profiles.append(profile)
    return profiles


def _ai_specialties(roles, ai_role_ids):
    profiles = []
    for key, label, description, title_pattern, work_pattern, skills, reference in SPECIALTIES:
        matching = specialty_sources(roles, ai_role_ids, title_pattern, work_pattern)
        notices = {source["drive_code"] or source["filename"]
                   for role in matching for source in role["sources"]}
        source_label, url, online_skills = reference
        profiles.append({
            "id": key,
            "label": label,
            "description": description,
            "notice_count": len(notices),
            "campus_skills": _campus_skills(skills, matching),
            "references": [{"label": source_label, "url": url, "skills": list(online_skills)}],
        })
    return profiles
