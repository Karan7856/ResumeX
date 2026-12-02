"""Validated contextual assessments and a local, optional roadmap projection."""
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from app.capability_reasoning import TECHNOLOGY_CATEGORIES, capability_proofs, technology_name
from app.candidate_profile import (
    CandidateExtractor, CandidateProfile, Contract, EvidenceRef, EvidenceValidator, extract_candidate_locally,
)
from app.competency_requirements import COMPETENCY_ALIASES, MANUAL_ASSESSMENT
from app.profile_matching import DEFINITIONS, curriculum
from app.resume_source import extract_source_blocks
from app.roadmap_technologies import PATTERNS


logger = logging.getLogger(__name__)
MAPPING_VERSION = "contextual-competency/5"
RAG_COMPETENCY = "rag/retrieval-augmented-generation"

# Each approved competency opts into specific reusable capability proofs.
# Framework and language topics also require a match to configured alternatives.
COMPETENCY_REQUIREMENTS = {
    RAG_COMPETENCY: "rag_pipeline",
    "llm/llm-api": "model_api", "integration/model-api": "model_api",
    "apis/http": "rest_api", "apis/rest-api": "rest_api", "apis/json": "json_exchange",
    "apis/fastapi": "backend_framework", "backend/fastapi": "backend_framework",
    "backend/request-validation": "request_validation",
    "apis/response-validation": "response_validation", "integration/response-validation": "response_validation",
    "ingestion/document-chunking": "document_chunking",
    "retrieval/embeddings": "semantic_embeddings", "retrieval/vector-search": "vector_search",
    "evaluation/cross-validation": "cross_validation", "evaluation/evaluation-metrics": "model_metrics",
    "evaluation/output-quality": "model_quality",
    "eval/retrieval-relevance": "retrieval_metrics", "eval/groundedness": "grounding_metrics",
    "containers/docker": "container_deployment", "deployment/docker": "container_deployment",
    "delivery/model-deployment": "model_deployment",
    **dict.fromkeys(("python/python", "python/functions", "python/exception-handling",
                     "apis/python", "language/python", "language/exception-handling",
                     "javascript/javascript", "web/javascript", "scripting/python"), "programming"),
    **COMPETENCY_ALIASES,
}
PROGRAMMING_PREREQUISITES = {"python/functions", "python/exception-handling", "language/exception-handling"}
TECHNOLOGY_BOUND = {"programming", "backend_framework", "container_deployment"}
PROJECT_REQUIREMENTS = {
    "ai-ml:rag": ("rag_pipeline", "model_api"),
    "ai-ml:applied-ai": ("model_api",),
    "ai-ml:agents": ("activity:workflow/tool-orchestration", "model_api"),
    "ai-ml:ml": ("activity:training/model-training", "activity:delivery/model-serving"),
    "data-engineer": ("data_pipeline_project", "activity:pipelines/etl", "activity:pipelines/data-ingestion"),
    "backend": ("backend_framework", "backend_implementation"),
    "full-stack": ("backend_framework", "backend_implementation"),
    "frontend": ("activity:frontend/react", "activity:frameworks/components"),
    "data-analyst": ("activity:dashboards/dashboards", "activity:dashboards/power-bi"),
    "data-scientist": ("activity:modeling/classification", "activity:modeling/feature-engineering"),
    "cloud-devops": ("container_deployment",),
    "ai-ml:mlops": ("model_deployment", "container_deployment"),
    "ai-ml:nlp": ("activity:tasks/text-classification", "activity:text/tokenization"),
    "ai-ml:vision": ("activity:detection/object-detection", "activity:vision-models/image-classification"),
    "ai-ml:voice": ("activity:asr/speech-recognition", "activity:tts/speech-synthesis"),
    "qa": ("activity:automation/selenium", "activity:test-design/test-cases"),
    "sales": ("activity:prospecting/lead-qualification", "activity:prospecting/lead-generation", "activity:pipeline/crm"),
}
PROJECT_EXTENSION_TOPICS = {
    "rag_pipeline": ("eval/retrieval-relevance", "eval/groundedness", "rag/source-citations"),
    "model_api": ("integration/response-validation", "llm/context-window",
                  "rag/retrieval-augmented-generation", "evaluation/prompt-regression-tests"),
    "activity:workflow/tool-orchestration": ("tools/argument-validation", "state/retries", "eval/task-success-rate"),
    "activity:training/model-training": ("evaluation/cross-validation", "features/data-leakage",
                                         "delivery/model-serving", "delivery/model-deployment"),
    "activity:delivery/model-serving": ("delivery/model-deployment", "evaluation/evaluation-metrics"),
    "data_pipeline_project": ("quality/data-validation", "pipelines/idempotency", "orchestration/retries"),
    "backend_framework": ("apis/error-handling", "testing/integration-tests", "security/authorization"),
    "backend_implementation": ("apis/error-handling", "testing/integration-tests", "security/authorization"),
}


