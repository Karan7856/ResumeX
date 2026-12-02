"""Deterministic scoring for structured job requirements and résumé evidence.

Rubric: each unique required skill, preferred skill, education requirement, and
stated minimum-experience requirement is one equal-weight criterion. A criterion
earns one point only when its structured evidence directly supports it. Skill
and education criteria without evidence remain unconfirmed rather than unmet;
they receive no score point and reduce evidence coverage. Equal item weights
avoid inventing unsupported priorities between requirement categories.
Responsibilities remain qualitative because the current models do not map
them to criterion-level résumé evidence.
"""

from dataclasses import dataclass
import re
from typing import Any, Mapping
from app.skill_normalizer import (
    SkillMatch,
    aliases_for_skill,
    get_canonical_skill,
    match_skills,
    normalize_skill,
)


_ALTERNATIVE_SEPARATOR = re.compile(
    r"\s+(?:or|and/or)\s+|(?<=\w)\s*/\s*(?=\w)",
    flags=re.IGNORECASE,
)
_SKILL_DESCRIPTORS = {
    "a", "an", "the", "and", "of", "in", "with", "using", "for",
    "skill", "skills", "proficient", "proficiency", "knowledge",
    "experience", "experienced", "programming", "language", "languages",
    "development", "developer", "version", "control", "database",
    "databases", "db",
    "solid", "working", "basic", "basics", "comfortable", "comfort",
    "frontend", "framework", "such", "as", "web", "relational",
    "at", "least", "one", "clear", "written",
}
def _normalize_text(value: str) -> str:
    return " ".join(value.casefold().split())


def _skill_key(value: str) -> str:
    normalized = normalize_skill(value)
    tokens = [token for token in normalized.split() if token not in _SKILL_DESCRIPTORS]
    simplified = " ".join(tokens)
    return get_canonical_skill(simplified).casefold()


def _skill_spelling(value: str) -> str:
    normalized = normalize_skill(value)
    return " ".join(token for token in normalized.split() if token not in _SKILL_DESCRIPTORS)


def _narrative_key(value: str) -> str:
    # Retain dots inside product names while discarding sentence punctuation.
    normalized = normalize_skill(value)
    normalized = re.sub(r"\.(?![a-z0-9])", " ", normalized)
    return " ".join(token for token in normalized.split() if token not in _SKILL_DESCRIPTORS)


def _skill_match(requirement: str, candidate_skills: list[str], narratives: list[str]) -> SkillMatch | None:
    requirement_key = _skill_key(requirement)
    for evidence in candidate_skills:
        evidence_key = _skill_key(evidence)
        if not requirement_key or requirement_key != evidence_key:
            continue
        method = "exact" if _skill_spelling(requirement) == _skill_spelling(evidence) else "alias"
        return SkillMatch(
            required_skill=requirement,
            resume_evidence=evidence,
            canonical_skill=get_canonical_skill(requirement_key),
            match_method=method,
            reason=("Normalized spellings are identical." if method == "exact" else
                    f"The résumé spelling is a configured alias for {get_canonical_skill(requirement_key)}."),
        )
    for narrative in narratives:
        for alias in aliases_for_skill(requirement_key):
            escaped = re.escape(alias)
            pattern = rf"(?<![\w]){escaped}(?![\w])"
            found = re.search(pattern, narrative, flags=re.IGNORECASE)
            if found and _contains_skill_mention(_narrative_key(narrative), _skill_key(alias)):
                evidence = found.group(0)
                method = "exact" if _skill_spelling(evidence) == _skill_spelling(requirement) else "alias"
                return SkillMatch(
                    required_skill=requirement,
                    resume_evidence=evidence,
                    canonical_skill=get_canonical_skill(requirement_key),
                    match_method=method,
                    reason="Direct skill mention found in résumé narrative.",
                    evidence_source="narrative",
                )
    return None


def _education_key(value: str) -> str:
    normalized = value.casefold()
    normalized = normalized.replace(".", " ")
    normalized = re.sub(r"\bb\s*s\s*c\b|\bbsc\b", " bachelor science ", normalized)
    normalized = re.sub(r"\bb\s*s\b|\bbs\b", " bachelor science ", normalized)
    normalized = re.sub(
        r"\bbachelor(?:'s)?\s+of\s+science\b", " bachelor science ", normalized
    )
    normalized = re.sub(r"\bbachelor(?:'s)?\b", " bachelor ", normalized)
    normalized = re.sub(r"\bm\s*s\s*c\b|\bmsc\b", " master science ", normalized)
    normalized = re.sub(r"\bm\s*s\b|\bms\b", " master science ", normalized)
    normalized = re.sub(
        r"\bmaster(?:'s)?\s+of\s+science\b", " master science ", normalized
    )
    normalized = re.sub(r"\bmaster(?:'s)?\b", " master ", normalized)
    normalized = re.sub(
        r"\bcomputer\s+science\b|\bcomp\s+sci\b|\bcs\b",
        " computer science ",
        normalized,
    )
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized)
    tokens = [token for token in normalized.split() if token not in {"of", "in", "degree", "the"}]
    return " ".join(tokens)


