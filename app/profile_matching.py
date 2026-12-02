"""Weighted coverage of the skills defined for each student-facing role."""

import re
import unicodedata

from app.contextual_evidence import NEGATIVE, contextual_matches, project_equivalent
from app.candidate_profile import EXPLICIT_NEGATION, EXPLICIT_PLAN, PLANNED_ENTRY, EvidenceValidator, extract_candidate_locally
from app.capability_reasoning import capability_proofs
from app.learning_assessment import learning_context
from app.resume_source import BULLET_START, SECTIONS, extract_source_blocks, source_blocks_from_text
from app.roadmap_technologies import technology_evidence
from app.skill_normalizer import aliases_for_skill

from app.roadmap_curriculum import assess, curriculum

from app.placement_ai_specialties import SPECIALTIES
from app.placement_skill_profiles import PROFILES



# Relative preparation priorities. Each role has a 100-point budget.
WEIGHTS = {
    "full-stack": dict(web=15, frontend=20, backend=20, apis=15, database=15, testing=10, git=5),
    "sales": dict(prospecting=25, outreach=15, discovery=20, pipeline=15, pitching=20, reporting=5),
    "backend": dict(language=25, apis=20, databases=20, services=10, security=10, testing=15),
    "qa": {"test-design": 25, "regression": 15, "defects": 15, "automation": 20, "api": 15, "scripting": 10},
    "data-scientist": dict(python=15, stats=20, prep=15, modeling=25, evaluation=15, visualization=10),
    "data-analyst": dict(sql=25, spreadsheets=15, cleaning=15, dashboards=20, analysis=20, python=5),
    "data-engineer": dict(sql=20, python=15, pipelines=25, warehousing=15, distributed=10, orchestration=10, quality=5),
    "cloud-devops": dict(linux=15, cloud=20, containers=15, cicd=20, iac=20, monitoring=10),
    "frontend": {"html-css": 20, "javascript": 25, "frameworks": 20, "responsive": 15, "apis": 10, "git": 5, "debugging": 5},
    "ai-ml:applied-ai": dict(python=20, integration=40, evaluation=25, delivery=15),
    "ai-ml:rag": dict(llm=15, ingestion=15, retrieval=25, rag=25, eval=20),
    "ai-ml:agents": dict(tools=25, workflow=30, state=15, apis=15, eval=15),
    "ai-ml:nlp": dict(text=20, tasks=30, transformers=25, adaptation=25),
    "ai-ml:voice": dict(asr=30, tts=25, audio=25, realtime=20),
    "ai-ml:vision": {"image-processing": 20, "detection": 35, "vision-models": 25, "evaluation": 20},
    "ai-ml:ml": dict(python=15, features=20, training=30, evaluation=20, delivery=15),
    "ai-ml:mlops": dict(delivery=30, containers=20, lifecycle=25, monitoring=25),
}



DEFINITIONS = {role[0]: role[4] for role in PROFILES if role[0] != "ai-ml"}
DEFINITIONS.update({f"ai-ml:{role[0]}": role[5] for role in SPECIALTIES})




def rubric(role_id):
    return [{"id": key, "label": label, "weight": WEIGHTS[role_id][key]}
            for key, label, _ in DEFINITIONS[role_id]]




# A concrete action and a skill must appear in the same r�sum� clause.
ACTION = re.compile(
    r"\b(?:built|developed|implemented|designed|created|wrote|trained|fine.tuned|"
    r"deployed|automated|tested|validated|evaluated|integrated|configured|"
    r"analyzed|analysed|queried|optimized|maintained|debugged|"
    r"generated|qualified|negotiated|closed|tracked|monitored|cleaned)\b", re.I
)
UNSUPPORTED = re.compile(
    r"\b(?:no experience|never used|not familiar|without using|"
    r"never worked with|have not used|did not use|no knowledge of|no (?:[\w+#.-]+ ){1,3}skills|interested in|want to learn|plan(?:ned|ning|s)? to|intend(?:ed|s)? to|seeking to learn|exposure to|(?:never|did not|have not|didn.t|haven.t) (?:built|build|developed|develop|trained|train|deployed|deploy|implemented|implement|queried|query))\b", re.I
)
GENERIC_ACTION_TARGET = {
    ("backend", "apis"): r"rest(?:ful)? (?:apis?|endpoints?)|http endpoints?|api endpoints?|crud endpoints?|graphql",
    ("cloud-devops", "monitoring"): r"observability|(?:application|infrastructure|service|system) (?:monitoring|logs?)|logging|grafana|prometheus",
    ("data-analyst", "analysis"): r"(?:business|analytics|sales|weekly|performance) report\w*|reporting dashboard\w*|(?:business|actionable|data) insights|kpis?",
}




