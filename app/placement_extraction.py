"""Per-role requirement extraction for one placement notice (Groq + deterministic checks).

The model proposes roles and evidence-backed requirements; Python decides what is
accepted. Rules enforced here, independent of the model:

* Every title, requirement and detail must quote the source verbatim.
* A requirement's skill text must appear inside its own quote.
* Requirements are attributed to a role only when the source ties them to it:
  - single-role notice: the role;
  - notice with "JD: <title>" sections: only quotes inside that role's section;
    quotes from another role's section are rejected (no cross-role contamination);
  - multi-role notice without sections: only when the quoted line names the role;
    everything else becomes a shared/unattributed requirement needing review.
* "required"/"preferred" are kept only when the source wording or heading supports
  them; otherwise the requirement is downgraded to "mentioned" and flagged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import re
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.jd_role_strict_classifier import _api_error_details, _strip_schema_titles
from dataclasses import replace

from app.placement_documents import ALL_ROLES_HEADING, PlacementDocument, detect_common_sections, detect_role_headings
from app.source_evidence import normalize_source_evidence

logger = logging.getLogger(__name__)

PROMPT_VERSION = "placement-extraction-v2"
SCHEMA_VERSION = "placement-wire-v1"
MAX_ATTEMPTS = 3  # first try + up to two retries, transient failures only
RATE_LIMIT_BACKOFF = (20.0, 40.0, 60.0)   # seconds, used when Groq sends no Retry-After header
MAX_RATE_LIMIT_WAITS = 4
SCHEMA_REJECTION_CODES = ("json_validate_failed", "tool_use_failed", "output_parse_failed")

Category = Literal["programming_language", "framework_library", "database", "tool_platform", "cloud_devops",
                   "cs_concept", "soft_skill", "domain_knowledge", "certification", "other"]
Strength = Literal["required", "preferred", "mentioned", "unclear"]


# --- wire schema (strict structured output) -------------------------------------------------

class _Wire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WireQuoted(_Wire):
    text: str
    quote: str


class WireRequirement(_Wire):
    skill: str
    category: Category
    strength: Strength
    quote: str


class WireRole(_Wire):
    company: str | None  # set when a notice lists several companies
    original_title: str
    role_type: Literal["technical", "non_technical", "unclear"]
    responsibilities: list[WireQuoted]
    requirements: list[WireRequirement]
    experience: list[WireQuoted]
    education: list[WireQuoted]


class WirePage(_Wire):
    company_name: str | None
    roles: list[WireRole]
    shared_requirements: list[WireRequirement]
    uncertainties: list[str]


WIRE_SCHEMA = _strip_schema_titles(WirePage.model_json_schema())

SYSTEM_PROMPT = """You extract job openings from ONE university placement notice. Use only the supplied text.

For each distinct job role offered in the notice return:
- original_title: copied exactly as written in the notice (do not rename, merge or translate).
- company: the company offering this role, exactly as written, when the notice lists more than one
  company; otherwise null.
- role_type: technical (software, IT, data, AI/ML, cloud, security, QA, hardware/engineering work),
  non_technical (sales, marketing, HR, operations, business development, content, finance, support
  without technical duties), or unclear.
- responsibilities, experience and education: short text plus an exact quote from the notice.
- requirements: ONE item per skill, technology, tool, concept or competency, named as written in the
  notice. Split lists: "Python, Node.js, Java" is three items that may share the same quote. Put years
  of experience, internships and certifications in experience or education, not in requirements. Each
  item needs an exact, contiguous quote (at most 250 characters) that contains the skill text.

