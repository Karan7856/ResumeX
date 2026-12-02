import os
import json
import sys
import time
from pathlib import Path
import argparse
from app.job_description_cli import parse_job_description
from app.ranking import select_candidate_groups
from app.comparison_result import (
    MatchDetails,
    MatchResult,
    SkillMatchDetail,
    QualitativeReview,
    parse_qualitative_review,
)
from app.scoring import CandidateScore, score_candidate
from app.screening_snapshot import (
    candidate_identifier,
    DEFAULT_SNAPSHOT_DIRECTORY,
    latest_snapshot,
    load_snapshot,
    make_candidate_snapshot,
    new_screening_snapshot,
    rank_snapshot,
    save_snapshot,
)
from pydantic import BaseModel, Field, field_validator

MODEL_NAME = "openai/gpt-oss-120b"
GENERATION_TEMPERATURE = 0


class JobD(BaseModel):
    role: str
    required_skills: list[str]
    preferred_skills: list[str]
    minimum_experience: float | None
    education_requirements: list[str]
    responsibilities: list[str]

def parse_job_requirements(job_description, client, model):
    jobd_schema = JobD.model_json_schema()
    system_prompt = f"""
You are an expert HR assistant.

Your job is to analyze job descriptions and extract
structured information from them.

Return ONLY valid JSON matching this schema:

{jobd_schema}
IMPORTANT:
Do NOT return the schema itself.
Do NOT return fields like "properties", "title" or "type".
Fill the schema with actual information extracted from the job description.

If minimum experience is not mentioned, return null.
If information for a list is missing, return an empty list.
Represent each distinct skill and education requirement as a concise list item.
Return atomic requirements: separate distinct technologies and criteria instead
of bundling them into long phrases. Keep explicit alternatives joined by "or"
as one list item (for example, "JavaScript or TypeScript").
Preserve alternatives connected by "or" within one requirement string. Do not
turn an alternative into multiple separately required criteria.
Use concrete skill names from the source; do not replace named technologies
with generic categories such as "programming languages".
Do not invent information.
"""
    user_prompt = f"""
Analyze the following job description:

{job_description}
"""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    response_format = {"type": "json_object"}
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        response_format=response_format,
        temperature=GENERATION_TEMPERATURE,
    )
    return JobD(**json.loads(response.choices[0].message.content))

class Experience(BaseModel):
    company: str | None = None
    role: str | None = None
    duration: str | None = None
    description: str | None = None
    skills_used: list[str] = Field(default_factory=list)

    @field_validator("skills_used", mode="before")
    @classmethod
    def empty_null_skills_used(cls, value):
        return [] if value is None else value

class Resume(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None

    total_experience_years: float | None = None

    skills: list[str] | None = None
    experiences: list[Experience] = Field(default_factory=list)
    education: list[str] | None = None
    projects: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)

    @field_validator("experiences", "projects", "certifications", mode="before")
    @classmethod
    def empty_null_collections(cls, value):
        return [] if value is None else value


