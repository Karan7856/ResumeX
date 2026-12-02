"""Resume-to-job analysis: match score, skill gaps and improvement advice.

Pipeline (one request, nothing stored):

    résumé bytes + target role + job description
      -> résumé text (pypdf / python-docx, in memory)
      -> job requirements, extracted ONCE (existing Groq prompt)
      -> structured résumé (existing Groq prompt)
      -> deterministic evidence matching (app.scoring) and match score
      -> deterministic skill-gap report
      -> AI explanation and advice (Groq), validated; deterministic fallback

The numeric score is computed here in Python from the extracted requirements and
the résumé evidence; the language model never chooses or changes it. "Not found
in résumé" means the text did not show evidence, not that the person lacks the
skill.
"""

from __future__ import annotations

import io
import json
import logging
import os
from pathlib import Path
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.scoring import CandidateScore, score_candidate


logger = logging.getLogger(__name__)

MIN_ROLE_CHARS = 2
MAX_ROLE_CHARS = 120
MIN_JD_CHARS = 80
MIN_JD_WORDS = 12
MAX_JD_CHARS = 30000
MIN_RESUME_CHARS = 100
MAX_LIST_ITEMS = 6

CREDIT_FULL = 1.0
CREDIT_PARTIAL = 0.5
SCORING_METHOD = (
    "Each required skill, preferred skill, education requirement and stated minimum experience "
    "extracted from the job description counts as one criterion. A criterion earns full credit (1) "
    "when the résumé lists the skill or shows it as a skill used in a role, half credit (0.5) when "
    "the skill only appears in a project, certification or experience description, and no credit "
    "when no evidence is found. Education earns credit when a listed qualification matches; "
    "experience earns credit when the stated years meet the minimum. Score = credits earned ÷ "
    "criteria × 100. The same extracted requirements are used for the whole analysis."
)
NOT_FOUND_NOTE = ("Not found in résumé means the résumé text does not show evidence for it. "
                  "It does not mean you lack the skill — if you have it, show it explicitly.")