Attribution rules (critical):
- Put a requirement under a role ONLY when the text explicitly ties it to that role (for example it
  appears in that role's own section, or the sentence names the role).
- If the notice lists several roles but the requirement is not tied to one of them, put it in
  shared_requirements. Never copy page-level requirements into every role.

Strength:
- required: explicit required/mandatory wording, or listed under a requirements/qualifications/
  skills-required heading.
- preferred: good to have, nice to have, preferred, plus, bonus, added advantage.
- mentioned: the skill only appears in responsibilities or descriptive text.
- unclear: anything else.

Do not infer skills from a job title or from general knowledge. Do not invent anything. Eligibility,
salary and dates are handled elsewhere; do not return them. List anything ambiguous in uncertainties."""


# --- results ---------------------------------------------------------------------------------

@dataclass
class Detail:
    kind: str
    text: str
    quote: str
    source_section: str
    status: str = "accepted"
    flags: list[str] = field(default_factory=list)


@dataclass
class Posting:
    original_title: str
    company: str | None
    role_type: str
    title_verified: bool
    catalogue_eligible: bool = False
    needs_review: bool = False
    review_reasons: list[str] = field(default_factory=list)
    model_role_type: str | None = None   # set when a reviewer override replaces role_type
    details: list[Detail] = field(default_factory=list)


@dataclass
class Requirement:
    scope: str                      # role | shared
    posting_index: int | None
    skill_text: str
    category: str
    strength: str
    strength_as_extracted: str
    quote: str
    source_section: str
    status: str = "accepted"
    flags: list[str] = field(default_factory=list)
    specificity: str = "specific"   # specific | soft_skill | generic (derived, never changes strength)
    applicability: str = "role"     # role | all_roles | unattributed


@dataclass
class PageResult:
    status: str                     # complete | incomplete | needs_review | failed
    company: str | None = None
    attribution_mode: str | None = None
    postings: list[Posting] = field(default_factory=list)
    requirements: list[Requirement] = field(default_factory=list)
    uncertainties: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    failure_category: str | None = None
    completeness: dict = field(default_factory=dict)
    review: dict = field(default_factory=dict)  # {"incomplete": [...], "review": [...], "info": [...]}


class ExtractionAPIError(RuntimeError):
    def __init__(self, category: str, transient: bool, http_status: int | None,
                 error_code: str | None = None, retry_after: float | None = None):
        super().__init__(f"Groq request failed: {category}")
        self.category, self.transient, self.http_status = category, transient, http_status
        self.error_code, self.retry_after = error_code, retry_after


def _error_code(error) -> str | None:
    """Groq's machine-readable error code (e.g. json_validate_failed); never the message text."""
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        inner = body.get("error", body)
        if isinstance(inner, dict) and isinstance(inner.get("code"), str):
            return inner["code"][:80]
    return None


def _retry_after(error) -> float | None:
    headers = getattr(getattr(error, "response", None), "headers", None) or {}
    try:
        return min(90.0, float(headers.get("retry-after")))
    except (TypeError, ValueError):
        return None


class ExtractionResponseError(RuntimeError):
    def __init__(self, category: str, errors: list, metadata: dict | None = None):
        super().__init__(f"Invalid extraction response: {category}")
        self.category, self.errors, self.metadata = category, errors, metadata or {}


# --- source helpers --------------------------------------------------------------------------

_n = normalize_source_evidence


def build_context(document: PlacementDocument) -> str:
    """The text the model sees: notice header, template fields and the job profile.

    Contact and logistics sections are excluded. Every quote is verified
    against this exact text.
    """
    fields = document.fields
    parts = [
        f"PAGE TITLE: {document.page_title or ''}",
        f"COMPANY (from page title): {document.company or 'not found'}",
        f"TITLES LISTED IN HEADER: {', '.join(document.header_titles) or 'none found'}",
        f"BATCH AND BRANCHES: {document.batch_line or ''}",
        f"ELIGIBILITY: {fields.get('eligibility', '')}",
        f"SALARY PACKAGE: {fields.get('salary_package', '')}",
        "SKILLS REQUIRED BOX:", *document.skills_box,
        "JOB PROFILE DETAILS:", document.job_profile,
    ]
    return "\n".join(parts).strip()


def _title_key(value: str) -> str:
    return re.sub(r"[^a-z0-9+#]+", " ", (value or "").casefold()).strip()


def _titles_match(a: str, b: str) -> bool:
    a, b = _title_key(a), _title_key(b)
    return bool(a and b) and (a == b or a in b or b in a)


def _contains(haystack: str, quote: str) -> bool:
    quote_key = _n(quote)
    return bool(quote_key) and quote_key in _n(haystack)


def locate(document: PlacementDocument, quote: str) -> str | None:
    """Where a quote occurs: 'role:<title>', 'job_profile', 'skills_box', 'header' or None."""
    for section in document.role_sections:
        if _contains(section.title + "\n" + section.text, quote):
            return f"role:{section.title}"
    if _contains(document.job_profile, quote):
        return "job_profile"
    if _contains("\n".join(document.skills_box), quote):
        return "skills_box"
    if _contains(build_context(document), quote):
        return "header"
    return None


def _line_containing(document: PlacementDocument, quote: str) -> str:
    key = _n(quote)
    for line in (document.job_profile + "\n" + "\n".join(document.skills_box)).splitlines():
        if key and key in _n(line):
            return line
    return ""


def _is_heading(line: str) -> bool:
    """A short label line such as 'Requirements:', 'Skills Required' or '1) Key Responsibilities'."""
    stripped = line.strip()
    if not stripped or stripped.startswith(("*", "-", "•")) or len(stripped) > 60:
        return False
    return stripped.endswith(":") or not re.search(r"[.!?,;]$", stripped)


def _in_all_roles_section(document: PlacementDocument, quote: str) -> bool:
    """True when the quote sits under a heading that says it applies to all roles."""
    heading = _heading_before(document, quote)
    return bool(heading and ALL_ROLES_HEADING.search(heading))


def _heading_before(document: PlacementDocument, quote: str) -> str:
    """Nearest preceding short heading line (e.g. 'Requirements:') in the profile."""
    lines = document.job_profile.splitlines()
    key = _n(quote)
    for index, line in enumerate(lines):
        if key and key[:60] in _n(line):
            for previous in reversed(lines[max(0, index - 25):index]):
                if _is_heading(previous):
                    return previous.strip()
            return ""
    return ""


REQUIRED_WORDS = re.compile(r"\b(required|requirements?|must|mandatory|essential|minimum|eligib\w*)\b", re.I)
PREFERRED_WORDS = re.compile(r"\b(prefer\w*|good[\s-]to[\s-]have|nice[\s-]to[\s-]have|plus|bonus|added advantage|"
                             r"desirable|desired|optional|advantageous)\b", re.I)
REQUIRED_HEADINGS = re.compile(r"(require|qualif|must|skills?\s*(required|set|needed)|eligib|key skills|"
                               r"technical skills|what we.{0,6}looking for|who (you are|should apply)|"
                               r"what you('ll)? (need|bring)|mandatory)", re.I)
PREFERRED_HEADINGS = re.compile(r"(prefer|good to have|nice to have|bonus|plus|desired|desirable)", re.I)


def verify_strength(document: PlacementDocument, requirement: WireRequirement, section: str) -> tuple[str, list[str]]:
    quote, claimed = requirement.quote, requirement.strength
    heading = _heading_before(document, quote) if section != "skills_box" else "Skills Required:"
    preferred_ok = bool(PREFERRED_WORDS.search(quote) or PREFERRED_HEADINGS.search(heading))
    required_ok = bool(REQUIRED_WORDS.search(quote) or REQUIRED_HEADINGS.search(heading))
    if claimed == "preferred":
        return ("preferred", []) if preferred_ok else ("mentioned", ["strength_not_supported"])
    if claimed == "required":
        if preferred_ok and not REQUIRED_WORDS.search(quote):
            return "preferred", ["strength_corrected_to_preferred"]
        return ("required", []) if required_ok else ("mentioned", ["strength_not_supported"])
    return claimed, []


# --- validation ------------------------------------------------------------------------------

def validate(document: PlacementDocument, wire: WirePage) -> PageResult:
    """Turn a structurally valid model response into an evidence-checked result."""
    result = PageResult(status="succeeded", company=document.company or wire.company_name,
                        uncertainties=[u for u in wire.uncertainties if u.strip()])
    if wire.company_name and document.company and _title_key(wire.company_name) != _title_key(document.company):
        result.flags.append("company_name_differs_from_page_title")
    if not wire.roles:
        result.flags.append("no_roles_extracted")

    multi_role = len(wire.roles) > 1 or len(document.header_titles) > 1
    if not document.role_sections and multi_role:
        # Headings that repeat a role's own title also delimit role sections.
        titles = [role.original_title for role in wire.roles] + list(document.header_titles)
        headed = detect_role_headings(document.job_profile, titles)
        if headed:
            document = replace(document, role_sections=headed)
            result.flags.append("role_sections_from_title_headings")
    if document.role_sections:
        result.attribution_mode = "role_sections"
    elif multi_role:
        result.attribution_mode = "shared_page"
    else:
        result.attribution_mode = "single_role"

    for index, role in enumerate(wire.roles):
        verified = bool(role.original_title.strip()) and _contains(build_context(document), role.original_title)
        company = (role.company or "").strip() or result.company
        posting = Posting(original_title=role.original_title.strip(), company=company, role_type=role.role_type,
                          title_verified=verified)
        if role.company and role.company.strip() and not _contains(build_context(document), role.company):
            posting.review_reasons.append("company_not_found_in_source")
        if not company:
            posting.review_reasons.append("company_unknown")
        if not verified:
            posting.review_reasons.append("title_not_found_in_source")
        if role.role_type == "unclear":
            posting.review_reasons.append("role_type_unclear")
        if _title_key(role.original_title) in {"intern", "interns", "trainee", "associate", "engineer"}:
            posting.review_reasons.append("generic_title")
        if result.attribution_mode == "shared_page":
            posting.review_reasons.append("multi_role_notice_without_role_sections")
        for kind, items in (("responsibility", role.responsibilities), ("experience", role.experience),
                            ("education", role.education)):
            for item in items:
                section = locate(document, item.quote) if item.quote.strip() else None
                detail = Detail(kind, item.text.strip(), item.quote, section or "not_found")
                if section is None:
                    detail.status, detail.flags = "rejected", ["quote_not_found_in_source"]
                elif result.attribution_mode == "role_sections" and section.startswith("role:") \
                        and not _titles_match(section[5:], role.original_title):
                    detail.status, detail.flags = "rejected", ["quote_from_another_role_section"]
                posting.details.append(detail)
        result.postings.append(posting)
        for requirement in role.requirements:
            result.requirements.append(_check_requirement(document, requirement, result, index))

    for requirement in wire.shared_requirements:
        # On a single-role notice, page-level requirements belong to that one role.
        owner = 0 if result.attribution_mode == "single_role" and len(result.postings) == 1 else None
        result.requirements.append(_check_requirement(document, requirement, result, owner, from_shared=True))

    seen = set()
    for requirement in result.requirements:  # the same skill twice in one scope is stored once
        if requirement.status != "accepted":
            continue
        key = (requirement.scope, requirement.posting_index, _n(requirement.skill_text))
        if key in seen:
            requirement.status = "rejected"
            requirement.flags.append("duplicate_requirement")
        seen.add(key)
    for posting in result.postings:
        posting.catalogue_eligible = posting.role_type == "technical"
        posting.needs_review = bool(posting.review_reasons)
    if any(r.status == "rejected" for r in result.requirements):
        result.flags.append("some_requirements_rejected")
    if any("unattributed_shared" in r.flags for r in result.requirements):
        result.flags.append("shared_requirements_need_review")
    needs_review = (result.flags or result.uncertainties or any(p.needs_review for p in result.postings))
    result.status = "needs_review" if needs_review else "complete"
    return result


def _check_requirement(document, wire_requirement, result, posting_index, *, from_shared=False) -> Requirement:
    skill, quote = wire_requirement.skill.strip(), wire_requirement.quote
    section = locate(document, quote) if quote.strip() else None
    requirement = Requirement(scope="role" if posting_index is not None else "shared", posting_index=posting_index,
                              skill_text=skill, category=wire_requirement.category,
                              strength=wire_requirement.strength, strength_as_extracted=wire_requirement.strength,
                              quote=quote, source_section=section or "not_found")
    if section is None:
        requirement.status, requirement.flags = "rejected", ["quote_not_found_in_source"]
        return requirement
    if not skill or _n(skill) not in _n(quote):
        requirement.status, requirement.flags = "rejected", ["skill_not_in_quote"]
        return requirement
    requirement.strength, strength_flags = verify_strength(document, wire_requirement, section)
    requirement.flags.extend(strength_flags)

    if posting_index is None:
        if _in_all_roles_section(document, quote):
            requirement.flags.append("explicitly_applies_to_all_roles")
        if result.attribution_mode != "single_role":
            requirement.flags.append("unattributed_shared")
        return requirement
    title = result.postings[posting_index].original_title
    mode = result.attribution_mode
    if mode == "role_sections":
        if section.startswith("role:"):
            if not _titles_match(section[5:], title):
                requirement.status = "rejected"
                requirement.flags.append("quote_from_another_role_section")
        else:
            requirement.scope, requirement.posting_index = "shared", None
            requirement.flags.append("moved_to_shared_outside_role_section")
            requirement.flags.append("unattributed_shared")
    elif mode == "shared_page":
        title_key, line_key = _title_key(title), _title_key(_line_containing(document, quote))
        if title_key and f" {title_key} " in f" {line_key} ":
            requirement.flags.append("attributed_by_title_in_quoted_line")
        else:
            requirement.scope, requirement.posting_index = "shared", None
            requirement.flags.append("unattributed_shared")
    return requirement


# --- model call ------------------------------------------------------------------------------

MAX_OUTPUT_TOKENS = 8192
TOP_LEVEL_FIELDS = ("company_name", "roles", "shared_requirements", "uncertainties")
PER_ROLE_THRESHOLD = 4              # notices with this many role sections are extracted role by role
INCOMPLETE_FAILURES = {"output_truncated", "response_incomplete"}

ONE_ROLE_INSTRUCTION = ("\n\nThis text contains exactly ONE role section of a larger notice. Return exactly one role, "
                        "using the section heading as original_title. Put nothing in shared_requirements.")
COMMON_INSTRUCTION = ("\n\nThis text contains only requirements that the notice applies to ALL of its roles, and the "
                      "page's Skills Required box. Return roles as an empty list and put every requirement in "
                      "shared_requirements.")


def _fill_role_level_lists(data) -> bool:
    """JSON mode: an omitted list inside a role means "none". Returns True if anything was filled."""
    filled = False
    for role in data.get("roles") or []:
        if isinstance(role, dict):
            for key, default in (("company", None), ("responsibilities", []), ("requirements", []),
                                 ("experience", []), ("education", [])):
                if key not in role:
                    role[key] = default if default is None else list(default)
                    filled = True
    return filled


def request_extraction(client, document: PlacementDocument, model: str, *, json_mode: bool = False,
                       context: str | None = None, instruction: str = "") -> tuple[WirePage, dict]:
    """One request: strict schema, or JSON mode with the schema in the prompt.

    Never accepts output that stopped at the token limit (finish_reason 'length'),
    and in JSON mode every top-level field must be present. Either way the
    response is validated locally against the same closed schema.
    """
    system = SYSTEM_PROMPT + instruction
    if json_mode:
        system += "\n\nReturn only a JSON object matching this JSON Schema:\n" + json.dumps(WIRE_SCHEMA)
        response_format = {"type": "json_object"}
    else:
        response_format = {"type": "json_schema", "json_schema": {
            "name": "resumex_placement_extraction_v1", "strict": True, "schema": WIRE_SCHEMA}}
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": context if context is not None else build_context(document)}],
            response_format=response_format,
            temperature=0,
            max_completion_tokens=MAX_OUTPUT_TOKENS,
        )
    except Exception as error:
        category, transient, status = _api_error_details(error)
        raise ExtractionAPIError(category, transient, status, _error_code(error), _retry_after(error)) from None
    usage = getattr(response, "usage", None)
    choice = response.choices[0] if getattr(response, "choices", None) else None
    content = getattr(getattr(choice, "message", None), "content", None)
    metadata = {"response_text": content, "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "finish_reason": getattr(choice, "finish_reason", None)}
    if metadata["finish_reason"] == "length":
        raise ExtractionResponseError("output_truncated", [{"finish_reason": "length"}], metadata)
    if not isinstance(content, str) or not content.strip():
        raise ExtractionResponseError("empty_response", [], metadata)
    try:
        if json_mode:
            data = json.loads(content)
            if not isinstance(data, dict):
                raise ExtractionResponseError("schema_mismatch", [{"msg": "response is not an object"}], metadata)
            missing = [key for key in TOP_LEVEL_FIELDS if key not in data]
            if missing:
                raise ExtractionResponseError("response_incomplete", [{"missing_fields": missing}], metadata)
            metadata["role_fields_defaulted"] = _fill_role_level_lists(data)
            return WirePage.model_validate(data), metadata
        return WirePage.model_validate_json(content), metadata
    except json.JSONDecodeError:
        raise ExtractionResponseError("malformed_json", [], metadata) from None
    except ValidationError as error:
        category = "malformed_json" if any(e["type"] == "json_invalid" for e in error.errors()) else "schema_mismatch"
        errors = [{"loc": list(e["loc"]), "type": e["type"], "msg": e["msg"]} for e in error.errors(include_input=False)]
        raise ExtractionResponseError(category, errors, metadata) from None


def _call(client, document, model, *, on_attempt, sleep, context=None, instruction="", part=None):
    """Bounded retries for one request. Returns (wire | None, metadata, failure_category | None, json_mode).

    Rate-limit waits have their own budget and do not consume attempts. Other
    transient errors retry; a strict-schema rejection falls back once to JSON
    mode. Invalid, truncated or incomplete output is never retried or accepted.
    """
    json_mode, attempt, rate_limit_waits = False, 0, 0
    label = [{"part": part}] if part else []
    while attempt < MAX_ATTEMPTS:
        attempt += 1
        try:
            wire, metadata = request_extraction(client, document, model, json_mode=json_mode,
                                                context=context, instruction=instruction)
        except ExtractionAPIError as error:
            if on_attempt:
                on_attempt(attempt=attempt, status="api_error", error_category=error.category,
                           http_status=error.http_status,
                           validation_errors=label + [{"error_code": error.error_code, "json_mode": json_mode}])
            if error.category == "rate_limit" and rate_limit_waits < MAX_RATE_LIMIT_WAITS:
                sleep(error.retry_after or RATE_LIMIT_BACKOFF[min(rate_limit_waits, len(RATE_LIMIT_BACKOFF) - 1)])
                rate_limit_waits += 1
                attempt -= 1  # waiting out a rate limit is not a failed attempt
                continue
            if attempt < MAX_ATTEMPTS and error.transient and error.category != "rate_limit":
                sleep(min(20.0, 5.0 * attempt))
                continue
            if attempt < MAX_ATTEMPTS and not json_mode and error.error_code in SCHEMA_REJECTION_CODES:
                json_mode = True  # strict decoding rejected the output; retry once, validated locally
                continue
            return None, {}, error.error_code or error.category, json_mode
        except ExtractionResponseError as error:
            if on_attempt:
                on_attempt(attempt=attempt, status="invalid_response", error_category=error.category,
                           validation_errors=label + error.errors, finish_reason=error.metadata.get("finish_reason"),
                           prompt_tokens=error.metadata.get("prompt_tokens"),
                           completion_tokens=error.metadata.get("completion_tokens"),
                           response_text=error.metadata.get("response_text"))
            return None, error.metadata, error.category, json_mode
        if on_attempt:
            on_attempt(attempt=attempt, status="success", prompt_tokens=metadata["prompt_tokens"],
                       completion_tokens=metadata["completion_tokens"], response_text=metadata["response_text"],
                       finish_reason=metadata["finish_reason"], validation_errors=label)
        return wire, metadata, None, json_mode
    return None, {}, "retries_exhausted", json_mode


def plan_sections(document: PlacementDocument) -> tuple[list, list]:
    """Role sections and 'applies to all roles' sections detected in the source (no model)."""
    roles = document.role_sections or detect_role_headings(document.job_profile, document.header_titles)
    common = detect_common_sections(document.job_profile, [section.title for section in roles])
    return roles, common


def extract_document(document: PlacementDocument, client, *, model: str, on_attempt=None,
                     sleep=time.sleep, call_interval: float = 0.0) -> PageResult:
    """Extract one notice; never raises. Large multi-role notices are extracted role by role."""
    roles, common = plan_sections(document)
    if len(roles) >= PER_ROLE_THRESHOLD:
        return _extract_by_sections(document, roles, common, client, model=model, on_attempt=on_attempt,
                                    sleep=sleep, call_interval=call_interval)
    wire, metadata, failure, json_mode = _call(client, document, model, on_attempt=on_attempt, sleep=sleep)
    if wire is None:
        status = "incomplete" if failure in INCOMPLETE_FAILURES else "failed"
        return finalize(document, PageResult(status=status, company=document.company, failure_category=failure))
    result = validate(document, wire)
    if json_mode:
        result.flags.append("extracted_in_json_mode")
    if metadata.get("role_fields_defaulted"):
        result.flags.append("role_fields_defaulted")
    return finalize(document, result)


def _extract_by_sections(document, roles, common, client, *, model, on_attempt, sleep, call_interval) -> PageResult:
    """One call per role section plus one for common requirements, merged without mixing them."""
    result = PageResult(status="complete", company=document.company, attribution_mode="per_role_calls")
    calls = 0

    def pause():
        nonlocal calls
        if calls and call_interval:
            sleep(call_interval)
        calls += 1

    for section in roles:
        pause()
        sub = replace(document, header_titles=[section.title], role_sections=[], skills_box=[],
                      job_profile=section.title + "\n" + section.text)
        wire, metadata, failure, json_mode = _call(client, sub, model, on_attempt=on_attempt, sleep=sleep,
                                                   context=build_context(sub), instruction=ONE_ROLE_INSTRUCTION,
                                                   part=f"role:{section.title}")
        if wire is None:
            result.flags.append(f"role_extraction_failed:{failure}")
            result.uncertainties.append(f"Role '{section.title}' was not extracted ({failure}).")
            if failure not in INCOMPLETE_FAILURES:
                result.failure_category = result.failure_category or failure
            continue
        part = validate(sub, wire)
        if json_mode and "extracted_in_json_mode" not in result.flags:
            result.flags.append("extracted_in_json_mode")
        if len(part.postings) != 1:
            result.flags.append("per_role_call_returned_unexpected_roles")
            result.uncertainties.append(f"Role section '{section.title}' returned {len(part.postings)} roles.")
        offset = len(result.postings)
        result.postings.extend(part.postings)
        for requirement in part.requirements:
            if requirement.posting_index is not None:
                requirement.posting_index += offset
            if requirement.source_section in ("job_profile", "header"):
                requirement.source_section = f"role:{section.title}"
            result.requirements.append(requirement)
        result.uncertainties.extend(part.uncertainties)
        result.flags.extend(flag for flag in part.flags if flag not in result.flags)

    if common or document.skills_box:
        pause()
        common_text = "\n".join(section.title + "\n" + section.text for section in common)
        sub = replace(document, header_titles=[], role_sections=[], job_profile=common_text)
        wire, metadata, failure, json_mode = _call(client, sub, model, on_attempt=on_attempt, sleep=sleep,
                                                   context=build_context(sub), instruction=COMMON_INSTRUCTION,
                                                   part="common")
        if wire is None:
            result.flags.append(f"common_extraction_failed:{failure}")
            result.uncertainties.append(f"Common requirements were not extracted ({failure}).")
        else:
            if wire.roles:
                result.flags.append("common_call_returned_roles_ignored")
            part = validate(sub, wire.model_copy(update={"roles": []}))
            for requirement in part.requirements:
                requirement.scope, requirement.posting_index = "shared", None
                in_common = any(_contains(section.title + "\n" + section.text, requirement.quote) for section in common)
                if in_common and "explicitly_applies_to_all_roles" not in requirement.flags:
                    requirement.flags.append("explicitly_applies_to_all_roles")
                if not in_common and "unattributed_shared" not in requirement.flags:
                    requirement.flags.append("unattributed_shared")
                result.requirements.append(requirement)
            result.uncertainties.extend(part.uncertainties)
    return finalize(document, result)


# --- completeness, specificity and status ---------------------------------------------------
#
# Specificity is a label only. It never changes a requirement's wording, category
# or strength.
#   language    – proficiency in a human language ("Fluent in English").
#   generic     – a vague expectation that names no concrete subject
#                 ("Strong Technical Skills", "problem-solving ability", "high standards").
#   soft_skill  – behavioural or interpersonal ("communication", "teamwork", "curiosity to learn").
#   specific    – a named technology, tool, concept or domain ("Python", "REST APIs", "OOPs").

LANGUAGE_WORDS = re.compile(r"\b(english|hindi|tamil|telugu|kannada|malayalam|marathi|bengali|french|german|"
                            r"spanish|japanese|mandarin|regional language|foreign language)\b", re.I)
# Vague expectations: every word comes from this vocabulary and at least one anchor is present.
GENERIC_TOKENS = {"good", "strong", "excellent", "basic", "sound", "solid", "overall", "high", "technical",
                  "programming", "coding", "computer", "it", "skills", "skill", "knowledge", "and", "communication",
                  "interpersonal", "aptitude", "reasoning", "logical", "analytical", "abilities", "ability",
                  "background", "concepts", "fundamentals", "with", "of", "in", "problem", "solving", "thinking",
                  "standards", "for", "engineering", "discipline", "quality", "product", "mindset", "a", "the"}
GENERIC_ANCHORS = {"technical", "programming", "coding", "computer", "aptitude", "reasoning", "logical",
                   "analytical", "problem", "standards", "discipline"}
# Behavioural / interpersonal phrases. Matched as phrases, not single broad words.
SOFT_SKILL_PHRASES = re.compile(
    r"\b(communication|interpersonal|teamwork|team player|team work|collaborat\w*|attitude|negotiat\w*|"
    r"leadership|confiden\w*|creativ\w*|curiosity|curious|eager(ness)? to learn|willing(ness)? to (learn|travel|relocate)|"
    r"passion (to|for) learn\w*|learning mindset|enthusias\w*|presentation skills|organi[sz]ational|time management|"
    r"prioriti[sz]\w*|meet(ing)? deadlines|adaptab\w*|target[\s-]driven|target[\s-]oriented|self[\s-]motivated|"
    r"ownership|work ethic|attention to detail|detail[\s-]oriented|networking abilit\w*|coordination|"
    r"comfortable with (travel|communication)|interest in)\b", re.I)


# A soft-skill word next to these is about technology ("data communication protocols",
# "collaboration tools such as Jira"), so the requirement stays specific.
TECHNICAL_CONTEXT = re.compile(r"\b(protocols?|networks?|networking stack|interfaces?|apis?|bus|tools?|jira|"
                               r"confluence|slack|git|github)\b", re.I)


def classify_specificity(skill_text: str) -> str:
    """language | generic | soft_skill | specific (see the module comment above)."""
    text = skill_text or ""
    if LANGUAGE_WORDS.search(text):
        return "language"
    tokens = [token for token in re.split(r"[^a-z]+", text.casefold()) if token]
    if tokens and set(tokens) <= GENERIC_TOKENS and GENERIC_ANCHORS & set(tokens):
        return "generic"
    if SOFT_SKILL_PHRASES.search(text) and not TECHNICAL_CONTEXT.search(text):
        return "soft_skill"
    return "specific"


def assess_completeness(document: PlacementDocument, result: PageResult) -> dict:
    """Compare roles found in the source with extracted roles.

    Source role headings (JD sections or title headings) are strong evidence: an
    unmatched heading is a genuinely missing role. Header titles that are not
    matched count as legitimate title differences only when the same number of
    extracted, source-verified titles match no header title.
    """
    headings = [section.title for section in plan_sections(document)[0]]
    extracted = [posting.original_title for posting in result.postings]
    verified = {posting.original_title for posting in result.postings if posting.title_verified}

    def matched(title, pool):
        return any(_titles_match(title, other) for other in pool)

    missing_headings = [title for title in headings if not matched(title, extracted)]
    header_unmatched = [title for title in document.header_titles
                        if not matched(title, extracted) and title not in missing_headings]
    extra = [title for title in extracted if not matched(title, list(document.header_titles) + headings)]
    extra_verified = [title for title in extra if title in verified]
    differences, missing_header = [], header_unmatched
    if header_unmatched and len(header_unmatched) == len(extra_verified) and not missing_headings:
        differences = [{"header_title": h, "extracted_title": e} for h, e in zip(header_unmatched, extra_verified)]
        missing_header = []
    paired = {d["extracted_title"] for d in differences}
    expected = len(set(headings) | set(document.header_titles)) or len(extracted)
    missing = missing_headings + missing_header
    return {
        "source_role_headings": headings,
        "header_titles": list(document.header_titles),
        "extracted_titles": extracted,
        "missing_roles": missing,
        "title_differences": differences,
        "roles_not_in_header": [title for title in extra_verified if title not in paired],
        "unverified_titles": [title for title in extracted if title not in verified],
        "expected_roles": expected,
        "found_roles": max(expected - len(missing), 0),
    }


# Every condition that affects the status, with a plain explanation.
INCOMPLETE_REASONS = {
    "output_truncated": "The model's output stopped at the token limit and was not accepted.",
    "response_incomplete": "The model's response was missing required top-level fields.",
    "roles_missing": "Roles present in the source were not extracted.",
    "role_extraction_failed": "A role section could not be extracted.",
    "common_extraction_failed": "The common (all-roles) section could not be extracted.",
    "no_roles_extracted": "No roles were extracted from a job notice.",
}
REVIEW_REASONS = {
    "some_requirements_rejected": "Some extracted requirements failed evidence checks; they are kept with "
                                  "their reasons and may need manual recovery.",
    "shared_requirements_need_review": "Some requirements could not be tied to a specific role.",
    "multi_role_notice_without_role_sections": "Several roles share one description, so requirements cannot be "
                                               "attributed to individual roles.",
    "generic_title": "The role title is generic (for example 'Intern').",
    "role_type_unclear": "The model could not tell whether the role is technical.",
    "title_not_found_in_source": "An extracted title does not appear in the notice.",
    "company_unknown": "No company could be determined for a role.",
    "company_not_found_in_source": "An extracted company name does not appear in the notice.",
    "company_name_differs_from_page_title": "The model's company name differs from the page title.",
    "per_role_call_returned_unexpected_roles": "A per-role extraction returned zero or several roles.",
    "common_call_returned_roles_ignored": "The common-section extraction returned roles, which were ignored.",
    "role_type_pending_human_review": "A reviewer marked the role type as uncertain pending human review.",
}
INFO_REASONS = {
    "title_differs_from_header": "An extracted title is worded differently from the page header but appears "
                                 "verbatim in the notice.",
    "role_not_listed_in_header": "A source-verified role is described in the notice but missing from the page "
                                 "header.",
    "extracted_in_json_mode": "Strict schema output was rejected by the API; JSON mode was used and validated "
                              "locally against the same schema.",
    "role_sections_from_title_headings": "Role sections were identified from headings that repeat role titles.",
    "role_fields_defaulted": "A role omitted an optional list (for example education), recorded as empty.",
}


def _reason(code: str, detail: str | None = None, table=None) -> dict:
    text = (table or {}).get(code, code)
    return {"code": code, "explanation": text + (f" ({detail})" if detail else "")}


def finalize(document: PlacementDocument, result: PageResult) -> PageResult:
    """Label requirements, check role completeness and set an explained status.

    complete:     every source role extracted and no review condition applies.
    incomplete:   something in the source was not captured (never "complete" just
                  because valid JSON was returned).
    needs_review: captured, but at least one listed review condition applies.
    failed:       no usable response.
    Informational notes (e.g. a verified title difference) never change the status.
    """
    for requirement in result.requirements:
        requirement.specificity = classify_specificity(requirement.skill_text)
        if requirement.scope == "role":
            requirement.applicability = "role"
        elif "explicitly_applies_to_all_roles" in requirement.flags:
            requirement.applicability = "all_roles"
        else:
            requirement.applicability = "unattributed"
    result.completeness = assess_completeness(document, result)
    if result.status == "failed" and not result.postings:
        # No usable response at all: failed takes priority over "roles missing".
        result.review = {"failed": [{"code": result.failure_category or "failed",
                                     "explanation": "No usable model response was obtained for this notice."}],
                         "incomplete": [], "review": [], "info": []}
        return result
    if any(r.applicability == "unattributed" and r.status == "accepted" for r in result.requirements) \
            and "shared_requirements_need_review" not in result.flags:
        result.flags.append("shared_requirements_need_review")
    if any(r.status == "rejected" for r in result.requirements) and "some_requirements_rejected" not in result.flags:
        result.flags.append("some_requirements_rejected")
    if result.completeness["missing_roles"] and "roles_missing" not in result.flags:
        result.flags.append("roles_missing")
    if result.completeness["title_differences"] and "title_differs_from_header" not in result.flags:
        result.flags.append("title_differs_from_header")
    if result.completeness["roles_not_in_header"] and "role_not_listed_in_header" not in result.flags:
        result.flags.append("role_not_listed_in_header")

    incomplete, review, info = [], [], []
    if result.failure_category in INCOMPLETE_FAILURES:
        incomplete.append(_reason(result.failure_category, table=INCOMPLETE_REASONS))
    for flag in result.flags:
        code, _, detail = flag.partition(":")
        if code in INCOMPLETE_REASONS:
            missing = "; ".join(result.completeness["missing_roles"]) if code == "roles_missing" else detail or None
            incomplete.append(_reason(code, missing, INCOMPLETE_REASONS))
        elif code in REVIEW_REASONS:
            review.append(_reason(code, detail or None, REVIEW_REASONS))
        elif code in INFO_REASONS:
            info.append(_reason(code, detail or None, INFO_REASONS))
        else:
            review.append(_reason(code, detail or None))  # unknown conditions are reviewed, never ignored
    for posting in result.postings:
        for code in posting.review_reasons:
            review.append(_reason(code, posting.original_title, REVIEW_REASONS))
        posting.needs_review = bool(posting.review_reasons)
    info.extend({"code": "model_note", "explanation": note} for note in result.uncertainties)
    result.review = {"incomplete": incomplete, "review": review, "info": info}

    if incomplete:
        result.status = "incomplete"
    elif review:
        result.status = "needs_review"
    else:
        result.status = "complete"
    return result
