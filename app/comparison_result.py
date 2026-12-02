import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SkillMatchDetail(BaseModel):
    """Auditable direct or configured-alias résumé skill match."""

    required_skill: str
    resume_evidence: str
    canonical_skill: str
    match_method: str
    status: str = "matched"
    reason: str = ""


class MatchDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_name: str | None
    matching_skills: list[str]
    missing_important_skills: list[str]
    experience_requirement_met: bool | None
    overall_match_percentage: float | None = Field(default=None, ge=0, le=100)
    final_verdict: str
    explanation: str = ""
    unconfirmed_skills: list[str] = Field(default_factory=list)
    matching_required_skills: list[str] = Field(default_factory=list)
    unconfirmed_required_skills: list[str] = Field(default_factory=list)
    matching_preferred_skills: list[str] = Field(default_factory=list)
    unconfirmed_preferred_skills: list[str] = Field(default_factory=list)
    matching_education_requirements: list[str] = Field(default_factory=list)
    unconfirmed_education_requirements: list[str] = Field(default_factory=list)
    evidence_coverage: float = Field(default=0, ge=0, le=100)
    skill_matches: list[SkillMatchDetail] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def normalize_known_aliases(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value

        normalized = dict(value)
        for canonical, alias in (
            ("candidate_name", "name"),
            ("final_verdict", "verdict"),
        ):
            if alias in normalized:
                if canonical in normalized and normalized[canonical] != normalized[alias]:
                    raise ValueError(
                        f"Conflicting values supplied for {canonical!r} and {alias!r}"
                    )
                normalized.setdefault(canonical, normalized[alias])
                del normalized[alias]
        return normalized


class QualitativeReview(BaseModel):
    """LLM-authored narrative fields, separate from deterministic scoring."""

    model_config = ConfigDict(extra="forbid")

    final_verdict: str
    explanation: str

    @model_validator(mode="before")
    @classmethod
    def normalize_verdict_alias(cls, value: Any) -> Any:
        if not isinstance(value, dict) or "verdict" not in value:
            return value
        normalized = dict(value)
        if (
            "final_verdict" in normalized
            and normalized["final_verdict"] != normalized["verdict"]
        ):
            raise ValueError("Conflicting values supplied for 'final_verdict' and 'verdict'")
        normalized.setdefault("final_verdict", normalized["verdict"])
        del normalized["verdict"]
        return normalized


class MatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: float | None = Field(default=None, ge=0, le=100)
    details: MatchDetails

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_score(cls, value: Any) -> Any:
        if not isinstance(value, dict) or "score" not in value:
            return value

        normalized = dict(value)
        outer_score = normalized["score"]
        raw_details = normalized.get("details")
        if isinstance(raw_details, MatchDetails):
            return normalized
        if not isinstance(raw_details, dict):
            raise ValueError("details must be an object when a legacy score is supplied")

        details = dict(raw_details)
        if "overall_match_percentage" not in details:
            details["overall_match_percentage"] = outer_score
        normalized["details"] = details
        return normalized

    @model_validator(mode="after")
    def validate_score_consistency(self) -> "MatchResult":
        if self.score != self.details.overall_match_percentage:
            raise ValueError(
                "score and details.overall_match_percentage must have the same value"
            )
        return self


def parse_match_result(raw_json: str) -> MatchResult:
    return MatchResult.model_validate(json.loads(raw_json))


def parse_qualitative_review(raw_json: str) -> QualitativeReview:
    return QualitativeReview.model_validate(json.loads(raw_json))
