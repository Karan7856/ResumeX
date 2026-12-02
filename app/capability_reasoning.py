"""Compose verified activity and technology evidence within one experience entry."""
from dataclasses import dataclass
import re
from typing import Literal

from app.candidate_profile import EvidenceRef
from app.competency_requirements import PREPARATION_REQUIREMENTS, REQUIREMENTS, action_view


def action(verbs, subject):
    # Dots inside tool names are part of the same assertion. A sentence-ending
    # dot still prevents a verb from borrowing the next assertion's artifact.
    return re.compile(rf"\b(?:{verbs})\b(?:[^.!?;]|\.(?!\s|$)){{0,120}}\b(?:{subject})\b", re.I)


TECHNOLOGY_CATEGORIES = {
    "language": {"python", "javascript", "typescript", "java", "go", "c#", "c++", "rust"},
    "backend_framework": {"fastapi", "django", "flask", "spring boot", "express", "asp.net core"},
    "model_provider": {"gemini", "groq", "openai", "anthropic", "claude", "mistral", "cohere", "azure openai"},
    "container": {"docker", "podman"},
    "js_ecosystem": {"node.js", "react", "express", "vue", "angular", "nestjs"},
}
TECHNOLOGY_ALIASES = {"gemini api": "gemini", "groq api": "groq", "openai api": "openai",
                      "anthropic api": "anthropic", "express.js": "express", "nodejs": "node.js",
                      "golang": "go", "js": "javascript", "ts": "typescript"}


def technology_name(value):
    name = " ".join(value.casefold().split())
    return TECHNOLOGY_ALIASES.get(name, name)


@dataclass(frozen=True)
class CapabilityProof:
    capability: str
    relationship: Literal["direct", "transferable"]
    evidence: tuple[EvidenceRef, ...]
    entry: EvidenceRef
    project: bool
    technology: str | None = None


@dataclass(frozen=True)
class RelationshipRequirement:
    capability: str
    technology_category: str
    activity: re.Pattern
    stack_context: re.Pattern | None
    relationship: Literal["direct", "transferable"]
    allow_project_scope: bool = False


SOFTWARE_WORK = action(
    "built|developed|implemented|wrote|integrated|trained|tested|deployed|automated|analy[sz]ed|preprocessed|created",
    r"software|code|scripts?|APIs?|endpoints?|backends?|services?|datasets?|models?|classifiers?|"
    r"pipelines?|apps?|applications?|systems?|tests?|automations?|web interfaces?|frontend|full.stack|"
    r"data (?:processing|analysis)|authentication|CRUD|client.server",
)
BACKEND_WORK = action("built|implemented|developed", r"routes?|endpoints?|services?|backends?|APIs?|full.stack applications?")
NAMED_BACKEND_APP = re.compile(
    r"\b(?:built|developed|implemented)\s+(?:an?\s+|the\s+)?(?:React\s+and\s+)?"
    r"(Express(?:\.js)?|FastAPI|Django|Spring Boot|Flask)\s+(?:app|application|workspace|service)\b", re.I,
)
MODEL_ACTION = re.compile(r"\b(?:integrated|called|invoked|connected|queried)\b", re.I)
MODEL_CONTEXT = action("integrated|called|invoked|connected|queried", r"LLMs?|language models?|model (?:APIs?|endpoints?|responses?)")
DEPLOYMENT_WORK = re.compile(
    r"(?:^\W*(?:I\s+)?|\b(?:and|then|also)\s+)"
    r"(?:deployed\s+\w|containeri[sz]ed\b[^.;]*\bdeploy\w*\b)", re.I,
)