# Keep preparation-stage terms independent of scored work. More specific
# integration and ASR evidence in the same resume can still earn credit.
GENERIC_ACTION_TARGET.update({
    ("ai-ml:applied-ai", "integration"): r"(?<!language )model apis?|ai services|inference endpoints?|integrat\w* (?:ai capabilities|ai models|external ai services|llms?|(?:an? )?llm api)",
    ("ai-ml:voice", "asr"): r"speech.to.text|automatic speech recognition|asr|whisper|transcription(?! errors?\b)",
})
CRITERION_ALIASES = {("ai-ml:voice", "tts"): "Speech synthesis", ("ai-ml:ml", "python"): "scikit-learn"}
CLAUSE_BREAK = re.compile(
    r"[\r\n;•]+|(?<=[.!?])\s+|\b(?:but|although|however|then)\b|"
    r",?\s+(?:and\s+)?(?=I (?:am|have no|have not)\b|(?:technical )?skills\s*:)|"
    r"(?:,\s*|\s+and\s+)(?=(?:I\s+)?(?:watched|studied|attended|read|learned|"
    r"observed|planned|hope|plan|did not|never|built|developed|implemented)\b)", re.I
)
EXPOSURE = re.compile(r"\b(?:watched|studied|attended|currently learning|only observed|familiar with)\b|"
                      r"\b(?:my|our) (?:colleague|teammate|instructor)\b", re.I)
NEGATED_TOOL_USE = re.compile(r"\b(?:never|not|didn.t|haven.t)\s+(?:\w+\s+){0,2}used\s+(?:the\s+)?$", re.I)
TOOL_USE = re.compile(r"\bused\s+(?:the\s+)?$", re.I)
WORK_OUTCOME = re.compile(
    r"^\s+to\s+(?:build|implement|train|preprocess|process|analy[sz]e|query|validate|"
    r"evaluate|develop|test|generate|automate|reconcile|parse|transform|classify)\s+\w+", re.I
)
PASSIVE_USE = re.compile(r"^\s+(?:was|were) (?:used|deployed|integrated) (?:to|for|in)\s+\w+", re.I)


# Project bullets often put the artifact before its implementation verb.
# Keep both the artifact and its outcome local to the technology mention.
ARTIFACT_USE = re.compile(
    r"^\s+(?:scripts?|services?|apps?|applications?|apis?|endpoints?|pipelines?)\b"
    r"(?:[^,:]{0,45}:\s*(?:implemented|built|validated|tested|deployed)\s+(?:CRUD|REST|requests?|schemas?|routes?|endpoints?|an? API)\b"
    r"|\s+that\s+(?:automated|processed|served|validated|reconciled|generated)\s+\w+)", re.I
)

SCORE_EXPOSURE = re.compile(
    r"^\s*(?:technical\s+)?(?:skills|languages|tools|technologies|tech(?:nology)? stack|certifications?)\s*:|"
    r"\b(?:lectures?|seminars?|course topics? only|certificate titles?|tutorial walkthroughs?)\b", re.I,
)
TUTORIAL_EXPOSURE = re.compile(
    r"\b(?:follow(?:ed|ing)|cop(?:ied|ying)|replicat(?:ed|ing)|from)\s+(?:(?:an?|the|online|guided)\s+){0,3}"
    r"(?:tutorial|walkthrough)\b|\b(?:tutorial|walkthrough)\s+(?:project|exercise)\b", re.I,
)
THIRD_PARTY = re.compile(r"^(?:the|my|our)\s+(?:instructor|teacher|mentor|teammate|colleague)\s+"
                         r"(?:\w+\s+){0,2}(?:built|developed|implemented|wrote|trained|deployed)\b", re.I)
