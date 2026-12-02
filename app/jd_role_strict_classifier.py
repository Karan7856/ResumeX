"""Versioned Groq Strict Structured Outputs contract for JD classification."""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.jd_role_classifier import (
    DEFAULT_MODEL_NAME,
    EvidenceQuote,
    ExistingRoleDecision,
    JDRoleClassification,
    ProposedRoleDecision,
    SkillEvidence,
    UnresolvedRoleDecision,
)
from app.jd_role_inputs import JDEvidencePacket
from app.role_taxonomy import RoleCatalogEntry
from app.source_evidence import has_explicit_multiple_openings, normalize_source_evidence, source_contains_quote


PROMPT_VERSION = "jd-role-classifier-v4-strict"
SCHEMA_VERSION = "jd-role-wire-v1"
LEGACY_PROMPT_VERSION = "jd-role-classifier-v3"
LEGACY_SCHEMA_VERSION = "jd-role-output-v3"
MAX_TRANSIENT_RETRIES = 2


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WireSkillMention(WireModel):
    skill_name: str
    source_quote: str
    requirement_strength: Literal["required", "preferred", "mentioned", "unclear"]


class WireRoleDecision(WireModel):
    decision: Literal["existing_role", "proposed_role", "unresolved"]
    existing_role_id: str | None
    existing_role_name: str | None
    proposed_role_name: str | None
    proposed_role_category: str | None
    proposed_role_description: str | None
    decision_reason: str
    unresolved_reason: str | None
    confidence: float
    supporting_quotes: list[str]
    responsibility_quotes: list[str]
    skill_mentions: list[WireSkillMention]


class StrictJDClassificationWire(WireModel):
    original_title: str | None
    hiring_structure: Literal["single_position", "separate_positions", "combined_position", "uncertain"]
    hiring_structure_reason: str
    structure_evidence: list[str]
    classification_reason: str
    roles: list[WireRoleDecision]


def _strip_schema_titles(node):
    if isinstance(node, dict):
        return {key: _strip_schema_titles(value) for key, value in node.items() if key != "title"}
    if isinstance(node, list):
        return [_strip_schema_titles(item) for item in node]
    return node


def strict_wire_json_schema() -> dict:
    """Return a required, closed-object schema limited to Groq-documented features."""
    return _strip_schema_titles(StrictJDClassificationWire.model_json_schema())


STRICT_WIRE_SCHEMA = strict_wire_json_schema()


class RoleClassifierError(RuntimeError):
    """Base error for a failed strict role-classification request."""


class RoleClassifierAPIError(RoleClassifierError):
    """Transport/API error with an explicit transient-retry classification."""

    def __init__(self, message: str, *, error_category: str, transient: bool, http_status: int | None = None):
        super().__init__(message)
        self.error_category = error_category
        self.transient = transient
        self.http_status = http_status


class RoleClassifierResponseError(RoleClassifierError):
    """Base for response validation errors; these are not automatically retried."""


class RoleClassifierStructuralError(RoleClassifierResponseError):
    """Response JSON or wire structure failed validation."""


class RoleClassifierSourceEvidenceError(RoleClassifierResponseError):
    """A quotation could not be verified against the source JD."""


class RoleClassifierSemanticError(RoleClassifierResponseError):
    """Structurally valid output conflicts with classification rules."""


SYSTEM_PROMPT = """Classify the supplied job description using responsibilities and expected work outputs.
Return one JSON object matching the response schema supplied by the API.

Rules:
- Each role has exactly one decision: existing_role, proposed_role, or unresolved.
- existing_role requires an approved catalog ID and matching catalog name; proposal fields must be null.
- proposed_role requires proposal fields; existing-role fields must be null.
- unresolved has no role identity/proposal values and includes an unresolved_reason.
- hiring_structure is single_position, separate_positions, combined_position, or uncertain. Separate positions require direct source evidence that multiple openings exist. Different responsibility groups alone are not proof. Use uncertain when the listing does not establish its hiring structure.
- A combined position has one role decision and may have multiple responsibility quotes. Do not split it because duties or technologies differ.
- Every quote must be copied from the source JD. Keep quoted wording intact; do not invent, repair, or paraphrase evidence.
- Skill mentions preserve source_quote and use required, preferred, mentioned, or unclear. Mark a skill required/preferred only when the source explicitly supports that strength. A technology mention alone is not a requirement.
- Use unresolved when role evidence is insufficient. Strict output guarantees structure only, not semantic accuracy.
"""