class AnalysisError(Exception):
    """A request-level failure with a safe, user-facing message."""

    def __init__(self, status_code: int, message: str, category: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.category = category


# --- inputs -------------------------------------------------------------------------

def validate_inputs(role: str, job_description: str) -> tuple[str, str]:
    role = " ".join((role or "").split())
    job_description = (job_description or "").strip()
    if len(role) < MIN_ROLE_CHARS or len(role) > MAX_ROLE_CHARS:
        raise AnalysisError(422, f"Enter a target job role ({MIN_ROLE_CHARS}–{MAX_ROLE_CHARS} characters).", "invalid_role")
    if len(job_description) > MAX_JD_CHARS:
        raise AnalysisError(422, f"The job description is too long (maximum {MAX_JD_CHARS:,} characters).", "invalid_job_description")
    if len(job_description) < MIN_JD_CHARS or len(re.findall(r"\w+", job_description)) < MIN_JD_WORDS:
        raise AnalysisError(422, "The job description is too short to analyze. Paste the complete description, "
                                 "including responsibilities and required skills.", "invalid_job_description")
    return role, job_description


def read_resume_text(content: bytes, suffix: str) -> str:
    """Extract text from PDF/DOCX bytes in memory; nothing is written to disk."""
    from app.resume_parser import read_docx, read_pdf

    try:
        text = read_pdf(io.BytesIO(content)) if suffix == ".pdf" else read_docx(io.BytesIO(content))
    except Exception as error:
        logger.info("Résumé text extraction failed: %s", type(error).__name__)
        raise AnalysisError(422, "We couldn't read this file. Make sure it is a valid, unprotected PDF or DOCX résumé.",
                            "unreadable_resume") from None
    text = (text or "").strip()
    if len(text) < MIN_RESUME_CHARS:
        raise AnalysisError(422, "We couldn't find enough text in this résumé. If it is a scanned image, upload a "
                                 "text-based PDF or a DOCX file.", "empty_resume")
    return text


# --- language-model steps ------------------------------------------------------------

def make_client():
    """Groq client from the server environment; the key never leaves the backend."""
    from dotenv import load_dotenv
    from groq import Groq

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise AnalysisError(503, "The analysis service is not configured on the server.", "not_configured")
    return Groq(api_key=api_key, max_retries=2, timeout=45.0)


def extract_job_requirements(client, role: str, job_description: str):
    """Extract requirements once per analysis with the existing prompt."""
    from app.resume_parser import MODEL_NAME, parse_job_requirements

    try:
        job = parse_job_requirements(f"Target role: {role}\n\n{job_description}", client, MODEL_NAME)
    except (json.JSONDecodeError, ValidationError, TypeError) as error:
        logger.warning("Job requirement extraction returned an invalid response: %s", type(error).__name__)
        raise AnalysisError(502, "We couldn't interpret the job description right now. Please try again.",
                            "requirements_invalid") from None
    except Exception as error:
        logger.warning("Job requirement extraction failed: %s", type(error).__name__)
        raise AnalysisError(502, "The analysis service is unavailable right now. Please try again shortly.",
                            "requirements_unavailable") from None
    if score_candidate(job.model_dump(), {}).score is None:
        raise AnalysisError(422, "The job description doesn't state enough concrete skills, qualifications or "
                                 "experience requirements to score against. Add them and try again.",
                            "no_scorable_requirements")
    return job


def extract_resume(client, resume_text: str):
    from app.resume_parser import MODEL_NAME, parse_resume

    try:
        return parse_resume(resume_text, client, MODEL_NAME)
    except (json.JSONDecodeError, ValidationError, TypeError) as error:
        logger.warning("Résumé extraction returned an invalid response: %s", type(error).__name__)
        raise AnalysisError(502, "We couldn't interpret the résumé right now. Please try again.",
                            "resume_invalid") from None
    except Exception as error:
        logger.warning("Résumé extraction failed: %s", type(error).__name__)
        raise AnalysisError(502, "The analysis service is unavailable right now. Please try again shortly.",
                            "resume_unavailable") from None


# --- deterministic analysis ------------------------------------------------------------

def _skill_entry(criterion, importance: str) -> dict:
    if criterion.status != "matched":
        status = "not_found"
    elif criterion.evidence_source == "narrative":
        status = "partial"
    else:
        status = "matched"
    return {
        "skill": criterion.criterion,
        "importance": importance,
        "status": status,
        "evidence": criterion.resume_evidence,
        "evidence_source": criterion.evidence_source if status != "not_found" else None,
        "credit": {"matched": CREDIT_FULL, "partial": CREDIT_PARTIAL}.get(status, 0.0),
    }


def compute_match(score: CandidateScore) -> tuple[dict, list[dict], list[dict]]:
    """Explainable match score plus required and preferred skill entries."""
    required, preferred, education, experience = [], [], [], []
    for criterion in score.criterion_results:
        if criterion.category == "required_skill":
            required.append(_skill_entry(criterion, "required"))
        elif criterion.category == "preferred_skill":
            preferred.append(_skill_entry(criterion, "preferred"))
        elif criterion.category == "education":
            education.append({"criterion": criterion.criterion,
                              "status": "matched" if criterion.status == "matched" else "not_found",
                              "credit": CREDIT_FULL if criterion.status == "matched" else 0.0})
        elif criterion.category == "experience":
            status = {"matched": "met", "not_met": "below_requirement"}.get(criterion.status, "not_found")
            experience.append({"criterion": criterion.criterion, "status": status,
                               "credit": CREDIT_FULL if status == "met" else 0.0})

    def category(key, label, items):
        return {"category": key, "label": label, "earned": sum(item["credit"] for item in items),
                "possible": float(len(items)), "items": items}

    breakdown = [group for group in (
        category("required_skills", "Required skills", required),
        category("preferred_skills", "Preferred skills", preferred),
        category("education", "Education", education),
        category("experience", "Experience", experience),
    ) if group["possible"]]
    earned = sum(group["earned"] for group in breakdown)
    possible = sum(group["possible"] for group in breakdown)
    overall = round(100 * earned / possible, 1) if possible else 0.0
    label = ("Strong match" if overall >= 75 else "Moderate match" if overall >= 50
             else "Limited match" if overall >= 25 else "Low match")
    return ({"overall": overall, "label": label, "earned": earned, "possible": possible,
             "method": SCORING_METHOD, "breakdown": breakdown}, required, preferred)


def _mentions(text: str | None, terms: list[str]) -> list[str]:
    if not text:
        return []
    return [term for term in terms if re.search(rf"(?<![\w]){re.escape(term)}(?![\w])", text, re.IGNORECASE)]


def relevant_evidence(resume, required: list[dict], preferred: list[dict], score: CandidateScore) -> dict:
    """Résumé items that relate to the job's skills; only what the résumé states."""
    terms = list(dict.fromkeys(
        part.strip() for entry in required + preferred
        for part in re.split(r"\s+(?:or|and/or)\s+|/", entry["skill"], flags=re.IGNORECASE)
        if part.strip()
    ))
    experience = []
    for item in resume.experiences:
        related = list(dict.fromkeys(_mentions(" ".join(item.skills_used or []), terms) + _mentions(item.description, terms)))
        if related:
            experience.append({"role": item.role, "company": item.company, "duration": item.duration,
                               "description": item.description, "related_skills": related})
    matched_education = set(score.matching_education_requirements)
    education = [{"entry": entry, "matches_requirement": entry in matched_education} for entry in (resume.education or [])]
    projects = [{"project": text, "related_skills": _mentions(text, terms)} for text in resume.projects if _mentions(text, terms)]
    certifications = [{"certification": text, "related_skills": _mentions(text, terms)}
                      for text in resume.certifications if _mentions(text, terms)]
    return {"relevant_experience": experience, "education": education, "projects": projects,
            "certifications": certifications}


def deterministic_strengths(required, preferred, score: CandidateScore, evidence: dict, job) -> list[str]:
    strengths = []
    direct = [entry["skill"] for entry in required if entry["status"] == "matched"]
    if direct:
        strengths.append(f"Direct evidence for {len(direct)} of {len(required)} required skills: {', '.join(direct[:6])}.")
    bonus = [entry["skill"] for entry in preferred if entry["status"] != "not_found"]
    if bonus:
        strengths.append(f"Shows preferred skills: {', '.join(bonus[:6])}.")
    if score.experience_requirement_met:
        strengths.append(f"Meets the stated minimum of {job.minimum_experience:g} years of experience.")
    if score.matching_education_requirements:
        strengths.append(f"Education matches the requirement: {', '.join(score.matching_education_requirements)}.")
    if evidence["projects"]:
        strengths.append(f"{len(evidence['projects'])} project(s) use skills this role asks for.")
    return strengths


def fallback_recommendation(entry: dict) -> str:
    if entry["status"] == "partial":
        return (f"{entry['skill']} appears only in a description. Add it to your skills section and state what you "
                f"built with it and the result.")
    return (f"If you have used {entry['skill']}, add it with a concrete example. If not, learn it and apply it in a "
            f"small project relevant to this role.")


def skill_gaps(required: list[dict], preferred: list[dict]) -> list[dict]:
    """Required skills that are partial or not found, then preferred skills not found."""
    gaps = []
    for entry in [e for e in required if e["status"] != "matched"] + [e for e in preferred if e["status"] == "not_found"]:
        gaps.append({
            "skill": entry["skill"],
            "importance": entry["importance"],
            "status": entry["status"],
            "job_requires": (f"The job description lists {entry['skill']} as a "
                             f"{'required' if entry['importance'] == 'required' else 'preferred'} skill."),
            "resume_shows": (f"Mentioned in a description (\"{entry['evidence']}\") but not listed as a skill."
                             if entry["status"] == "partial" else "No mention found in the résumé text."),
            "recommendation": fallback_recommendation(entry),
        })
    return gaps


def fallback_advice(role, required, preferred, gaps, score_summary, resume, job) -> dict:
    missing = [g["skill"] for g in gaps if g["importance"] == "required" and g["status"] == "not_found"]
    partial = [g["skill"] for g in gaps if g["status"] == "partial"]
    preferred_missing = [g["skill"] for g in gaps if g["importance"] == "preferred"]
    direct = sum(1 for entry in required if entry["status"] == "matched")
    sections = []
    if not resume.skills:
        sections.append("Add a dedicated Skills section listing the tools and technologies you use.")
    if partial:
        sections.append(f"List {', '.join(partial[:4])} in your Skills section, not only inside descriptions.")
    if resume.experiences and any(not (item.description or "").strip() for item in resume.experiences):
        sections.append("Describe each role with responsibilities, technologies used and measurable results.")
    if not resume.projects:
        sections.append("Add a Projects section with one or two projects relevant to this role.")
    if job.education_requirements and not resume.education:
        sections.append("Add your education, including degree, field of study and dates.")
    focus = (missing + partial + preferred_missing)[:3]
    return {
        "summary": (f"For the {role} role, the résumé shows direct evidence for {direct} of {len(required)} required "
                    f"skills and scores {score_summary['overall']:g}/100 ({score_summary['label'].lower()})."),
        "score_explanation": SCORING_METHOD,
        "strengths": [],
        "learning_priorities": [f"Learn or demonstrate {skill}" for skill in (missing + preferred_missing)[:5]]
                               or [f"Show clearer evidence of {skill}" for skill in partial[:5]],
        "project_suggestions": ([f"Build a project for a {role} role that uses {', '.join(focus)} and describe the "
                                 f"outcome on your résumé."] if focus else []),
        "resume_section_improvements": sections,
        "experience_to_clarify": [f"Explain where and how you used {skill}, with a result." for skill in partial[:4]],
    }


# --- AI explanation and advice -------------------------------------------------------

class _SkillAdvice(BaseModel):
    model_config = ConfigDict(extra="ignore")
    skill: str = Field(min_length=1, max_length=120)
    recommendation: str = Field(min_length=1, max_length=600)


class AdviceResponse(BaseModel):
    """Language-model output: text only, never a score."""

    model_config = ConfigDict(extra="ignore")
    summary: str = Field(min_length=1, max_length=1200)
    score_explanation: str = Field(min_length=1, max_length=1500)
    strengths: list[str] = Field(default_factory=list)
    skill_advice: list[_SkillAdvice] = Field(default_factory=list)
    learning_priorities: list[str] = Field(default_factory=list)
    project_suggestions: list[str] = Field(default_factory=list)
    resume_section_improvements: list[str] = Field(default_factory=list)
    experience_to_clarify: list[str] = Field(default_factory=list)


ADVICE_PROMPT = """You are a careful career coach reviewing a résumé against one job.
The deterministic analysis below is authoritative. Use only the facts provided.

Rules:
- Never state, change or recompute a numeric score. Refer to the score only as given.
- Never invent experience, skills, qualifications, employers, dates or achievements.
- A skill marked "not_found" was not found in the résumé text; do not say the person lacks it.
- A skill marked "partial" appears only in a description; advise making the evidence explicit.
- Recommendations must be specific to the target role and job requirements.
- Keep every item to one or two sentences. At most 6 items per list.

Return JSON with exactly these keys:
summary (string), score_explanation (string, explains how the given score follows from the
breakdown), strengths (list of strings grounded in matched evidence), skill_advice (list of
{"skill": one of the gap skills, "recommendation": what to learn or improve}),
learning_priorities (list, most important first), project_suggestions (list),
resume_section_improvements (list), experience_to_clarify (list).
"""


def generate_advice(client, payload: dict) -> AdviceResponse:
    from app.resume_parser import GENERATION_TEMPERATURE, MODEL_NAME

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "system", "content": ADVICE_PROMPT},
                  {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        response_format={"type": "json_object"},
        temperature=GENERATION_TEMPERATURE,
    )
    return AdviceResponse.model_validate_json(response.choices[0].message.content)


