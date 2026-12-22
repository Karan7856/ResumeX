"""Local upload and planner contracts. All résumés here are synthetic."""
import os
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api import app
from app.analysis import read_resume_text
from app.contextual_personalization import contextual_roadmap_learning
from app.profile_matching import score_text
from test_analysis import make_docx, make_pdf
from test_universal_roadmaps import FIXTURES


class ContextualRoadmapIntegrationTests(TestCase):
    def upload(self, role, content, flag):
        with patch.dict(os.environ, {"RESUMEX_CONTEXTUAL_ROADMAP": flag, "RESUMEX_CONTEXTUAL_SHADOW": "0"}), patch(
            "app.contextual_extractor.GroqCandidateExtractor", side_effect=AssertionError("External extraction")
        ) as provider:
            response = TestClient(app).post(f"/api/placement/skill-profiles/{role}/analyze",
                                            files={"resume": ("fixture.docx", content)})
            provider.assert_not_called()
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_all_17_roles_keep_scoring_and_curricula_with_flag_on_and_off(self):
        for role, (artifact, first, second) in FIXTURES.items():
            with self.subTest(role=role):
                content = make_docx(["PROJECTS", "Sample project | GitHub", f"Built a {artifact}.",
                                     f"Skills: {first}, {second}."])
                before = self.upload(role, content, "0")
                after = self.upload(role, content, "1")
                self.assertEqual({k: v for k, v in before.items() if k != "learning"},
                                 {k: v for k, v in after.items() if k != "learning"})
                self.assertNotIn("contextual_topics", before["learning"])
                self.assertEqual(len(after["learning"]["contextual_topics"]),
                                 sum(len(stage["skills"]) for stage in before["roadmap"]))

    def test_source_errors_fall_back_to_complete_legacy_response(self):
        content = make_docx(["PROJECTS", "Sample service | GitHub",
                             "Built REST APIs in Java to display approved book inventory for school libraries."])
        before = self.upload("backend", content, "0")
        with patch("app.contextual_personalization.extract_source_blocks", side_effect=ValueError("private evidence")), \
                self.assertLogs("app.contextual_personalization", "WARNING") as logs:
            after = self.upload("backend", content, "1")
        self.assertEqual(after, before)
        self.assertNotIn("private evidence", " ".join(logs.output))

    def test_full_stack_projects_keep_scope_and_do_not_infer_security_or_deployment(self):
        content = make_docx(["PROJECTS", "Inventory | GitHub",
                             "Developed a React and Express app to manage equipment records.",
                             "Tech stack: React, TypeScript, Express, MongoDB",
                             "Text processing | GitHub", "Built a Python application to analyze sample text.",
                             "Tech stack: Python, PostgreSQL", "SKILLS", "Docker, OAuth, Spring Boot"])
        result = self.upload("full-stack", content, "1")["learning"]["full_stack_preparation"]
        app_project = result["projects"][0]
        self.assertEqual(set(app_project["tools"]), {"react", "typescript", "express", "mongodb"})
        self.assertTrue(app_project["backendProof"])
        self.assertNotIn("security/authentication", result["topics"])
        self.assertNotIn("deploy/release", result["topics"])

    def test_local_flag_takes_precedence_over_remote_shadow(self):
        content = make_docx(["PROJECTS", "Sample service | GitHub",
                             "Built REST APIs in Python to display approved book inventory for school libraries."])
        with patch.dict(os.environ, {"RESUMEX_CONTEXTUAL_ROADMAP": "1", "RESUMEX_CONTEXTUAL_SHADOW": "1",
                                     "RESUMEX_CONTEXTUAL_REMOTE": "1"}), patch("app.api.run_contextual_shadow") as shadow:
            response = TestClient(app).post("/api/placement/skill-profiles/backend/analyze",
                                            files={"resume": ("sample.docx", content)})
        shadow.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertIn("contextual_topics", response.json()["learning"])

    def test_stack_before_activity_preserves_named_roadmap_project(self):
        content = make_docx([
            "Projects", "Invoice Tracker | GitHub", "Tech Stack: PostgreSQL",
            "Built REST endpoints using FastAPI to manage invoices.",
        ])
        before = self.upload("full-stack", content, "0")
        after = self.upload("full-stack", content, "1")
        self.assertEqual({k: v for k, v in before.items() if k != "learning"},
                         {k: v for k, v in after.items() if k != "learning"})
        project, = after["learning"]["full_stack_preparation"]["projects"]
        self.assertEqual(project["title"], "Invoice Tracker")
        self.assertEqual(set(project["tools"]), {"postgresql", "fastapi"})
        self.assertTrue(project["backendProof"])

    def test_wrapped_stack_and_ambiguous_projects_preserve_advanced_gaps(self):
        role = "ai-ml:rag"
        content = make_pdf([
            "PROJECTS", "Public records assistant | GitHub",
            "Built an application in Python that summarizes public records.",
            "Leveraged Gemini API to generate summaries.", "Tech stack: Python,", "FastAPI",
            "Retrieval extension (planned)", "Planned to add vector search and RAG.",
            "SKILLS", "Qdrant, Java, Chroma, Elm",
        ])
        legacy = score_text(role, read_resume_text(content, ".pdf"))["learning"]
        learning = contextual_roadmap_learning(role, content, ".pdf", legacy)
        topics = learning["contextual_topics"]
        self.assertEqual(learning["project"]["kind"], "llm-app")
        self.assertEqual(topics["python/functions"]["relationship"], "transferable")
        self.assertEqual(topics["llm/llm-api"]["relationship"], "direct")
        self.assertEqual(topics["llm/llm-api"]["technology"], "gemini")
        self.assertEqual(learning["technologies"]["FastAPI"]["status"], "applied")
        self.assertEqual(learning["technologies"]["Qdrant"]["status"], "listed")
        self.assertNotIn("Elm", learning["technologies"])
        for topic in ("rag/retrieval-augmented-generation", "retrieval/vector-search", "eval/groundedness"):
            self.assertEqual(topics[topic]["relationship"], "unknown")