def _api_error_details(exc: Exception) -> tuple[str, bool, int | None]:
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__.casefold()
    if status == 429 or "ratelimit" in name or "rate_limit" in name:
        return "rate_limit", True, status
    if isinstance(exc, (ConnectionError, TimeoutError)) or "connection" in name or "timeout" in name:
        return "connection_error", True, status
    if isinstance(status, int):
        return "http_api_error", status >= 500, status
    return "api_error", False, None


def _verify_quote(packet: JDEvidencePacket, quote: str, *, body_only: bool = False) -> str:
    if not isinstance(quote, str) or not quote.strip():
        raise RoleClassifierSourceEvidenceError("Source evidence quote is empty")
    if source_contains_quote(packet.source_context, quote):
        return "source_context"
    if not body_only and source_contains_quote(packet.original_title, quote):
        return "original_title"
    raise RoleClassifierSourceEvidenceError("Evidence quote is not present in the source JD")


def _validate_wire_semantics(wire: StrictJDClassificationWire, packet: JDEvidencePacket,
                             catalog: list[RoleCatalogEntry]) -> None:
    if wire.original_title != packet.original_title:
        raise RoleClassifierSemanticError("Model output original_title does not match the source packet")
    if not wire.roles or len(wire.roles) > 12:
        raise RoleClassifierSemanticError("Classification must contain between one and twelve role decisions")
    for quote in wire.structure_evidence:
        _verify_quote(packet, quote)
    for role in wire.roles:
        if len(role.supporting_quotes) > 12 or len(role.responsibility_quotes) > 12 or len(role.skill_mentions) > 50:
            raise RoleClassifierSemanticError("A role exceeds the supported evidence or skill-mention limits")
        for quote in role.supporting_quotes:
            _verify_quote(packet, quote)
        for quote in role.responsibility_quotes:
            _verify_quote(packet, quote, body_only=True)
        if not role.decision_reason.strip():
            raise RoleClassifierSemanticError("Each role decision requires a reason")
        for mention in role.skill_mentions:
            _verify_quote(packet, mention.source_quote, body_only=True)
            if not normalize_source_evidence(mention.skill_name) or not source_contains_quote(mention.source_quote, mention.skill_name):
                raise RoleClassifierSourceEvidenceError("Skill name is not present in its source quote")
            if mention.requirement_strength == "required" and not re.search(
                r"\b(required|requirement|mandatory|must[-\s]+have|essential)\b",
                normalize_source_evidence(mention.source_quote),
            ):
                raise RoleClassifierSemanticError("Required skill strength lacks explicit required language")
            if mention.requirement_strength == "preferred" and not re.search(
                r"\b(preferred|desirable|nice[-\s]+to[-\s]+have|good[-\s]+to[-\s]+have|bonus|a plus)\b",
                normalize_source_evidence(mention.source_quote),
            ):
                raise RoleClassifierSemanticError("Preferred skill strength lacks explicit preferred language")
        strengths = {}
        for mention in role.skill_mentions:
            key = normalize_source_evidence(mention.skill_name)
            prior = strengths.get(key)
            if prior is not None and prior != mention.requirement_strength:
                raise RoleClassifierSemanticError("One skill cannot have conflicting requirement strengths")
            strengths[key] = mention.requirement_strength

    if len(wire.structure_evidence) > 8:
        raise RoleClassifierSemanticError("Hiring-structure evidence exceeds the supported limit")
    if sum(len(role.supporting_quotes) for role in wire.roles) > 16:
        raise RoleClassifierSemanticError("Classification evidence exceeds the supported limit")

    unresolved = [role for role in wire.roles if role.decision == "unresolved"]
    catalog_by_id = {entry.role_id: entry for entry in catalog}
    for role in wire.roles:
        if role.decision == "unresolved":
            if any(value is not None for value in (role.existing_role_id, role.existing_role_name, role.proposed_role_name,
                                                   role.proposed_role_category, role.proposed_role_description)):
                raise RoleClassifierSemanticError("unresolved decisions cannot include role identity or proposal fields")
            if not (role.unresolved_reason or "").strip():
                raise RoleClassifierSemanticError("unresolved decisions require an unresolved_reason")
        elif role.decision == "existing_role":
            if any(value is not None for value in (role.proposed_role_name, role.proposed_role_category,
                                                   role.proposed_role_description, role.unresolved_reason)):
                raise RoleClassifierSemanticError("existing_role cannot include proposal or unresolved fields")
            entry = catalog_by_id.get(role.existing_role_id or "")
            if entry is None or entry.node_type not in {"canonical_role", "specialized_subrole"} or entry.lifecycle_status != "approved":
                raise RoleClassifierSemanticError("Existing-role ID is not present in the approved catalog")
            if role.existing_role_name != entry.role_name:
                raise RoleClassifierSemanticError("Existing-role name and catalog ID do not agree")
        elif role.decision == "proposed_role":
            if role.existing_role_id is not None or role.existing_role_name is not None or role.unresolved_reason is not None:
                raise RoleClassifierSemanticError("proposed_role cannot include existing-role or unresolved fields")
            if not all((role.proposed_role_name, role.proposed_role_category, role.proposed_role_description)):
                raise RoleClassifierSemanticError("proposed_role requires a name, category, and description")
    resolved = [role for role in wire.roles if role.decision != "unresolved"]
    if wire.hiring_structure in {"single_position", "combined_position"} and len(wire.roles) != 1:
        raise RoleClassifierSemanticError(f"{wire.hiring_structure} must contain exactly one role decision")
    if wire.hiring_structure == "separate_positions":
        if len(wire.roles) < 2:
            raise RoleClassifierSemanticError("separate_positions requires at least two role decisions")
        evidence = " ".join(wire.structure_evidence)
        if not evidence or not any(has_explicit_multiple_openings(q) for q in wire.structure_evidence):
            raise RoleClassifierSemanticError("separate_positions requires source evidence explicitly indicating multiple openings")
    if not unresolved and wire.hiring_structure != "uncertain":
        if any(not role.supporting_quotes for role in resolved):
            raise RoleClassifierSourceEvidenceError("Every resolved role requires supporting source evidence")
        if any(not role.responsibility_quotes for role in resolved):
            raise RoleClassifierSourceEvidenceError("Every resolved role requires source-backed responsibilities")
    elif not wire.structure_evidence and not any(role.supporting_quotes for role in wire.roles):
        raise RoleClassifierSourceEvidenceError("Unresolved classifications require source evidence for review")

    names = []
    for role in resolved:
        if role.decision == "existing_role":
            names.append(role.existing_role_name or "")
        elif role.decision == "proposed_role":
            names.append(role.proposed_role_name or "")
    normalized_names = [normalize_source_evidence(name) for name in names]
    if len(normalized_names) != len(set(normalized_names)):
        raise RoleClassifierSemanticError("Duplicate role decisions are not allowed")


