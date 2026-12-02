"""Shared Phase 2B-F corrections, using sanitized structures only."""
from unittest import TestCase

from app.contextual_personalization import evaluate_contextual_candidate
from app.resume_source import _blocks
from test_capability_reasoning import project, relationships


def pdf_lines(*lines):
    return _blocks((line, 1, None, 1) for line in lines)


class ContextualCorrectionTests(TestCase):
    def test_inline_full_stack_app_supports_reuse_without_establishing_advanced_skills(self):
        result = evaluate_contextual_candidate("full-stack", project(
            "Catalog tool | GitHub", "Developed a React and Express app to publish catalog entries.",
            "Generated SQL schema exports for download."))
        topics = {topic.competency_id: topic for topic in result.assessment.competencies}
        self.assertEqual(topics["frontend/react"].relationship, "direct")
        self.assertEqual(topics["backend/fastapi"].technology, "express")
        self.assertEqual(topics["web/javascript"].relationship, "transferable")
        self.assertIsNone(topics["web/javascript"].technology)
        for key in ("database/sql", "frontend/component-state", "apis/error-handling"):
            self.assertEqual(topics[key].relationship, "unknown")
        self.assertIsNotNone(result.project)

    def test_wrapped_technology_and_multiline_stack_keep_their_own_entry(self):
        blocks = pdf_lines(
            "PROJECTS", "Stock portal | GitHub", "• Built a full-stack application using React and",
            "Express for inventory.", "• Tech Stack: React,",
            "MongoDB, Docker Compose", "Order portal | GitHub",
            "• Built an application using Python.",
        )
        result = evaluate_contextual_candidate("full-stack", blocks)
        first, second = result.profile.projects
        self.assertEqual({tool.name for tool in first.technologies}, {"React", "Express", "MongoDB", "Docker Compose"})
        self.assertEqual({tool.name for tool in second.technologies}, {"Python"})
        self.assertEqual(relationships(result)["backend/fastapi"], "direct")
        self.assertEqual(relationships(result)["web/javascript"], "transferable")
        self.assertNotIn("JavaScript", {tool.name for tool in first.technologies})

    def test_dated_work_heading_and_training_boundary_do_not_merge(self):
        blocks = pdf_lines(
            "WORK EXPERIENCE", "Log processing service", "Example Employer May 2025",
            "• Built a data pipeline for application metrics.", "• Tech Stack: Python, Airflow",
            "TRAININGS", "Training lab | Certificate", "• Planned to add Kafka and run automated deployment.",
        )
        result = evaluate_contextual_candidate("data-engineer", blocks)
        self.assertEqual({tool.name for tool in result.profile.work_experience[0].technologies}, {"Python", "Airflow"})
        self.assertFalse(result.profile.training[0].demonstrated_capabilities)
        self.assertEqual(relationships(result)["python/python"], "transferable")

    def test_explicit_rag_behaviors_can_be_corroborated_but_remain_scoped(self):
        positive = project("Document application | GitHub",
                           "Implemented a RAG system across user documents.",
                           "Constructed a semantic retrieval pipeline using document chunking, embeddings and vector search to retrieve context for queries.",
                           "Enabled source-grounded responses with inline citations that quote source text and page references.")
        result = relationships(evaluate_contextual_candidate("ai-ml:rag", positive))
        for key in ("rag/retrieval-augmented-generation", "rag/source-citations",
                    "retrieval/vector-search", "ingestion/document-chunking", "retrieval/embeddings"):
            self.assertEqual(result[key], "direct", key)
        for extra in ("Notes on citations | GitHub", "Did not implement vector retrieval in this project."):
            blocks = project("Document application | GitHub",
                             "Implemented a RAG system across user documents.",
                             "Constructed vector search to retrieve context for queries.", extra,
                             "Enabled source-grounded responses with inline citations.")
            self.assertEqual(relationships(evaluate_contextual_candidate(
                "ai-ml:rag", blocks))["rag/retrieval-augmented-generation"], "unknown")

    def test_implemented_artifact_phrasing_and_project_reuse(self):
        result = evaluate_contextual_candidate("ai-ml:ml", project(
            "Reporting frontend | GitHub", "Implemented a React web application.",
            "Text classification service | GitHub",
            "Built a classifier trained on labeled messages.",
            "Engineered a TF-IDF pipeline to produce numerical features for classification.",
            "Developed a backend to serve prediction requests.",
            "Deployed a web app that returns model predictions.",
        ))
        for key in ("training/model-training", "features/feature-engineering", "delivery/model-serving", "delivery/model-deployment"):
            self.assertEqual(relationships(result)[key], "direct", key)
        self.assertEqual(result.project.source.block_id, "b4")
        self.assertIn("features/data-leakage", result.project.extension_topics)
        self.assertNotIn("delivery/model-serving", result.project.extension_topics)

    def test_api_use_does_not_create_an_error_handling_assessment(self):
        result = evaluate_contextual_candidate("ai-ml:applied-ai", project(
            "Report tool | GitHub", "Leveraged Gemini API to generate summary questions.",
            "Implemented REST endpoints to serve reports.",
        ))
        self.assertEqual(relationships(result)["llm/llm-api"], "direct")
        self.assertEqual(relationships(result)["apis/error-handling"], "unknown")
        self.assertEqual(relationships(result)["integration/response-validation"], "unknown")

    def test_generated_output_is_distinct_from_a_technology_used_in_the_project(self):
        blocks = project("Design tool | GitHub", "Implemented SQL schema export.",
                         "Query tool | GitHub", "Wrote SQL queries to retrieve order records.")
        result = evaluate_contextual_candidate("data-engineer", blocks)
        first, second = result.profile.projects
        self.assertNotIn("SQL", {tool.name for tool in first.technologies})
        self.assertIn("SQL", {tool.name for tool in second.technologies})
        self.assertEqual(relationships(result)["sql/sql"], "direct")
