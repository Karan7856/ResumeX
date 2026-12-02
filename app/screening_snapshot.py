"""JSON persistence for immutable deterministic screening inputs and scores."""

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import uuid

from app.scoring import score_candidate


SCORING_RUBRIC_VERSION = "equal-item-v1"
DEFAULT_SNAPSHOT_DIRECTORY = Path("screening_snapshots")


def _normalize(value):
    if isinstance(value, dict):
        return {key: _normalize(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [_normalize(item) for item in value]
    if isinstance(value, str):
        return " ".join(value.split())
    return value


def make_candidate_snapshot(candidate_id, candidate_name, job, resume_evidence):
    normalized_job = _normalize(job)
    normalized_evidence = _normalize(resume_evidence)
    score = score_candidate(normalized_job, normalized_evidence)
    return {
        "candidate_id": candidate_id,
        "candidate_name": candidate_name,
        "job_requirements": normalized_job,
        "resume_evidence": normalized_evidence,
        "score": score.score,
        "evidence_coverage": score.evidence_coverage,
        "assessment": {
            "matching_required_skills": list(score.matching_required_skills),
            "unconfirmed_required_skills": list(score.unconfirmed_required_skills),
            "matching_preferred_skills": list(score.matching_preferred_skills),
            "unconfirmed_preferred_skills": list(score.unconfirmed_preferred_skills),
            "matching_education_requirements": list(score.matching_education_requirements),
            "unconfirmed_education_requirements": list(score.unconfirmed_education_requirements),
            "experience_requirement_met": score.experience_requirement_met,
            "criterion_results": [
                {"category": item.category, "criterion": item.criterion,
                 "status": item.status, "resume_evidence": item.resume_evidence,
                 "canonical_skill": item.canonical_skill,
                 "match_method": item.match_method, "reason": item.reason}
                for item in score.criterion_results
            ],
            "skill_matches": [
                {"required_skill": item.required_skill,
                 "resume_evidence": item.resume_evidence,
                 "canonical_skill": item.canonical_skill,
                 "match_method": item.match_method,
                 "status": item.status, "reason": item.reason}
                for item in score.skill_matches
            ],
        },
    }


def new_screening_snapshot(job, candidates):
    return {
        "snapshot_version": 1,
        "run_id": str(uuid.uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scoring_rubric_version": SCORING_RUBRIC_VERSION,
        "job_requirements": _normalize(job),
        "candidates": candidates,
    }


def save_snapshot(snapshot, directory=DEFAULT_SNAPSHOT_DIRECTORY):
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = directory / f"screening-{stamp}-{snapshot['run_id']}.json"
    path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_snapshot(path):
    snapshot = json.loads(Path(path).read_text(encoding="utf-8"))
    if snapshot.get("snapshot_version") != 1:
        raise ValueError("Unsupported screening snapshot version")
    if snapshot.get("scoring_rubric_version") != SCORING_RUBRIC_VERSION:
        raise ValueError("Snapshot uses an unsupported scoring rubric version")
    if not isinstance(snapshot.get("candidates"), list):
        raise ValueError("Snapshot candidates must be a list")
    return snapshot


def latest_snapshot(directory=DEFAULT_SNAPSHOT_DIRECTORY):
    snapshots = sorted(Path(directory).glob("screening-*.json"))
    return snapshots[-1] if snapshots else None


def rank_snapshot(snapshot):
    from app.ranking import rank_candidates

    # A saved screening is an immutable record. Re-ranking sorts its saved score
    # and never recalculates it under a later alias configuration.
    return rank_candidates(snapshot["candidates"])


def candidate_identifier(path):
    """Stable identifier derived from the resume filename, independent of score."""
    stem = Path(path).stem.casefold()
    slug = re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or "candidate"
    return slug