class CompetencyAssessment(Contract):
    competency_id: str
    relationship: Literal["direct", "transferable", "mentioned", "unknown"]
    reason_code: Literal["topic_activity", "project_capability", "related_capability", "technology_mention",
                         "insufficient_evidence", "manual_assessment_required"]
    evidence: tuple[EvidenceRef, ...] = Field(default=(), max_length=4)
    technology: str | None = None
    uncertainty: Literal["insufficient_evidence", "manual_assessment_required"] | None = None


class LearningAssessment(Contract):
    schema_version: Literal["learning-assessment/v1"] = "learning-assessment/v1"
    role_id: str
    curriculum_version: str
    competencies: tuple[CompetencyAssessment, ...]


def _curriculum(role_id):
    stages = curriculum(role_id, DEFINITIONS[role_id])
    version = hashlib.sha256(json.dumps(stages, sort_keys=True).encode()).hexdigest()
    topics = {f"{stage['id']}/{skill['id']}": skill["options"] for stage in stages for skill in stage["skills"]}
    return version, topics


def _alternatives(key, options, topics):
    if key in {"python/functions", "python/exception-handling"}:
        options = topics["python/python"]
    elif key == "language/exception-handling":
        options = topics["language/python"]
    return {technology_name(option) for option in options}


def _assess(role_id, profile, validator, proofs):
    version, topics = _curriculum(role_id)
    model_proofs = [proof for proof in proofs if proof.capability == "model_api" and proof.relationship == "direct"]
    model_provider = next((proof.technology for proof in model_proofs if proof.technology), None)
    if not model_provider:
        model_activities = {ref for proof in model_proofs for ref in proof.evidence}
        model_provider = next((technology_name(link.name)
                               for entry in (*profile.projects, *profile.work_experience, *profile.training)
                               for link in entry.technologies
                               if link.relationship == "inline" and link.activity in model_activities
                               and technology_name(link.name) in TECHNOLOGY_CATEGORIES["model_provider"]), None)
    mentions = sorted(profile.mentioned_technologies,
                      key=lambda tool: (validator.resolve(tool.evidence).order, tool.name, tool.evidence.excerpt))
    assessments = []
    for key, options in sorted(topics.items()):
        capability = COMPETENCY_REQUIREMENTS.get(key)
        alternatives = _alternatives(key, options, topics)
        proof = next((proof for proof in proofs if proof.capability == capability
                      and (capability not in TECHNOLOGY_BOUND or proof.technology in alternatives)), None)
        if not proof and key in {"web/javascript", "javascript/javascript"}:
            proof = next((item for item in proofs if item.capability == "js_ecosystem"), None)
        mention = next((tool.evidence for tool in mentions if technology_name(tool.name) in alternatives), None)
        if proof:
            reason = ("related_capability" if proof.relationship == "transferable" else
                      "project_capability" if proof.technology else "topic_activity")
            frontend_tools = ({technology_name(tool) for ref in proof.evidence
                               for tool in re.findall(r"\b(?:React|Vue|Angular)\b", ref.excerpt, re.I)}
                              if key in {"frontend/react", "frameworks/react"} else set())
            item = CompetencyAssessment(competency_id=key, relationship=proof.relationship,
                                        reason_code=reason, evidence=proof.evidence,
                                        technology=(proof.technology if capability in TECHNOLOGY_BOUND and proof.capability != "js_ecosystem" else
                                                    model_provider if capability == "model_api" else
                                                    next(iter(frontend_tools)) if len(frontend_tools) == 1 else None))
        elif capability in TECHNOLOGY_BOUND and mention and key not in PROGRAMMING_PREREQUISITES:
            item = CompetencyAssessment(competency_id=key, relationship="mentioned",
                                        reason_code="technology_mention", evidence=(mention,))
        elif key in MANUAL_ASSESSMENT:
            item = CompetencyAssessment(competency_id=key, relationship="unknown",
                                        reason_code="manual_assessment_required", uncertainty="manual_assessment_required")
        else:
            item = CompetencyAssessment(competency_id=key, relationship="unknown",
                                        reason_code="insufficient_evidence", uncertainty="insufficient_evidence")
        assessments.append(item)
    return LearningAssessment(role_id=role_id, curriculum_version=version, competencies=tuple(assessments))


def validate_learning_assessment(assessment, profile, validator):
    """Verify that each recorded relationship follows from the same deterministic rules."""
    expected = assess_candidate(assessment.role_id, profile, validator)
    actual = {item.competency_id: item for item in assessment.competencies}
    if (assessment.curriculum_version != expected.curriculum_version
            or len(actual) != len(assessment.competencies)
            or actual != {item.competency_id: item for item in expected.competencies}):
        raise ValueError("Assessment does not match the approved curriculum and evidence")
    return assessment