def _skill_projection(role: WireRoleDecision):
    required: list[str] = []
    preferred: list[str] = []
    distinguishing: list[str] = []
    evidence: list[SkillEvidence] = []
    seen = set()
    responsibility_text = " ".join(role.responsibility_quotes)
    for mention in role.skill_mentions:
        skill_name = mention.skill_name.strip()
        key = normalize_source_evidence(skill_name)
        if key in seen:
            continue
        seen.add(key)
        if mention.requirement_strength == "required":
            required.append(skill_name)
            evidence.append(SkillEvidence(skill=skill_name, category="required", basis="explicit_required", source_field="source_context", quote=mention.source_quote))
        elif mention.requirement_strength == "preferred":
            preferred.append(skill_name)
            evidence.append(SkillEvidence(skill=skill_name, category="preferred", basis="explicit_preferred", source_field="source_context", quote=mention.source_quote))
        elif mention.requirement_strength == "mentioned" and source_contains_quote(responsibility_text, mention.skill_name):
            distinguishing.append(skill_name)
            evidence.append(SkillEvidence(skill=skill_name, category="distinguishing", basis="responsibility_context", source_field="source_context", quote=mention.source_quote))
    reason = None
    if not required or not preferred or not distinguishing:
        reason = "Skills are listed only when the JD gives explicit requirement strength or role-specific responsibility context."
    return required, preferred, distinguishing, evidence, reason


