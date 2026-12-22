"""HTTP API: upload validation, error handling, end-to-end analysis (Groq mocked)."""

import importlib.util
import json
import unittest
from unittest.mock import patch

from test_analysis import ADVICE, JD, RESUME_LINES, FakeClient, job_model, make_docx, make_pdf, pipeline_client, resume_model


HAS_API_STACK = all(importlib.util.find_spec(name) for name in ("fastapi", "multipart", "httpx"))
PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@unittest.skipUnless(HAS_API_STACK, "install FastAPI, python-multipart, and httpx to run API tests")
class AnalyzeApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app import analysis, api
        cls.analysis, cls.api = analysis, api
        cls.client = TestClient(api.app)

    def post(self, content=None, filename="resume.pdf", mime=PDF_MIME, role="Backend Developer", jd=JD, fake=None):
        content = make_pdf(RESUME_LINES) if content is None else content
        fake = fake or pipeline_client()
        with patch.object(self.analysis, "make_client", return_value=fake):
            response = self.client.post("/api/analyze", files={"resume": (filename, content, mime)},
                                        data={"role": role, "job_description": jd})
        return response, fake

    def test_end_to_end_pdf_and_docx_analysis(self):
        for content, filename, mime in ((make_pdf(RESUME_LINES), "cv.pdf", PDF_MIME),
                                        (make_docx(RESUME_LINES), "cv.docx", DOCX_MIME)):
            with self.subTest(filename=filename):
                response, fake = self.post(content, filename, mime)
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                self.assertEqual(len(fake.requests), 3)
                self.assertEqual(body["role"], "Backend Developer")
                self.assertEqual(body["score"]["overall"], 64.3)
                self.assertEqual([e["skill"] for e in body["skills"]["missing"]], ["Kubernetes"])
                self.assertEqual(body["advice_source"], "ai")
                for key in ("summary", "score", "skills", "skill_gaps", "strengths", "recommendations",
                            "relevant_experience", "education", "projects", "certifications", "notes"):
                    self.assertIn(key, body)

    def test_invalid_files_are_rejected_before_any_model_call(self):
        cases = [
            (b"plain text", "resume.txt", "text/plain", 415),
            (b"%PDF-1.4 x", "resume.pdf", "image/png", 415),               # MIME mismatch
            (b"not a pdf at all", "resume.pdf", PDF_MIME, 415),            # signature mismatch
            (make_pdf(RESUME_LINES), "resume.docx", DOCX_MIME, 415),       # PDF bytes named .docx
            (b"%PDF-" + b"0" * (10 * 1024 * 1024), "resume.pdf", PDF_MIME, 413),
            (b"%PDF-1.4 corrupt", "resume.pdf", PDF_MIME, 422),             # unreadable
            (make_pdf(["Hi"]), "resume.pdf", PDF_MIME, 422),                # no text (scanned)
        ]
        for content, filename, mime, status in cases:
            with self.subTest(filename=filename, mime=mime, status=status):
                fake = FakeClient()
                response, _ = self.post(content, filename, mime, fake=fake)
                self.assertEqual(response.status_code, status, response.text)
                self.assertEqual(fake.requests, [])
                self.assertIsInstance(response.json()["detail"], str)

    def test_generic_octet_stream_is_accepted_when_signature_matches(self):
        response, _ = self.post(make_pdf(RESUME_LINES), "cv.pdf", "application/octet-stream")
        self.assertEqual(response.status_code, 200, response.text)

    def test_invalid_role_and_job_description(self):
        for role, jd in (("", JD), ("Dev", ""), ("Dev", "Need a Python developer."), ("x", JD)):
            with self.subTest(role=role, jd=jd[:15]):
                fake = FakeClient()
                response, _ = self.post(role=role, jd=jd, fake=fake)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(fake.requests, [])

    def test_job_description_without_scorable_requirements_returns_422(self):
        empty = job_model(required_skills=[], preferred_skills=[], minimum_experience=None, education_requirements=[])
        response, _ = self.post(fake=FakeClient(empty.model_dump_json()))
        self.assertEqual(response.status_code, 422)
        self.assertIn("doesn't state enough concrete", response.json()["detail"])
        self.assertNotIn("score", response.json())

    def test_service_errors_are_safe(self):
        response, _ = self.post(fake=FakeClient(RuntimeError("internal secret path C:/x")))
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("secret", response.text)
        with patch.object(self.analysis, "make_client",
                          side_effect=self.analysis.AnalysisError(503, "The analysis service is not configured on the server.", "not_configured")):
            response = self.client.post("/api/analyze", files={"resume": ("cv.pdf", make_pdf(RESUME_LINES), PDF_MIME)},
                                        data={"role": "Backend Developer", "job_description": JD})
        self.assertEqual(response.status_code, 503)
        with patch.object(self.analysis, "analyze", side_effect=ValueError("resume text leaked")):
            response = self.client.post("/api/analyze", files={"resume": ("cv.pdf", make_pdf(RESUME_LINES), PDF_MIME)},
                                        data={"role": "Backend Developer", "job_description": JD})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("leaked", response.text)

    def test_missing_fields_return_422(self):
        response = self.client.post("/api/analyze", data={"role": "Dev", "job_description": JD})
        self.assertEqual(response.status_code, 422)

    def test_requests_do_not_share_results(self):
        first, _ = self.post(fake=pipeline_client(resume=resume_model(skills=["Python", "SQL", "Docker", "Kubernetes"])))
        second, _ = self.post()
        self.assertNotEqual(first.json()["score"]["overall"], second.json()["score"]["overall"])
        self.assertEqual(second.json()["score"]["overall"], 64.3)

    def test_recruiter_functionality_is_not_exposed(self):
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        recruiter_header = {"X-ResumeX-Role": "recruiter-demo"}
        for method, path in (("get", "/api/jobs"), ("post", "/api/jobs"), ("get", "/api/submissions"),
                             ("post", "/api/submissions"), ("get", "/api/summary"), ("get", "/api/positions"),
                             ("get", "/api/submissions/x"), ("post", "/api/submissions/x/screen"),
                             ("put", "/api/submissions/x/job"), ("get", "/api/jobs/x/rankings")):
            with self.subTest(path=path):
                response = getattr(self.client, method)(path, headers=recruiter_header)
                self.assertIn(response.status_code, (404, 405))
        paths = set(self.api.app.openapi()["paths"])
        self.assertEqual(paths, {"/api/health", "/api/analyze", "/api/copilot/chat", "/api/placement/roles",
                                 "/api/placement/stats",
                                 "/api/placement/reviewed-roles", "/api/placement/roles/{role_id}/analyze",
                                 "/api/placement/target-roles", "/api/placement/target-roles/{target_id}/analyze",
                                 "/api/placement/roles/{role_id}", "/api/placement/review/export",
                                 "/api/placement/discovered-roles", "/api/placement/discovered-roles/{role_id}",
                                 "/api/placement/skill-profiles", "/api/placement/skill-profiles/{profile_id}/analyze",
                                 "/api/placement/review/roles/{role_id}",
                                 "/api/placement/review/roles/{role_id}/evidence/{item_id}"})

    def test_vercel_entrypoint_serves_health(self):
        import importlib
        import os
        import sys
        from fastapi.testclient import TestClient

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RESUMEX_CONTEXTUAL_ROADMAP", None)
            sys.modules.pop("api.index", None)
            vercel_module = importlib.import_module("api.index")
            self.assertEqual(os.environ.get("RESUMEX_CONTEXTUAL_ROADMAP"), "1")
            response = TestClient(vercel_module.app).get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_allowed_origins_defaults_and_env_parsing(self):
        with patch.dict("os.environ", {"ALLOWED_ORIGINS": ""}, clear=False):
            self.assertEqual(
                self.api._allowed_origins(),
                ["http://localhost:5173", "http://127.0.0.1:5173"],
            )
        with patch.dict(
            "os.environ",
            {"ALLOWED_ORIGINS": " https://resumex.vercel.app/ , https://preview.example.com , http://localhost:5173/ , "},
            clear=False,
        ):
            self.assertEqual(
                self.api._allowed_origins(),
                [
                    "http://localhost:5173",
                    "http://127.0.0.1:5173",
                    "https://resumex.vercel.app",
                    "https://preview.example.com",
                ],
            )

    def test_discovered_roles_falls_back_to_snapshot_when_html_dir_empty(self):
        with patch.object(self.api, "discovered_roles", return_value=({}, 0)):
            listing = self.client.get("/api/placement/discovered-roles")
            self.assertEqual(listing.status_code, 200, listing.text)
            payload = listing.json()
            self.assertTrue(payload["is_snapshot"])
            self.assertGreater(len(payload["roles"]), 0)
            self.assertGreater(len(payload["top_families"]), 0)

            first_id = payload["roles"][0]["id"]
            detail = self.client.get(f"/api/placement/discovered-roles/{first_id}")
            self.assertEqual(detail.status_code, 200, detail.text)
            self.assertEqual(detail.json()["id"], first_id)

            profiles = self.client.get("/api/placement/skill-profiles")
            self.assertEqual(profiles.status_code, 200, profiles.text)
            self.assertGreater(profiles.json()["files_scanned"], 0)

        with patch.object(self.api, "_can_use_catalogue_snapshot", return_value=True):
            targets = self.client.get("/api/placement/target-roles")
            self.assertEqual(targets.status_code, 200, targets.text)
            tbody = targets.json()
            self.assertEqual(len(tbody["roles"]), 4)
            self.assertEqual(len(tbody["preparation_roles"]), 5)
            self.assertEqual(self.client.get("/api/placement/roles").status_code, 200)
            self.assertEqual(self.client.get("/api/placement/reviewed-roles").status_code, 200)


    def test_copilot_rejects_nonfinite_json_constants(self):
        from fastapi.testclient import TestClient

        client = TestClient(self.api.app)
        resp = client.post(
            "/api/copilot/chat",
            data={"message": "hello", "custom_jd_summary": '{"score_overall": NaN}', "use_llm": "false"},
        )
        self.assertEqual(resp.status_code, 422)


if __name__ == "__main__":
    unittest.main()
