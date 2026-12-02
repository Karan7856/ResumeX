import unittest

from app.profile_matching import score_text


def status(role, criterion, text):
    rows = score_text(role, text)["criteria"]
    return next(row["status"] for row in rows if row["id"] == criterion)


class EvidenceRegression(unittest.TestCase):
    def test_practical_evidence(self):
        for expected, texts in {
            "applied": ["Built a REST API using Python.", "Implemented data processing scripts using Python.",
                        "For a course project, I built a Python weather dashboard.",
                        "Python was used to automate payroll reconciliation.",
                        "Built an API using Python and PostgreSQL."],
            "listed": ["Skills: Python.", "Watched a Python lecture.",
                       "Built a community garden and watched a Python lecture.",
                       "Familiar with Python but no practical experience.", "Currently learning Python.",
                       "Built a garden. Python", "Projects: built a garden.\nSkills: Python, Python, Python",
                       "Built a garden, then attended a Python seminar.",
                       "My colleague implemented Python scripts."],
            "missing": ["No experience with Python.", "Planned to build a Python application.",
                        "Built an application without mentioning its implementation language."],
        }.items():
            for text in texts:
                with self.subTest(text=text):
                    self.assertEqual(status("backend", "language", text), expected)
        result = score_text("backend", "Built a Java application and studied Python.")
        self.assertIn("Java", result["criteria"][0]["evidence"])
        self.assertEqual(status("data-engineer", "python", "Built a Java application and studied Python."), "listed")

    def test_original_vectors(self):
        words = ["Whisper", "speech synthesis", "speaker diarization", "WebRTC"]
        action = lambda w: f"Implemented {w} for the student project and documented the results."
        for text, points in [("\n".join(map(action, words)), 100), (action(words[0])+"\nSkills: speech synthesis", 42.5),
                             ("Skills: "+", ".join(words), 50)]:
            with self.subTest(text=text):
                self.assertEqual(score_text("ai-ml:voice", text)["score"], points)
        for role, text, points in [
            ("frontend", "I react calmly when plans change.", 0),
            ("ai-ml:ml", "Implemented sklearn pipelines for forecasts.", 15),
            ("ai-ml:nlp", "Strong attention to detail.", 0),
            ("data-scientist", "I plan to use Python to forecast demand.", 0),
            ("data-analyst", "I have no SQL skills.", 0),
            ("ai-ml:applied-ai", "Implemented LLM API for a student project.", 0),
            ("ai-ml:voice", "Implemented transcription errors for a student project.", 0),
        ]:
            with self.subTest(role=role):
                self.assertEqual(score_text(role, text)["score"], points)

    def test_mlops_ci_cd_contributes_only_to_scored_delivery(self):
        # QA-081 includes CI/CD in the scored delivery criterion. QA-154 tests
        # that the separate curriculum stage contributes no additional weight.
        for text, expected, points in [
            ("Implemented CI/CD for a student project.", "applied", 30),
            ("Skills: CI/CD. CI/CD.", "listed", 15),
            ("Will implement CI/CD for a student project.", "missing", 0),
        ]:
            result = score_text("ai-ml:mlops", text)
            delivery = next(row for row in result["criteria"] if row["id"] == "delivery")
            stage = next(stage for stage in result["roadmap"] if stage["id"] == "cicd")
            self.assertIsNone(stage["criterion_id"])
            self.assertEqual((delivery["status"], delivery["points"], result["score"]), (expected, points, points))

    def test_weighted_certifications_and_unrelated_actions(self):
        self.assertEqual(status("backend", "language", "Built a community garden for a Python lecture."), "listed")
        self.assertEqual(status("backend", "language", "Will build a Python backend."), "missing")
        self.assertEqual(status("backend", "language", "Python was not used."), "missing")
        self.assertEqual(status("backend", "language", "Projects\nBooking tool (planned) | GitHub\nBuilt a Python service."), "missing")
        self.assertEqual(status("qa", "automation", "Certifications\nImplemented Playwright tests (certificate title)."), "listed")
        self.assertEqual(status("qa", "automation", "Certifications\nBuilt Playwright tests\nPROJECTS\nBuilt Playwright tests for checkout."), "applied")

    def test_qa_only_listed_terms_receive_partial_credit_once(self):
        terms = "automated test suites, Playwright, test cases"
        result = score_text("qa", f"Skills: {terms}. {terms}.")
        rows = {row["id"]: row for row in result["criteria"]}
        for key in ("test-design", "automation"):
            self.assertEqual(rows[key]["status"], "listed")
            self.assertEqual(rows[key]["points"], rows[key]["weight"] / 2)
        self.assertEqual(result["score"], score_text("qa", "Skills: " + terms)["score"])
        self.assertEqual(status("qa", "automation", "Built automated test suites with Playwright for checkout."), "applied")
        self.assertEqual(status("qa", "automation", "Automated test suites with Playwright to verify checkout."), "applied")
        for phrase in ("Automated testing", "Automated regression tests"):
            with self.subTest(phrase=phrase):
                inventory = f"{phrase}, Playwright, test cases."
                self.assertEqual(status("qa", "automation", inventory), "listed")
                self.assertEqual(status("qa", "test-design", inventory), "listed")
        self.assertEqual(status("qa", "automation", "Automated regression tests using Playwright against checkout."), "applied")

    def test_rag_credit_requires_a_vector_to_generation_link(self):
        role = "ai-ml:rag"
        api = "Integrated the Gemini LLM API with LangChain and retrieved data from an external search API."
        self.assertEqual(status(role, "llm", api), "applied")
        self.assertEqual(status(role, "rag", api), "missing")
        self.assertEqual(status(role, "retrieval", api), "missing")
        self.assertEqual(status(role, "rag", "Built a RAG assistant with LangChain and retrieved data from a weather API."), "listed")
        self.assertEqual(status(role, "ingestion", "Implemented chunking for uploaded documents."), "applied")
        self.assertEqual(status(role, "ingestion", "Configured the model context window."), "missing")
        self.assertEqual(status(role, "retrieval", "Generated document embeddings for a library project."), "applied")
        self.assertEqual(status(role, "rag", "Generated document embeddings for a library project."), "missing")
        direct = "Retrieved relevant passages from a vector index and fed the passages to the LLM for question answering."
        self.assertEqual(status(role, "rag", direct), "applied")
        self.assertEqual(status(role, "retrieval", direct), "applied")
        split = ("PROJECTS\nSearch | GitHub\nImplemented vector search for document passages.\n"
                 "Assistant | GitHub\nBuilt a RAG assistant using LangChain.\n"
                 "Fed vector-retrieved passages into an LLM.")
        self.assertEqual(status(role, "rag", split), "listed")
        vector = "PROJECTS\nDocument assistant | GitHub\nImplemented vector search for document passages.\n"
        answer = "Implemented answer generation that fed vector-retrieved passages into an LLM."
        self.assertEqual(status(role, "rag", vector + answer), "applied")
        self.assertEqual(status(role, "rag", vector + "Separate assistant | GitHub\n" + answer), "missing")
        self.assertEqual(status(role, "rag", "Will implement a RAG assistant."), "missing")
        self.assertEqual(status(role, "rag", "Did not implement a RAG assistant."), "missing")

    def test_synthesis_semantic_equivalent_stays_distinct_from_asr(self):
        text = "Converted text into spoken audio for a voice assistant."
        self.assertEqual(status("ai-ml:voice", "tts", text), "applied")
        self.assertEqual(status("ai-ml:voice", "asr", text), "missing")

    def test_weighted_scoring_respects_inventory_and_attribution(self):
        for role, key, text, expected in [
            ("qa", "automation", "SKILLS\nDesigned test cases and Playwright test automation.", "listed"),
            ("qa", "test-design", "Skills: Playwright. Designed test cases, test cases.", "listed"),
            ("backend", "language", "Built a garden, Python was my preferred language.", "listed"),
            ("backend", "language", "Built a Python REST API by following a tutorial.", "listed"),
            ("backend", "apis", "Built a Python REST API from a tutorial.", "listed"),
            ("backend", "apis", "The instructor built a Python REST API.", "listed"),
            ("backend", "language", "PROJECTS\nPlanned Projects\nBuilt a Python booking service.", "missing"),
            ("backend", "language", "Would implement a Python service for bookings.", "missing"),
            ("cloud-devops", "cicd", "Built a local demo, future work: Kubernetes and CI/CD.", "missing"),
            ("backend", "language", "Future work: automated tests. Built a Python service.", "applied"),
            ("backend", "security", "Built a FastAPI service that could use authentication.", "missing"),
            ("backend", "security", "Built a FastAPI service that might use authentication.", "missing"),
            ("backend", "language", "Built a FastAPI service that might use authentication.", "applied"),
            ("backend", "security", "Built a FastAPI service. Authentication was not needed.", "missing"),
            ("backend", "security", "Built a FastAPI service. Authentication wasn’t implemented.", "missing"),
            ("backend", "security", "Built a FastAPI service, with authentication still to be implemented.", "missing"),
            ("ai-ml:rag", "rag", "Designed a RAG system that could retrieve relevant passages from a vector index and feed them to the LLM.", "listed"),
            ("backend", "language", "For a course project, I built a Python weather dashboard.", "applied"),
            ("backend", "language", "Followed a tutorial, then I built my own Python weather dashboard.", "applied"),
            ("backend", "language", "Built a FastAPI service that could use authentication.", "applied"),
            ("backend", "security", "Implemented authentication with password verification and tested unauthorized requests.", "applied"),
            ("backend", "language", "SKILLS\nPython\nPROJECTS\nBuilt a Python service.", "applied"),
            ("backend", "language", "PROJECTS\nFuture projects\nPlanned Python service.\nWORK EXPERIENCE\nBuilt a Python service.", "applied"),
        ]:
            with self.subTest(role=role, key=key, text=text):
                self.assertEqual(status(role, key, text), expected)

    def test_rag_tutorial_does_not_supply_project_proof(self):
        lines = ("PROJECTS\nVector search tutorial project | GitHub\n"
                 "Retrieved relevant passages from a vector index and fed the passages to the LLM for question answering.")
        self.assertNotEqual(status("ai-ml:rag", "rag", lines), "applied")
        self.assertEqual(status("ai-ml:rag", "retrieval", lines), "listed")

    def test_technology_boundaries(self):
        for term in ["TTS", "text-to-speech", "speech synthesis"]:
            self.assertEqual(status("ai-ml:voice", "tts", "Skills: "+term), "listed")
        for role, key, phrase in [("ai-ml:voice","tts","speech recognition"), ("backend","language","JavaScript"),
                                  ("ai-ml:agents","tools","LLM API")]:
            self.assertEqual(status(role,key,phrase),"missing")
        from app.skill_normalizer import get_canonical_skill
        for left,right in [("SQL","MySQL"),("machine learning","deep learning")]:
            self.assertNotEqual(get_canonical_skill(left),get_canonical_skill(right))


class ProjectWordingTests(unittest.TestCase):
    def test_backend_projects_and_exposure(self):
        cases = [
            ("Developed a RESTful API using Python and FastAPI for room bookings.", ("applied", "applied")),
            ("FastAPI service for room bookings: implemented CRUD endpoints and validated requests with Pydantic.", ("applied", "applied")),
            ("Python scripts that automated weekly invoice reconciliation.", ("applied", "missing")),
            ("Maintained a FastAPI service and implemented REST endpoints for room bookings.", ("applied", "applied")),
            ("Built a community garden and watched a Python lecture.", ("listed", "missing")),
            ("FastAPI service: tested garden soil.", ("listed", "missing")),
            ("Planned to build a FastAPI service with REST endpoints.", ("missing", "missing")),
            ("Skills: Python, REST APIs, FastAPI.", ("listed", "listed")),
            ("Watched a lecture. Built a booking site.", ("missing", "missing")),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(tuple(status("backend", key, text) for key in ("language", "apis")), expected)