RELATIONSHIP_REQUIREMENTS = (
    RelationshipRequirement("programming", "language", SOFTWARE_WORK, SOFTWARE_WORK,
                            "transferable", allow_project_scope=True),
    RelationshipRequirement("backend_framework", "backend_framework", BACKEND_WORK, BACKEND_WORK,
                            "direct", allow_project_scope=True),
    RelationshipRequirement("model_api", "model_provider", MODEL_ACTION, MODEL_CONTEXT, "direct",
                            allow_project_scope=True),
    RelationshipRequirement("container_deployment", "container", DEPLOYMENT_WORK, DEPLOYMENT_WORK, "direct"),
    RelationshipRequirement("js_ecosystem", "js_ecosystem", SOFTWARE_WORK, SOFTWARE_WORK,
                            "transferable", allow_project_scope=True),
)

RAG_PIPELINE = re.compile(
    r"\bretriev\w+\s+(?:(?:the|relevant|ranked|matching|top)\s+){0,3}"
    r"(?:passages?|chunks?|documents?|snippets?|results?|context)\b[^.;]{0,75}"
    r"\b(?:vector (?:index|search|store|database)|embedding similarity|semantic vector search)\b[^.;]{0,100}"
    r"\b(?:fed|passed|supplied|inserted|injected)\b[^.;]{0,30}"
    r"\b(?:them|passages?|chunks?|documents?|snippets?|results?|context)\b"
    r"[^.;]{0,30}\b(?:to|into|for)\b[^.;]{0,30}"
    r"\b(?:LLM|language model|generation prompt|answer generation)\b", re.I,
)
VECTOR_TO_GENERATION = re.compile(
    r"\b(?:fed|passed|supplied|inserted|injected)\b[^.;]{0,70}"
    r"\b(?:vector.retrieved (?:passages?|chunks?|context|results?)|"
    r"(?:passages?|chunks?|context|results?) from (?:the |a )?vector (?:index|store|database))"
    r"[^.;]{0,45}\b(?:to|into|for)\b[^.;]{0,30}"
    r"\b(?:LLM|language model|generation prompt|answer generation)\b", re.I,
)
DIRECT_REQUIREMENTS = {
    "rag_pipeline": RAG_PIPELINE,
    "model_api": action("integrated|called|invoked|implemented", r"(?:LLM|language model|model) APIs?|model endpoints?"),
    "backend_implementation": action("built|implemented|developed", r"REST(?:ful)? (?:APIs?|endpoints?)|backend (?:services?|applications?)"),
    "rest_api": action("built|implemented|developed|integrated|called|consumed|tested", r"REST(?:ful)? (?:APIs?|endpoints?)|HTTP (?:APIs?|endpoints?)"),
    "json_exchange": action("serialized|deserialized|parsed|validated|returned|generated", r"JSON (?:responses?|payloads?|requests?|objects?)"),
    "request_validation": action("validated|enforced|checked", r"request (?:schemas?|payloads?|inputs?)"),
    "response_validation": action("validated|enforced|checked", r"(?:JSON |structured )responses?|response schemas?"),
    "document_chunking": action("chunked|split|segmented", r"documents?|passages?|text chunks?"),
    "semantic_embeddings": action("generated|computed|encoded", r"(?:document|sentence|text|semantic) embeddings"),
    "vector_search": re.compile(r"\b(?:implemented\s+(?:a\s+)?(?:vector search|nearest.neighbor search)|"
                                r"(?:queried|retrieved)\b[^.;]{0,90}\b(?:vector (?:index|store|database)|embedding similarity))\b", re.I),
    "cross_validation": action("evaluated|validated|compared|ran", r"cross.validation|(?:five|ten|[0-9]+).fold validation"),
    "model_metrics": re.compile(r"\b(?:evaluated|measured|benchmarked|compared|trained)\b[^.;]{0,100}"
                                r"\b(?:(?:model\w*|classifier\w*|predictions?)\b[^.;]{0,120}\b(?:accuracy|F1|metrics)"
                                r"|confusion matrices|classification metrics|precision and recall)\b", re.I),
    "retrieval_metrics": action("evaluated|measured|benchmarked", r"retrieval (?:relevance|recall)|recall@[0-9]+|MRR|nDCG"),
    "grounding_metrics": action("evaluated|measured|benchmarked", r"answer (?:groundedness|faithfulness)|groundedness of (?:the )?answers"),
    "model_deployment": action("deployed|published|served", r"(?:trained |production )?models?|inference endpoints?"),
}
TRANSFER_REQUIREMENTS = {
    "semantic_embeddings": action("implemented|trained|built|configured", r"(?:embedding|embeddings) layers?"),
    "model_quality": DIRECT_REQUIREMENTS["model_metrics"],
}

