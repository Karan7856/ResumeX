"""Groq-backed semantic JD role classification, isolated from resume scoring."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, confloat, model_validator

from app.jd_role_inputs import JDEvidencePacket
from app.role_taxonomy import RoleCatalogEntry
from app.source_evidence import has_explicit_multiple_openings, normalize_source_evidence, source_contains_quote


DEFAULT_MODEL_NAME = "openai/gpt-oss-120b"
PROMPT_VERSION = "jd-role-classifier-v3"
SCHEMA_VERSION = "jd-role-output-v3"


class EvidenceQuote(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_field: Literal["source_context", "original_title"]
    quote: str = Field(min_length=3, max_length=1200)


class SkillEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    skill: str = Field(min_length=1, max_length=120)
    category: Literal["required", "preferred", "distinguishing"]
    basis: Literal["explicit_required", "explicit_preferred", "responsibility_context"]
    source_field: Literal["source_context"]
    quote: str = Field(min_length=3, max_length=1200)


class RoleAssignmentEvidence(BaseModel):
    """Fields common to all role decisions, including unresolved outcomes."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    core_responsibilities: list[str] = Field(default_factory=list, max_length=12)
    responsibility_evidence: list[EvidenceQuote] = Field(default_factory=list, max_length=12)
    required_skills: list[str] = Field(default_factory=list, max_length=30)
    preferred_skills: list[str] = Field(default_factory=list, max_length=30)
    distinguishing_skills: list[str] = Field(default_factory=list, max_length=20)
    skill_evidence: list["SkillEvidence"] = Field(default_factory=list, max_length=50)
    skills_not_specified_reason: str | None = Field(default=None, max_length=500)
    classification_reason: str = Field(min_length=8, max_length=1200)
    supporting_evidence: list[EvidenceQuote] = Field(min_length=1, max_length=12)
    confidence: confloat(ge=0.0, le=1.0) = Field(
        description="Uncalibrated model confidence; never use as a probability without pilot calibration."
    )

    @model_validator(mode="after")
    def validate_evidence_and_skills(self):
        if len(self.core_responsibilities) != len(self.responsibility_evidence):
            raise ValueError("Each role responsibility requires its own source-linked responsibility_evidence in the same order")
        if any(item.source_field != "source_context" for item in self.responsibility_evidence):
            raise ValueError("Role responsibilities must be evidenced by source_context, not title alone")
        if self.decision == "proposed_role" and not any(item.source_field == "source_context" for item in self.supporting_evidence):
            raise ValueError("Proposed roles require source_context evidence beyond the title")
        skill_categories = (("required_skills", "required"), ("preferred_skills", "preferred"), ("distinguishing_skills", "distinguishing"))
        for field_name, category in skill_categories:
            current = getattr(self, field_name)
            evidenced = list(dict.fromkeys(e.skill for e in self.skill_evidence if e.category == category))
            if not current and evidenced:
                setattr(self, field_name, evidenced)
        skill_map = {
            "required": (self.required_skills, "explicit_required"),
            "preferred": (self.preferred_skills, "explicit_preferred"),
            "distinguishing": (self.distinguishing_skills, None),
        }
        for category, (names, expected_basis) in skill_map.items():
            evidence_names = {e.skill.casefold() for e in self.skill_evidence if e.category == category}
            if names and not evidence_names:
                raise ValueError(f"{category} skills require source-linked skill_evidence")
            if any(name.casefold() not in evidence_names for name in names):
                raise ValueError(f"Every {category} skill must have matching source evidence")
            if expected_basis and any(e.category == category and e.basis != expected_basis for e in self.skill_evidence):
                raise ValueError(f"{category} skills require {expected_basis} evidence")
            for item in (e for e in self.skill_evidence if e.category == category):
                if normalize_source_evidence(item.skill) not in normalize_source_evidence(item.quote):
                    raise ValueError(f"{category} skill evidence must quote the skill name from source_context")
                if category == "required" and not re.search(r"\b(required|requirement|mandatory|must[-\s]+have|essential)\b", normalize_source_evidence(item.quote)):
                    raise ValueError("required skills need explicit required/mandatory source language")
                if category == "preferred" and not re.search(r"\b(preferred|desirable|nice[-\s]+to[-\s]+have|good[-\s]+to[-\s]+have|bonus|a plus)\b", normalize_source_evidence(item.quote)):
                    raise ValueError("preferred skills need explicit preferred/desirable source language")
        if (not self.required_skills or not self.preferred_skills or not self.distinguishing_skills) and not (self.skills_not_specified_reason or "").strip():
            raise ValueError("Unavailable skill categories require skills_not_specified_reason")
        return self