def assess_candidate(role_id: str, profile: CandidateProfile, validator: EvidenceValidator) -> LearningAssessment:
    validator.validate(profile)
    return _assess(role_id, profile, validator, capability_proofs(profile, validator))


@dataclass(frozen=True)
class ProjectOpportunity:
    source: EvidenceRef
    capability: str
    evidence: tuple[EvidenceRef, ...]
    extension_topics: tuple[str, ...] = ()


def _project_opportunity(role_id, profile, assessment, proofs, validator):
    priorities = PROJECT_REQUIREMENTS.get(role_id, ())
    candidates = [proof for proof in proofs if proof.project and proof.capability in priorities]
    if not candidates:
        return None
    entries = {project.source: project for project in profile.projects}
    by_entry = {}
    for proof in proofs:
        if proof.project:
            by_entry.setdefault(proof.entry, set()).add(proof.capability)
    # Among role-aligned candidates prefer a bounded project over an orphaned
    # bullet, then favor practical overlap and confirmed stack/domain context.
    role_capabilities = {COMPETENCY_REQUIREMENTS.get(item.competency_id) for item in assessment.competencies}
    missing = {item.competency_id for item in assessment.competencies
               if item.relationship == "unknown" and item.uncertainty == "insufficient_evidence"}
    domains = {fact.activity for fact in profile.domains}

    def extension_topics(proof):
        return tuple(key for key in PROJECT_EXTENSION_TOPICS.get(proof.capability, ()) if key in missing)

    def rank(proof):
        block = validator.resolve(proof.entry)
        project = entries[proof.entry]
        return (block.entry_anchor != block.id, priorities.index(proof.capability),
                not extension_topics(proof), -len(by_entry[proof.entry] & role_capabilities), not project.technologies,
                not bool(domains.intersection(project.demonstrated_capabilities)), block.order)

    best = min(candidates, key=rank)
    return ProjectOpportunity(best.entry, best.capability, best.evidence, extension_topics(best))


def _shadow_result(source, role_id, profile, validator, fallback_reason=None):
    validator.validate(profile)
    proofs = capability_proofs(profile, validator)
    assessment = _assess(role_id, profile, validator, proofs)
    return ShadowEvaluation(source, profile, assessment, fallback_reason,
                            _project_opportunity(role_id, profile, assessment, proofs, validator), tuple(proofs))


def build_contextual_assessment(role_id: str, content: bytes, suffix: str,
                                extractor: CandidateExtractor = extract_candidate_locally) -> LearningAssessment:
    """Versioned boundary for a future deterministic planner adapter."""
    blocks = extract_source_blocks(content, suffix)
    return assess_candidate(role_id, extractor(blocks), EvidenceValidator(blocks))


def contextual_shadow_enabled():
    return os.getenv("RESUMEX_CONTEXTUAL_SHADOW") == "1"


def contextual_planner_enabled():
    return os.getenv("RESUMEX_CONTEXTUAL_ROADMAP") == "1"