def _clean_list(values: list[str]) -> list[str]:
    return [value.strip() for value in values if isinstance(value, str) and value.strip()][:MAX_LIST_ITEMS]


def _advice_payload(role, job, resume, score_summary, required, preferred, gaps, evidence) -> dict:
    # Contact details are deliberately excluded from what is sent for advice.
    return {
        "target_role": role,
        "job_requirements": job.model_dump(),
        "score": {"overall": score_summary["overall"], "label": score_summary["label"],
                  "breakdown": [{key: group[key] for key in ("label", "earned", "possible")}
                                for group in score_summary["breakdown"]],
                  "method": SCORING_METHOD},
        "required_skills": [{key: e[key] for key in ("skill", "status", "evidence")} for e in required],
        "preferred_skills": [{key: e[key] for key in ("skill", "status", "evidence")} for e in preferred],
        "gap_skills": [gap["skill"] for gap in gaps],
        "resume": {
            "total_experience_years": resume.total_experience_years,
            "skills": resume.skills,
            "experiences": [{"role": x.role, "company": x.company, "duration": x.duration,
                             "description": x.description, "skills_used": x.skills_used} for x in resume.experiences],
            "education": resume.education, "projects": resume.projects, "certifications": resume.certifications,
        },
        "relevant_evidence": evidence,
    }