PLANNED_HEADING = re.compile(r"^(?:planned|proposed|future)\s+projects?\s*:?$", re.I)
FUTURE_START = re.compile(r"^(?:(?:I|we)\s+)?(?:would|could|will|might)\s+|^(?:I|we)\s+may\s+|^hypothetically\b", re.I)
FUTURE_ASSERTION = re.compile(
    r"\b(?:future work|next steps)\s*:|"
    r"\b(?:(?:I|we|it|that|which)\s+)?(?:would|could|will|might|may)\s+(?:be\s+)?"
    r"(?:use|support|add|build|implement|integrate|deploy|retrieve|train|test|built|used|implemented|deployed)\b", re.I,
)
DETACHED_MENTION = re.compile(
    r"\s*[,–—]\s*(?=[^,;.!?]{1,45}\s+(?:was|is)\s+(?:my|our)\s+(?:preferred|favorite)\b)", re.I,
)
TEST_SUITE_NOUN = re.compile(r"\s+test\s+suites?\b", re.I)
TEST_INVENTORY_NOUN = re.compile(r"\s+(?:[\w-]+\s+){0,2}(?:tests|testing)(?=\s*,|[.!?]?$)", re.I)
TEST_SUITE_PURPOSE = re.compile(r"\bto (?:verify|check|test|validate|cover)\s+\w+", re.I)
SYNTHESIS_ACTION = re.compile(
    r"^(?:I\s+)?(?:converted|turned|transformed|rendered)\s+(?:written\s+)?text\s+(?:to|into|as)\s+"
    r"(?:spoken (?:audio|words)|(?:natural.sounding |syntheti[cz]ed )?speech)\b", re.I,
)
NO_IMPLEMENTATION = re.compile(
    r"^\s*(?:\((?:planned|not implemented)\)|"
    r"(?:(?:was|were|is|are)\s+(?:never|not)|(?:wasn|weren|isn|aren)['’]t)\s+"
    r"(?:used|implemented|built|deployed|needed|required|supported)\b|"
    r"(?:(?:is|was)\s+)?(?:still\s+)?to be\s+(?:implemented|built|deployed|added)\b)", re.I,
)
EXCLUDED_MENTION = re.compile(r"\b(?:no|without)\s+(?:(?:any|using|implementing)\s+){0,2}$", re.I)
RAG_SCORING_PROOFS = {
    "llm": {"model_api"},
    "ingestion": {"document_chunking"},
    "retrieval": {"vector_search", "semantic_embeddings"},
    "rag": {"rag_pipeline"},
    "eval": {"retrieval_metrics", "grounding_metrics"},
}
RAG_SCORING_TERMS = {
    "ingestion": r"chunking|document ingestion",
    "rag": r"rag (?:pipelines?|architecture|workflows?|systems?|assistants?)|retrieval.augmented generation|RAG",
}