def _values(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _alternatives(value: str) -> list[str]:
    return [part.strip() for part in _ALTERNATIVE_SEPARATOR.split(value) if part.strip()]


def _skill_requirement_key(value: str) -> tuple[str, ...]:
    keys = tuple(sorted({_skill_key(part) for part in _alternatives(value)} - {""}))
    return keys or (_normalize_text(value),)


def _education_requirement_key(value: str) -> tuple[str, ...]:
    keys = tuple(sorted({_education_key(part) for part in _alternatives(value)} - {""}))
    return keys or (_normalize_text(value),)


def _unique_requirements(values: Any, key_function) -> list[str]:
    unique = {}
    for value in _values(values):
        unique.setdefault(key_function(value), value)
    return list(unique.values())


def _unique_skill_requirements(values: Any) -> list[str]:
    unique = {}
    for value in _values(values):
        alternatives = _alternatives(value)
        if len(alternatives) > 1:
            items = [value]
        else:
            items = re.split(r"[,;]+|\s+and\s+", value, flags=re.IGNORECASE)
        for item in items:
            item = re.sub(r"^\s*and\s+", "", item, flags=re.IGNORECASE).strip()
            if item:
                unique.setdefault(_skill_requirement_key(item), item)
    return list(unique.values())


def _skill_evidence_values(values: Any) -> list[str]:
    return [
        part.strip()
        for value in _values(values)
        for part in re.split(r"[,;\n|]+", value)
        if part.strip()
    ]


def _candidate_skill_evidence(
    candidate_evidence: Mapping[str, Any],
) -> tuple[list[str], list[str]]:
    skills = _skill_evidence_values(candidate_evidence.get("skills"))
    narratives = []
    experiences = candidate_evidence.get("experiences")
    if isinstance(experiences, (list, tuple)):
        for experience in experiences:
            if isinstance(experience, Mapping):
                skills.extend(_skill_evidence_values(experience.get("skills_used")))
                narratives.extend(_values([experience.get("role"), experience.get("description")]))
    narratives.extend(_values(candidate_evidence.get("projects")))
    narratives.extend(_values(candidate_evidence.get("certifications")))
    return skills, narratives


@dataclass(frozen=True)
class CriterionResult:
    category: str
    criterion: str
    status: str
    resume_evidence: str | None = None
    canonical_skill: str | None = None
    match_method: str | None = None
    reason: str = ""
    evidence_source: str | None = None


@dataclass(frozen=True)
class CandidateScore:
    score: float | None
    evidence_coverage: float
    matching_required_skills: tuple[str, ...]
    unconfirmed_required_skills: tuple[str, ...]
    matching_preferred_skills: tuple[str, ...]
    unconfirmed_preferred_skills: tuple[str, ...]
    matching_education_requirements: tuple[str, ...]
    unconfirmed_education_requirements: tuple[str, ...]
    experience_requirement_met: bool | None
    criterion_results: tuple[CriterionResult, ...]
    skill_matches: tuple[SkillMatch, ...]

    @property
    def matching_skills(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(
            self.matching_required_skills + self.matching_preferred_skills
        ))

    @property
    def unconfirmed_skills(self) -> tuple[str, ...]:
        return self.unconfirmed_required_skills + self.unconfirmed_preferred_skills


def experience_requirement_status(
    minimum_experience: float | None,
    total_experience_years: float | None,
) -> bool | None:
    """Return met, not met, or unknown without defaulting missing values."""
    if minimum_experience is None or total_experience_years is None:
        return None
    return total_experience_years >= minimum_experience


def _contains_skill_mention(text_key: str, skill_key: str) -> bool:
    text_tokens = text_key.split()
    skill_tokens = skill_key.split()
    if not skill_tokens:
        return False

    negation_terms = {"no", "not", "without", "lack", "lacks", "lacking", "unfamiliar", "never"}
    for start in range(len(text_tokens) - len(skill_tokens) + 1):
        if text_tokens[start:start + len(skill_tokens)] != skill_tokens:
            continue
        context = text_tokens[max(0, start - 3): min(len(text_tokens), start + len(skill_tokens) + 3)]
        if not negation_terms.intersection(context):
            return True
    return False


def _assess_skill_group(requirements, candidate_skills, narratives, category):
    matches = []
    unconfirmed = []
    explanations = []
    criteria = []
    matched_count = 0
    known_count = 0
    for requirement in requirements:
        matched_options = []
        matched_explanations = []
        for alternative in _alternatives(requirement):
            explanation = _skill_match(alternative, candidate_skills, narratives)
            if explanation:
                matched_options.append(alternative)
                matched_explanations.append(explanation)
        if matched_options:
            matches.extend(matched_options)
            matched_count += 1
            known_count += 1
            explanations.extend(matched_explanations)
            # Prefer listed-skill evidence over a narrative mention when alternatives differ.
            chosen = next((item for item in matched_explanations if item.evidence_source == "skills_list"),
                          matched_explanations[0])
            criteria.append(CriterionResult(
                category, requirement, "matched", chosen.resume_evidence,
                chosen.canonical_skill, chosen.match_method, chosen.reason, chosen.evidence_source,
            ))
        else:
            # No listed match is unknown; it does not prove the skill is absent.
            unconfirmed.append(requirement)
            criteria.append(CriterionResult(
                category, requirement, "unknown",
                reason="No direct or configured-alias evidence was found.",
            ))
    return (tuple(dict.fromkeys(matches)), tuple(unconfirmed), matched_count,
            known_count, tuple(explanations), criteria)


def score_candidate(
    job_requirements: Mapping[str, Any],
    candidate_evidence: Mapping[str, Any],
) -> CandidateScore:
    """Score direct evidence with one equal point per explicit requirement."""
    required_skills = _unique_skill_requirements(job_requirements.get("required_skills"))
    required_keys = {_skill_requirement_key(item) for item in required_skills}
    preferred_skills = [
        item
        for item in _unique_skill_requirements(job_requirements.get("preferred_skills"))
        if _skill_requirement_key(item) not in required_keys
    ]

    candidate_skills, candidate_narratives = _candidate_skill_evidence(candidate_evidence)
    (matching_required, unconfirmed_required, required_matches, required_known,
     required_explanations, required_criteria) = _assess_skill_group(
        required_skills, candidate_skills, candidate_narratives, "required_skill"
    )
    (matching_preferred, unconfirmed_preferred, preferred_matches, preferred_known,
     preferred_explanations, preferred_criteria) = _assess_skill_group(
        preferred_skills, candidate_skills, candidate_narratives, "preferred_skill"
    )

    education_requirements = _unique_requirements(
        job_requirements.get("education_requirements"), _education_requirement_key
    )
    candidate_education = _values(candidate_evidence.get("education"))
    education_by_key = {}
    for item in candidate_education:
        key = _education_key(item)
        if key:
            education_by_key.setdefault(key, item)

    matching_education = []
    unconfirmed_education = []
    education_matches = 0
    education_known = 0
    criterion_results = list(required_criteria + preferred_criteria)
    for requirement in education_requirements:
        matched_evidence = [
            education_by_key[key]
            for key in _education_requirement_key(requirement)
            if key in education_by_key
        ]
        if matched_evidence:
            matching_education.extend(matched_evidence)
            education_matches += 1
            education_known += 1
            criterion_results.append(CriterionResult("education", requirement, "matched"))
        else:
            unconfirmed_education.append(requirement)
            criterion_results.append(CriterionResult("education", requirement, "unknown"))

    minimum_experience = job_requirements.get("minimum_experience")
    has_experience_requirement = minimum_experience is not None
    experience_met = experience_requirement_status(
        minimum_experience,
        candidate_evidence.get("total_experience_years"),
    )
    experience_matches = int(experience_met is True)
    experience_known = int(has_experience_requirement and experience_met is not None)
    if has_experience_requirement:
        criterion_results.append(CriterionResult(
            "experience", f"At least {minimum_experience} years",
            "unknown" if experience_met is None else "matched" if experience_met else "not_met",
        ))

    criterion_count = (
        len(required_skills)
        + len(preferred_skills)
        + len(education_requirements)
        + int(has_experience_requirement)
    )
    matched_count = required_matches + preferred_matches + education_matches + experience_matches
    known_count = required_known + preferred_known + education_known + experience_known

    if criterion_count:
        score = round(100 * matched_count / criterion_count, 2)
        evidence_coverage = round(100 * known_count / criterion_count, 2)
    else:
        score = None
        evidence_coverage = 0.0

    return CandidateScore(
        score=score,
        evidence_coverage=evidence_coverage,
        matching_required_skills=matching_required,
        unconfirmed_required_skills=unconfirmed_required,
        matching_preferred_skills=matching_preferred,
        unconfirmed_preferred_skills=unconfirmed_preferred,
        matching_education_requirements=tuple(dict.fromkeys(matching_education)),
        unconfirmed_education_requirements=tuple(unconfirmed_education),
        experience_requirement_met=experience_met,
        criterion_results=tuple(criterion_results),
        skill_matches=required_explanations + preferred_explanations,
    )
