"""Deterministic skill spelling normalization and configured alias matching.

Aliases are intentionally explicit. Unknown names match only after safe
Unicode, case, whitespace, and punctuation normalization; there is no fuzzy,
semantic, or substring matching.
"""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import unicodedata
from typing import Mapping, Sequence


class AliasConfigurationError(ValueError):
    """Raised when one spelling is assigned to multiple canonical skills."""


@dataclass(frozen=True)
class SkillMatch:
    required_skill: str
    resume_evidence: str
    canonical_skill: str
    match_method: str
    status: str = "matched"
    reason: str = ""
    # "skills_list": a listed skill (skills or an experience's skills_used);
    # "narrative": only mentioned in project, certification or experience text.
    evidence_source: str = "skills_list"


def normalize_skill(skill: str) -> str:
    """Normalize Unicode, case, spacing, and harmless punctuation.

    Periods, plus signs, and hash signs are retained because they distinguish
    names such as Node.js, C++, and C#.
    """
    if not isinstance(skill, str):
        return ""
    value = unicodedata.normalize("NFKC", skill).casefold().strip()
    value = value.replace("‐", "-").replace("‑", "-").replace("–", "-").replace("—", "-")
    value = value.replace("-", " ")
    value = re.sub(r"\s*\.\s*", ".", value)
    value = re.sub(r"\s*\+\s*", "+", value)
    value = re.sub(r"\s*#\s*", "#", value)
    output = []
    for char in value:
        if unicodedata.category(char).startswith("P") and char not in ".+#":
            output.append(" ")
        else:
            output.append(char)
    value = " ".join("".join(output).split())
    value = re.sub(r"\bc\s*\+\s*\+\b", "c++", value)
    value = re.sub(r"\bc\s*#\b", "c#", value)
    return value


def _build_alias_index(config: Mapping[str, Sequence[str]]) -> dict[str, str]:
    index: dict[str, str] = {}
    for canonical, aliases in config.items():
        canonical_key = normalize_skill(canonical)
        if not canonical_key or not isinstance(aliases, (list, tuple)):
            raise AliasConfigurationError("Each canonical skill needs a non-empty alias list")
        if any(not isinstance(alias, str) or not normalize_skill(alias) for alias in aliases):
            raise AliasConfigurationError(f"Aliases for {canonical!r} must be non-empty strings")
        if canonical_key not in {normalize_skill(alias) for alias in aliases if isinstance(alias, str)}:
            raise AliasConfigurationError(f"Alias list for {canonical!r} must include the canonical spelling")
        for alias in (canonical, *aliases):
            alias_key = normalize_skill(alias)
            existing = index.get(alias_key)
            if existing is not None and existing != canonical:
                raise AliasConfigurationError(
                    f"Alias {alias!r} maps to both {existing!r} and {canonical!r}"
                )
            index[alias_key] = canonical
    return index


_CONFIG_PATH = Path(__file__).with_name("skill_aliases.json")
_ALIAS_CONFIG = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
_ALIAS_INDEX = _build_alias_index(_ALIAS_CONFIG)
_ALIASES_BY_CANONICAL = {
    canonical: tuple(aliases) for canonical, aliases in _ALIAS_CONFIG.items()
}


def normalize_skill_list(skills: list[str]) -> list[str]:
    """Return unique normalized spellings without changing the input list."""
    if not isinstance(skills, (list, tuple)):
        return []
    result = []
    seen = set()
    for skill in skills:
        normalized = normalize_skill(skill)
        canonical_key = get_canonical_skill(normalized).casefold() if normalized else ""
        if normalized and canonical_key not in seen:
            seen.add(canonical_key)
            result.append(normalized)
    return result


def get_canonical_skill(skill: str) -> str:
    """Return the configured canonical name or normalized unknown spelling."""
    normalized = normalize_skill(skill)
    return _ALIAS_INDEX.get(normalized, normalized)


def aliases_for_skill(skill: str) -> tuple[str, ...]:
    """Return configured spellings for a canonical skill, including itself."""
    canonical = get_canonical_skill(skill)
    for name, aliases in _ALIASES_BY_CANONICAL.items():
        if name.casefold() == canonical.casefold():
            return aliases
    return (skill,)


def match_skills(
    required_skills: Sequence[str], candidate_skills: Sequence[str]
) -> list[SkillMatch]:
    """Match each distinct requirement to the first direct or alias evidence.

    Matching is one-to-one by normalized requirement and exact by canonical
    identity. Duplicate candidate evidence cannot add points or duplicate rows.
    """
    evidence_by_canonical: dict[str, tuple[str, str]] = {}
    for evidence in candidate_skills:
        normalized = normalize_skill(evidence)
        if not normalized:
            continue
        canonical = get_canonical_skill(evidence)
        evidence_by_canonical.setdefault(canonical.casefold(), (evidence, normalized))

    matches: list[SkillMatch] = []
    seen_requirements = set()
    for requirement in required_skills:
        normalized_requirement = normalize_skill(requirement)
        if not normalized_requirement:
            continue
        canonical = get_canonical_skill(requirement)
        key = canonical.casefold()
        if key in seen_requirements:
            continue
        seen_requirements.add(key)
        evidence = evidence_by_canonical.get(key)
        if evidence is None:
            continue
        original_evidence, normalized_evidence = evidence
        method = "exact" if normalized_evidence == normalized_requirement else "alias"
        matches.append(SkillMatch(
            required_skill=requirement,
            resume_evidence=original_evidence,
            canonical_skill=canonical,
            match_method=method,
            reason=("Normalized spellings are identical." if method == "exact"
                    else f"{original_evidence!r} and {requirement!r} share configured canonical skill {canonical!r}."),
        ))
    return matches