def match_evidence(pattern, clauses, *, listed_only=(), scoring=False):
    listed = None
    for clause in clauses:
        if scoring and (EXPLICIT_PLAN.search(clause) or EXPLICIT_NEGATION.search(clause)):
            continue
        for match in pattern.finditer(clause):
            before, after = clause[:match.start()], clause[match.end():]
            if scoring and (NO_IMPLEMENTATION.match(after) or EXCLUDED_MENTION.search(before)):
                continue
            term = match.group().casefold()
            if term == "attention" and re.match(r"\s+to\b", after, re.I):
                continue
            if term == "react" and (re.search(r"\b(?:i|we|they|can|must)\s+$", before, re.I)
                                    and not re.match(r"\s+(?:components?|hooks?|apps?|framework)\b", after, re.I)):
                continue
            evidence = clause[max(0, match.start()-110):match.end()+110]
            listed = listed or evidence
            if scoring and (clause in listed_only or SCORE_EXPOSURE.search(clause)):
                continue
            # A preceding action may govern a list of tools. An action in
            # a later independent assertion cannot demonstrate this mention.
            start = max(0, match.start() - 95)
            action = next((candidate for candidate in ACTION.finditer(clause, start, match.start())
                           if not (scoring and candidate.group().casefold() == "automated"
                                   and (TEST_SUITE_NOUN.match(clause, candidate.end())
                                        or TEST_INVENTORY_NOUN.match(clause, candidate.end()))
                                   and not TEST_SUITE_PURPOSE.search(clause, candidate.end()))), None)
            negated = action and re.search(r"\b(?:never|not|didn.t|haven.t)\s+(?:\w+\s+){0,2}$", clause[start:action.start()], re.I)
            tool_use = (TOOL_USE.search(before) and WORK_OUTCOME.match(after)
                        and not NEGATED_TOOL_USE.search(before))
            directly_used = (action and not negated) or tool_use or PASSIVE_USE.match(after) or ARTIFACT_USE.match(after)
            if directly_used and not EXPOSURE.search(clause) and len(clause.split()) >= 3:
                return "applied", evidence
    return ("listed", listed) if listed else ("missing", None)


def scoring_scope(blocks):
    planned = {block.id for block in blocks if block.entry_anchor == block.id and PLANNED_ENTRY.search(block.normalized_text)}
    tutorial_entries = {block.id for block in blocks if block.entry_anchor == block.id
                        and TUTORIAL_EXPOSURE.search(block.normalized_text)}
    planned_section = skills_section = False
    clauses, listed_only, practical_blocks, practical_clauses = [], set(), [], set()
    for block in blocks:
        heading = block.normalized_text.rstrip(":").casefold()
        if PLANNED_HEADING.fullmatch(block.normalized_text):
            planned_section = True
        elif heading in SECTIONS:
            planned_section = False
            skills_section = SECTIONS[heading] == "skills"
        if planned_section or block.entry_anchor in planned:
            continue
        source = unicodedata.normalize("NFKC", block.text)
        statement = BULLET_START.sub("", source.strip())
        third_party = bool(THIRD_PARTY.search(statement))
        tutorial_entry = block.entry_anchor in tutorial_entries
        tutorial = tutorial_entry or bool(TUTORIAL_EXPOSURE.search(source))
        inventory = skills_section or block.section == "certifications" or bool(SCORE_EXPOSURE.match(source.strip()))
        future = FUTURE_START.match(statement) or FUTURE_ASSERTION.search(source)
        # Keep a project anchor even when there is no implementation on its heading.
        mention_only = inventory or tutorial or third_party
        anchor = block.entry_anchor == block.id and not mention_only
        if anchor or not (mention_only or future):
            practical_blocks.append(block)
        for part in CLAUSE_BREAK.split(source):
            for clause in map(str.strip, DETACHED_MENTION.split(part)):
                if FUTURE_START.match(BULLET_START.sub("", clause)):
                    continue
                qualifier = FUTURE_ASSERTION.search(clause)
                if qualifier:
                    prefix = clause[:qualifier.start()].rstrip()
                    clause = re.sub(r"(?:[,;:]|\b(?:and|that|which)\b)\s*$", "", prefix).rstrip()
                if not clause or UNSUPPORTED.search(clause):
                    continue
                clauses.append(clause)
                if inventory or tutorial_entry or TUTORIAL_EXPOSURE.search(clause) or THIRD_PARTY.search(clause):
                    listed_only.add(clause)
                else:
                    practical_clauses.add(clause)
    return clauses, listed_only - practical_clauses, tuple(practical_blocks)