def contextual_roadmap_learning(role_id, content, suffix, legacy, *, hybrid_opt_in=False):
    """Project validated local evidence into learning data, leaving score fields alone."""
    try:
        blocks = extract_source_blocks(content, suffix)
        if not blocks:
            return None
        result = evaluate_contextual_candidate(role_id, blocks)
        topics = {}
        for item in result.assessment.competencies:
            state = item.relationship
            if state == "direct" and role_id == "ai-ml:rag" and item.competency_id == "rag/source-citations":
                # This authored check includes abstention as well as citations.
                # Citation implementation alone supports targeted practice.
                state = "partial"
            topics[item.competency_id] = {"relationship": state,
                                          "evidence": " ".join(ref.excerpt for ref in item.evidence)[:600] if item.evidence else None,
                                          "evidence_ids": [ref.block_id for ref in item.evidence],
                                          "reason_code": item.reason_code}
            if item.technology:
                topics[item.competency_id]["technology"] = item.technology

        technologies = {}
        supported_tools = {technology_name(name): name for name in PATTERNS}
        for mention in result.profile.mentioned_technologies:
            name = supported_tools.get(technology_name(mention.name))
            if name:
                technologies.setdefault(name, {"status": "listed", "evidence": mention.evidence.excerpt[:240]})
        entries = (*result.profile.projects, *result.profile.work_experience, *result.profile.training)
        if result.project:
            entries = sorted(entries, key=lambda entry: entry.source != result.project.source)
        for entry in entries:
            for link in entry.technologies:
                name = supported_tools.get(technology_name(link.name))
                if name and link.relationship != "uncertain" and technologies.get(name, {}).get("status") != "applied":
                    technologies[name] = {"status": "applied", "evidence": link.activity.excerpt[:240]}

        project = None
        if result.project:
            kind = "role"
            if role_id == "ai-ml:rag":
                kind = "rag" if result.project.capability == "rag_pipeline" else "llm-app"
            elif role_id == "data-analyst":
                kind = "dashboard"
            quote = EvidenceValidator(blocks).activity_quote(result.project.evidence[0])
            project = {"kind": kind, "evidence": quote,
                       "extension_topics": result.project.extension_topics}
            if role_id == "ai-ml:rag" and kind == "rag":
                chosen = next(entry for entry in result.profile.projects if entry.source == result.project.source)
                vector_activities = {ref for proof in result.proofs if proof.entry == chosen.source
                                     and proof.capability == "vector_search" and proof.relationship == "direct"
                                     for ref in proof.evidence}
                for link in chosen.technologies:
                    if (link.relationship == "inline" and link.activity in vector_activities
                            and link.name in {"FAISS", "Chroma", "pgvector", "Qdrant"}):
                        technologies[link.name] = {"status": "applied", "evidence": link.activity.excerpt[:240],
                                                   "project_scoped": True}
        foundation_names = {"git/git": {"git"}, "web/html": {"html"}, "web/css": {"css"},
                            "sql/sql": {"mysql", "postgresql", "sql"},
                            "databases/sql": {"mysql", "postgresql", "sql"}, "database/sql": {"mysql", "postgresql", "sql"}}
        foundations = {key: mention.evidence.excerpt[:240] for key, names in foundation_names.items() if key in topics
                       for mention in result.profile.mentioned_technologies if technology_name(mention.name) in names}
        full_stack = {}
        if role_id == "full-stack":
            from app.full_stack_preparation import full_stack_evidence

            full_stack["full_stack_preparation"] = full_stack_evidence(result.profile, blocks)
            if hybrid_opt_in:
                from app import hybrid_roadmap

                if hybrid_roadmap.enabled(content):
                    known = {**topics, **full_stack["full_stack_preparation"]["topics"]}
                    full_stack["hybrid"] = hybrid_roadmap.evaluate(result.profile, blocks, known)
        normal = {}
        if role_id in {"ai-ml:nlp", "full-stack", "data-analyst"}:
            from app.normal_roadmap_evidence import normal_roadmap_evidence

            updates = normal_roadmap_evidence(role_id, result.profile, EvidenceValidator(blocks), topics)
            if updates:
                normal["normal_roadmap"] = updates
        return {**legacy, **full_stack, **normal, "contextual_topics": topics, "technologies": technologies, "project": project,
                "foundation_mentions": foundations}
    except Exception as error:
        # The upload can still return the complete deterministic result. Never log candidate evidence.
        logger.warning("Contextual roadmap unavailable: %s", type(error).__name__)
        return None


@dataclass
class ShadowEvaluation:
    source: Literal["local_shadow", "contextual", "deterministic_fallback"]
    profile: CandidateProfile
    assessment: LearningAssessment
    fallback_reason: str | None = None
    project: ProjectOpportunity | None = None
    proofs: tuple = ()


def evaluate_contextual_candidate(role_id, blocks, extractor: CandidateExtractor | None = None):
    """In-memory comparison boundary for the pilot. Never return this over the upload API."""
    from app.contextual_extractor import ExtractionRejected

    validator = EvidenceValidator(blocks)
    if extractor is not None:
        try:
            profile = extractor(blocks)
            return _shadow_result("contextual", role_id, profile, validator)
        except ExtractionRejected as error:
            reason = str(error)
        except ValueError:
            reason = "invalid_evidence"
    else:
        reason = None
    profile = extract_candidate_locally(blocks)
    return _shadow_result("deterministic_fallback" if reason else "local_shadow",
                          role_id, profile, validator, reason)


def run_contextual_shadow(role_id, content, suffix):
    try:
        if not contextual_shadow_enabled() or os.getenv("RESUMEX_CONTEXTUAL_REMOTE") != "1":
            build_contextual_assessment(role_id, content, suffix)
            return
        from app.contextual_extractor import GroqCandidateExtractor

        extractor = GroqCandidateExtractor()
        result = evaluate_contextual_candidate(role_id, extract_source_blocks(content, suffix), extractor)
        metrics = extractor.metrics
        logger.info(
            "Contextual shadow source=%s outcome=%s fallback=%s requested=%s input_tokens=%s output_tokens=%s latency_ms=%s",
            result.source, metrics.outcome, result.fallback_reason, metrics.requested,
            metrics.input_tokens, metrics.output_tokens, metrics.latency_ms,
        )
    except Exception as error:
        # Shadow errors cannot alter the legacy response or disclose résumé text.
        logger.warning("Contextual shadow unavailable: %s", type(error).__name__)
