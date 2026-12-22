"""Deterministic, read-only tools for the ResumeX Career Copilot agent.

Design principles:
- ADR-01: Every numeric score, delta, and ranking comes from deterministic Python code.
- ADR-02: Missing text is reported as "not found in resume", never as proof the
  candidate lacks a skill. Project citations stay scoped to validated SourceBlocks.
- ADR-04: PII (name, email, phone, URLs, personal-field lines) is redacted before
  excerpts leave this module for the LLM.
- ADR-05: Simulations return preview_only=True and never mutate official scores.
- ADR-06: CopilotContext lives strictly in memory for a single HTTP request.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Any

from app import profile_matching
from app.candidate_profile import CandidateProfile, EvidenceValidator, extract_candidate_locally
from app.contextual_extractor import EMAIL, PERSONAL_FIELD, PHONE, REDACTED, URL
from app.contextual_personalization import contextual_planner_enabled, contextual_roadmap_learning
from app.placement_ai_specialties import SPECIALTIES
from app.placement_skill_profiles import PROFILES
from app.placement_stats import query_placement_stats
from app.resume_source import SourceBlock, extract_source_blocks, source_blocks_from_text


ROLE_LABELS: dict[str, str] = {
    role[0]: role[1] for role in PROFILES if role[0] != "ai-ml"
}
ROLE_LABELS.update({f"ai-ml:{spec[0]}": spec[1] for spec in SPECIALTIES})

TOOL_LABELS: dict[str, str] = {
    "list_career_roles": "Checked role rubrics",
    "compare_all_roles": "Compared all 17 roles",
    "inspect_role_evidence": "Inspected resume evidence",
    "simulate_score_upgrade": "Simulated what-if score",
    "get_study_and_project_plan": "Planned study & project priorities",
    "generate_interview_prep_context": "Prepared grounded interview probes",
    "query_campus_placements": "Queried campus placement notices",
}

EPISTEMIC_LABELS: dict[str, str] = {
    "applied": "Demonstrated (full credit)",
    "listed": "Mentioned only (half credit)",
    "missing": "Not found in resume (0 credit — does not mean you lack the skill)",
}

MAX_EXCERPT_CHARS = 280
NO_RESUME_ERROR = {
    "error": "no_resume_uploaded",
    "hint": "Upload a PDF or DOCX resume to run personalized analysis.",
}


def detect_candidate_name(blocks: tuple[SourceBlock, ...] | list[SourceBlock]) -> str | None:
    """Match contextual_extractor._provider_blocks header-name detection."""
    if not blocks:
        return None
    first = blocks[0]
    prefix = first.normalized_text.partition("|")[0].strip()
    words = prefix.split()
    if (
        first.section is None
        and first.entry_anchor is None
        and 2 <= len(words) <= 5
        and all(word.isalpha() and word[0].isupper() for word in words)
    ):
        return prefix
    return None


_EXTRA_PHONE = re.compile(
    r"(?<!\w)(?:\+\d{1,3}[ .-]?)?\d{5}[ .-]\d{5}(?!\w)"
)


def redact_pii(text: str | None, candidate_name: str | None = None) -> str:
    """Strip emails, URLs, phones, personal-field lines, and detected header name."""
    if not text:
        return ""
    value = str(text)
    if PERSONAL_FIELD.search(value.strip()):
        return REDACTED
    for pattern in (EMAIL, URL, PHONE, _EXTRA_PHONE):
        value = pattern.sub(REDACTED, value)
    if candidate_name:
        name_pattern = re.compile(rf"(?<!\w){re.escape(candidate_name)}(?!\w)", re.I)
        value = name_pattern.sub(REDACTED, value)
    return " ".join(value.split())


def _safe_excerpt(text: str | None, candidate_name: str | None, limit: int = MAX_EXCERPT_CHARS) -> str:
    cleaned = redact_pii(text, candidate_name)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


@dataclass
class CopilotContext:
    """In-memory, single-request context holding optional resume bytes and caches."""

    resume_text: str | None = None
    resume_bytes: bytes | None = None
    resume_suffix: str | None = None
    active_role_id: str | None = None
    custom_jd_summary: dict[str, Any] | None = None
    placement_context: dict[str, Any] | None = None

    _blocks: tuple[SourceBlock, ...] | None = field(default=None, init=False, repr=False)
    _blocks_loaded: bool = field(default=False, init=False, repr=False)
    _candidate_name: str | None = field(default=None, init=False, repr=False)
    _profile: CandidateProfile | None = field(default=None, init=False, repr=False)
    _profile_loaded: bool = field(default=False, init=False, repr=False)
    _role_scores: dict[str, dict[str, Any]] = field(default_factory=dict, init=False, repr=False)
    _contextual_learning: dict[str, dict[str, Any] | None] = field(default_factory=dict, init=False, repr=False)

    @property
    def has_resume(self) -> bool:
        return bool(self.resume_text and self.resume_text.strip())

    def blocks(self) -> tuple[SourceBlock, ...]:
        if self._blocks_loaded:
            return self._blocks or ()
        self._blocks_loaded = True
        if not self.has_resume:
            self._blocks = ()
            return ()
        parsed: tuple[SourceBlock, ...] = ()
        if self.resume_bytes and self.resume_suffix in {".pdf", ".docx"}:
            try:
                parsed = tuple(extract_source_blocks(self.resume_bytes, self.resume_suffix))
            except (OSError, ValueError):
                parsed = ()
        if not parsed:
            parsed = tuple(source_blocks_from_text(self.resume_text or ""))
        self._blocks = parsed
        self._candidate_name = detect_candidate_name(parsed)
        return parsed

    @property
    def candidate_name(self) -> str | None:
        if not self._blocks_loaded:
            self.blocks()
        return self._candidate_name

    def candidate_profile(self) -> CandidateProfile | None:
        if self._profile_loaded:
            return self._profile
        self._profile_loaded = True
        blocks = self.blocks()
        if not blocks:
            self._profile = None
            return None
        try:
            validator = EvidenceValidator(blocks)
            self._profile = validator.validate(extract_candidate_locally(blocks))
        except ValueError:
            self._profile = None
        return self._profile

    def score_role(self, role_id: str) -> dict[str, Any]:
        if role_id in self._role_scores:
            return self._role_scores[role_id]
        if self.resume_bytes and self.resume_suffix in {".pdf", ".docx"}:
            result = profile_matching.score_upload(role_id, self.resume_text or "", self.resume_bytes, self.resume_suffix)
        else:
            result = profile_matching.score_text(role_id, self.resume_text or "", source_blocks=self.blocks())
        self._role_scores[role_id] = result
        return result

    def learning_for_role(self, role_id: str) -> dict[str, Any]:
        scored = self.score_role(role_id)
        legacy = scored.get("learning") or {}
        if role_id in self._contextual_learning:
            return self._contextual_learning[role_id] or legacy
        contextual = None
        if contextual_planner_enabled() and self.resume_bytes and self.resume_suffix in {".pdf", ".docx"}:
            contextual = contextual_roadmap_learning(role_id, self.resume_bytes, self.resume_suffix, legacy)
        self._contextual_learning[role_id] = contextual
        return contextual or legacy


def _resolve_role_id(ctx: CopilotContext, role_id: str | None) -> tuple[str | None, dict[str, Any] | None]:
    target = (role_id or ctx.active_role_id or "").strip()
    if not target or target not in profile_matching.DEFINITIONS:
        return None, {
            "error": "unknown_role",
            "requested_role": target or None,
            "valid_roles": [{"role_id": rid, "label": ROLE_LABELS.get(rid, rid)} for rid in profile_matching.DEFINITIONS],
        }
    return target, None


def _clamp_int(value: Any, default: int, low: int, high: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, parsed))


def _upgrade_hint(status: str, label: str) -> str:
    if status == "applied":
        return "Already demonstrated with full credit in your resume."
    if status == "listed":
        return (
            f"'{label}' is currently mentioned only (half credit). If you actually used it, describe the concrete "
            "action, tool/artifact, and outcome in a project or experience bullet."
        )
    return (
        f"'{label}' was not found in your resume text (this does not mean you lack the skill). "
        "If you have hands-on experience with it, add an action-oriented bullet showing how you applied it."
    )


def _project_summaries(profile: CandidateProfile | None, candidate_name: str | None, limit: int = 5) -> list[dict[str, Any]]:
    if profile is None:
        return []
    projects: list[dict[str, Any]] = []
    for entry in profile.projects[:limit]:
        implemented = [
            _safe_excerpt(act.evidence.excerpt, candidate_name, 180)
            for act in entry.activities
            if act.state == "implemented"
        ][:3]
        techs = list(dict.fromkeys(tech.name for tech in entry.technologies))[:8]
        projects.append({
            "block_id": entry.source.block_id,
            "title": _safe_excerpt(entry.source.excerpt, candidate_name, 100),
            "technologies": techs,
            "implemented_highlights": implemented,
        })
    return projects


def _planned_or_uncertain_notes(profile: CandidateProfile | None, candidate_name: str | None, limit: int = 5) -> list[str]:
    if profile is None:
        return []
    notes: list[str] = []
    for group in (profile.projects, profile.work_experience, profile.training):
        for entry in group:
            for act in entry.activities:
                if act.state in {"planned", "negated", "uncertain"}:
                    notes.append(f"[{act.state}] {_safe_excerpt(act.evidence.excerpt, candidate_name, 160)}")
                    if len(notes) >= limit:
                        return notes
    for assoc in profile.uncertain_associations:
        notes.append(
            f"[uncertain tool link: {assoc.name}] {_safe_excerpt(assoc.activity.excerpt, candidate_name, 140)}"
        )
        if len(notes) >= limit:
            break
    return notes


# --- Tool implementations ------------------------------------------------------------

def list_career_roles(ctx: CopilotContext, role_id: str | None = None) -> dict[str, Any]:
    """List all 17 built-in roles or inspect one role's 100-point rubric."""
    if role_id is not None and str(role_id).strip():
        target = str(role_id).strip()
        if target not in profile_matching.DEFINITIONS:
            return {
                "error": "unknown_role",
                "requested_role": target,
                "valid_roles": [{"role_id": rid, "label": ROLE_LABELS.get(rid, rid)} for rid in profile_matching.DEFINITIONS],
            }
        stages = profile_matching.curriculum(target, profile_matching.DEFINITIONS[target])
        return {
            "role_id": target,
            "label": ROLE_LABELS.get(target, target),
            "total_weight": sum(item["weight"] for item in profile_matching.rubric(target)),
            "rubric": profile_matching.rubric(target),
            "roadmap_stages": [stage["label"] for stage in stages],
        }
    roles = []
    for rid in profile_matching.DEFINITIONS:
        rubric = sorted(profile_matching.rubric(rid), key=lambda row: (-row["weight"], row["id"]))
        roles.append({
            "role_id": rid,
            "label": ROLE_LABELS.get(rid, rid),
            "criteria_count": len(rubric),
            "top_criteria": [{"id": r["id"], "label": r["label"], "weight": r["weight"]} for r in rubric[:3]],
        })
    return {"total_roles": len(roles), "roles": roles}