class ExistingRoleDecision(RoleAssignmentEvidence):
    decision: Literal["existing_role"]
    assignment_type: Literal["primary", "secondary"]
    role_id: str = Field(min_length=1, max_length=80)
    role_name: str = Field(min_length=2, max_length=120)


class ProposedRoleDecision(RoleAssignmentEvidence):
    decision: Literal["proposed_role"]
    assignment_type: Literal["primary", "secondary"]
    proposed_role_name: str = Field(min_length=2, max_length=120)
    proposed_role_category: str = Field(min_length=2, max_length=80)
    proposed_role_description: str = Field(min_length=12, max_length=800)
    core_responsibilities: list[str] = Field(min_length=1, max_length=12)


class UnresolvedRoleDecision(RoleAssignmentEvidence):
    decision: Literal["unresolved"]
    unresolved_reason: str = Field(min_length=8, max_length=800)


RoleAssignment = Annotated[
    Union[ExistingRoleDecision, ProposedRoleDecision, UnresolvedRoleDecision],
    Field(discriminator="decision"),
]


class JDRoleClassification(BaseModel):
    """Validated classification for one source JD; proposals remain suggestions."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    original_title: str | None = Field(default=None, max_length=300)
    assignments: list[RoleAssignment] = Field(min_length=1, max_length=12)
    classification_status: Literal["classified", "ambiguous", "unresolved"]
    listing_scope: Literal["single_role", "separate_openings", "combined_position", "primary_with_secondary", "ambiguous"]
    listing_scope_reason: str = Field(min_length=8, max_length=1200)
    listing_scope_evidence: list[EvidenceQuote] = Field(min_length=1, max_length=8)
    classification_reason: str = Field(min_length=8, max_length=1600)
    supporting_evidence: list[EvidenceQuote] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def validate_scope_and_decisions(self):
        roles = [x for x in self.assignments if x.decision != "unresolved"]
        unresolved = [x for x in self.assignments if x.decision == "unresolved"]
        names = [(x.role_name if isinstance(x, ExistingRoleDecision) else x.proposed_role_name).casefold() for x in roles]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate role decisions are not allowed")
        if self.classification_status == "unresolved" and (roles or len(unresolved) != 1):
            raise ValueError("unresolved classification requires exactly one unresolved decision")
        if self.classification_status == "classified" and (unresolved or self.listing_scope == "ambiguous"):
            raise ValueError("classified output cannot contain unresolved decisions or ambiguous scope")
        if self.classification_status == "ambiguous" and self.listing_scope != "ambiguous":
            raise ValueError("ambiguous classification requires ambiguous listing_scope")
        if self.listing_scope == "single_role" and (len(self.assignments) != 1 or (roles and self.assignments[0].assignment_type != "primary")):
            raise ValueError("single_role scope requires exactly one primary role decision")
        if self.listing_scope == "combined_position" and (len(roles) != 1 or len(self.assignments) != 1):
            raise ValueError("combined_position must remain one role assignment")
        if self.listing_scope in {"separate_openings", "primary_with_secondary"}:
            if len(roles) < 2 or sum(a.assignment_type == "primary" for a in roles) != 1:
                raise ValueError("multi-role scope requires multiple decisions with exactly one primary role")
        if self.listing_scope == "ambiguous" and self.classification_status not in {"ambiguous", "unresolved"}:
            raise ValueError("ambiguous listing scope must be sent for manual review")
        return self


class RoleClassificationError(RuntimeError):
    """Base error for a failed, non-persisting classification request."""


class RoleClassifierAPIError(RoleClassificationError):
    """Groq request failure. Callers may retry transient failures explicitly."""


class RoleClassifierResponseError(RoleClassificationError):
    """Malformed or unsupported model output; never converted into a role record."""


def classification_cache_fingerprint(
    packet: JDEvidencePacket,
    *,
    model_name: str = DEFAULT_MODEL_NAME,
    prompt_version: str = PROMPT_VERSION,
    taxonomy_version: str,
    schema_version: str = SCHEMA_VERSION,
) -> str:
    """Reproducible cache key; any source or classifier contract change invalidates it."""
    material = {
        "source_content_hash": packet.source_content_hash,
        "extraction_version": packet.extraction_version,
        "prompt_version": prompt_version,
        "model_name": model_name,
        "taxonomy_version": taxonomy_version,
        "schema_version": schema_version,
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


SYSTEM_PROMPT = f"""You classify job descriptions by their responsibilities and expected work outputs.

