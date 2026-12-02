"""Phase 2: evidence-based role consolidation and company-level skill consensus.

Deterministic, no API calls. It reads every document's *current* extraction
(table current_extractions) and rebuilds the derived tables in one transaction:
role_categories, role_assignments, category_stats, skill_consensus and
skill_company_evidence. Human decisions (role_assignment_reviews) are never
rebuilt; they are applied on top of the rules.

Consolidation (every technical posting ends in exactly one state):
  assigned         the title names one role category AND the posting's own evidence
                   (role-attributed requirements or responsibilities) supports it;
  held_for_review  ambiguous: generic/unclear title, several categories, no
                   role-specific evidence, unclear role type, training roles;
  excluded         non-technical role (kept in the catalogue store, not in the
                   technical role catalogue);
  unresolved       the notice's extraction is incomplete or failed.
A title alone never assigns a posting, and categories are never merged
(Data Analyst, Data Scientist, Data Engineer and AI/ML Engineer stay separate).

Consensus (per role category, counted per DISTINCT company, never per posting):
  usable companies  companies with an assigned posting from a complete or
                    needs_review extraction and at least one accepted requirement;
  required/preferred/mentioned counts  companies with that explicit strength
                    (strength 'unclear' counts as mentioned);
  common_required   required by more than 50% of usable companies;
  common_preferred  preferred by more than 50% (counts are never merged);
  additional        required or preferred by 50% or fewer;
  mentioned         never explicitly required or preferred (never promoted).
With one usable company nothing is "common": required/preferred skills are
company_specific and the category is labelled insufficient_evidence.
Soft skills form their own group and are marked mandatory_soft_skill (product
decision, 2026-11-22); their source counts are kept unchanged.
Requirements that apply to all roles are counted once per company; unattributed
requirements are excluded from consensus and reported.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import re
import unicodedata
import uuid
from pathlib import Path

from app import placement_store as store
from app.skill_normalizer import normalize_skill

RULES_VERSION = "placement-catalogue-v1"
SEASON_LABEL = ("University placement data for the collected 2027-batch placement season "
                "(apply-before dates Aug 2025 - Sep 2026); not an industry-wide trend.")
USABLE_STATUSES = ("complete", "needs_review")
STRENGTH_RANK = {"required": 3, "preferred": 2, "mentioned": 1, "unclear": 1}

# --- role categories ----------------------------------------------------------------------------
# (id, name, family, title pattern, evidence terms). Patterns run on a lower-cased title.
# 'language' categories apply only when no function category matches; 'software_engineer'
# is the general fallback for software titles.

CATEGORIES = [
    ("frontend_developer", "Frontend Developer", "software",
     r"front[\s-]?end|\bui developer\b",
     ["react", "angular", "vue", "html", "css", "javascript", "typescript", "next.js", "nextjs", "redux",
      "tailwind", "ui", "responsive", "dom", "bootstrap", "figma", "web"]),
    ("backend_developer", "Backend Developer", "software",
     r"back[\s-]?end|\bapi developer\b|microservices",
     ["api", "apis", "rest", "microservices", "spring", "spring boot", "django", "flask", "fastapi", "node.js",
      "node", "express", "server", "database", "sql", "postgresql", "mysql", "mongodb", "redis", "java", "go",
      "golang", "kafka"]),
    ("fullstack_developer", "Full Stack Developer", "software",
     r"full[\s-]?stack|\bmean\b|\bmern\b",
     ["react", "angular", "vue", "html", "css", "javascript", "typescript", "node.js", "node", "express", "api",
      "rest", "database", "sql", "mongodb", "django", "spring", "full stack", "frontend", "backend"]),
    ("mobile_developer", "Mobile App Developer", "software",
     r"android|\bios\b|flutter|react native|mobile|\bapp developer\b",
     ["android", "ios", "flutter", "dart", "kotlin", "swift", "react native", "mobile", "firebase"]),
    ("qa_test_engineer", "QA / Test Engineer (SDET)", "quality",
     r"\bqa\b|quality assurance|quality analyst|quality engineer|\btest|\bsdet\b|\bqc engineer",
     ["test", "testing", "selenium", "cypress", "playwright", "automation", "qa", "test cases", "jira",
      "bug", "manual testing", "api testing", "postman", "junit", "pytest", "quality"]),
    ("devops_cloud_engineer", "DevOps / Cloud Engineer", "infrastructure",
     r"devops|devsecops|cloud engineer|\binfra|site reliability|\bsre\b|platform engineer|cloud computing",
     ["docker", "kubernetes", "ci/cd", "ci cd", "jenkins", "terraform", "aws", "azure", "gcp", "google cloud",
      "linux", "ansible", "monitoring", "cloud", "devops", "github actions", "bash", "shell"]),
    ("data_analyst", "Data Analyst", "data",
     r"data analy|analytics intern|\banalytics\b",
     ["sql", "excel", "power bi", "tableau", "dashboard", "analytics", "pandas", "statistics", "data analysis",
      "visualization", "reporting", "python", "looker"]),
    ("data_scientist", "Data Scientist", "data",
     r"data scien|decision scientist",
     ["machine learning", "statistics", "modeling", "modelling", "scikit", "pandas", "numpy", "python",
      "predictive", "regression", "deep learning", "data analysis", "sql"]),
    ("data_engineer", "Data Engineer", "data",
     r"data engineer|data migration|\betl\b|data engineering",
     ["etl", "pipeline", "pipelines", "spark", "pyspark", "airflow", "kafka", "warehouse", "sql", "bigquery",
      "snowflake", "hadoop", "databricks", "data modeling", "data migration", "dbt"]),
    ("ai_ml_engineer", "AI / ML Engineer", "ai",
     r"machine learning|\bml\b|\bai\b(?![\s-]native)|artificial intelligence|gen ?ai|generative|agentic|\bllm|"
     r"ai[\s-]ops|chat ?gpt",
     ["machine learning", "deep learning", "tensorflow", "pytorch", "llm", "llms", "nlp", "genai",
      "generative ai", "langchain", "rag", "model", "models", "neural", "computer vision", "transformers",
      "hugging face", "agents", "agentic", "prompt", "ai", "scikit", "openai"]),
    ("cybersecurity_analyst", "Cybersecurity Analyst", "security",
     r"secur|\bsoc\b|penetration|red team|cyber",
     ["security", "penetration", "soc", "siem", "vulnerability", "firewall", "network security", "threat",
      "owasp", "incident", "malware", "iam", "encryption", "burp"]),
    ("embedded_iot_engineer", "Embedded / IoT Engineer", "hardware",
     r"embedded|\biot\b|firmware|robotic|drone|\buav\b",
     ["embedded", "iot", "microcontroller", "firmware", "arduino", "raspberry", "sensors", "c", "rtos",
      "robotics", "ros", "pcb", "mqtt", "electronics"]),
    ("technical_support_engineer", "Technical / Application Support Engineer", "support",
     r"support|production services|application production",
     ["support", "troubleshooting", "troubleshoot", "ticket", "incident", "sql", "linux", "logs",
      "customer", "issues", "itil", "monitoring"]),
    ("game_developer", "Game Developer", "software",
     r"\bgame|unreal|\bunity\b",
     ["unreal", "unity", "c++", "c#", "game", "blueprints", "3d", "graphics"]),
    ("salesforce_low_code_developer", "Salesforce / Low-Code Developer", "software",
     r"salesforce|power apps",
     ["salesforce", "apex", "lightning", "power apps", "power automate", "crm", "soql"]),
    ("ui_ux_designer", "UI/UX Designer", "design",
     r"\bui\s*/?\s*ux\b|\bux\b|product design",
     ["figma", "ux", "ui", "wireframe", "wireframes", "prototype", "prototyping", "user research", "adobe xd",
      "design"]),
    ("business_analyst", "Business Analyst", "business_tech",
     r"business analyst",
     ["sql", "excel", "requirements", "documentation", "jira", "power bi", "tableau", "analysis",
      "stakeholder", "process", "data"]),
    ("network_engineer", "Network Engineer", "infrastructure",
     r"network engineer|network analyst",
     ["network", "networking", "tcp/ip", "routing", "switching", "ccna", "telecom", "lan", "wan", "dns"]),
    ("python_developer", "Python Developer", "language",
     r"\bpython\b",
     ["python", "django", "flask", "fastapi", "pandas"]),
    ("java_developer", "Java Developer", "language",
     r"\bjava\b",
     ["java", "spring", "spring boot", "hibernate", "j2ee"]),
    ("cpp_developer", "C++ Developer", "language",
     r"c\+\+",
     ["c++", "stl", "dsa", "data structures"]),
    ("dotnet_developer", ".NET Developer", "language",
     r"\.net|dot ?net|c sharp|\bc#",
     [".net", "c#", "asp.net", "dotnet"]),
    ("software_engineer", "Software Engineer / Developer (General)", "software",
     r"software|\bsde\b|\bswe\b|developer|programmer|product engineer|engineering intern|application development|"
     r"\bcoder\b|technical staff|enterprise solutions engineer|integration engineer",
     ["programming", "python", "java", "javascript", "c++", "c", "c#", "go", "typescript", "data structures",
      "algorithms", "dsa", "oop", "oops", "object oriented", "git", "sql", "api", "apis", "database", "react",
      "node.js", "software", "coding", "debugging"]),
]
CATEGORY_BY_ID = {c[0]: c for c in CATEGORIES}
LANGUAGE_CATEGORIES = {c[0] for c in CATEGORIES if c[2] == "language"}
FALLBACK_CATEGORY = "software_engineer"
WEB_TITLE = re.compile(r"\bweb\b|website", re.I)
TRAINING_TITLE = re.compile(r"trainer|instructor|teacher|coach|\bfaculty\b|mentor", re.I)


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").casefold()


def _term_hits(terms, text: str) -> list[str]:
    hits = []
    for term in terms:
        if re.search(r"(?<![a-z0-9+#.])" + re.escape(term) + r"(?![a-z0-9+#])", text):
            hits.append(term)
    return hits


def title_categories(title: str) -> list[str]:
    """Function categories named by the title; language categories only if none; then the fallback."""
    text = _norm(title)
    matched = [c[0] for c in CATEGORIES if c[0] != FALLBACK_CATEGORY and re.search(c[3], text)]
    functions = [c for c in matched if c not in LANGUAGE_CATEGORIES]
    if functions:
        return functions
    if len(matched) == 1:
        return matched
    if len(matched) > 1:  # e.g. "Product Engineer (Java / Python)": a general software role
        return [FALLBACK_CATEGORY]
    if re.search(CATEGORY_BY_ID[FALLBACK_CATEGORY][3], text) or WEB_TITLE.search(text):
        return [FALLBACK_CATEGORY]
    return []


def assign_posting(title: str, role_type: str, evidence_text: str, *, has_role_evidence: bool,
                   title_verified: bool = True) -> dict:
    """Rule-based state for one posting. Returns {state, category, suggested, method, reasons, evidence}."""
    reasons, evidence = [], {}
    if role_type == "non_technical":
        return {"state": "excluded", "category": None, "suggested": None, "method": "role_type",
                "reasons": ["non_technical_role"], "evidence": {}}
    if role_type != "technical":
        reasons.append("role_type_unclear")
    if not title_verified:
        reasons.append("title_not_verified")
    if TRAINING_TITLE.search(title or ""):
        reasons.append("training_or_teaching_role")
    text = _norm(evidence_text)
    candidates = title_categories(title)
    for category in candidates:
        evidence[category] = _term_hits(CATEGORY_BY_ID[category][4], text)
    scores = {c: len(h) for c, h in evidence.items()}

    chosen, suggested = None, None
    if not candidates:
        reasons.append("generic_or_unrecognised_title")
        all_scores = {c[0]: len(_term_hits(c[4], text)) for c in CATEGORIES if c[0] != FALLBACK_CATEGORY}
        best = max(all_scores.items(), key=lambda kv: (kv[1], kv[0] == FALLBACK_CATEGORY))
        suggested = best[0] if best[1] >= 2 else None
    elif WEB_TITLE.search(title) and not re.search(r"front|back|full", _norm(title)):
        # "Web Developer" names the web, not the layer: the posting's own evidence decides.
        fe = _term_hits(CATEGORY_BY_ID["frontend_developer"][4], text)
        be = _term_hits(CATEGORY_BY_ID["backend_developer"][4], text)
        evidence.update({"frontend_developer": fe, "backend_developer": be})
        if fe and be:
            chosen = "fullstack_developer"
        elif fe:
            chosen = "frontend_developer"
        if chosen:
            evidence[chosen] = sorted(set(fe + be))
        else:
            reasons.append("web_title_without_layer_evidence")
    elif len(candidates) == 1:
        chosen = candidates[0]
    else:
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        if ranked[0][1] >= 3 and ranked[0][1] >= 2 * ranked[1][1]:
            chosen = ranked[0][0]
            reasons_note = "resolved_by_evidence_among:" + ",".join(candidates)
            evidence["resolution"] = [reasons_note]
        else:
            reasons.append("title_names_several_role_categories")
            suggested = ranked[0][0]

    if chosen and not has_role_evidence:
        reasons.append("no_role_specific_evidence")
    elif chosen and not (scores.get(chosen) or evidence.get(chosen)):
        reasons.append("evidence_does_not_support_title_category")
    if chosen and reasons:
        suggested, chosen = chosen, None
    if chosen:
        return {"state": "assigned", "category": chosen, "suggested": None, "method": "title_and_evidence",
                "reasons": [], "evidence": evidence}
    return {"state": "held_for_review", "category": None, "suggested": suggested, "method": "rules",
            "reasons": reasons or ["unresolved_consolidation"], "evidence": evidence}


# --- skill and company keys --------------------------------------------------------------------

SKILL_ALIASES = {
    "React": ["react", "react.js", "reactjs", "react js"], "Next.js": ["next.js", "nextjs", "next js"],
    "Node.js": ["node.js", "nodejs", "node js", "node"], "Express.js": ["express", "express.js", "expressjs"],
    "JavaScript": ["javascript", "java script", "js"], "TypeScript": ["typescript", "ts"],
    "Vue.js": ["vue", "vue.js", "vuejs"], "Angular": ["angular", "angularjs", "angular.js"],
    "HTML": ["html", "html5"], "CSS": ["css", "css3"], "REST APIs": ["rest", "rest api", "rest apis", "restful",
    "restful api", "restful apis", "restful services", "rest services", "rest apis design"],
    "OOP": ["oop", "oops", "object oriented programming", "object oriented", "oops concepts", "oop concepts",
            "object oriented programming oop", "object oriented programming oops"],
    "Data Structures and Algorithms": ["dsa", "data structures and algorithms", "data structures algorithms",
                                       "data structures & algorithms", "data structure and algorithms"],
    "Machine Learning": ["machine learning", "ml"], "Deep Learning": ["deep learning", "dl"],
    "Artificial Intelligence": ["artificial intelligence", "ai"], "Generative AI": ["generative ai", "genai",
    "gen ai"], "LLMs": ["llm", "llms", "large language models", "large language model"],
    "NLP": ["nlp", "natural language processing"], "Computer Vision": ["computer vision", "cv"],
    "AWS": ["aws", "amazon web services"], "GCP": ["gcp", "google cloud", "google cloud platform"],
    "Azure": ["azure", "microsoft azure"], "CI/CD": ["ci/cd", "ci cd", "cicd", "ci/cd pipelines", "ci cd pipelines"],
    "Docker": ["docker"], "Kubernetes": ["kubernetes", "k8s"], "Git": ["git"], "GitHub": ["github"],
    "SQL": ["sql"], "MySQL": ["mysql", "my sql"], "PostgreSQL": ["postgresql", "postgres"],
    "MongoDB": ["mongodb", "mongo db", "mongo"], "Python": ["python", "python3", "python 3"], "Java": ["java"],
    "C++": ["c++", "cpp"], "C": ["c"], "C#": ["c#", "c sharp"], ".NET": [".net", "dotnet", "dot net"],
    "Spring Boot": ["spring boot", "springboot"], "Django": ["django"], "Flask": ["flask"],
    "FastAPI": ["fastapi", "fast api"], "Power BI": ["power bi", "powerbi"], "Excel": ["excel", "ms excel",
    "microsoft excel", "advanced excel"], "Tableau": ["tableau"], "Pandas": ["pandas"], "NumPy": ["numpy"],
    "TensorFlow": ["tensorflow"], "PyTorch": ["pytorch"], "Scikit-learn": ["scikit learn", "sklearn",
    "scikit-learn"], "Linux": ["linux"], "Selenium": ["selenium"], "DBMS": ["dbms", "database management systems",
    "database management system"], "Operating Systems": ["operating systems", "os", "operating system"],
    "Computer Networks": ["computer networks", "computer networking", "networking"],
    "Microservices": ["microservices", "microservice architecture", "microservices architecture"],
    "Flutter": ["flutter"], "React Native": ["react native"], "Kotlin": ["kotlin"], "Swift": ["swift"],
    "Figma": ["figma"], "Tailwind CSS": ["tailwind", "tailwind css", "tailwindcss"],
}
_ALIAS_INDEX = {alias: canonical for canonical, aliases in SKILL_ALIASES.items() for alias in aliases}
FILLER_PREFIX = re.compile(r"^(strong|good|solid|basic|sound|excellent|hands on|working|in depth|deep|"
                           r"proficiency in|proficient in|knowledge of|understanding of|familiarity with|"
                           r"experience (with|in)|exposure to|expertise in)\s+")
FILLER_SUFFIX = re.compile(r"\s+(programming|language|languages|basics|fundamentals|framework|frameworks|library|"
                           r"skills?|concepts|knowledge|development)$")
SOFT_SKILLS = [
    ("Communication", r"communicat"), ("Teamwork and collaboration", r"team|collaborat"),
    ("Problem solving", r"problem[\s-]?solv"), ("Analytical thinking", r"analytic|logical|reasoning|critical thinking"),
    ("Leadership", r"leadership|lead\b"), ("Time management", r"time management|deadline|prioriti"),
    ("Adaptability", r"adaptab|flexib"), ("Attention to detail", r"detail"),
    ("Willingness to learn", r"learn|curio"), ("Ownership and initiative", r"ownership|initiative|self[\s-]?motivat|proactive"),
    ("Interpersonal skills", r"interpersonal"), ("Presentation skills", r"presentation"),
    ("Creativity", r"creativ"), ("Work ethic", r"work ethic|discipline|commitment"),
]


def skill_key(skill_text: str, specificity: str, category: str = "") -> tuple[str, str, str]:
    """(key, display name, group). Group: technical | soft_skill | language | general.

    A requirement the model categorised as soft_skill is treated as one even when
    the word-list specificity label said 'specific'.
    """
    base = normalize_skill(skill_text)
    if specificity == "specific" and category == "soft_skill":
        specificity = "soft_skill"
    if specificity == "language":
        return f"language:{base}", skill_text.strip(), "language"
    if specificity in ("soft_skill", "generic"):
        for name, pattern in SOFT_SKILLS:
            if re.search(pattern, base):
                return f"soft:{name.casefold()}", name, "soft_skill"
        if specificity == "soft_skill":
            return f"soft:{base}", skill_text.strip(), "soft_skill"
        return f"general:{base}", skill_text.strip(), "general"
    value = base
    for _ in range(2):
        value = FILLER_SUFFIX.sub("", FILLER_PREFIX.sub("", value)).strip()
    canonical = _ALIAS_INDEX.get(value) or _ALIAS_INDEX.get(base)
    if canonical:
        return f"tech:{canonical.casefold()}", canonical, "technical"
    return f"tech:{value or base}", skill_text.strip(), "technical"


LEGAL_SUFFIX = re.compile(r"\b(pvt|private|ltd|limited|llp|inc|llc|co|corp|corporation|opc)\b\.?", re.I)


def company_key(name: str | None) -> str:
    value = _norm(name or "unknown company")
    value = LEGAL_SUFFIX.sub(" ", value)
    return " ".join(re.sub(r"[^a-z0-9&+]+", " ", value).split()) or "unknown company"


# --- build -------------------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def classify(required: int, preferred: int, mentioned_only: bool, usable: int, group: str) -> str:
    if group == "soft_skill":
        return "mandatory_soft_skill"
    if group in ("language", "general"):
        return group
    if mentioned_only:
        return "mentioned"
    if usable <= 1:
        return "company_specific"
    if required * 2 > usable:
        return "common_required"
    if preferred * 2 > usable:
        return "common_preferred"
    return "additional_company_specific"


def sample_label(usable: int) -> str:
    return "insufficient_evidence" if usable <= 1 else "limited_evidence" if usable == 2 else "majority"


def build_catalogue(path) -> dict:
    """Rebuild consolidation and consensus from current extractions. Returns the build summary."""
    store.initialize(path)
    build_id = f"catalogue-{uuid.uuid4().hex[:12]}"
    with store.transaction(path) as db:
        for table in ("skill_company_evidence", "skill_consensus", "category_stats", "role_assignments"):
            db.execute(f"DELETE FROM {table}")
        for cid, name, family, _, _ in CATEGORIES:
            db.execute("INSERT INTO role_categories VALUES (?,?,?,?, 'proposed') ON CONFLICT (id) DO UPDATE SET "
                       "name=excluded.name, family=excluded.family, description=excluded.description",
                       (cid, name, family, f"{name} ({family}); rule set {RULES_VERSION}."))
        db.execute("INSERT INTO catalogue_builds VALUES (?,?,?, '{}')", (build_id, _now(), RULES_VERSION))
        rows = db.execute("""SELECT p.*, e.status AS extraction_status, e.id AS extraction_id, d.company AS page_company
            FROM current_extractions c JOIN document_extractions e ON e.id = c.extraction_id
            JOIN postings p ON p.extraction_id = e.id JOIN documents d ON d.id = p.document_id
            ORDER BY d.relative_path, p.position""").fetchall()
        reviews = {}
        for review in db.execute("SELECT * FROM role_assignment_reviews ORDER BY id"):
            reviews[(review["document_id"], review["original_title"])] = review  # latest decision wins
        overrides = {(r["document_id"], r["original_title"]): r["reason"]
                     for r in db.execute("SELECT * FROM role_type_overrides")}

        assignments = {}
        for posting in rows:
            role_reqs = db.execute("SELECT skill_text FROM requirements WHERE posting_id=? AND status='accepted'",
                                   (posting["id"],)).fetchall()
            details = db.execute("SELECT text, quote FROM posting_details WHERE posting_id=? AND status='accepted' "
                                 "AND kind='responsibility'", (posting["id"],)).fetchall()
            text = " \n ".join([r["skill_text"] for r in role_reqs] + [d["text"] + " " + d["quote"] for d in details])
            outcome = assign_posting(posting["original_title"], posting["role_type"], text,
                                     has_role_evidence=bool(role_reqs or details),
                                     title_verified=bool(posting["title_verified"]))
            key = (posting["document_id"], posting["original_title"])
            if key in overrides and outcome["state"] != "excluded":
                outcome["reasons"].append("role_type_override: " + overrides[key])
            if posting["extraction_status"] not in USABLE_STATUSES:
                outcome = {**outcome, "state": "unresolved", "category": None,
                           "suggested": outcome["category"] or outcome["suggested"],
                           "reasons": [f"extraction_{posting['extraction_status']}"] + outcome["reasons"]}
            review_status = "unreviewed"
            if key in reviews:
                review = reviews[key]
                review_status = "human_decision"
                state = {"assign": "assigned", "hold": "held_for_review", "exclude": "excluded"}[review["decision"]]
                outcome = {**outcome, "state": state, "category": review["category_id"],
                           "method": "human_review", "reasons": [f"human_review: {review['reason']}"]}
            assignments[posting["id"]] = (posting, outcome)
            db.execute("INSERT INTO role_assignments VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (posting["id"], build_id, posting["document_id"],
                        company_key(posting["company"] or posting["page_company"]), outcome["state"],
                        outcome["category"], outcome["suggested"], outcome["method"],
                        json.dumps(outcome["reasons"], ensure_ascii=False),
                        json.dumps(outcome["evidence"], ensure_ascii=False), review_status))

        # --- consensus per category ---
        by_category = defaultdict(list)
        for posting, outcome in assignments.values():
            if outcome["state"] == "assigned":
                by_category[outcome["category"]].append(posting)
        held_suggestions = defaultdict(int)
        for posting, outcome in assignments.values():
            if outcome["state"] in ("held_for_review", "unresolved") and outcome["suggested"]:
                held_suggestions[outcome["suggested"]] += 1
        for category_id, postings in sorted(by_category.items()):
            companies, usable = set(), set()
            evidence = defaultdict(lambda: defaultdict(lambda: {"strengths": set(), "ids": []}))
            names, groups = {}, {}
            needs_review_present = False
            documents_seen = set()
            for posting in postings:
                company = company_key(posting["company"] or posting["page_company"])
                companies.add(company)
                needs_review_present |= posting["extraction_status"] == "needs_review"
                reqs = db.execute("SELECT * FROM requirements WHERE posting_id=? AND status='accepted'",
                                  (posting["id"],)).fetchall()
                if posting["extraction_id"] not in documents_seen:  # all-roles items: once per notice
                    documents_seen.add(posting["extraction_id"])
                    reqs += db.execute("SELECT * FROM requirements WHERE extraction_id=? AND status='accepted' "
                                       "AND applicability='all_roles'", (posting["extraction_id"],)).fetchall()
                if reqs:
                    usable.add(company)
                for r in reqs:
                    key, name, group = skill_key(r["skill_text"], r["specificity"], r["category"])
                    names.setdefault(key, name); groups[key] = group
                    slot = evidence[key][company]
                    slot["strengths"].add(r["strength"]); slot["ids"].append(r["id"])
            n_usable = len(usable)
            for key in sorted(evidence):
                per_company = evidence[key]
                required = sum("required" in v["strengths"] for v in per_company.values())
                preferred = sum("preferred" in v["strengths"] for v in per_company.values())
                strongest = {c: max(v["strengths"], key=lambda s: STRENGTH_RANK.get(s, 0)) for c, v in per_company.items()}
                mentioned = sum(STRENGTH_RANK.get(s, 0) == 1 for s in strongest.values())
                mentioned_only = required == 0 and preferred == 0
                db.execute("INSERT INTO skill_consensus VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (category_id, key, build_id, names[key], groups[key], required, preferred, mentioned,
                            len(per_company), n_usable,
                            classify(required, preferred, mentioned_only, n_usable, groups[key])))
                for company, v in sorted(per_company.items()):
                    db.execute("INSERT INTO skill_company_evidence VALUES (?,?,?,?,?,?)",
                               (category_id, key, company, strongest[company], json.dumps(sorted(v["strengths"])),
                                json.dumps(sorted(v["ids"]))))
            reasons = []
            if needs_review_present:
                reasons.append("some source extractions are needs_review (not human-verified)")
            if held_suggestions.get(category_id):
                reasons.append(f"{held_suggestions[category_id]} held/unresolved posting(s) may belong here")
            reasons.append("role assignments are rule-based and not yet human-approved")
            db.execute("INSERT INTO category_stats VALUES (?,?,?,?,?,?,?,?,?)",
                       (category_id, build_id, len(companies), n_usable, len({p["document_id"] for p in postings}),
                        len(postings), sample_label(n_usable), 1, json.dumps(reasons)))
        summary = _summary(db)
        db.execute("UPDATE catalogue_builds SET summary_json=? WHERE id=?", (json.dumps(summary), build_id))
    summary["build_id"] = build_id
    return summary


def _summary(db) -> dict:
    one = lambda sql, args=(): db.execute(sql, args).fetchone()[0]
    job = "is_job_related=1 AND status='read'"
    current = ("FROM current_extractions c JOIN document_extractions e ON e.id=c.extraction_id")
    statuses = dict(db.execute(f"SELECT e.status, COUNT(*) {current} GROUP BY 1").fetchall())
    postings_current = "SELECT p.* FROM current_extractions c JOIN postings p ON p.extraction_id=c.extraction_id"
    return {
        "season": SEASON_LABEL,
        "source_pages": one("SELECT COUNT(*) FROM documents"),
        "non_job_pages_excluded": one(f"SELECT COUNT(*) FROM documents WHERE NOT ({job})"),
        "job_opportunities": one(f"SELECT COUNT(*) FROM documents WHERE {job}"),
        "distinct_companies_source": one(f"SELECT COUNT(DISTINCT company) FROM documents WHERE {job}"),
        "opportunities_with_extraction": sum(statuses.values()),
        "opportunities_not_yet_extracted": one(f"SELECT COUNT(*) FROM documents WHERE {job} AND id NOT IN "
                                               "(SELECT document_id FROM current_extractions)"),
        "extraction_status": statuses,
        "extracted_roles": one(f"SELECT COUNT(*) FROM ({postings_current})"),
        "distinct_original_titles": one(f"SELECT COUNT(DISTINCT original_title) FROM ({postings_current})"),
        "role_types": dict(db.execute(f"SELECT role_type, COUNT(*) FROM ({postings_current}) GROUP BY 1").fetchall()),
        "assignment_states": dict(db.execute("SELECT state, COUNT(*) FROM role_assignments GROUP BY 1").fetchall()),
        "consolidated_roles_with_postings": one("SELECT COUNT(*) FROM category_stats"),
        "sample_labels": dict(db.execute("SELECT sample_label, COUNT(*) FROM category_stats GROUP BY 1").fetchall()),
        "unattributed_requirements": one(f"SELECT COUNT(*) {current} JOIN requirements r ON r.extraction_id=e.id "
                                         "WHERE r.status='accepted' AND r.applicability='unattributed'"),
        "all_roles_requirements": one(f"SELECT COUNT(*) {current} JOIN requirements r ON r.extraction_id=e.id "
                                      "WHERE r.status='accepted' AND r.applicability='all_roles'"),
        "rejected_requirements": one(f"SELECT COUNT(*) {current} JOIN requirements r ON r.extraction_id=e.id "
                                     "WHERE r.status='rejected'"),
        "accepted_requirements": one(f"SELECT COUNT(*) {current} JOIN requirements r ON r.extraction_id=e.id "
                                     "WHERE r.status='accepted'"),
        "consensus_classes": dict(db.execute("SELECT consensus_class, COUNT(*) FROM skill_consensus "
                                             "GROUP BY 1").fetchall()),
    }


# --- export ------------------------------------------------------------------------------------

def export_catalogue(path) -> dict:
    """The full catalogue as plain data: consensus layer plus company-specific layer."""
    with store.transaction(path) as db:
        build = db.execute("SELECT * FROM catalogue_builds ORDER BY built_at DESC LIMIT 1").fetchone()
        roles = []
        for stats in db.execute("SELECT s.*, c.name, c.family, c.lifecycle FROM category_stats s "
                                "JOIN role_categories c ON c.id=s.category_id ORDER BY s.usable_companies DESC, c.name"):
            cid = stats["category_id"]
            skills = defaultdict(list)
            for s in db.execute("SELECT * FROM skill_consensus WHERE category_id=? ORDER BY "
                                "required_companies DESC, preferred_companies DESC, any_companies DESC, skill_name",
                                (cid,)):
                skills[s["consensus_class"]].append({
                    "skill": s["skill_name"], "group": s["skill_group"],
                    "required_by": s["required_companies"], "preferred_by": s["preferred_companies"],
                    "mentioned_by": s["mentioned_companies"], "evidenced_by": s["any_companies"],
                    "of_companies": s["usable_companies"],
                    "frequency": f"{s['required_companies']}/{s['usable_companies']} required, "
                                 f"{s['preferred_companies']}/{s['usable_companies']} preferred, "
                                 f"{s['any_companies']}/{s['usable_companies']} any"})
            companies = []
            for a in db.execute("""SELECT a.*, p.original_title, p.company, p.role_type, p.model_role_type,
                    d.file_name, d.company AS page_company, d.page_category, d.fields_json, d.batch_line,
                    d.apply_before_date, e.status AS extraction_status, p.extraction_id
                    FROM role_assignments a JOIN postings p ON p.id=a.posting_id JOIN documents d ON d.id=a.document_id
                    JOIN document_extractions e ON e.id=p.extraction_id
                    WHERE a.category_id=? AND a.state='assigned' ORDER BY a.company_key, p.original_title""", (cid,)):
                fields = json.loads(a["fields_json"])
                requirements = [dict(skill=r["skill_text"], strength=r["strength"], category=r["category"],
                                     specificity=r["specificity"], applies_to=r["applicability"], quote=r["quote"])
                                for r in db.execute("SELECT * FROM requirements WHERE status='accepted' AND "
                                                    "(posting_id=? OR (extraction_id=? AND applicability='all_roles'))",
                                                    (a["posting_id"], a["extraction_id"]))]
                details = defaultdict(list)
                for d in db.execute("SELECT kind, text, quote FROM posting_details WHERE posting_id=? AND "
                                    "status='accepted'", (a["posting_id"],)):
                    details[d["kind"]].append({"text": d["text"], "quote": d["quote"]})
                companies.append({
                    "company": a["company"] or a["page_company"], "company_key": a["company_key"],
                    "original_title": a["original_title"], "source_file": a["file_name"],
                    "opportunity_type": a["page_category"], "drive_code": fields.get("drive_code"),
                    "eligibility": fields.get("eligibility"), "batch": a["batch_line"],
                    "salary_package": fields.get("salary_package"), "apply_before": a["apply_before_date"],
                    "extraction_status": a["extraction_status"], "review_status": a["review_status"],
                    "responsibilities": details["responsibility"], "education": details["education"],
                    "experience": details["experience"], "requirements": requirements})
            roles.append({
                "role_id": cid, "role_name": stats["name"], "family": stats["family"],
                "category_lifecycle": stats["lifecycle"],
                "distinct_companies": stats["companies"], "companies_with_usable_evidence": stats["usable_companies"],
                "source_opportunities": stats["opportunities"], "postings": stats["postings"],
                "evidence_level": stats["sample_label"], "provisional": bool(stats["provisional"]),
                "provisional_reasons": json.loads(stats["provisional_reasons_json"]),
                "original_titles": sorted({c["original_title"] for c in companies}),
                "mandatory_soft_skills": skills["mandatory_soft_skill"],
                "common_required_skills": skills["common_required"],
                "common_preferred_skills": skills["common_preferred"],
                "additional_company_specific_skills": skills["additional_company_specific"] + skills["company_specific"],
                "mentioned_skills": skills["mentioned"],
                "language_requirements": skills["language"], "general_expectations": skills["general"],
                "company_requirements": companies})
        unplaced = [dict(r) for r in db.execute("""SELECT a.state, a.suggested_category_id, a.reasons_json, p.original_title,
                COALESCE(p.company, d.company) AS company, d.file_name, p.role_type FROM role_assignments a
                JOIN postings p ON p.id=a.posting_id JOIN documents d ON d.id=a.document_id
                WHERE a.state <> 'assigned' ORDER BY a.state, d.file_name""")]
        for row in unplaced:
            row["reasons"] = json.loads(row.pop("reasons_json"))
        not_extracted = [dict(r) for r in db.execute("""SELECT d.file_name, d.company, e.status, e.failure_category
                FROM documents d LEFT JOIN current_extractions c ON c.document_id=d.id
                LEFT JOIN document_extractions e ON e.id=c.extraction_id
                WHERE d.is_job_related=1 AND d.status='read' AND (e.id IS NULL OR e.status IN ('failed','incomplete'))
                ORDER BY d.file_name""")]
    return {"rules_version": RULES_VERSION, "season": SEASON_LABEL, "build_id": build["id"] if build else None,
            "built_at": build["built_at"] if build else None,
            "summary": json.loads(build["summary_json"]) if build else {},
            "consensus_rules": {
                "unit": "distinct companies with usable evidence (complete or needs_review extraction, "
                        "at least one accepted requirement)",
                "common_required": "explicitly required by more than 50% of usable companies",
                "common_preferred": "explicitly preferred by more than 50% (never merged with required)",
                "additional_company_specific": "required or preferred by 50% or fewer, or by the only company",
                "mentioned": "never explicitly required or preferred; never promoted by frequency",
                "mandatory_soft_skill": "soft skills are mandatory by product decision; source counts unchanged",
                "evidence_levels": {"insufficient_evidence": "1 company", "limited_evidence": "2 companies",
                                    "majority": "3 or more companies"}},
            "roles": roles, "postings_not_in_catalogue": unplaced,
            "opportunities_without_usable_extraction": not_extracted}


def load_catalogue(json_path) -> dict:
    """Read an exported catalogue (for the student-facing analyzer integration)."""
    return json.loads(Path(json_path).read_text(encoding="utf-8"))


def record_review(path, *, document_id, original_title, decision, reviewer, reason, category_id=None) -> None:
    """A human decision for one posting; applied on the next build. History is kept."""
    if not reviewer.strip() or not reason.strip():
        raise ValueError("Reviewer and reason are required.")
    if decision == "assign" and category_id not in CATEGORY_BY_ID:
        raise ValueError(f"Unknown category {category_id!r}.")
    with store.transaction(path) as db:
        if not db.execute("SELECT 1 FROM postings WHERE document_id=? AND original_title=?",
                          (document_id, original_title)).fetchone():
            raise ValueError("No posting with that document and original title.")
        db.execute("INSERT INTO role_assignment_reviews (document_id, original_title, decision, category_id, reviewer, "
                   "reason, created_at) VALUES (?,?,?,?,?,?,?)",
                   (document_id, original_title, decision, category_id if decision == "assign" else None,
                    reviewer.strip(), reason.strip(), _now()))


def report_markdown(catalogue: dict) -> str:
    s = catalogue["summary"]
    lines = ["# ResumeX placement role catalogue", "", f"_{catalogue['season']}_", "",
             f"Build `{catalogue['build_id']}` - rules `{catalogue['rules_version']}` - {catalogue['built_at']}", "",
             "**Status: provisional.** Role assignments are rule-based and have not been approved by a human "
             "reviewer; most source extractions are `needs_review`.", "", "## Coverage", ""]
    rows = [("Source pages", s["source_pages"]), ("Non-job pages excluded", s["non_job_pages_excluded"]),
            ("Job opportunities", s["job_opportunities"]),
            ("Distinct companies (page titles)", s["distinct_companies_source"]),
            ("Opportunities with an extraction", s["opportunities_with_extraction"]),
            ("Opportunities not yet extracted", s["opportunities_not_yet_extracted"])]
    rows += [(f"Extraction status: {k}", v) for k, v in sorted(s["extraction_status"].items())]
    rows += [("Extracted roles (postings)", s["extracted_roles"]),
             ("Distinct original titles (extracted)", s["distinct_original_titles"])]
    rows += [(f"Role type: {k}", v) for k, v in sorted(s["role_types"].items())]
    rows += [(f"Postings {k.replace('_', ' ')}", v) for k, v in sorted(s["assignment_states"].items())]
    rows += [("Consolidated roles with assigned postings", s["consolidated_roles_with_postings"])]
    rows += [(f"Roles with {k.replace('_', ' ')}", v) for k, v in sorted(s["sample_labels"].items())]
    rows += [("Accepted requirements", s["accepted_requirements"]), ("Rejected skill items", s["rejected_requirements"]),
             ("Unattributed requirements (excluded from consensus)", s["unattributed_requirements"]),
             ("All-roles requirements (counted once per company)", s["all_roles_requirements"])]
    lines += ["| Measure | Count |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rows]

    def skill_list(items, limit=12):
        return "; ".join(f"{i['skill']} ({i['required_by']} req / {i['preferred_by']} pref / "
                         f"{i['evidenced_by']} any, of {i['of_companies']})" for i in items[:limit]) or "none"

    for role in catalogue["roles"]:
        lines += ["", f"## {role['role_name']} (`{role['role_id']}`)",
                  f"{role['distinct_companies']} companies ({role['companies_with_usable_evidence']} with usable "
                  f"evidence) - {role['source_opportunities']} opportunities - {role['postings']} postings - "
                  f"evidence level **{role['evidence_level']}** - provisional",
                  f"Original titles: {', '.join(role['original_titles'])}", "",
                  f"- **Mandatory soft skills:** {skill_list(role['mandatory_soft_skills'])}",
                  f"- **Common required:** {skill_list(role['common_required_skills'])}",
                  f"- **Common preferred:** {skill_list(role['common_preferred_skills'])}",
                  f"- **Additional / company-specific:** {skill_list(role['additional_company_specific_skills'], 15)}",
                  f"- **Mentioned only:** {skill_list(role['mentioned_skills'], 15)}",
                  f"- **Language:** {skill_list(role['language_requirements'])}"]
    held = [p for p in catalogue["postings_not_in_catalogue"]]
    lines += ["", "## Postings not in the technical catalogue", "",
              "| State | File | Company | Title | Role type | Suggested | Reasons |", "|---|---|---|---|---|---|---|"]
    for p in held:
        lines.append(f"| {p['state']} | `{p['file_name']}` | {p['company']} | {p['original_title']} | {p['role_type']} "
                     f"| {p['suggested_category_id'] or ''} | {'; '.join(p['reasons'])} |")
    lines += ["", "## Opportunities without a usable extraction", ""]
    lines += [f"- `{o['file_name']}` {o['company']}: {o['status'] or 'not extracted'} {o['failure_category'] or ''}"
              for o in catalogue["opportunities_without_usable_extraction"]] or ["- none"]
    return "\n".join(lines) + "\n"