def score_context(role_id, blocks):
    scoring_clauses, listed_only, blocks = scoring_scope(blocks)
    practical = [clause for clause in scoring_clauses if clause not in listed_only and not SCORE_EXPOSURE.search(clause)
                 and not EXPLICIT_PLAN.search(clause) and not EXPLICIT_NEGATION.search(clause)]
    context = contextual_matches(role_id, practical)
    if role_id == "ai-ml:voice":
        speech = next((clause for clause in practical if SYNTHESIS_ACTION.search(clause) and not NEGATIVE.search(clause)), None)
        if speech:
            context["tts"] = speech[:240]
    if role_id == "ai-ml:rag":
        # A standalone activity may prove one capability. Unanchored lines
        # never combine into a multi-step project.
        blocks = tuple(block.model_copy(update={"entry_anchor": block.id})
                       if not block.entry_anchor and block.section is None else block for block in blocks)
        validator = EvidenceValidator(blocks)
        try:
            profile = validator.validate(extract_candidate_locally(blocks))
            proofs = [proof for proof in capability_proofs(profile, validator) if proof.relationship == "direct"]
        except ValueError:
            proofs = []
        for key, capabilities in RAG_SCORING_PROOFS.items():
            proof = next((item for item in proofs if item.capability in capabilities), None)
            if proof:
                context[key] = " ".join(ref.excerpt for ref in proof.evidence)[:240]
    return scoring_clauses, listed_only, context


def score_upload(role_id, text, content, suffix):
    if role_id != "ai-ml:rag":
        return score_text(role_id, text)
    try:
        blocks = extract_source_blocks(content, suffix)
    except (OSError, ValueError):
        blocks = None
    return score_text(role_id, text, source_blocks=blocks)


def score_text(role_id, text, *, source_blocks=None):
    text = unicodedata.normalize("NFKC", text)
    clauses = [part.strip() for part in CLAUSE_BREAK.split(text) if part.strip() and not UNSUPPORTED.search(part)]
    contextual = contextual_matches(role_id, clauses)
    scoring_clauses, listed_only, scoring_context = score_context(
        role_id, source_blocks if source_blocks is not None else source_blocks_from_text(text)
    )
    rows = rubric(role_id)
    learning_rows = []
    for row, (key, _, terms) in zip(rows, DEFINITIONS[role_id]):
        terms = GENERIC_ACTION_TARGET.get((role_id, key), terms)
        canonical = CRITERION_ALIASES.get((role_id, key))
        if canonical:
            terms += "|" + "|".join(map(re.escape, aliases_for_skill(canonical)))
        pattern = re.compile(rf"(?<!\w)(?:{terms})(?!\w)", re.I)
        learning_status, learning_evidence = match_evidence(pattern, clauses)
        if learning_status != "applied" and key in contextual:
            learning_status, learning_evidence = "applied", contextual[key]
        learning_rows.append({"id": key, "status": learning_status, "evidence": learning_evidence})
        if role_id == "ai-ml:rag" and key in RAG_SCORING_TERMS:
            pattern = re.compile(rf"(?<!\w)(?:{RAG_SCORING_TERMS[key]})(?!\w)", re.I)
        status, evidence = match_evidence(pattern, scoring_clauses, listed_only=listed_only, scoring=True)
        if role_id == "ai-ml:rag" and key in {"rag", "retrieval"} and status == "applied":
            status = "listed"
        if status != "applied" and key in scoring_context:
            status, evidence = "applied", scoring_context[key]
        credit = {"applied": 1, "listed": 0.5, "missing": 0}[status]
        row.update(points=row["weight"] * credit, evidence=evidence, status=status)
    roadmap = assess(curriculum(role_id, DEFINITIONS[role_id]), clauses, match_evidence)
    for stage in roadmap:
        for skill in stage["skills"]:
            key = stage["id"] + "/" + skill["id"]
            if skill["status"] != "applied" and key in contextual:
                skill.update(status="applied", evidence=contextual[key])
    learning = learning_context(role_id, roadmap, learning_rows, clauses, match_evidence, text)
    if learning.get("project") is None:
        equivalent = next((value for key, value in contextual.items()
                           if "/" in key and project_equivalent(role_id, value)), None)
        if equivalent:
            learning["project"] = {"kind": "role", "evidence": equivalent}
    learning["technologies"] = technology_evidence(clauses, match_evidence)
    return {"profile_id": role_id, "score": sum(row["points"] for row in rows), "criteria": rows,
            "roadmap": roadmap, "learning": learning}
