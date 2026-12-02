"""Additional Normal Roadmap evidence from validated, project-scoped activities."""

import re

from app.capability_reasoning import technology_name
from app.competency_requirements import ASSERTION_BREAK, action_view
from app.full_stack_preparation import DATABASE, FRONTEND


TOKENIZATION = re.compile(
    r"\b(?:preprocessed|processed|prepared)\b"
    r"[^.;]{0,105}\b(?:text(?:ual data)?|sentences|reviews|documents|corpus)\b"
    r"[^.;]{0,30}\b(?:using|with|by)\s+(?:custom\s+)?(?:tokeni[sz](?:ation|ing)|word indexing|sequence padding|token sequences?)\b"
    r"|\b(?:implemented|applied)\s+(?:custom\s+)?(?:tokeni[sz]ation|word indexing|sequence padding)\s+"
    r"(?:to|for|on)\s+(?:the\s+)?(?:text|sentences|reviews|documents|corpus)\b"
    r"|\btokeni[sz]ed\s+(?:(?:the|raw|movie|customer)\s+){0,3}(?:text|sentences|reviews|documents)\b", re.I,
)
CLASSIFICATION = re.compile(
    r"\b(?:built|developed|implemented|trained|fitted)\b[^.;]{0,90}"
    r"\b(?:sentiment (?:analysis model|classifier)|text classifier|classification model)\b"
    r"[^.;]{0,95}\b(?:classif\w*|categoris\w*|categoriz\w*|predict\w*)\b"
    r"[^.;]{0,65}\b(?:reviews|text|messages|sentences|documents|labels|sentiment)\b"
    r"|\b(?:trained|fitted|built|developed)\s+(?:(?:a|an|the|custom|binary|multiclass|RNN|neural)\s+){0,4}"
    r"(?:text|sentiment) classifier\b"
    r"|\b(?:classified|categorized|categorised)\b[^.;]{0,40}\b(?:reviews|text|messages|documents)\b"
    r"[^.;]{0,40}\b(?:positive|negative|labels|categories)\b", re.I,
)
MODEL_CHECK = re.compile(
    r"\b(?:evaluated|validated|tested|benchmarked|compared)\b[^.;]{0,75}"
    r"\b(?:model|classifier|predictions?|performance)\b", re.I,
)
PREPROCESSING = re.compile(
    r"\b(?:preprocessed|prepared|cleaned|transformed)\b[^.;]{0,55}\b(?:data|dataset|records|features)\b"
    r"[^.;]{0,105}\b(?:encoding|encoded|scaling|scaled|feature engineering|exploratory data analysis|EDA)\b", re.I,
)
SEGMENT_ANALYSIS = re.compile(
    r"\b(?:analyzed|analysed|compared|evaluated|extracted)\b[^.;]{0,100}\b(?:risk|trends?|insights|performance|patterns)\b"
    r"[^.;]{0,80}\b(?:through|across|\bby\b|between|versus|vs\b)\b"
    r"[^.;]{0,75}\b(?:segments?|regions?|groups?|cohorts?|loans?|customers?|categories|classes)\b", re.I,
)
INTEGRATED_API = re.compile(r"\b(?:integrated|connected|wired|linked)\b[^.;]{0,100}"
                            r"\b(?:REST(?:ful)? APIs?|HTTP endpoints?|API endpoints?|backend services?)\b", re.I)
INTERACTIVE_UI = re.compile(r"\binteractive\s+(?:(?:React|Vue|Angular)\s+)?(?:dashboards?|forms?|interfaces?)\b", re.I)
DEPLOYMENT = re.compile(r"\b(?:containeri[sz]ed\s+(?:Docker\s+)?deployment|deployed\b[^.;]{0,70}\b(?:app(?:lication)?|service|backend)\b)", re.I)
STRUCTURED_EXCHANGE = re.compile(
    r"\b(?:parsed|serialized|serialised|validated|returned|handled|generated)\s+"
    r"(?:(?:structured|API)\s+)?(?:JSON (?:requests?|responses?|payloads?)|structured (?:requests?|responses?|payloads?))\b", re.I,
)
EDA = re.compile(r"\b(?:performed|conducted|carried out)\s+(?:an?\s+)?(?:exploratory data analysis|EDA)\b", re.I)
TUTORIAL = re.compile(r"\b(?:followed|copied|replicated)\b[^.;]{0,80}\b(?:tutorial|walkthrough|example)\b|\b(?:tutorial|walkthrough)\s+(?:project|exercise)\b", re.I)
UNSUPPORTED = re.compile(r"\b(?:not|never)\s+(?:implemented|used|built|tested|deployed|trained)\b|\b(?:without|todo|planned|proposed)\b", re.I)


