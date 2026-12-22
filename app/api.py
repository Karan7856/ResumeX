"""ResumeX API: analyze one resume against a target role and job description.

The API is stateless. Uploaded files are read in memory for a single request and
never stored; nothing about one analysis is available to another request.
"""

import json
import logging
import os
import secrets
import sqlite3
from hashlib import sha256
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

from app import analysis
from app import copilot_agent
from app import placement_stats
from app import profile_matching, placement_scoring
from app.copilot_tools import CopilotContext
from app.contextual_personalization import (
    contextual_planner_enabled, contextual_roadmap_learning, contextual_shadow_enabled, run_contextual_shadow,
)
from app.placement_discovered_roles import discovered_roles
from app.placement_role_families import top_role_families
from app.placement_skill_profiles import target_skill_profiles
from app.placement_preparation_roles import preparation_roles
from app.role_benchmarks import (
    data_analyst_benchmark,
    data_engineer_benchmark,
    frontend_benchmark,
    quality_engineer_benchmark,
)
from app.placement_catalogue_reader import PHASE_F, ROOT, citations, placement_catalogue
from app.placement_review_store import ReviewConflict, ReviewStore, evidence_id, verify_source


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
# Signature (magic bytes) and accepted browser MIME types per extension. Some
# browsers send a generic type, so the file signature is the decisive check.
ALLOWED_FILES = {
    ".pdf": (b"%PDF-", {"application/pdf", "application/x-pdf", "application/octet-stream"}),
    ".docx": (b"PK\x03\x04", {"application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              "application/octet-stream", "application/zip"}),
}
logger = logging.getLogger(__name__)
def _allowed_origins() -> list[str]:
    origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
    extra = os.getenv("ALLOWED_ORIGINS", "")
    for item in extra.split(","):
        cleaned = item.strip().rstrip("/")
        if cleaned:
            origins.append(cleaned)
    return list(dict.fromkeys(origins))


app = FastAPI(title="ResumeX", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


def _read_placement_catalogue():
    try:
        return placement_catalogue()
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        raise HTTPException(503, "The placement catalogue is temporarily unavailable.") from None


def _snapshot_path() -> Path:
    return ROOT / "app" / "data" / "campus_placement_snapshot.json.gz"


def _can_use_catalogue_snapshot() -> bool:
    return not (ROOT / PHASE_F / "build-manifest.json").exists() and _snapshot_path().is_file()


@app.get("/api/placement/roles")
def placement_roles():
    if _can_use_catalogue_snapshot():
        snap = placement_stats.load_snapshot_section("placement_roles", _snapshot_path())
        if isinstance(snap, dict):
            return snap
    return _read_placement_catalogue().listing()


@app.get("/api/placement/stats")
def placement_package_stats(
    min_lpa: float | None = Query(default=None, allow_inf_nan=False),
    max_lpa: float | None = Query(default=None, allow_inf_nan=False),
    strict_above: bool = False,
    role: str | None = None,
    company: str | None = None,
    min_stipend: float | None = Query(default=None, allow_inf_nan=False),
    sort_by: str = "highest",
    limit: int = 25,
):
    result = placement_stats.query_placement_stats(
        min_lpa=min_lpa,
        max_lpa=max_lpa,
        strict_above=strict_above,
        role_query=role,
        company_query=company,
        min_stipend=min_stipend,
        sort_by=sort_by,
        limit=limit,
    )
    if not result.get("available"):
        raise HTTPException(503, "Placement package data is unavailable.")
    return result


@app.get("/api/placement/discovered-roles")
def placement_discovered_roles():
    roles, file_count = discovered_roles(ROOT / "job_descriptions/portal_2027")
    is_snapshot = False
    if file_count == 0 and not roles:
        snap = placement_stats.load_snapshot_discovered_roles()
        if snap is not None:
            roles, file_count = snap
            is_snapshot = True
    return {
        "files_scanned": file_count,
        "is_snapshot": is_snapshot,
        "top_families": top_role_families(roles.values()),
        "roles": [
            {"id": role["id"], "label": role["label"], "notice_count": len(role["sources"]),
             "companies": sorted({source["company"] for source in role["sources"] if source["company"]})}
            for role in roles.values()
        ],
    }


@app.get("/api/placement/skill-profiles")
def placement_skill_profiles():
    roles, file_count = discovered_roles(ROOT / "job_descriptions/portal_2027")
    if file_count == 0 and not roles:
        snap = placement_stats.load_snapshot_discovered_roles(_snapshot_path())
        if snap is not None:
            roles, file_count = snap
    profiles = target_skill_profiles(roles)
    for profile in profiles:
        if "specialties" in profile:
            for specialty in profile["specialties"]:
                key = f"{profile['id']}:{specialty['id']}"
                specialty["roadmap"] = profile_matching.curriculum(key, profile_matching.DEFINITIONS[key])
                specialty["criteria"] = profile_matching.rubric(key)
        else:
            profile["roadmap"] = profile_matching.curriculum(profile["id"], profile_matching.DEFINITIONS[profile["id"]])
            profile["criteria"] = profile_matching.rubric(profile["id"])
    return {"files_scanned": file_count, "profiles": profiles}


@app.post("/api/placement/skill-profiles/{profile_id}/analyze")
async def analyze_skill_profile(profile_id: str, resume: UploadFile = File(...), hybrid_opt_in: bool = Form(False)):
    if profile_id not in profile_matching.DEFINITIONS:
        raise HTTPException(404, "Choose an available target role.")
    content, suffix = await _read_upload(resume)
    try:
        text = await run_in_threadpool(analysis.read_resume_text, content, suffix)
    except analysis.AnalysisError as error:
        raise HTTPException(error.status_code, error.message) from None
    result = await run_in_threadpool(profile_matching.score_upload, profile_id, text, content, suffix)
    if contextual_planner_enabled():
        learning = await run_in_threadpool(contextual_roadmap_learning, profile_id, content, suffix, result["learning"],
                                           hybrid_opt_in=hybrid_opt_in)
        if learning is not None:
            result["learning"] = learning
    elif contextual_shadow_enabled():
        await run_in_threadpool(run_contextual_shadow, profile_id, content, suffix)
    return result


@app.get("/api/placement/discovered-roles/{role_id}")
def placement_discovered_role(role_id: str):
    roles, file_count = discovered_roles(ROOT / "job_descriptions/portal_2027")
    if file_count == 0 and not roles:
        snap = placement_stats.load_snapshot_discovered_roles()
        if snap is not None:
            roles, _ = snap
    if role_id not in roles:
        raise HTTPException(404, "This job title is unavailable.")
    return roles[role_id]


@app.get("/api/placement/roles/{role_id}")
def placement_role(role_id: str):
    if _can_use_catalogue_snapshot():
        details = placement_stats.load_snapshot_section("reviewed_role_details", _snapshot_path())
        if isinstance(details, dict):
            if role_id in details:
                return details[role_id]
            raise HTTPException(404, "This placement role is unavailable.")
    catalogue = _read_placement_catalogue()
    try:
        detail = catalogue.detail(role_id, review_store().history(role_id)) if role_id in catalogue.roles else None
    except (sqlite3.Error, OSError, ReviewConflict):
        raise HTTPException(503, "Placement review status is unavailable.") from None
    if detail is None:
        raise HTTPException(404, "This placement role is unavailable.")
    detail["checklist"] = placement_scoring.checklist(detail)
    if detail["checklist"]:
        detail["scoring"].update(enabled=True, reason="Available for the reviewed required skills.")
    return detail


@app.get("/api/placement/reviewed-roles")
def reviewed_roles():
    if _can_use_catalogue_snapshot():
        snap = placement_stats.load_snapshot_section("reviewed_roles", _snapshot_path())
        if isinstance(snap, dict):
            return snap
    catalogue = _read_placement_catalogue()
    eligible = []
    for role_id in placement_scoring.REVIEWED_ROLES:
        if role_id in catalogue.roles and placement_role(role_id)["checklist"]:
            eligible.append(catalogue.role_summary(catalogue.roles[role_id]))
    return {"roles": eligible}


def _eligible_target_roles():
    catalogue = _read_placement_catalogue()
    try:
        current_publication = sha256((ROOT / PHASE_F / "build-manifest.json").read_bytes()).hexdigest()
    except OSError:
        raise HTTPException(503, "The placement catalogue is temporarily unavailable.") from None
    if current_publication != catalogue.publication_id:
        raise HTTPException(503, "The placement catalogue changed. Reload the backend publication.")
    eligible = {}
    for role_id in placement_scoring.REVIEWED_ROLES:
        if role_id in catalogue.roles:
            detail = placement_role(role_id)
            if detail["checklist"]:
                eligible.setdefault(detail["family_id"], []).append(detail)
    # The current publication only supports single-posting checklists.
    # Multiple eligible postings need an explicitly reviewed consolidation.
    for family in catalogue.families:
        family_id = family["family_id"]
        postings = eligible.get(family_id, [])
        if len(postings) != 1:
            continue
        detail = postings[0]
        if detail["checklist"] and detail["publication_id"] == catalogue.publication_id:
            reviewed = detail["checklist"]
            benchmark = None
            label = family["label"]
            if family_id == "data_analytics":
                benchmark, label = data_analyst_benchmark(reviewed), "Data Analyst"
            elif family_id == "data_engineering":
                benchmark, label = data_engineer_benchmark(reviewed), "Data Engineer"
            elif family_id == "frontend":
                benchmark, label = frontend_benchmark(reviewed), "Frontend Developer"
            elif family_id == "quality_engineering":
                benchmark, label = quality_engineer_benchmark(reviewed), "Quality Engineer"
            yield {
                "id": family_id,
                "label": label,
                "status": catalogue.status,
                "supporting_companies": 1,
                "coverage": detail["coverage"],
                "company": detail["company"],
                "original_title": detail["original_title"],
                "checklist": benchmark or reviewed,
                "reviewed_checklist": reviewed,
                "evidence": detail["evidence"],
            }


@app.get("/api/placement/target-roles")
def target_roles():
    if _can_use_catalogue_snapshot():
        snap = placement_stats.load_snapshot_section("target_roles", _snapshot_path())
        if isinstance(snap, dict):
            return snap
    roles = list(_eligible_target_roles())
    return {"roles": roles, "preparation_roles": preparation_roles(_read_placement_catalogue())}


@app.post("/api/placement/target-roles/{target_id}/analyze")
async def analyze_target_role(target_id: str, resume: UploadFile = File(...), checklist_version: str = Form(...)):
    def current():
        if _can_use_catalogue_snapshot():
            snap = placement_stats.load_snapshot_section("target_roles", _snapshot_path())
            snap_roles = snap.get("roles", ()) if isinstance(snap, dict) else ()
            target = next((role for role in snap_roles if role["id"] == target_id), None)
        else:
            target = next((role for role in _eligible_target_roles() if role["id"] == target_id), None)
        if target is None or target["checklist"]["version"] != checklist_version:
            raise HTTPException(409, "The reviewed checklist is unavailable or has changed. Refresh the roles.")
        return target["checklist"]

    return await _analyze_placement_upload(resume, current)


@app.post("/api/placement/roles/{role_id}/analyze")
async def analyze_placement(role_id: str, resume: UploadFile = File(...), checklist_version: str = Form(...)):
    def current():
        reviewed = placement_role(role_id)["checklist"]
        if not reviewed or reviewed["version"] != checklist_version:
            raise HTTPException(409, "The reviewed checklist is unavailable or has changed. Refresh the posting.")
        return reviewed

    return await _analyze_placement_upload(resume, current)


async def _analyze_placement_upload(resume, current):
    reviewed = await run_in_threadpool(current)
    content, suffix = await _read_upload(resume)
    try:
        result = await run_in_threadpool(placement_scoring.analyze_checklist, content, suffix, reviewed)
    except analysis.AnalysisError as error:
        raise HTTPException(error.status_code, error.message) from None
    await run_in_threadpool(current)
    return result


def review_store():
    return ReviewStore(ROOT / "outputs/placement_review/approval-ledger-v1.sqlite3")


def require_reviewer(request: Request, authorization: str = Header(default="")):
    token = os.environ.get("RESUMEX_REVIEW_TOKEN", "")
    reviewer = os.environ.get("RESUMEX_REVIEWER_ID", "").strip()
    forwarded = any(name == "forwarded" or name.startswith("x-forwarded-")
                    or name in {"x-real-ip", "x-client-ip"} for name in request.headers)
    if (os.environ.get("RESUMEX_REVIEW_MODE") != "local" or len(token) < 32 or not reviewer
            or forwarded or not request.client or request.client.host not in {"127.0.0.1", "::1"}):
        raise HTTPException(404, "Reviewer mode is unavailable.")
    if not secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
        raise HTTPException(401, "Reviewer authorization required.", headers={"WWW-Authenticate": "Bearer"})
    return reviewer


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected", "needs_clarification"]
    approved_strength: Literal["required", "preferred", "mentioned"] | None = None
    reason: str = Field(min_length=1, max_length=2000)
    expected_revision: int | None = Field(ge=1)
    publication_id: str = Field(pattern=r"^[0-9a-f]{64}$")


@app.get("/api/placement/review/roles/{role_id}")
def placement_review_detail(role_id: str, reviewer: str = Depends(require_reviewer)):
    catalogue = _read_placement_catalogue()
    role = catalogue.roles.get(role_id)
    if role is None:
        raise HTTPException(404, "This placement role is unavailable.")
    try:
        history = review_store().history(role_id)
    except (sqlite3.Error, OSError, ReviewConflict):
        raise HTTPException(503, "Placement review history is unavailable.") from None
    notice = catalogue.notices[role["notice_id"]]
    rows = []
    for row in catalogue.observations[role_id]:
        eid = evidence_id(row)
        events = [dict(event, stale=event.get("publication_id") != catalogue.publication_id)
                  for event in history if event["evidence_id"] == eid]
        current = [event for event in events if not event["stale"]]
        hold = catalogue.review_hold(row, current[-1] if current else None)
        rows.append({"approval_hold": hold, "structure_hold": row.get("approval_hold"), "evidence_id": eid, "original_wording": row["raw_text"],
                     "criterion_id": catalogue.criteria[role_id][eid],
                     "normalized_skill": row["normalized_skill"], "original_strength": row["strength"],
                     "alternative_group": row["alternative_group_id"], "alternative_branch": row["alternative_branch"],
                     "ownership": row["role_attribution_confidence"], "interpretation": row["skill_interpretation_status"],
                     "use": row["use"], "citations": citations(row, notice), "history": events,
                     "status": "held" if hold else current[-1]["decision"] if current else "not_yet_reviewed"})
    return {**catalogue.role_summary(role), "items": rows, "reviewer": reviewer,
            "publication_id": catalogue.publication_id,
            "stale_history": [event for event in history if event.get("publication_id") != catalogue.publication_id],
            "counts": {status: sum(row["status"] == status for row in rows)
                       for status in ("not_yet_reviewed", "approved", "rejected", "needs_clarification", "held")}}


@app.post("/api/placement/review/roles/{role_id}/evidence/{item_id}")
def placement_review_decision(role_id: str, item_id: str, decision: ReviewDecision,
                              reviewer: str = Depends(require_reviewer)):
    catalogue = _read_placement_catalogue()
    if decision.publication_id != catalogue.publication_id:
        raise HTTPException(409, "The catalogue publication changed. Refresh the evidence before reviewing.")
    row = next((r for r in catalogue.observations.get(role_id, ()) if evidence_id(r) == item_id), None)
    if row is None:
        raise HTTPException(404, "This placement evidence is unavailable.")
    try:
        source = verify_source(catalogue.source_root, catalogue.notices[row["notice_id"]], row)
        return review_store().record(row, reviewer, decision.decision, decision.approved_strength,
                                     decision.reason, decision.expected_revision, catalogue.publication_id, source=source)
    except ReviewConflict as error:
        raise HTTPException(409, str(error)) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except (sqlite3.Error, OSError):
        raise HTTPException(503, "The placement review could not be saved.") from None


@app.get("/api/placement/review/export")
def placement_review_export(reviewer: str = Depends(require_reviewer)):
    try:
        return review_store().export()
    except (sqlite3.Error, OSError, ReviewConflict):
        raise HTTPException(503, "Placement review history is unavailable.") from None


async def _read_upload(resume: UploadFile) -> tuple[bytes, str]:
    suffix = Path(resume.filename or "").suffix.lower()
    if suffix not in ALLOWED_FILES:
        raise HTTPException(415, "Upload a PDF or DOCX resume.")
    signature, mime_types = ALLOWED_FILES[suffix]
    content_type = (resume.content_type or "").split(";")[0].strip().lower()
    if content_type and content_type not in mime_types:
        raise HTTPException(415, "The file type does not match a PDF or DOCX resume.")
    content = await resume.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The resume exceeds the 10 MB upload limit.")
    if not content.startswith(signature):
        raise HTTPException(415, "The file contents do not match the selected resume type.")
    return content, suffix


@app.post("/api/analyze")
async def analyze_resume(
    resume: UploadFile = File(...),
    role: str = Form(..., max_length=analysis.MAX_ROLE_CHARS * 2),
    job_description: str = Form(..., max_length=analysis.MAX_JD_CHARS * 2),
):
    """Resume + target role + job description -> score, skill gaps and advice."""
    content, suffix = await _read_upload(resume)
    try:
        return await run_in_threadpool(analysis.analyze, content, suffix, role, job_description)
    except analysis.AnalysisError as error:
        logger.info("Analysis stopped: %s", error.category)
        raise HTTPException(error.status_code, error.message) from None
    except Exception as error:
        # Never echo exception text: it may contain file paths or resume content.
        logger.error("Analysis failed unexpectedly: %s", type(error).__name__)
        raise HTTPException(500, "The analysis failed unexpectedly. Please try again.") from None


def _parse_json_field(raw: str | None, expected_type: type, invalid_msg: str, type_msg: str):
    if raw is None or not raw.strip():
        return None
    def _reject_nonfinite(constant: str):
        raise ValueError(f"Unsupported JSON constant: {constant}")
    try:
        parsed = json.loads(raw, parse_constant=_reject_nonfinite)
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(422, invalid_msg) from None
    if not isinstance(parsed, expected_type):
        raise HTTPException(422, type_msg)
    return parsed


@app.post("/api/copilot/chat")
async def copilot_chat(
    message: str = Form(..., max_length=copilot_agent.MAX_MESSAGE_CHARS * 2),
    active_role_id: str | None = Form(default=None),
    history: str | None = Form(default=None, max_length=30000),
    custom_jd_summary: str | None = Form(default=None, max_length=15000),
    use_llm: bool = Form(default=True),
    resume: UploadFile | None = File(default=None),
):
    """Stateless Career Copilot chat backed by deterministic ResumeX tools."""
    parsed_history = _parse_json_field(
        history, list, "Invalid conversation history format.", "Conversation history must be a list."
    )
    parsed_jd_summary = _parse_json_field(
        custom_jd_summary, dict, "Invalid job description summary format.", "Job description summary must be an object."
    )

    resume_bytes = None
    resume_suffix = None
    resume_text = None
    if resume is not None and (resume.filename or "").strip():
        resume_bytes, resume_suffix = await _read_upload(resume)
        try:
            resume_text = await run_in_threadpool(analysis.read_resume_text, resume_bytes, resume_suffix)
        except analysis.AnalysisError as error:
            raise HTTPException(error.status_code, error.message) from None

    role_id = active_role_id.strip() if active_role_id and active_role_id.strip() in profile_matching.DEFINITIONS else None
    ctx = CopilotContext(
        resume_text=resume_text,
        resume_bytes=resume_bytes,
        resume_suffix=resume_suffix,
        active_role_id=role_id,
        custom_jd_summary=parsed_jd_summary,
    )
    try:
        return await run_in_threadpool(
            copilot_agent.run_copilot_agent,
            message,
            ctx,
            history=parsed_history,
            use_llm=use_llm,
        )
    except analysis.AnalysisError as error:
        logger.info("Copilot stopped: %s", error.category)
        raise HTTPException(error.status_code, error.message) from None
    except Exception as error:
        logger.error("Copilot failed unexpectedly: %s", type(error).__name__)
        raise HTTPException(500, "Copilot failed unexpectedly. Please try again.") from None