def final_score(job, resume, score_result: CandidateScore, client, model):
    review_schema = QualitativeReview.model_json_schema()
    prompt = f"""
    You are an HR reviewer. Provide only a concise qualitative explanation and
    verdict. Do not calculate or return any numeric score.

    DETERMINISTIC EVIDENCE SUMMARY:
    Matching required skills: {list(score_result.matching_required_skills)}
    Unconfirmed required skills: {list(score_result.unconfirmed_required_skills)}
    Matching preferred skills: {list(score_result.matching_preferred_skills)}
    Unconfirmed preferred skills: {list(score_result.unconfirmed_preferred_skills)}
    Matching education requirements: {list(score_result.matching_education_requirements)}
    Unconfirmed education requirements: {list(score_result.unconfirmed_education_requirements)}
    Experience requirement met: {score_result.experience_requirement_met}
    Evidence coverage: {score_result.evidence_coverage}%

    Return JSON matching this schema:

    {review_schema}

    Treat this deterministic evidence summary as authoritative. Do not claim a
    skill or education requirement is confirmed unless it appears in its
    matching list. Describe unconfirmed items as unknown, not missing. Report
    experience only with the status shown above. If evidence is uncertain, keep
    the explanation neutral. Do not include or reinterpret numeric scores.
    Keep the response concise and easy to read.
    """
    message={
        "role": "user",
        "content" : prompt
    }
    messages=[message]
    response_format={
        "type": "json_object"
    }
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        response_format=response_format,
        temperature=GENERATION_TEMPERATURE,
    )
    review = parse_qualitative_review(response.choices[0].message.content)
    details = MatchDetails(
        candidate_name=resume.name,
        matching_skills=list(score_result.matching_skills),
        missing_important_skills=[],
        experience_requirement_met=score_result.experience_requirement_met,
        overall_match_percentage=score_result.score,
        final_verdict=review.final_verdict,
        explanation=review.explanation,
        unconfirmed_skills=list(score_result.unconfirmed_skills),
        matching_required_skills=list(score_result.matching_required_skills),
        unconfirmed_required_skills=list(score_result.unconfirmed_required_skills),
        matching_preferred_skills=list(score_result.matching_preferred_skills),
        unconfirmed_preferred_skills=list(score_result.unconfirmed_preferred_skills),
        matching_education_requirements=list(
            score_result.matching_education_requirements
        ),
        unconfirmed_education_requirements=list(
            score_result.unconfirmed_education_requirements
        ),
        evidence_coverage=score_result.evidence_coverage,
        skill_matches=[
            SkillMatchDetail(
                required_skill=item.required_skill,
                resume_evidence=item.resume_evidence,
                canonical_skill=item.canonical_skill,
                match_method=item.match_method,
                status=item.status,
                reason=item.reason,
            )
            for item in score_result.skill_matches
        ],
    )
    return MatchResult(score=score_result.score, details=details)
def parse_resume(resume_text, client, model):
    system_prompt = f"""
    You are an expert resume parser.

    Extract information from the resume based on its meaning,
    not only based on exact section headings.

    Different resumes may use different headings.

    For example:
    - Experience
    - Professional Experience
    - Work History
    - Employment
    - Internships

    These may all contain relevant experience.

    Skills may also appear in the skills section, work experience,
    internships or projects.

    Return ONLY valid JSON matching this schema:

    {Resume.model_json_schema()}

    Important rules:

    1. Do not invent information.
    2. For collection fields that represent listed entries (experiences,
       projects, certifications, and each experience's skills_used), return
       an empty array when there are no entries; do not return null.
    3. For skills and education, return null when the resume does not provide
       enough evidence to identify entries. Do not treat missing extraction as
       proof that the candidate lacks a qualification. Use an empty array only
       when the resume clearly contains no entries for that field.
    5. Include internships inside experiences.
    6. Extract skills mentioned across the entire resume.
    7. Preserve concrete named skills (for example, Python, Java, Git, and
       MySQL); do not replace them with broad labels such as "programming
       languages". Return null when skill evidence is insufficient, or an
       empty array when the resume clearly lists no skills.
    """
    user_prompt = f"""
    Parse the following resume:

    {resume_text}
    """
    message_system={
        "role" : "system",
        "content" : system_prompt
    }
    message_user={
        "role" : "user",
        "content" : user_prompt
    }
    messages=[message_system, message_user]
    response_format={
        "type": "json_object"
    }
    response=client.chat.completions.create(
        model=model,
        messages=messages,
        response_format=response_format,
        temperature=GENERATION_TEMPERATURE,
    )
    raw_output = response.choices[0].message.content
    data = json.loads(raw_output)
    resume = Resume(**data)
    return resume


def read_pdf(file_path):
    from pypdf import PdfReader

    reader = PdfReader(file_path)
    text = ""
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text += page_text + "\n"
    return text

def read_docx(file_path):
    from docx import Document

    document = Document(file_path)
    text = ""
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            text += paragraph.text + "\n"
    
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    text += cell.text + "\n"
    return text


def read_resume(file_path):
    if file_path.suffix.lower() == ".pdf":
        return read_pdf(file_path)
    elif file_path.suffix.lower() == ".docx":
        return read_docx(file_path)
    else:
        return None