def normal_roadmap_evidence(role_id, profile, validator, current):
    topics, project_topics = {}, {}
    nlp_project = None

    def record(target, key, state, evidence, **details):
        if (current.get(key, {}).get("relationship") != "direct"
                and (key not in target or state == "direct")):
            target[key] = {"relationship": state, "evidence": evidence, **details}

    for entry in profile.projects:
        if TUTORIAL.search(entry.source.excerpt):
            continue
        scoped = {}
        classifications = []
        for ref in entry.demonstrated_capabilities:
            quote = validator.activity_quote(ref)
            if TUTORIAL.search(quote) or UNSUPPORTED.search(quote):
                continue
            assertions = ASSERTION_BREAK.split(action_view(quote))
            if role_id == "ai-ml:nlp":
                if any(TOKENIZATION.search(text) for text in assertions):
                    record(topics, "text/tokenization", "direct", quote)
                if any(CLASSIFICATION.search(text) for text in assertions):
                    record(topics, "tasks/text-classification", "direct", quote)
                    classifications.append(quote)
                if any(MODEL_CHECK.search(text) for text in assertions):
                    record(scoped, "evaluation/evaluation-metrics", "transferable", quote,
                           check="Use existing classifier predictions to calculate two metrics and explain one error. If you did not retain predictions, use a small labeled sample.")
            elif role_id == "data-analyst":
                if any(PREPROCESSING.search(text) for text in assertions):
                    record(topics, "cleaning/data-validation", "transferable", quote,
                           check="Choose one field from your dataset. Check its type and allowed values, flag one invalid example, and verify the rule against a valid row.")
                if any(SEGMENT_ANALYSIS.search(text) or EDA.search(text) for text in assertions):
                    record(topics, "analysis/trend-analysis", "transferable", quote,
                           check="Compare one KPI across two periods and one segment. Explain whether the segment supports the observed change and name one limitation.")
            elif role_id == "full-stack":
                for text in assertions:
                    tools = {technology_name(link.name) for link in entry.technologies
                             if link.relationship == "inline" and link.activity == ref
                             and link.evidence.excerpt.casefold() in text.casefold()}
                    frontend = FRONTEND & tools
                    database = DATABASE & tools
                    if INTEGRATED_API.search(text):
                        if frontend:
                            record(scoped, "integration/client-api", "transferable", quote,
                                   check="Trace one existing browser request in DevTools and explain how its response updates the interface.")
                            if INTERACTIVE_UI.search(text):
                                record(scoped, "frontend/component-state", "transferable", quote,
                                       check="Use an existing dashboard control to trace one state change and verify that resetting it restores the initial view.")
                        if len(database) == 1:
                            record(scoped, "database/persistence", "transferable", quote, technology=next(iter(database)),
                                   check="Trace one existing record through the application and database. Verify it remains readable after restarting the service.")
                    if DEPLOYMENT.search(text) and "docker" in tools:
                        record(scoped, "deploy/release", "transferable", quote,
                               check="Start the existing container in a test environment and run one smoke check. Identify the required configuration and a rollback step.")
                    if STRUCTURED_EXCHANGE.search(text):
                        record(scoped, "apis/json", "transferable", quote)
        if role_id == "full-stack" and scoped:
            project_topics[entry.source.block_id] = scoped
        if role_id == "ai-ml:nlp" and classifications:
            for key, evidence in scoped.items():
                topics.setdefault(key, evidence)
            if nlp_project is None:
                nlp_project = {
                    "kind": "role", "title": entry.source.excerpt.split("|")[0].strip(),
                    "evidence": classifications[0],
                    "upgrade_check": "Extend the existing classifier with a pretrained transformer. Reuse the coursework exercises, compare the baseline and transformer on the same held-out split, and document the metrics and one error pattern.",
                }
    result = {}
    if topics:
        result["contextual_topics"] = topics
    if project_topics:
        result["project_topics"] = project_topics
    if nlp_project:
        result["project"] = nlp_project
    return result