# These patterns prove narrowly specified behaviors, independently of tool
# brands. Alternatives feed the existing competency IDs in the shadow path.
COMPOSED_DIRECT = {
    "model_api": re.compile(r"\b(?:used|called|invoked)\b[^.;]{0,70}\b(?:Gemini|Groq|OpenAI|Anthropic|LLM|language model) API\b"
                             r"[^.;]{0,110}\b(?:generate|generat\w+|inference|predictions|responses|questions)\b", re.I),
    "document_chunking": action("built|implemented|designed", r"(?:document|text) chunking"),
    "semantic_embeddings": re.compile(r"\b(?:built|implemented)\b[^.;]{0,65}\b(?:semantic retrieval|semantic search|document retrieval)"
                                      r"[^.;]{0,90}\b(?:using|with)\b[^.;]{0,80}\bembeddings\b", re.I),
    "vector_search": re.compile(r"\b(?:built|implemented)\b[^.;]{0,105}\bvector search\b[^.;]{0,80}"
                                r"\b(?:retriev\w+|queries|passages|context)\b", re.I),
    "activity:ingestion/source-metadata": re.compile(r"\b(?:built|implemented|generated)\b[^.;]{0,130}\b(?:citations|source references)\b"
                                                    r"[^.;]{0,125}\bpage references?\b[^.;]{0,80}\b(?:document|source)\b", re.I),
    "activity:modeling/feature-engineering": re.compile(r"\b(?:built|implemented)\b[^.;]{0,130}\b(?:TF-IDF|one-hot encoding)\b"
                                                       r"[^.;]{0,120}\b(?:features|classification|recommendation|dataset|vectoriz\w+)\b", re.I),
    "activity:training/model-training": re.compile(r"\b(?:built|developed|implemented)\b[^.;]{0,80}\b(?:classifier|model|regressor)\b"
                                                   r"[^.;]{0,80}\btrained on\b[^.;]{0,120}\b(?:dataset|samples?|messages|records|labeled|labelled)\b", re.I),
    "activity:delivery/model-serving": re.compile(r"\b(?:developed|built|implemented)\b[^.;]{0,100}\b(?:backend|API|endpoint)\b"
                                                  r"[^.;]{0,100}\b(?:serve|serving)\b[^.;]{0,70}\b(?:prediction|inference|recommendation) requests\b", re.I),
    "model_deployment": re.compile(r"\bdeployed\b[^.;]{0,145}\b(?:web app|application|service)\b"
                                   r"[^.;]{0,95}\b(?:predictions|inference|classification results)\b", re.I),
    "executed_tool_workflow": re.compile(r"\b(?:built|implemented|configured)\b[^.;]{0,100}\b(?:LangGraph|agent)\b"
                                         r"[^.;]{0,100}\bworkflow\b[^.;]{0,200}\b(?:pulls|calls|queries|invokes|fetches)\b"
                                         r"[^.;]{0,140}\b(?:in parallel|sequentially|conditional routing)\b", re.I),
    "data_pipeline_project": re.compile(r"\b(?:built|implemented|automated|migrated)\b[^.;]{0,80}"
                                        r"\b(?:pipeline|ingestion|migration)\b[^.;]{0,100}"
                                        r"\b(?:Kafka|events|records|data|warehouse|transforms)\b", re.I),
}
COMPOSED_TRANSFER = {
    "activity:git/git": action("built|developed|implemented", r"Git (?:learning|visualization|simulation)"),
    "activity:database/sql": action("built|implemented|designed", r"SQL.to.relational.algebra|SQL (?:parser|query optimizer|query optimiser)"),
    "activity:databases/joins": action("implemented|configured", r"join reordering|join order optimization"),
    "activity:state/session-memory": re.compile(r"\b(?:built|implemented|developed)\b[^.;]{0,70}\bfollow-up chat\b"
                                               r"[^.;]{0,120}\b(?:reus\w+|retain\w+|carry\w+)\b[^.;]{0,100}\b(?:context|data|history)\b", re.I),
}
RAG_DECLARATION = action("implemented|built|developed", r"retrieval augmented generation|retrieval-augmented generation|RAG (?:system|pipeline)")
RAG_GROUNDED_ANSWERS = re.compile(r"\bsource.grounded (?:answers|responses)\b[^.;]{0,120}\b(?:citations|source references)\b", re.I)
DOCUMENT_INGESTION = re.compile(r"\b(?:extract|ingest|collect)\w*\b[^.;]{0,55}\b(?:server logs|documents|event records|source files)\b", re.I)
PIPELINE_BUILD = action("built|implemented|developed", r"data pipeline|ingestion pipeline")