def compare_all_roles(ctx: CopilotContext, top_n: int = 5) -> dict[str, Any]:
    """Deterministically score and rank all 17 built-in career roles."""
    if not ctx.has_resume:
        return dict(NO_RESUME_ERROR)
    limit = _clamp_int(top_n, default=5, low=1, high=len(profile_matching.DEFINITIONS))
    rankings = []
    for rid in profile_matching.DEFINITIONS:
        res = ctx.score_role(rid)
        criteria = res["criteria"]
        applied_count = sum(1 for c in criteria if c["status"] == "applied")
        listed_count = sum(1 for c in criteria if c["status"] == "listed")
        missing_count = sum(1 for c in criteria if c["status"] == "missing")
        gaps = sorted(
            (c for c in criteria if c["status"] != "applied"),
            key=lambda c: (-(c["weight"] - c["points"]), c["id"]),
        )
        top_missing = gaps[0]["label"] if gaps else None
        score = float(res["score"])
        rankings.append({
            "role_id": rid,
            "label": ROLE_LABELS.get(rid, rid),
            "score": score,
            "applied_count": applied_count,
            "listed_count": listed_count,
            "missing_count": missing_count,
            "top_missing_criterion": top_missing,
            "points_to_80": round(max(0.0, 80.0 - score), 1),
        })
    rankings.sort(key=lambda item: (-item["score"], -item["applied_count"], item["role_id"]))
    active_rank = None
    if ctx.active_role_id in profile_matching.DEFINITIONS:
        for idx, item in enumerate(rankings, start=1):
            if item["role_id"] == ctx.active_role_id:
                active_rank = {"rank": idx, **item}
                break
    return {
        "total_roles_evaluated": len(rankings),
        "active_role_id": ctx.active_role_id if ctx.active_role_id in profile_matching.DEFINITIONS else None,
        "active_role_rank": active_rank,
        "top_matches": rankings[:limit],
    }


