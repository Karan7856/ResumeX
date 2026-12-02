"""Analysis pipeline: extraction, matching, scoring, gaps and advice (Groq mocked)."""

import io
import json
import unittest
from types import SimpleNamespace

from app import analysis
from app.resume_parser import Experience, JobD, Resume
from app.scoring import score_candidate


RESUME_LINES = [
    "Jordan Example - Backend Developer",
    "Skills: Python, SQL, Git",
    "Experience: Software Engineer at Acme (2021-2024). Built REST APIs in Python and deployed services with Docker.",
    "Projects: Inventory tracker using FastAPI and PostgreSQL.",
    "Education: B.Sc. Computer Science",
]
JD = ("We are hiring a Backend Developer. Required: Python, SQL, Docker and Kubernetes. Preferred: AWS. "
      "Bachelor's degree in Computer Science. At least 2 years of experience building APIs.")


def make_pdf(lines) -> bytes:
    """A small valid text PDF built by hand so the test needs no PDF writer."""
    text = "BT /F1 11 Tf 40 760 Td 14 TL " + " ".join(
        "(" + line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*" for line in lines) + " ET"
    stream = text.encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def make_docx(lines) -> bytes:
    from docx import Document
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Certifications: AWS Cloud Practitioner"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def job_model(**overrides):
    values = dict(role="Backend Developer", required_skills=["Python", "SQL", "Docker", "Kubernetes"],
                  preferred_skills=["AWS"], minimum_experience=2, education_requirements=["Bachelor's in Computer Science"],
                  responsibilities=["Build APIs"])
    values.update(overrides)
    return JobD(**values)


def resume_model(**overrides):
    values = dict(
        name="Jordan Example", email="jordan@example.test", phone="+1 555 0100",
        total_experience_years=3, skills=["Python", "SQL", "Git"],
        experiences=[Experience(company="Acme", role="Software Engineer", duration="2021-2024",
                                description="Built REST APIs in Python and deployed services with Docker.",
                                skills_used=["Python"])],
        education=["Bachelor of Computer Science"], projects=["Inventory tracker using FastAPI and PostgreSQL"],
        certifications=[],
    )
    values.update(overrides)
    return Resume(**values)


ADVICE = {
    "summary": "AI summary of the match.",
    "score_explanation": "AI explanation of the given score.",
    "strengths": ["Clear Python API experience."],
    "skill_advice": [{"skill": "Kubernetes", "recommendation": "Deploy a small service to a local Kubernetes cluster."},
                     {"skill": "Rust", "recommendation": "Not a gap skill; must be ignored."}],
    "learning_priorities": ["Kubernetes basics"],
    "project_suggestions": ["Containerise the inventory tracker and deploy it."],
    "resume_section_improvements": ["List Docker in the skills section."],
    "experience_to_clarify": ["Explain the Docker deployment at Acme."],
    "overall_score": 99,
}


class FakeClient:
    """Returns queued chat-completion contents in order; records requests."""

    def __init__(self, *contents):
        self.contents = list(contents)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append(kwargs)
        content = self.contents.pop(0)
        if isinstance(content, Exception):
            raise content
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def pipeline_client(advice=ADVICE, job=None, resume=None):
    return FakeClient((job or job_model()).model_dump_json(), (resume or resume_model()).model_dump_json(),
                      advice if isinstance(advice, Exception) else json.dumps(advice))


class DocumentExtractionTests(unittest.TestCase):
    def test_pdf_text_is_extracted_in_memory(self):
        text = analysis.read_resume_text(make_pdf(RESUME_LINES), ".pdf")
        self.assertIn("Skills: Python, SQL, Git", text)
        self.assertIn("Inventory tracker", text)

    def test_docx_paragraphs_and_tables_are_extracted(self):
        text = analysis.read_resume_text(make_docx(RESUME_LINES), ".docx")
        self.assertIn("Built REST APIs", text)
        self.assertIn("AWS Cloud Practitioner", text)

    def test_corrupt_and_empty_documents_are_rejected_clearly(self):
        for content, suffix, category in ((b"%PDF-1.4 broken", ".pdf", "unreadable_resume"),
                                          (b"PK\x03\x04 not a docx", ".docx", "unreadable_resume"),
                                          (make_pdf(["Hi"]), ".pdf", "empty_resume")):
            with self.subTest(category=category, suffix=suffix):
                with self.assertRaises(analysis.AnalysisError) as raised:
                    analysis.read_resume_text(content, suffix)
                self.assertEqual((raised.exception.status_code, raised.exception.category), (422, category))


class InputValidationTests(unittest.TestCase):
    def test_role_and_job_description_validation(self):
        self.assertEqual(analysis.validate_inputs("  Backend   Developer ", f"  {JD}  "), ("Backend Developer", JD))
        for role, jd in (("", JD), ("x", JD), ("Dev", ""), ("Dev", "Python developer needed."),
                         ("Dev", "word " * 3), ("Dev", "x" * (analysis.MAX_JD_CHARS + 1))):
            with self.subTest(role=role, jd=jd[:20]):
                with self.assertRaises(analysis.AnalysisError) as raised:
                    analysis.validate_inputs(role, jd)
                self.assertEqual(raised.exception.status_code, 422)


class MatchingAndScoringTests(unittest.TestCase):
    def setUp(self):
        self.job, self.resume = job_model(), resume_model()
        self.score = score_candidate(self.job.model_dump(), self.resume.model_dump())
        self.summary, self.required, self.preferred = analysis.compute_match(self.score)

    def test_skills_are_split_into_matched_partial_and_not_found(self):
        status = {entry["skill"]: entry["status"] for entry in self.required}
        self.assertEqual(status, {"Python": "matched", "SQL": "matched", "Docker": "partial", "Kubernetes": "not_found"})
        self.assertEqual([(e["skill"], e["status"]) for e in self.preferred], [("AWS", "not_found")])
        docker = next(e for e in self.required if e["skill"] == "Docker")
        self.assertEqual((docker["evidence"], docker["evidence_source"], docker["credit"]), ("Docker", "narrative", 0.5))

    def test_score_is_deterministic_and_explainable(self):
        # Required 1+1+0.5+0, preferred 0, education 1, experience 1 => 4.5 of 7 criteria.
        self.assertEqual((self.summary["earned"], self.summary["possible"], self.summary["overall"]), (4.5, 7.0, 64.3))
        self.assertEqual(self.summary["label"], "Moderate match")
        self.assertEqual([g["category"] for g in self.summary["breakdown"]],
                         ["required_skills", "preferred_skills", "education", "experience"])
        self.assertIn("half credit (0.5)", self.summary["method"])
        again = analysis.compute_match(score_candidate(self.job.model_dump(), self.resume.model_dump()))[0]
        self.assertEqual(again, self.summary)

    def test_experience_and_education_statuses(self):
        below = analysis.compute_match(score_candidate(self.job.model_dump(), resume_model(total_experience_years=1).model_dump()))[0]
        unknown = analysis.compute_match(score_candidate(self.job.model_dump(), resume_model(total_experience_years=None).model_dump()))[0]
        status = lambda summary: next(g for g in summary["breakdown"] if g["category"] == "experience")["items"][0]["status"]
        self.assertEqual((status(self.summary), status(below), status(unknown)), ("met", "below_requirement", "not_found"))

    def test_gaps_never_claim_the_skill_is_absent(self):
        gaps = analysis.skill_gaps(self.required, self.preferred)
        self.assertEqual([(g["skill"], g["status"], g["importance"]) for g in gaps],
                         [("Docker", "partial", "required"), ("Kubernetes", "not_found", "required"), ("AWS", "not_found", "preferred")])
        for gap in gaps:
            self.assertTrue(gap["job_requires"] and gap["resume_shows"] and gap["recommendation"])
            self.assertNotRegex(gap["resume_shows"] + gap["recommendation"], r"(?i)\b(lacks?|does not have|doesn't have)\b")
        self.assertEqual(gaps[1]["resume_shows"], "No mention found in the résumé text.")

    def test_relevant_evidence_only_uses_resume_content(self):
        evidence = analysis.relevant_evidence(self.resume, self.required, self.preferred, self.score)
        self.assertEqual(evidence["relevant_experience"][0]["related_skills"], ["Python", "Docker"])
        self.assertEqual(evidence["education"], [{"entry": "Bachelor of Computer Science", "matches_requirement": True}])
        self.assertEqual(evidence["projects"], [])  # FastAPI/PostgreSQL are not job skills here


class PipelineTests(unittest.TestCase):
    def run_pipeline(self, client, **overrides):
        args = dict(content=make_pdf(RESUME_LINES), suffix=".pdf", role="Backend Developer", job_description=JD, client=client)
        args.update(overrides)
        return analysis.analyze(**args)

    def test_requirements_are_extracted_once_and_reused(self):
        client = pipeline_client()
        result = self.run_pipeline(client)
        self.assertEqual(len(client.requests), 3)  # requirements, résumé, advice
        self.assertIn("Target role: Backend Developer", client.requests[0]["messages"][1]["content"])
        self.assertEqual(result["job_requirements"]["required_skills"], ["Python", "SQL", "Docker", "Kubernetes"])
        advice_payload = json.loads(client.requests[2]["messages"][1]["content"])
        self.assertEqual(advice_payload["job_requirements"], result["job_requirements"])
        self.assertTrue(all(request["temperature"] == 0 for request in client.requests))

    def test_ai_advice_is_used_but_cannot_change_the_score_or_invent_gaps(self):
        result = self.run_pipeline(pipeline_client())
        self.assertEqual(result["advice_source"], "ai")
        self.assertEqual(result["score"]["overall"], 64.3)  # the model's "overall_score": 99 is ignored
        self.assertEqual(result["summary"], "AI summary of the match.")
        self.assertEqual(result["score"]["explanation"], "AI explanation of the given score.")
        gaps = {gap["skill"]: gap for gap in result["skill_gaps"]}
        self.assertEqual(gaps["Kubernetes"]["recommendation"], "Deploy a small service to a local Kubernetes cluster.")
        self.assertNotIn("Rust", gaps)
        self.assertIn("Clear Python API experience.", result["strengths"])
        self.assertEqual(result["recommendations"]["learning_priorities"], ["Kubernetes basics"])

    def test_advice_failure_falls_back_to_deterministic_advice(self):
        for failure in (RuntimeError("network down"), "{not json", json.dumps({"summary": ""})):
            with self.subTest(failure=str(failure)[:20]):
                result = self.run_pipeline(pipeline_client(advice=failure) if isinstance(failure, Exception)
                                           else FakeClient(job_model().model_dump_json(), resume_model().model_dump_json(), failure))
                self.assertEqual(result["advice_source"], "fallback")
                self.assertEqual(result["score"]["overall"], 64.3)
                self.assertIn("2 of 4 required skills", result["summary"])
                self.assertTrue(result["recommendations"]["learning_priorities"])
                self.assertTrue(all(gap["recommendation"] for gap in result["skill_gaps"]))

    def test_result_shape_and_privacy(self):
        result = self.run_pipeline(pipeline_client(), content=make_docx(RESUME_LINES), suffix=".docx")
        self.assertEqual(set(result["skills"]), {"matched", "partially_matched", "missing", "preferred"})
        self.assertEqual([e["skill"] for e in result["skills"]["partially_matched"]], ["Docker"])
        self.assertEqual(result["experience"], {"required_years": 2.0, "resume_years": 3.0, "status": "met"})
        flattened = json.dumps(result)
        for private in ("jordan@example.test", "+1 555 0100", "Jordan Example"):
            self.assertNotIn(private, flattened)

    def test_vague_job_description_is_rejected_without_a_score(self):
        empty = job_model(required_skills=[], preferred_skills=[], minimum_experience=None, education_requirements=[])
        client = FakeClient(empty.model_dump_json())
        with self.assertRaises(analysis.AnalysisError) as raised:
            self.run_pipeline(client)
        self.assertEqual((raised.exception.status_code, raised.exception.category), (422, "no_scorable_requirements"))
        self.assertEqual(len(client.requests), 1)  # stops before résumé parsing

    def test_language_model_failures_map_to_safe_errors(self):
        cases = [
            (FakeClient(RuntimeError("secret detail")), 502, "requirements_unavailable"),
            (FakeClient("not json"), 502, "requirements_invalid"),
            (FakeClient(job_model().model_dump_json(), RuntimeError("boom")), 502, "resume_unavailable"),
            (FakeClient(job_model().model_dump_json(), '{"skills": 5}'), 502, "resume_invalid"),
        ]
        for client, status, category in cases:
            with self.subTest(category=category):
                with self.assertRaises(analysis.AnalysisError) as raised:
                    self.run_pipeline(client)
                self.assertEqual((raised.exception.status_code, raised.exception.category), (status, category))
                self.assertNotIn("secret detail", raised.exception.message)

    def test_invalid_inputs_fail_before_any_model_call(self):
        client = FakeClient()
        for overrides in ({"job_description": "too short"}, {"role": ""}, {"content": make_pdf(["Hi"])}):
            with self.subTest(overrides=list(overrides)):
                with self.assertRaises(analysis.AnalysisError):
                    self.run_pipeline(client, **overrides)
        self.assertEqual(client.requests, [])


if __name__ == "__main__":
    unittest.main()