def run_screening(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = list(sys.argv[1:] if argv is None else argv)
    if "--rank-snapshot" in args:
        parser = argparse.ArgumentParser(description="Rank a saved ResumeX screening snapshot.")
        parser.add_argument("--rank-snapshot", required=True, type=Path)
        snapshot = load_snapshot(parser.parse_args(args).rank_snapshot)
        ranked = rank_snapshot(snapshot)
        top_2, worst_2 = select_candidate_groups(ranked)
        _print_candidate_groups(top_2, worst_2)
        return ranked

    explicit_new_screening = "--new-screening" in args or "--job-description" in args
    if "--new-screening" in args:
        args.remove("--new-screening")
    if not explicit_new_screening:
        saved_path = latest_snapshot(DEFAULT_SNAPSHOT_DIRECTORY)
        if saved_path is not None:
            snapshot = load_snapshot(saved_path)
            ranked = rank_snapshot(snapshot)
            top_2, worst_2 = select_candidate_groups(ranked)
            print(f"Ranking saved screening snapshot: {saved_path}")
            _print_candidate_groups(top_2, worst_2)
            return ranked

    job_description = parse_job_description(args)

    from dotenv import load_dotenv
    from groq import Groq

    project_root = Path(__file__).resolve().parent.parent
    load_dotenv(project_root / ".env")
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError(
            "GROQ_API_KEY not found. Check the .env file in the project root."
        )

    model = MODEL_NAME
    client = Groq(api_key=api_key)
    job = parse_job_requirements(job_description, client, model)

    if job.minimum_experience is not None:
        print(f"Minimum experience requirement: {job.minimum_experience} years")
    if job.education_requirements:
        print("Education requirements:", job.education_requirements)

    resume_folder = Path("resumes")
    all_results = []
    snapshot_candidates = []
    for file_path in resume_folder.iterdir():
        if file_path.suffix.lower() not in [".pdf", ".docx"]:
            continue
        print("\nProcessing:", file_path.name)
        resume_text = read_resume(file_path)
        parsed_resume = parse_resume(resume_text, client, model)
        score_result = score_candidate(
            job.model_dump(),
            parsed_resume.model_dump(),
        )
        snapshot_candidates.append(
            make_candidate_snapshot(
                candidate_identifier(file_path),
                parsed_resume.name,
                job.model_dump(),
                parsed_resume.model_dump(),
            )
        )
        time.sleep(5)
        result = final_score(job, parsed_resume, score_result, client, model)
        time.sleep(5)
        print("Score:", "N/A" if result.score is None else result.score)
        all_results.append({
            "candidate_id": candidate_identifier(file_path),
            "name": result.details.candidate_name or parsed_resume.name,
            "score": result.score,
            "details": result.details,
        })

    snapshot = new_screening_snapshot(job.model_dump(), snapshot_candidates)
    snapshot_path = save_snapshot(snapshot, DEFAULT_SNAPSHOT_DIRECTORY)
    print(f"Screening snapshot saved: {snapshot_path}")
    from app.ranking import rank_candidates
    all_results = rank_candidates(all_results)
    top_2, worst_2 = select_candidate_groups(all_results)

    _print_candidate_groups(top_2, worst_2)


def _print_candidate_groups(top_2, worst_2):

    print("TOP 2 CANDIDATES")
    for candidate in top_2:
        score_label = "N/A" if candidate["score"] is None else f"{candidate['score']}%"
        print(candidate.get("name", candidate.get("candidate_name")), "-", score_label)
        details = candidate.get("details")
        print(details.model_dump() if hasattr(details, "model_dump") else candidate.get("assessment", {}))

    print("LOWEST 2 CANDIDATES")
    for candidate in worst_2:
        score_label = "N/A" if candidate["score"] is None else f"{candidate['score']}%"
        print(candidate.get("name", candidate.get("candidate_name")), "-", score_label)
        details = candidate.get("details")
        print(details.model_dump() if hasattr(details, "model_dump") else candidate.get("assessment", {}))


if __name__ == "__main__":
    run_screening()