def inspect_role_evidence(
    ctx: CopilotContext,
    role_id: str | None = None,
    criterion_id: str | None = None,
) -> dict[str, Any]:
    """Return criterion-level evidence, epistemic status, and project provenance."""
    if not ctx.has_resume:
        return dict(NO_RESUME_ERROR)
    target, err = _resolve_role_id(ctx, role_id)
    if err:
        return err
    res = ctx.score_role(target)
    candidate_name = ctx.candidate_name
    criteria = res["criteria"]
    if criterion_id and str(criterion_id).strip():
        wanted = str(criterion_id).strip()
        filtered = [c for c in criteria if c["id"] == wanted]
        if not filtered:
            return {
                "error": "unknown_criterion",
                "role_id": target,
                "requested_criterion": wanted,
                "valid_criteria": [c["id"] for c in criteria],
            }
        criteria = filtered
    profile = ctx.candidate_profile()
    skills_inventory = []
    if profile is not None:
        skills_inventory = list(dict.fromkeys(m.name for m in profile.mentioned_technologies))[:15]
    return {
        "role_id": target,
        "label": ROLE_LABELS.get(target, target),
        "score": float(res["score"]),
        "criteria": [
            {
                "id": c["id"],
                "label": c["label"],
                "weight": c["weight"],
                "points": c["points"],
                "status": c["status"],
                "epistemic_label": EPISTEMIC_LABELS.get(c["status"], c["status"]),
                "evidence": _safe_excerpt(c.get("evidence"), candidate_name) or None,
                "upgrade_hint": _upgrade_hint(c["status"], c["label"]),
            }
            for c in criteria
        ],
        "detected_projects": _project_summaries(profile, candidate_name, limit=5),
        "skills_inventory_items": skills_inventory,
        "planned_or_uncertain_notes": _planned_or_uncertain_notes(profile, candidate_name, limit=5),
    }


