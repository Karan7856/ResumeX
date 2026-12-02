"""Regression invariants for validated evidence and the planner bridge."""
from unittest import TestCase

from app.contextual_personalization import contextual_roadmap_learning, evaluate_contextual_candidate
from app.resume_source import source_blocks_from_text
from test_analysis import make_docx, make_pdf


def projected(lines, role="full-stack", format="docx"):
    generated = make_pdf(lines) if format == "pdf" else make_docx(lines)
    result = contextual_roadmap_learning(role, generated, "." + format, {})
    assert result is not None
    return result


def assessed(role, *lines):
    blocks = source_blocks_from_text("\n".join(lines))
    return {item.competency_id: item.relationship
            for item in evaluate_contextual_candidate(role, blocks).assessment.competencies}


class UniversalEvidenceTests(TestCase):
    def test_modal_scope_applies_only_to_the_speculative_predicate(self):
        for format in ("pdf", "docx"):
            result = projected(["Projects", "Beacon | GitHub",
                "Implemented JWT authentication and could add role-based authorization later.",
                "Built an API that could process submitted documents.",
                "Stored ticket records in MongoDB so operators could reopen them.",
                "Built a service and returned JSON responses and might add API error handling."], format=format)
            bridge = result["full_stack_preparation"]["topics"]
            self.assertEqual(bridge["database/persistence"]["relationship"], "direct")
            self.assertEqual(bridge["security/authentication"]["relationship"], "direct")
            self.assertNotIn("authorization", bridge["security/authentication"]["evidence"])
            self.assertNotIn("security/authorization", bridge)
            self.assertEqual(result["contextual_topics"]["apis/json"]["relationship"], "direct")
            self.assertEqual(result["contextual_topics"]["apis/error-handling"]["relationship"], "unknown")
        for text in ("Could implement JWT authentication.", "Planned to implement JWT authentication.",
                     "Did not implement JWT authentication.", "Copied a tutorial and implemented JWT authentication."):
            self.assertNotIn("security/authentication", projected(["Projects", "Beacon | GitHub", text])["full_stack_preparation"]["topics"])
    def test_candidate_evidence_does_not_follow_portfolio_selection(self):
        scopes = [
            ["Station Ledger | GitHub", "Built a full-stack dispatch application using MERN.",
             "Implemented JWT sign-in for dispatcher accounts."],
            ["Field Dispatch | GitHub", "Built a mobile application using React Native.",
             "Integrated a Node.js REST API with MongoDB to store shipment records."],
        ]
        for groups in (scopes, scopes[::-1]):
            for format in ("pdf", "docx"):
                with self.subTest(order=groups[0][0], format=format):
                    result = projected(["PROJECTS", *groups[0], *groups[1]], format=format)
                    bridge = result["full_stack_preparation"]
                    self.assertEqual(len(bridge["projects"]), 1)
                    tools = bridge["projects"][0]["tools"]
                    self.assertEqual({tool: tools.get(tool) for tool in ("mongodb", "express", "react", "node.js")},
                                     {"mongodb": 1, "express": 1, "react": 1, "node.js": 1})
                    topics = bridge["topics"]
                    self.assertEqual(topics["database/persistence"]["relationship"], "direct")
                    self.assertEqual(result["contextual_topics"]["apis/http"]["relationship"], "direct")
                    self.assertEqual(topics["security/authentication"]["relationship"], "direct")
                    self.assertNotEqual(topics["database/persistence"]["evidence_ids"], topics["security/authentication"]["evidence_ids"])
                    self.assertNotIn("security/authorization", topics)
                    self.assertNotIn("security/password-handling", topics)
                    self.assertNotIn("integration/client-api", topics)

    def test_storage_paraphrases_keep_credit_and_inventory_does_not(self):
        variants = (
            "Persisted order records using MongoDB.",
            "Saved invoice records in MongoDB.",
            "Integrated an HTTP API with MongoDB for storing payment records.",
        )
        for name, text in zip(("Auster", "Station Seven", "Copper Dune"), variants):
            with self.subTest(name=name):
                result = projected(["PROJECTS", name + " | GitHub", text])
                self.assertEqual(result["full_stack_preparation"]["topics"]["database/persistence"]["relationship"], "direct")
        for text in ("Skills: MongoDB, MongoDB", "Planned to persist records in MongoDB.",
                     "Did not store records in MongoDB.", "Followed a MongoDB tutorial on storing records.",
                     "Integrated an analytics service for records read from MongoDB.",
                     "Built a ticketing API. MongoDB was listed as a potential replacement."):
            with self.subTest(text=text):
                result = projected(["PROJECTS", "Auster | GitHub", text])
                self.assertNotIn("database/persistence", result["full_stack_preparation"]["topics"])

    def test_advanced_gaps_keep_their_stronger_evidence_thresholds(self):
        cases = (
            ("backend", "apis/error-handling", "Integrated REST endpoints for customer orders."),
            ("frontend", "responsive/keyboard-navigation", "Built a responsive React application for booking rooms."),
            ("ai-ml:ml", "evaluation/cross-validation", "Trained a model using labeled historical purchases."),
            ("ai-ml:rag", "retrieval/vector-search", "Integrated LangChain with external web search."),
            ("cloud-devops", "cicd/ci-cd", "Deployed an application using Docker."),
        )
        for role, topic, text in cases:
            with self.subTest(role=role):
                self.assertEqual(assessed(role, "Projects", "Cove | GitHub", text)[topic], "unknown")

    def test_skill_order_repetition_and_unrelated_work_do_not_promote_sql(self):
        for skills in ("SQL, MySQL", "MySQL, SQL, SQL"):
            with self.subTest(skills=skills):
                result = assessed("data-engineer", "Skills: " + skills, "Projects", "Cape | GitHub",
                                  "Organized a volunteer cleanup for the library.")
                self.assertEqual(result["sql/join"], "unknown")