def _to_application_model(wire: StrictJDClassificationWire, packet: JDEvidencePacket) -> JDRoleClassification:
    uncertain = wire.hiring_structure == "uncertain" or any(role.decision == "unresolved" for role in wire.roles)
    all_support = [q for role in wire.roles for q in role.supporting_quotes]
    scope_quotes = wire.structure_evidence or all_support
    if not scope_quotes:
        raise RoleClassifierSourceEvidenceError("Classification requires source evidence")
    scope_evidence = [EvidenceQuote(source_field=_verify_quote(packet, q), quote=q) for q in scope_quotes[:8]]
    classification_evidence = [EvidenceQuote(source_field=_verify_quote(packet, q), quote=q) for q in (all_support or scope_quotes)[:16]]

    if uncertain:
        why = next((role.unresolved_reason for role in wire.roles if role.unresolved_reason), None)
        if not why:
            why = wire.hiring_structure_reason.strip() or "The job description does not establish a reliable role decision or hiring structure."
        listing_scope = "single_role" if wire.hiring_structure == "single_position" else "ambiguous"
        scope_reason = wire.hiring_structure_reason
        if listing_scope == "ambiguous" and wire.hiring_structure != "uncertain":
            scope_reason = f"{wire.hiring_structure}: {scope_reason}"
        assignment = UnresolvedRoleDecision(
            decision="unresolved",
            core_responsibilities=[], responsibility_evidence=[], required_skills=[], preferred_skills=[],
            distinguishing_skills=[], skill_evidence=[], skills_not_specified_reason="Role uncertainty prevents reliable skill classification.",
            classification_reason=wire.classification_reason, supporting_evidence=classification_evidence[:12],
            confidence=wire.roles[0].confidence, unresolved_reason=why,
        )
        return JDRoleClassification(
            original_title=wire.original_title, assignments=[assignment], classification_status="unresolved",
            listing_scope=listing_scope, listing_scope_reason=scope_reason,
            listing_scope_evidence=scope_evidence, classification_reason=wire.classification_reason,
            supporting_evidence=classification_evidence,
        )

    assignments = []
    resolved_roles = [role for role in wire.roles if role.decision != "unresolved"]
    for index, role in enumerate(resolved_roles):
        support = [EvidenceQuote(source_field=_verify_quote(packet, q), quote=q) for q in role.supporting_quotes[:12]]
        responsibility_evidence = [EvidenceQuote(source_field="source_context", quote=q) for q in role.responsibility_quotes[:12]]
        req, pref, distinguishing, skill_evidence, skills_reason = _skill_projection(role)
        common = dict(
            decision=role.decision, classification_reason=role.decision_reason,
            supporting_evidence=support, confidence=role.confidence,
            core_responsibilities=role.responsibility_quotes[:12], responsibility_evidence=responsibility_evidence,
            required_skills=req, preferred_skills=pref, distinguishing_skills=distinguishing,
            skill_evidence=skill_evidence, skills_not_specified_reason=skills_reason,
        )
        if role.decision == "existing_role":
            assignments.append(ExistingRoleDecision(
                **common, assignment_type="primary" if index == 0 else "secondary",
                role_id=role.existing_role_id, role_name=role.existing_role_name,
            ))
        else:
            assignments.append(ProposedRoleDecision(
                **common, assignment_type="primary" if index == 0 else "secondary",
                proposed_role_name=role.proposed_role_name, proposed_role_category=role.proposed_role_category,
                proposed_role_description=role.proposed_role_description,
            ))
    scope = {"single_position": "single_role", "separate_positions": "separate_openings", "combined_position": "combined_position"}[wire.hiring_structure]
    return JDRoleClassification(
        original_title=wire.original_title, assignments=assignments, classification_status="classified",
        listing_scope=scope, listing_scope_reason=wire.hiring_structure_reason,
        listing_scope_evidence=scope_evidence, classification_reason=wire.classification_reason,
        supporting_evidence=classification_evidence,
    )