Return only a JSON object conforming to this Pydantic schema:
{json.dumps(JDRoleClassification.model_json_schema(), ensure_ascii=False)}

Contract rules:
- Each item in assignments has exactly one decision: existing_role, proposed_role, or unresolved.
- existing_role must use a role_id and role_name exactly from the supplied approved role catalog. It must not include proposed-role fields.
- proposed_role must not use role_id or existing role_name. Supply proposed_role_name, category, a source-grounded description, and at least one responsibility with exact source-linked responsibility_evidence.
- unresolved must have no role name, role ID, or proposal fields, no assignment_type, and a clear unresolved_reason explaining insufficient evidence. This outcome goes to human review.
- Every assignment requires assignment-specific classification_reason and at least one short, verbatim supporting_evidence quote. If responsibilities are returned, include one exact responsibility_evidence quote for each responsibility in the same order. The document also requires classification_reason and supporting_evidence. Quotes must come only from the supplied JD fields and must be exact. Never invent or repair evidence.
- Use responsibilities and expected outputs as the main role evidence. Skills and technologies support the decision; Python, SQL, a role title, or use of an LLM API alone cannot determine a role. A backend role using an LLM API is not automatically an AI role.
- Keep required_skills, preferred_skills, and distinguishing_skills separate. Required/preferred require explicit source language. Skills must have exact source_context skill_evidence. Empty arrays are valid; explain any unavailable category in skills_not_specified_reason. Never infer a skill from the title or invent a skill.
- Choose listing_scope based on explicit listing structure. separate_openings requires evidence of multiple openings. combined_position means one assignment with multiple responsibility areas. primary_with_secondary requires a genuinely distinct secondary work area. Do not split because technologies differ or responsibilities are mixed. Use ambiguous status and scope when separation is uncertain.
- Use one primary assignment and secondary assignments only for supported distinct roles. Every role assignment must carry its own evidence. Do not duplicate one job under similar titles.
- Preserve original_title exactly. Do not count company descriptions, internship duration, training length, contracts, or bonds as job responsibilities or experience requirements.
- Do not approve or merge proposed roles. If source evidence cannot support a decision, use unresolved rather than guessing.
"""


def _validate_against_packet(
    result: JDRoleClassification,
    packet: JDEvidencePacket,
    catalog: list[RoleCatalogEntry],
) -> None:
    if result.original_title != packet.original_title:
        raise ValueError("Model output original_title does not match the source packet")
    catalog_by_id = {entry.role_id: entry for entry in catalog}
    assignments = result.assignments
    for assignment in assignments:
        if assignment.decision == "existing_role":
            entry = catalog_by_id.get(assignment.role_id or "")
            if entry is None:
                raise ValueError("Model returned an existing-role ID not present in the supplied catalog")
            if entry.node_type not in {"canonical_role", "specialized_subrole"} or entry.lifecycle_status != "approved" or entry.role_name.casefold() != (assignment.role_name or "").casefold():
                raise ValueError("Model existing-role name and catalog ID do not agree")
        for evidence in assignment.supporting_evidence:
            available = packet.evidence_text(evidence.source_field)
            if not source_contains_quote(available, evidence.quote):
                raise ValueError(f"Evidence quote is not present in source field {evidence.source_field!r}")
        for evidence in assignment.responsibility_evidence:
            available = packet.evidence_text(evidence.source_field)
            if not source_contains_quote(available, evidence.quote):
                raise ValueError(f"Responsibility evidence quote is not present in source field {evidence.source_field!r}")
        for evidence in assignment.skill_evidence:
            available = packet.evidence_text(evidence.source_field)
            if not source_contains_quote(available, evidence.quote):
                raise ValueError(f"Skill evidence quote is not present in source field {evidence.source_field!r}")
    for evidence in result.supporting_evidence:
        available = packet.evidence_text(evidence.source_field)
        if not source_contains_quote(available, evidence.quote):
            raise ValueError(f"Classification evidence is not present in source field {evidence.source_field!r}")
    for evidence in result.listing_scope_evidence:
        available = packet.evidence_text(evidence.source_field)
        if not source_contains_quote(available, evidence.quote):
            raise ValueError(f"Scope evidence quote is not present in source field {evidence.source_field!r}")
    if result.listing_scope == "separate_openings":
        if not any(has_explicit_multiple_openings(item.quote) for item in result.listing_scope_evidence):
            raise ValueError("separate_openings requires source evidence explicitly indicating multiple openings")


def classify_jd(
    packet: JDEvidencePacket,
    client,
    catalog: list[RoleCatalogEntry],
    *,
    model: str = DEFAULT_MODEL_NAME,
    prompt_version: str = PROMPT_VERSION,
    proposal_only: bool = False,
    on_response_metadata=None,
    retry_feedback: dict | None = None,
) -> JDRoleClassification:
    """Classify one eligible JD using an injected Groq-compatible client.

    This function performs no environment access or persistence. Callers own API
    credentials, caching, retries, and database writes.
    """
    if not packet.job_related:
        raise ValueError("Non-job records must not be sent to the role classifier")
    if not catalog and not proposal_only:
        raise ValueError("Supply the reviewed role catalog; an empty catalog is unsafe")
    if len({entry.role_id for entry in catalog}) != len(catalog):
        raise ValueError("Role catalog contains duplicate stable IDs")
    if len({entry.role_name.casefold() for entry in catalog}) != len(catalog):
        raise ValueError("Role catalog contains duplicate names; resolve them before classification")
    catalog_data = [entry.model_dump() for entry in catalog]
    user_payload = {
        "source": packet.model_dump(mode="json"),
        "approved_role_catalog": catalog_data,
        "instructions": (
            "The source context is authoritative. heuristic_skill_mentions are unverified hints, "
            "not required/preferred labels. Return original_title exactly as supplied."
        ),
    }
    if retry_feedback:
        user_payload["response_repair_context"] = retry_feedback
    proposal_rule = ("No approved roles are supplied. Use proposed_role only when the source supports a distinct role; otherwise use unresolved.\n" if proposal_only else "")
    repair_rule = (
        "This is a bounded correction attempt. Correct only the supplied validation issues. Preserve valid content, "
        "use the source packet as the only evidence, and do not fabricate facts or evidence. The prior response "
        "is included for diagnosis; return a complete corrected JSON object.\n"
        if retry_feedback else ""
    )
    system_prompt = SYSTEM_PROMPT + proposal_rule + repair_rule + f"\nPrompt version: {prompt_version}.\n"
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
            temperature=0,
        )
    except Exception as exc:
        if on_response_metadata:
            on_response_metadata({"status": "api_error", "error_code": type(exc).__name__, "http_status": getattr(exc, "status_code", None)})
        raise RoleClassifierAPIError("Groq role-classification request failed") from exc

    try:
        usage = getattr(response, "usage", None)
        content = response.choices[0].message.content
        if on_response_metadata:
            on_response_metadata({
                "status": "response_received",
                "response_text": content if isinstance(content, str) else None,
                "response_id": getattr(response, "id", None),
                "response_model": getattr(response, "model", None),
                "finish_reason": getattr(response.choices[0], "finish_reason", None),
                "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "total_tokens": getattr(usage, "total_tokens", None),
            })
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Empty model response")
        result = JDRoleClassification.model_validate_json(content)
        _validate_against_packet(result, packet, catalog)
        if on_response_metadata:
            on_response_metadata({"status": "success", "error_category": None, "validation_errors": []})
        return result
    except (IndexError, AttributeError, TypeError, ValueError, ValidationError) as exc:
        if on_response_metadata:
            errors = exc.errors(include_input=False, include_url=False) if isinstance(exc, ValidationError) else []
            category = _validation_category(exc, errors)
            safe_errors = [{"loc": list(e.get("loc", ())), "type": e.get("type"), "msg": e.get("msg")} for e in errors]
            if not safe_errors:
                safe_errors = [{"type": type(exc).__name__, "msg": str(exc)}]
            on_response_metadata({"status": "invalid_response", "error_code": type(exc).__name__, "error_category": category, "validation_errors": safe_errors})
        raise RoleClassifierResponseError("Groq returned malformed or unsupported role output") from exc


def _validation_category(exc: Exception, errors: list[dict]) -> str:
    text = str(exc).casefold()
    types = {str(item.get("type", "")) for item in errors}
    if "json_invalid" in types or "empty model response" in text:
        return "malformed_json"
    if any(t == "missing" for t in types):
        return "missing_fields"
    if any("type" in t or t.endswith("parsing") for t in types):
        return "invalid_field_types"
    if any(term in text for term in ("evidence quote is not present", "responsibility evidence quote is not present", "skill evidence quote is not present", "classification evidence is not present")):
        return "unsupported_evidence"
    role_locations={str(part) for item in errors for part in item.get("loc", ())}
    if role_locations.intersection({"assignments", "decision", "role_id", "listing_scope"}) or any(term in text for term in ("role assignment", "assignments", "decision", "role_id", "duplicate", "proposed_role")):
        return "inconsistent_role_assignments"
    return "schema_validation"