def _has_contradiction(entry, name):
    if not name:
        return False
    labels = {name, *(alias for alias, canonical in TECHNOLOGY_ALIASES.items() if canonical == name)}
    return any(activity.state == "negated" and any(
        re.search(rf"(?<!\w){re.escape(label)}(?!\w)", activity.evidence.excerpt, re.I)
        for label in labels
    ) for activity in entry.activities)


def capability_proofs(profile, validator):
    """Input is a validated profile. Uncertain links and listed tools supply no practical proof."""
    entries = [(entry, True) for entry in profile.projects] + [
        (entry, False) for entry in (*profile.work_experience, *profile.training)
    ]
    proofs = []
    for entry, project in entries:
        entry_proofs = []
        activities = sorted(entry.demonstrated_capabilities,
                            key=lambda ref: (validator.resolve(ref).order, ref.excerpt))
        negated = tuple(activity.evidence.excerpt for activity in entry.activities if activity.state == "negated")
        rules = (*REQUIREMENTS, *PREPARATION_REQUIREMENTS)
        blocked = {rule.capability for rule in rules if any(rule.artifact_pattern.search(text) for text in negated)}
        requirements = tuple(rule for rule in rules if rule.capability not in blocked)
        vector_bridges = []
        rag_declarations = []
        grounded_answers = []
        ingestion_sources = []
        pipelines = []
        for work in activities:
            continuation = validator.activity_continuation(work)
            text = validator.implemented_text(validator.resolve(work), work.excerpt)
            variants = [(action_view(text), (work,))]
            if continuation:
                variants.append((action_view(text + " " + continuation.excerpt), (work, continuation)))
            for relationship, rules in (("direct", DIRECT_REQUIREMENTS), ("direct", COMPOSED_DIRECT),
                                        ("transferable", TRANSFER_REQUIREMENTS), ("transferable", COMPOSED_TRANSFER)):
                for capability, pattern in rules.items():
                    if capability in blocked:
                        continue
                    proof = next((refs for text, refs in variants if pattern.search(text)), None)
                    if proof:
                        entry_proofs.append(CapabilityProof(capability, relationship, proof, entry.source, project))
            for rule in requirements:
                proof = next((refs for text, refs in variants if rule.supports(text)), None)
                if proof:
                    entry_proofs.append(CapabilityProof(rule.capability, "direct", proof, entry.source, project))
            bridge = next((refs for text, refs in variants if VECTOR_TO_GENERATION.search(text)), None)
            if bridge:
                vector_bridges.append(bridge)
            for pattern, evidence in ((RAG_DECLARATION, rag_declarations), (RAG_GROUNDED_ANSWERS, grounded_answers),
                                      (DOCUMENT_INGESTION, ingestion_sources),
                                      (PIPELINE_BUILD, pipelines)):
                found = next((refs for text, refs in variants if pattern.search(text)), None)
                if found:
                    evidence.append(found)
        vector = next((proof for proof in entry_proofs if proof.capability == "vector_search"), None)
        if vector and vector_bridges:
            refs = tuple(dict.fromkeys((*vector.evidence, *vector_bridges[0])))
            entry_proofs.append(CapabilityProof("rag_pipeline", "direct", refs, entry.source, project))
        # An explicit implemented RAG system can be corroborated by vector
        # search and answer citations in its own entry, including wrapped lines.
        if vector and rag_declarations and grounded_answers:
            refs = tuple(dict.fromkeys((*rag_declarations[0][:1], *vector.evidence[:1], *grounded_answers[0])))
            entry_proofs.append(CapabilityProof("rag_pipeline", "direct", refs, entry.source, project))
        if any(re.search(r"\b(?:RAG|vector retrieval|vector search|retrieval.augmented generation)\b", text, re.I)
               for text in negated):
            entry_proofs = [proof for proof in entry_proofs if proof.capability != "rag_pipeline"]
        if pipelines and ingestion_sources and "activity:pipelines/data-ingestion" not in blocked:
            refs = tuple(dict.fromkeys((*pipelines[0], *ingestion_sources[0])))
            entry_proofs.append(CapabilityProof("activity:pipelines/data-ingestion", "direct", refs, entry.source, project))
        for link in entry.technologies:
            technology = technology_name(link.name)
            if _has_contradiction(entry, technology):
                continue
            if link.relationship == "inline" and any(technology_name(match.group(1)) == technology
                    for match in NAMED_BACKEND_APP.finditer(action_view(link.activity.excerpt))):
                entry_proofs.append(CapabilityProof("backend_framework", "direct", (link.activity,),
                                                    entry.source, project, technology))
            for rule in RELATIONSHIP_REQUIREMENTS:
                if technology not in TECHNOLOGY_CATEGORIES[rule.technology_category]:
                    continue
                work_options = activities if rule.allow_project_scope and link.relationship == "project_stack" else (link.activity,)
                for work in work_options:
                    pattern = rule.activity if link.relationship == "inline" else rule.stack_context
                    if pattern is None or not pattern.search(action_view(work.excerpt)):
                        continue
                    relationship = ("transferable" if rule.capability in {"backend_framework", "container_deployment"}
                                    and link.relationship == "project_stack" else rule.relationship)
                    refs = tuple(dict.fromkeys((work, link.evidence, link.activity)))
                    entry_proofs.append(CapabilityProof(rule.capability, relationship, refs, entry.source, project, technology))
                    break
        direct = {}
        for proof in entry_proofs:
            if proof.relationship == "direct":
                direct.setdefault(proof.capability, proof)
        if "executed_tool_workflow" in direct and "activity:workflow/tool-orchestration" not in blocked:
            seed = direct["executed_tool_workflow"]
            entry_proofs.append(CapabilityProof("activity:workflow/tool-orchestration", "direct", seed.evidence, entry.source, project))
        for rule in requirements:
            if rule.transfer_from in direct and rule.capability not in direct:
                seed = direct[rule.transfer_from]
                entry_proofs.append(CapabilityProof(rule.capability, "transferable", seed.evidence, entry.source, project))
        proofs.extend(entry_proofs)
    return sorted(set(proofs), key=lambda proof: (
        proof.relationship != "direct", validator.resolve(proof.entry).order,
        len(proof.evidence), tuple((validator.resolve(ref).order, ref.excerpt) for ref in proof.evidence),
        proof.capability, proof.technology or "",
    ))