def classify_jd(packet: JDEvidencePacket, client, catalog: list[RoleCatalogEntry], *,
                model: str = DEFAULT_MODEL_NAME, prompt_version: str = PROMPT_VERSION,
                proposal_only: bool = False, on_response_metadata=None) -> JDRoleClassification:
    """Request one strict wire response, validate it, then project to internal models."""
    if not packet.job_related:
        raise ValueError("Non-job records must not be sent to the role classifier")
    if not catalog and not proposal_only:
        raise ValueError("Supply the reviewed role catalog; an empty catalog is unsafe")
    if len({entry.role_id for entry in catalog}) != len(catalog):
        raise ValueError("Role catalog contains duplicate stable IDs")
    if len({entry.role_name.casefold() for entry in catalog}) != len(catalog):
        raise ValueError("Role catalog contains duplicate names; resolve them before classification")
    user_payload = {
        "source": packet.model_dump(mode="json"),
        "approved_role_catalog": [entry.model_dump() for entry in catalog],
    }
    system_prompt = SYSTEM_PROMPT
    if proposal_only:
        system_prompt += "No approved roles are available. Use proposed_role only when the source supports a distinct role; otherwise use unresolved.\n"
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system_prompt},
                      {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}],
            response_format={"type": "json_schema", "json_schema": {
                "name": "resumex_jd_role_classification_v1", "strict": True,
                "schema": STRICT_WIRE_SCHEMA,
            }},
            temperature=0,
        )
    except Exception as exc:
        category, transient, status = _api_error_details(exc)
        if on_response_metadata:
            on_response_metadata({"status": "api_error", "error_code": type(exc).__name__,
                                  "http_status": status, "error_category": category,
                                  "api_error_body": json.dumps(getattr(exc, "body", None), ensure_ascii=False, default=str)[:2000]
                                  if getattr(exc, "body", None) is not None else None,
                                  "retryable": transient})
        raise RoleClassifierAPIError("Groq role-classification request failed", error_category=category,
                                     transient=transient, http_status=status) from exc

    usage = getattr(response, "usage", None)
    content = getattr(getattr(response.choices[0], "message", None), "content", None) if getattr(response, "choices", None) else None
    metadata = {
        "status": "response_received", "response_text": content if isinstance(content, str) else None,
        "response_id": getattr(response, "id", None), "response_model": getattr(response, "model", None),
        "finish_reason": getattr(response.choices[0], "finish_reason", None) if getattr(response, "choices", None) else None,
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "completion_tokens": getattr(usage, "completion_tokens", None),
        "total_tokens": getattr(usage, "total_tokens", None),
    }
    if on_response_metadata:
        on_response_metadata(metadata)
    try:
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Empty model response")
        wire = StrictJDClassificationWire.model_validate_json(content)
    except (ValidationError, ValueError, TypeError) as exc:
        errors = exc.errors(include_input=False, include_url=False) if isinstance(exc, ValidationError) else [{"loc": [], "type": type(exc).__name__, "msg": str(exc)}]
        category = "malformed_json" if any(error.get("type") == "json_invalid" for error in errors) else "structural_validation"
        safe_errors = [{"loc": list(error.get("loc", ())), "type": error.get("type"), "msg": error.get("msg")} for error in errors]
        if on_response_metadata:
            on_response_metadata({"status": "invalid_response", "error_category": category,
                                  "validation_stage": "structural", "validation_errors": safe_errors})
        raise RoleClassifierStructuralError("Groq response failed strict wire validation") from exc
    try:
        _validate_wire_semantics(wire, packet, catalog)
        result = _to_application_model(wire, packet)
    except RoleClassifierSourceEvidenceError as exc:
        if on_response_metadata:
            on_response_metadata({"status": "invalid_response", "error_category": "source_evidence_validation",
                                  "validation_stage": "source_evidence", "validation_errors": [{"type": type(exc).__name__, "msg": str(exc)}]})
        raise
    except (RoleClassifierSemanticError, ValidationError, ValueError) as exc:
        if on_response_metadata:
            errors = exc.errors(include_input=False, include_url=False) if isinstance(exc, ValidationError) else [{"type": type(exc).__name__, "msg": str(exc)}]
            on_response_metadata({"status": "invalid_response", "error_category": "semantic_validation",
                                  "validation_stage": "semantic", "validation_errors": errors})
        if isinstance(exc, RoleClassifierSemanticError):
            raise
        raise RoleClassifierSemanticError("Wire response could not be projected to the application model") from exc
    if on_response_metadata:
        on_response_metadata({"status": "success", "error_category": None, "validation_stage": None, "validation_errors": []})
    return result
