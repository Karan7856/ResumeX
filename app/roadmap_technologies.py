"""Recognize technology familiarity for planning without changing scoring."""

import re

from app.learning_assessment import LIST_OR_EXPOSURE


TECHNOLOGIES = """
Python|Java|Spring Boot|FastAPI|JavaScript|TypeScript|Node.js|Express|Django|Go|
PostgreSQL|MySQL|React|Vue|Angular|Excel|Google Sheets|Power BI|Tableau|
Chroma|pgvector|Qdrant|Selenium|Playwright|Cypress|Postman|REST Assured|
HubSpot|Salesforce|Airflow|Prefect|Dagster|Matplotlib|Seaborn|
AWS|Azure|GCP|Terraform|CloudFormation|GitHub Actions|GitLab CI|Jenkins|
RabbitMQ|Kafka|PyTorch|TensorFlow|LangGraph
"""
ALIASES = {
    "Node.js": r"node\.js|nodejs",
    "Express": r"(?-i:Express)(?:\.js)?|express\.js",
    "Go": r"golang|(?-i:Go)(?=\s+(?:language|services?|apis?|programming|backends?|modules?)\b)",
    "JavaScript": r"javascript|java\s*script",
    "FastAPI": r"fast\s*api",
    "PostgreSQL": r"postgres(?:ql)?",
    "Power BI": r"power\s*bi",
    "Vue": r"vue(?:\.js)?",
    "Chroma": r"chroma(?:db)?",
    "AWS": r"aws|amazon web services",
    "GCP": r"gcp|google cloud(?: platform)?",
}
PATTERNS = {
    name: re.compile(rf"(?<!\w)(?:{ALIASES.get(name, re.escape(name))})(?!\w)", re.I)
    for name in TECHNOLOGIES.replace("\n", "").strip().split("|")
}


EXPRESS_CONTEXT = re.compile(
    r"\bexpress\.js\b|\bnode(?:\.js|js)\b|"
    r"\b(?:using|with|in|via)\s+express\b|"
    r"\bexpress\s+(?:routes?|middleware|apis?|framework|services?)\b|"
    r"^\s*(?:skills|tools|stack|frameworks|technologies)\s*:", re.I
)


def technology_evidence(clauses, match_evidence):
    result = {}
    for name, pattern in PATTERNS.items():
        candidates = [clause for clause in clauses if EXPRESS_CONTEXT.search(clause)] if name == "Express" else clauses
        practical = [clause for clause in candidates if not LIST_OR_EXPOSURE.search(clause)]
        state, evidence = match_evidence(pattern, practical)
        if state != "applied":
            state, evidence = match_evidence(pattern, candidates)
            if state == "applied":
                state = "listed"
        if state != "missing":
            result[name] = {"status": state, "evidence": evidence}
    return result