def simulate_score_upgrade(
    ctx: CopilotContext,
    role_id: str | None = None,
    upgrades: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Preview hypothetical score changes without mutating official scores."""
    if not ctx.has_resume:
        return dict(NO_RESUME_ERROR)
    target, err = _resolve_role_id(ctx, role_id)
    if err:
        return err
    res = ctx.score_role(target)
    current_score = float(res["score"])
    by_id = {c["id"]: c for c in res["criteria"]}
    credit_map = {"applied": 1.0, "listed": 0.5}

    leverage = sorted(
        (
            {
                "criterion_id": c["id"],
                "label": c["label"],
                "current_status": c["status"],
                "weight": c["weight"],
                "current_points": c["points"],
                "potential_gain_to_applied": round(float(c["weight"]) - float(c["points"]), 1),
            }
            for c in res["criteria"]
            if c["status"] != "applied"
        ),
        key=lambda item: (-item["potential_gain_to_applied"], item["criterion_id"]),
    )

    ignored: list[str] = []
    requested: list[dict[str, str]] = []
    if upgrades and isinstance(upgrades, list):
        for entry in upgrades:
            if not isinstance(entry, dict):
                continue
            cid = str(entry.get("criterion_id", "")).strip()
            status = str(entry.get("target_status", "applied")).strip().lower()
            if cid not in by_id or status not in credit_map:
                ignored.append(cid or "<empty>")
                continue
            requested.append({"criterion_id": cid, "target_status": status})
    else:
        for item in leverage[:2]:
            requested.append({"criterion_id": item["criterion_id"], "target_status": "applied"})

    simulated_points = {c["id"]: float(c["points"]) for c in res["criteria"]}
    changes = []
    for item in requested:
        cid = item["criterion_id"]
        target_status = item["target_status"]
        orig = by_id[cid]
        new_pts = float(orig["weight"]) * credit_map[target_status]
        old_pts = simulated_points[cid]
        # Never downgrade a criterion during an upgrade simulation.
        if new_pts > old_pts:
            simulated_points[cid] = new_pts
            changes.append({
                "criterion_id": cid,
                "label": orig["label"],
                "from_status": orig["status"],
                "to_status": target_status,
                "from_points": old_pts,
                "to_points": new_pts,
                "point_gain": round(new_pts - old_pts, 1),
            })

    simulated_score = round(sum(simulated_points.values()), 1)
    return {
        "preview_only": True,
        "note": "Hypothetical what-if preview only; does not change your official resume score.",
        "role_id": target,
        "label": ROLE_LABELS.get(target, target),
        "current_score": current_score,
        "simulated_score": simulated_score,
        "score_delta": round(simulated_score - current_score, 1),
        "changes": changes,
        "ignored_criteria": ignored,
        "highest_leverage_upgrades": leverage[:3],
    }


def get_study_and_project_plan(
    ctx: CopilotContext,
    role_id: str | None = None,
    max_items: int = 6,
) -> dict[str, Any]:
    """Return prerequisite-ordered gap topics and project reuse guidance."""
    if not ctx.has_resume:
        return dict(NO_RESUME_ERROR)
    target, err = _resolve_role_id(ctx, role_id)
    if err:
        return err
    limit = _clamp_int(max_items, default=6, low=1, high=12)
    res = ctx.score_role(target)
    learning = ctx.learning_for_role(target)
    candidate_name = ctx.candidate_name

    priority_topics: list[dict[str, Any]] = []
    for stage in res.get("roadmap", []):
        for skill in stage.get("skills", []):
            status = skill.get("status", "missing")
            if status != "applied":
                priority_topics.append({
                    "stage_id": stage["id"],
                    "stage_label": stage["label"],
                    "topic_id": f"{stage['id']}/{skill['id']}",
                    "topic_label": skill["label"],
                    "status": status,
                })
            if len(priority_topics) >= limit:
                break
        if len(priority_topics) >= limit:
            break

    reusable_projects: list[dict[str, Any]] = []
    if isinstance(learning.get("project_opportunities"), list):
        for opp in learning["project_opportunities"][:3]:
            if isinstance(opp, dict):
                reusable_projects.append({
                    "kind": opp.get("kind"),
                    "evidence": _safe_excerpt(opp.get("evidence"), candidate_name, 200),
                    "extension_topics": list(opp.get("extension_topics") or [])[:4],
                })
    elif isinstance(learning.get("project"), dict):
        proj = learning["project"]
        reusable_projects.append({
            "kind": proj.get("kind"),
            "evidence": _safe_excerpt(proj.get("evidence"), candidate_name, 200),
            "extension_topics": list(proj.get("extension_topics") or [])[:4],
        })

    missing_criteria_summary = sorted(
        (
            {
                "id": c["id"],
                "label": c["label"],
                "status": c["status"],
                "weight": c["weight"],
                "points": c["points"],
                "gap_points": round(float(c["weight"]) - float(c["points"]), 1),
            }
            for c in res["criteria"]
            if c["status"] != "applied"
        ),
        key=lambda row: (-row["gap_points"], row["id"]),
    )
    return {
        "role_id": target,
        "label": ROLE_LABELS.get(target, target),
        "current_score": float(res["score"]),
        "priority_topics": priority_topics,
        "reusable_project_opportunities": reusable_projects,
        "missing_criteria_summary": missing_criteria_summary,
    }


def generate_interview_prep_context(
    ctx: CopilotContext,
    role_id: str | None = None,
    focus: str = "mixed",
) -> dict[str, Any]:
    """Build grounded interview probe targets from verified resume excerpts."""
    if not ctx.has_resume:
        return dict(NO_RESUME_ERROR)
    target, err = _resolve_role_id(ctx, role_id)
    if err:
        return err
    normalized_focus = str(focus or "mixed").strip().lower()
    if normalized_focus not in {"projects", "gaps", "mixed"}:
        normalized_focus = "mixed"

    res = ctx.score_role(target)
    profile = ctx.candidate_profile()
    candidate_name = ctx.candidate_name
    probe_targets: list[dict[str, Any]] = []

    if normalized_focus in {"projects", "mixed"}:
        for proj in _project_summaries(profile, candidate_name, limit=3):
            excerpt = proj["implemented_highlights"][0] if proj["implemented_highlights"] else proj["title"]
            probe_targets.append({
                "type": "project_deep_dive",
                "block_id": proj["block_id"],
                "topic": proj["title"],
                "technologies": proj["technologies"],
                "excerpt": excerpt,
                "angle": "Probe architecture choices, tradeoffs, debugging, and measurable impact on this specific project.",
            })

    if normalized_focus in {"gaps", "mixed"}:
        listed = [c for c in res["criteria"] if c["status"] == "listed"]
        for c in sorted(listed, key=lambda row: -row["weight"])[:3]:
            probe_targets.append({
                "type": "verify_mentioned_skill",
                "criterion_id": c["id"],
                "topic": c["label"],
                "excerpt": _safe_excerpt(c.get("evidence"), candidate_name, 180) or None,
                "angle": "Ask for a concrete applied example to verify hands-on depth beyond a mention.",
            })
        missing = [c for c in res["criteria"] if c["status"] == "missing"]
        for c in sorted(missing, key=lambda row: -row["weight"])[:3]:
            probe_targets.append({
                "type": "foundational_gap_review",
                "criterion_id": c["id"],
                "topic": c["label"],
                "excerpt": None,
                "angle": "Review core fundamentals and prepare an honest answer since this skill is not shown in the resume.",
            })

    return {
        "role_id": target,
        "label": ROLE_LABELS.get(target, target),
        "focus": normalized_focus,
        "grounding_rule": (
            "Only ask project deep-dives about the listed verbatim resume excerpts; "
            "never assume unstated experience."
        ),
        "probe_targets": probe_targets,
    }


def _optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def query_campus_placements(
    ctx: CopilotContext,
    min_lpa: float | None = None,
    max_lpa: float | None = None,
    strict_above: bool = False,
    role_query: str | None = None,
    company_query: str | None = None,
    min_stipend: float | None = None,
    sort_by: str = "highest",
    limit: int = 15,
) -> dict[str, Any]:
    """Query local campus placement notices by package (LPA/stipend) and role."""
    del ctx  # Works with or without an uploaded resume.
    return query_placement_stats(
        min_lpa=_optional_float(min_lpa),
        max_lpa=_optional_float(max_lpa),
        strict_above=bool(strict_above),
        role_query=str(role_query).strip() if role_query else None,
        company_query=str(company_query).strip() if company_query else None,
        min_stipend=_optional_float(min_stipend),
        sort_by=str(sort_by or "highest"),
        limit=_clamp_int(limit, default=15, low=1, high=50),
    )


# --- Tool schemas & dispatcher -------------------------------------------------------

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_career_roles",
            "description": (
                "List all 17 built-in ResumeX career roles, or pass role_id to inspect one role's "
                "100-point rubric weights and roadmap stages. Works without an uploaded resume."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "role_id": {
                        "type": "string",
                        "description": "Optional role ID (e.g. 'backend', 'full-stack', 'ai-ml:rag').",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_all_roles",
            "description": (
                "Deterministically score the uploaded resume across all 17 career roles and rank "
                "the best fits along with top missing criteria and points needed to reach 80."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "top_n": {
                        "type": "integer",
                        "description": "How many top-ranked roles to return (1-17, default 5).",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_role_evidence",
            "description": (
                "Inspect deterministic criterion-level score, demonstrated/mentioned/missing status, "
                "redacted resume excerpts, detected projects, and planned/uncertain notes for a role."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "role_id": {
                        "type": "string",
                        "description": "Optional target role ID; defaults to the user's active role.",
                    },
                    "criterion_id": {
                        "type": "string",
                        "description": "Optional criterion ID to focus on (e.g. 'rag', 'sql', 'testing').",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "simulate_score_upgrade",
            "description": (
                "Run a read-only hypothetical what-if simulation showing how the deterministic score "
                "changes if specific criteria move to 'listed' or 'applied'. Never mutates the official score."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "role_id": {
                        "type": "string",
                        "description": "Optional target role ID; defaults to the user's active role.",
                    },
                    "upgrades": {
                        "type": "array",
                        "description": "Optional list of hypothetical criterion upgrades. Omit to preview the top 2 highest-leverage gaps.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "criterion_id": {"type": "string"},
                                "target_status": {"type": "string", "enum": ["applied", "listed"]},
                            },
                            "required": ["criterion_id"],
                            "additionalProperties": False,
                        },
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_study_and_project_plan",
            "description": (
                "Return prerequisite-ordered gap topics from the role roadmap, highest-weight missing "
                "criteria, and reusable portfolio project opportunities from the resume."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "role_id": {
                        "type": "string",
                        "description": "Optional target role ID; defaults to the user's active role.",
                    },
                    "max_items": {
                        "type": "integer",
                        "description": "Maximum number of priority topics to return (1-12, default 6).",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_interview_prep_context",
            "description": (
                "Extract grounded interview probe targets strictly tied to verbatim project excerpts, "
                "mentioned-only skills to verify, and missing foundational criteria."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "role_id": {
                        "type": "string",
                        "description": "Optional target role ID; defaults to the user's active role.",
                    },
                    "focus": {
                        "type": "string",
                        "enum": ["projects", "gaps", "mixed"],
                        "description": "Focus area for interview probes (default 'mixed').",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_campus_placements",
            "description": (
                "Query local university placement notices by package threshold (LPA), monthly internship stipend, "
                "role title/family (e.g. 'SDE', 'Data Analyst', 'AI/ML', 'Backend', 'QA'), or company name. "
                "Returns exact unique company counts, total drive counts, package summary stats, and matching notices. "
                "Works without an uploaded resume."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "min_lpa": {
                        "type": "number",
                        "description": "Minimum annual CTC in LPA (e.g. 10 for 10 LPA).",
                    },
                    "max_lpa": {
                        "type": "number",
                        "description": "Maximum annual CTC in LPA.",
                    },
                    "strict_above": {
                        "type": "boolean",
                        "description": "True for 'strictly above / > X LPA', False for 'at least / >= X LPA'.",
                    },
                    "role_query": {
                        "type": "string",
                        "description": "Role family or title keyword (e.g. 'Data Analyst', 'SDE', 'Backend', 'AI/ML').",
                    },
                    "company_query": {
                        "type": "string",
                        "description": "Optional company name substring filter.",
                    },
                    "min_stipend": {
                        "type": "number",
                        "description": "Minimum monthly internship stipend in INR (e.g. 30000).",
                    },
                    "sort_by": {
                        "type": "string",
                        "enum": ["highest", "lowest"],
                        "description": "Use 'lowest' when the user asks for the lowest/minimum package offered; default 'highest'.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of matching companies to return (1-50, default 15).",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
]

_TOOL_REGISTRY = {
    "list_career_roles": list_career_roles,
    "compare_all_roles": compare_all_roles,
    "inspect_role_evidence": inspect_role_evidence,
    "simulate_score_upgrade": simulate_score_upgrade,
    "get_study_and_project_plan": get_study_and_project_plan,
    "generate_interview_prep_context": generate_interview_prep_context,
    "query_campus_placements": query_campus_placements,
}


def _summarize_tool_result(name: str, result: dict[str, Any]) -> str:
    if "error" in result:
        return f"Stopped: {result['error']}"
    if name == "list_career_roles":
        if "rubric" in result:
            return f"Loaded {result['label']} rubric ({len(result['rubric'])} criteria)"
        return f"Listed {result['total_roles']} career roles"
    if name == "compare_all_roles":
        top = result.get("top_matches") or []
        best = f" — best fit: {top[0]['label']} ({top[0]['score']}/100)" if top else ""
        return f"Ranked {result['total_roles_evaluated']} roles{best}"
    if name == "inspect_role_evidence":
        return f"{result['label']}: {result['score']}/100 across {len(result['criteria'])} criteria"
    if name == "simulate_score_upgrade":
        return f"Preview {result['current_score']} -> {result['simulated_score']} ({result['score_delta']:+g} pts)"
    if name == "get_study_and_project_plan":
        return f"{len(result['priority_topics'])} priority topics for {result['label']}"
    if name == "generate_interview_prep_context":
        return f"{len(result['probe_targets'])} grounded interview probes for {result['label']}"
    if name == "query_campus_placements":
        return (
            f"Found {result['unique_companies_count']} unique companies "
            f"across {result['matching_notices_count']} drives"
        )
    return "Completed"


def execute_tool(ctx: CopilotContext, name: str, raw_args: str | dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Safely parse arguments, execute a read-only tool, and return (output, trace)."""
    label = TOOL_LABELS.get(name, name)
    if name not in _TOOL_REGISTRY:
        output = {"error": "unknown_tool", "tool": name, "available_tools": list(_TOOL_REGISTRY)}
        return output, {"tool": name, "label": label, "args": {}, "summary": f"Unknown tool: {name}", "ok": False}

    if raw_args is None or raw_args == "":
        args: dict[str, Any] = {}
    elif isinstance(raw_args, dict):
        args = dict(raw_args)
    elif isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
        except json.JSONDecodeError:
            output = {"error": "invalid_arguments", "message": "Tool arguments must be valid JSON object."}
            return output, {"tool": name, "label": label, "args": {}, "summary": "Invalid JSON arguments", "ok": False}
        if not isinstance(parsed, dict):
            output = {"error": "invalid_arguments", "message": "Tool arguments must be a JSON object."}
            return output, {"tool": name, "label": label, "args": {}, "summary": "Arguments must be an object", "ok": False}
        args = parsed
    else:
        output = {"error": "invalid_arguments", "message": "Unsupported argument type."}
        return output, {"tool": name, "label": label, "args": {}, "summary": "Invalid argument type", "ok": False}

    fn = _TOOL_REGISTRY[name]
    try:
        output = fn(ctx, **args)
    except TypeError:
        output = {"error": "invalid_arguments", "message": f"Unexpected arguments for {name}."}
        return output, {"tool": name, "label": label, "args": {}, "summary": "Unexpected tool arguments", "ok": False}

    ok = "error" not in output
    trace = {
        "tool": name,
        "label": label,
        "args": args,
        "summary": _summarize_tool_result(name, output),
        "ok": ok,
    }
    return output, trace