# --- orchestration -----------------------------------------------------------------------

def analyze(content: bytes, suffix: str, role: str, job_description: str, client=None) -> dict:
    """Run one complete analysis. Raises AnalysisError with a safe message."""
    role, job_description = validate_inputs(role, job_description)
    resume_text = read_resume_text(content, suffix)
    client = client or make_client()
    job = extract_job_requirements(client, role, job_description)  # once per analysis
    resume = extract_resume(client, resume_text)

    score = score_candidate(job.model_dump(), resume.model_dump())
    score_summary, required, preferred = compute_match(score)
    evidence = relevant_evidence(resume, required, preferred, score)
    gaps = skill_gaps(required, preferred)
    fallback = fallback_advice(role, required, preferred, gaps, score_summary, resume, job)

    advice_source = "ai"
    try:
        advice = generate_advice(client, _advice_payload(role, job, resume, score_summary, required, preferred, gaps, evidence))
    except Exception as error:
        logger.warning("Advice generation failed; using deterministic advice: %s", type(error).__name__)
        advice, advice_source = None, "fallback"

    if advice is not None:
        gap_names = {gap["skill"].casefold(): gap for gap in gaps}
        for item in advice.skill_advice:
            gap = gap_names.get(item.skill.strip().casefold())
            if gap is not None:  # advice for skills outside the gap list is ignored
                gap["recommendation"] = item.recommendation.strip()

    def pick(field):
        values = _clean_list(getattr(advice, field)) if advice is not None else []
        return values or fallback[field]

    strengths = deterministic_strengths(required, preferred, score, evidence, job)
    for item in (_clean_list(advice.strengths) if advice is not None else []):
        if item not in strengths:
            strengths.append(item)

    return {
        "role": role,
        "summary": advice.summary.strip() if advice is not None else fallback["summary"],
        "score": {**score_summary, "explanation": advice.score_explanation.strip() if advice is not None
                  else fallback["score_explanation"]},
        "skills": {
            "matched": [e for e in required if e["status"] == "matched"],
            "partially_matched": [e for e in required if e["status"] == "partial"],
            "missing": [e for e in required if e["status"] == "not_found"],
            "preferred": preferred,
        },
        "skill_gaps": gaps,
        "experience": {
            "required_years": job.minimum_experience,
            "resume_years": resume.total_experience_years,
            "status": (None if job.minimum_experience is None else
                       "met" if score.experience_requirement_met else
                       "below_requirement" if score.experience_requirement_met is False else "not_found"),
        },
        **evidence,
        "strengths": strengths[:MAX_LIST_ITEMS + 4],
        "recommendations": {field: pick(field) for field in (
            "learning_priorities", "project_suggestions", "resume_section_improvements", "experience_to_clarify")},
        "job_requirements": job.model_dump(),
        "advice_source": advice_source,
        "notes": [NOT_FOUND_NOTE],
    }
