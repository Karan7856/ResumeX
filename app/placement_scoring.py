"""Placement MVP: translate current approved evidence into deterministic skill slots."""
from collections import Counter
from hashlib import sha256
import json
import re

from app import analysis
from app.scoring import score_candidate

REVIEWED_ROLES = (
    "f5556a953bffa1e7a08bd310ea4891a2de9a225c55cbfb90c93323e8a51a45e9:role:2",
    "d92a811a2cdfa74c5bd1c41c4e14fa6158d8fab9028eeb29a11111e2317bc42c:role:3",
    "14f2bc58c3180514e1291ef0a3759dcfa4e69c7832d20758dad1ffcd9e448ed9:role:1",
    "d912bcf91c963d1c737f5165f7ec1749e248921e924991f8526c414638869a02:role:2",
)


def checklist(detail):
    if detail["role_id"] not in REVIEWED_ROLES or not detail["scoring"]["meets_evidence_policy"]:
        return None
    slots = [s for s in detail["evidence"]["required"] if s["human_review_status"] == "human_approved"]
    counts = Counter(key for slot in slots for key in slot["criterion_ids"])
    criteria = []
    for slot in slots:
        ids = slot["criterion_ids"]
        if len(ids) != 1 or counts[ids[0]] != 1 or any(len(branch) != 1 for branch in slot["branches"]):
            continue
        options = [branch[0] for branch in slot["branches"]]
        # The scorer parses separators in strings. Never silently split an atomic label.
        if any(re.search(r"[,;/]|\s+(?:and|or)\s+", o["label"], re.I) for o in options):
            continue
        criteria.append({"id": ids[0], "skill": " or ".join(o["label"] for o in options), "options": options})
    labels = [item["skill"] for item in criteria]
    projected = score_candidate({"required_skills": labels}, {}).criterion_results
    if len(criteria) < 3 or [c.criterion for c in projected] != labels:
        return None
    payload = {"role_id": detail["role_id"], "publication_id": detail["publication_id"], "criteria": criteria}
    return {**payload, "version": sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()}


def analyze_checklist(content, suffix, reviewed):
    text = analysis.read_resume_text(content, suffix)
    resume = analysis.extract_resume(analysis.make_client(), text)
    requirements = {"required_skills": [c["skill"] for c in reviewed["criteria"]]}
    score = score_candidate(requirements, resume.model_dump())
    summary, required, _ = analysis.compute_match(score)
    criteria = [{**criterion, **result} for criterion, result in zip(reviewed["criteria"], required, strict=True)]
    earned, possible = summary["earned"], summary["possible"]
    overall = summary["overall"]
    if reviewed.get("kind") == "role_benchmark":
        for criterion in criteria:
            criterion["weighted_points"] = criterion["weight"] * criterion["credit"]
        earned = sum(criterion["weighted_points"] for criterion in criteria)
        possible = sum(criterion["weight"] for criterion in criteria)
        overall = round(100 * earned / possible, 2)
    return {"checklist_version": reviewed["version"], "score": overall,
            "earned": earned, "possible": possible, "criteria": criteria}
