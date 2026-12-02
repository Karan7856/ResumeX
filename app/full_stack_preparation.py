"""Project-scoped signals for learning. The scorer does not consume this projection."""
import re

from app.capability_reasoning import capability_proofs, technology_name
from app.candidate_profile import EvidenceValidator


FRONTEND = {"react", "vue", "angular"}
BACKEND = {"express", "fastapi", "django", "spring boot"}
DATABASE = {"postgresql", "mysql", "mongodb"}
OUTCOMES = {
    "security/authentication": "activity:security/authentication",
    "security/authorization": "activity:security/authorization",
    "deploy/logging": "activity:deployment/structured-logs",
    "database/persistence": "activity:database/persistence",
    "database/document-model": "activity:database/document-model",
    "integration/client-api": "activity:integration/client-api",
    "web/css": "activity:web/responsive-layout",
}
LANGUAGES = {"python", "java", "javascript", "typescript"}
STACK_ALIASES = {"mern": ("mongodb", "express", "react", "node.js")}
BACKEND_CAPABILITIES = {"backend_framework", "backend_implementation", "rest_api"}
ROLE_OUTCOMES = BACKEND_CAPABILITIES | set(OUTCOMES.values()) | {"json_exchange", "request_validation",
    "activity:frontend/react", "activity:frontend/component-state", "activity:testing/integration-tests",
    "activity:testing/unit-tests"}

# These checks apply only to validated implementation activities. In particular,
# a deployment technology or skill-list entry cannot satisfy a deployment task.
OPERATION = re.compile(r"\bdeployed\s+(?:(?:the|a|an|my|our)\s+)?"
                       r"(?:(?:full.stack|web|production|containerized)\s+){0,2}"
                       r"(?:app(?:lication)?|service|backend|website|frontend)\b", re.I)
def full_stack_evidence(profile, blocks):
    validator = EvidenceValidator(blocks)
    proofs = capability_proofs(profile, validator)
    topics = {}
    projects = []

    def record(key, refs, relationship="direct", technology=None):
        if key not in topics or topics[key]["relationship"] != "direct" and relationship == "direct":
            topics[key] = {"relationship": relationship, "evidence": " ".join(ref.excerpt for ref in refs)[:600],
                           "evidence_ids": [ref.block_id for ref in refs]}
            if technology:
                topics[key]["technology"] = technology

    languages = {}
    for proof in proofs:
        if proof.capability == "programming" and proof.technology in LANGUAGES:
            languages.setdefault(proof.technology, {"relationship": proof.relationship,
                                                    "evidence": proof.evidence[0].excerpt[:240],
                                                    "technology": proof.technology})
        if proof.relationship == "direct":
            for topic, capability in OUTCOMES.items():
                if proof.capability == capability:
                    entry = next(entry for entry in (*profile.projects, *profile.work_experience, *profile.training)
                                 if entry.source == proof.entry)
                    if topic == "integration/client-api" and any(technology_name(link.name) == "react native"
                            and link.activity in proof.evidence for link in entry.technologies):
                        continue
                    databases = {technology_name(link.name) for link in entry.technologies
                                 if link.relationship == "inline" and link.activity in proof.evidence
                                 and technology_name(link.name) in DATABASE}
                    tool = next(iter(databases)) if len(databases) == 1 and topic == "database/persistence" else None
                    # Schema design in a document store establishes relevant design experience,
                    # but does not necessarily demonstrate choosing between embedding and referencing.
                    relationship = "transferable" if topic == "database/document-model" else "direct"
                    record(topic, proof.evidence, relationship, tool)

    for entry in (*profile.projects, *profile.work_experience):
        tools = {}
        tool_evidence = {}
        example = None
        for link in entry.technologies:
            name = technology_name(link.name)
            if link.activity not in entry.demonstrated_capabilities or link.relationship == "uncertain":
                continue
            # Prefer an inline link to a stack declaration when both exist.
            strength = 2 if link.relationship == "inline" else 1
            if strength > tools.get(name, 0):
                tools[name] = strength
                tool_evidence[name] = link.evidence.excerpt[:240]
            for tool in STACK_ALIASES.get(name, ()):
                if tool not in tools:
                    tools[tool] = 1
                    tool_evidence[tool] = link.evidence.excerpt[:240]
            if name in BACKEND | FRONTEND or name in STACK_ALIASES:
                example = example or link.activity
        for ref in entry.demonstrated_capabilities:
            if OPERATION.search(ref.excerpt):
                record("deploy/release", (ref,), "partial")
        if (entry in profile.projects and example and ("react native" not in tools or FRONTEND & tools.keys())
                and (FRONTEND & tools.keys() or BACKEND & tools.keys())):
            outcomes = {proof.capability for proof in proofs if proof.entry == entry.source and proof.relationship == "direct"}
            projects.append({"sourceId": entry.source.block_id, "title": entry.source.excerpt.split("|")[0].strip()[:100],
                             "evidence": validator.activity_quote(example), "tools": tools,
                             "toolEvidence": tool_evidence, "backendProof": bool(outcomes & BACKEND_CAPABILITIES),
                             "implementationCoverage": len(outcomes & ROLE_OUTCOMES)})

    return {"projects": projects, "topics": topics, "languages": languages}
