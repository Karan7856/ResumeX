"""Sanitized cross-block evidence regressions for the shadow assessment."""
from unittest import TestCase

from app.candidate_profile import EvidenceRef, TechnologyAssociation
from app.contextual_personalization import evaluate_contextual_candidate
from app.resume_source import _blocks, extract_source_blocks
from test_analysis import make_docx
from test_contextual_extractor import mock_extractor


def project(*lines):
    return extract_source_blocks(make_docx(["PROJECTS", *lines]), ".docx")


def relationships(evaluation):
    return {item.competency_id: item.relationship for item in evaluation.assessment.competencies}


class CapabilityReasoningTests(TestCase):
    def test_programming_uses_implemented_work_and_configured_language_alternatives(self):
        for language, framework in (("Python", "FastAPI"), ("Java", "Spring Boot"), ("JavaScript", "Express")):
            with self.subTest(language=language):
                blocks = project(f"Stock tracker | {language}, {framework} | GitHub",
                                 "Designed an inventory workflow.",
                                 "Implemented backend endpoints and stored inventory updates.")
                backend = evaluate_contextual_candidate("backend", blocks)
                self.assertEqual(relationships(backend)["language/python"], "transferable")
                self.assertEqual(relationships(backend)["language/exception-handling"], "transferable")
                full_stack = evaluate_contextual_candidate("full-stack", blocks)
                self.assertEqual(relationships(full_stack)["backend/fastapi"], "transferable")
                self.assertEqual(full_stack.project.source.block_id, "b2")
                rag = relationships(evaluate_contextual_candidate("ai-ml:rag", blocks))
                self.assertEqual(rag["python/functions"], "transferable" if language == "Python" else "unknown")

    def test_model_api_cross_block_and_inline_proof_do_not_shortcut_rag_or_validation(self):
        for provider in ("Gemini", "Groq", "Anthropic"):
            with self.subTest(provider=provider):
                blocks = project(f"Market assistant | {provider}, LangChain | GitHub",
                                 "Designed a financial research workflow.",
                                 f"Integrated LangChain with {provider} and external search services.",
                                 "Implemented JSON fallback storage for failed database writes.")
                result = evaluate_contextual_candidate("ai-ml:rag", blocks)
                topics = relationships(result)
                self.assertEqual(topics["llm/llm-api"], "direct")
                self.assertEqual(topics["rag/retrieval-augmented-generation"], "unknown")
                self.assertEqual(topics["retrieval/vector-search"], "unknown")
                self.assertEqual(result.project.capability, "model_api")
                self.assertEqual(relationships(evaluate_contextual_candidate(
                    "ai-ml:applied-ai", blocks))["integration/response-validation"], "unknown")
        blocks = project("Research assistant | Groq | GitHub", "Designed a question workflow.",
                         "Integrated a language model to generate research summaries.")
        result = evaluate_contextual_candidate("ai-ml:rag", blocks)
        api = next(item for item in result.assessment.competencies if item.competency_id == "llm/llm-api")
        self.assertEqual(api.relationship, "direct")
        self.assertEqual({ref.block_id for ref in api.evidence}, {"b2", "b3", "b4"})

    def test_unrelated_listed_planned_negated_and_unknown_tools_do_not_create_practical_proof(self):
        blocks = project("Reporting tool | Python, Gemini | GitHub",
                         "Designed a reporting workflow.",
                         "Did not use Python or Gemini.",
                         "Separate project | Docker, NovelStack | GitHub",
                         "Implemented a backend service and used an external search API.",
                         "Planned to deploy the service with Docker.")
        rag = relationships(evaluate_contextual_candidate("ai-ml:rag", blocks))
        self.assertNotEqual(rag["python/python"], "transferable")
        self.assertEqual(rag["python/functions"], "unknown")
        self.assertEqual(rag["llm/llm-api"], "unknown")
        self.assertEqual(rag["rag/retrieval-augmented-generation"], "unknown")
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "cloud-devops", blocks))["containers/docker"], "mentioned")
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "full-stack", blocks))["backend/fastapi"], "unknown")

    def test_pdf_wrapped_deployment_uses_the_original_fragment_and_respects_boundaries(self):
        lines = ["PROJECTS", "Stock tracker | Python | GitHub",
                 "Implemented backend endpoints for",
                 "inventory records and containerized the service using Docker for deployment."]
        blocks = _blocks((line, 1, None, 1) for line in lines)
        result = evaluate_contextual_candidate("cloud-devops", blocks)
        docker = next(item for item in result.assessment.competencies if item.competency_id == "containers/docker")
        self.assertEqual(docker.relationship, "direct")
        self.assertTrue(any(ref.block_id == "b4" for ref in docker.evidence))
        broken = _blocks((line, 2 if index == 3 else 1, None, 2 if index == 3 else 1)
                         for index, line in enumerate(lines))
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "cloud-devops", broken))["containers/docker"], "mentioned")
        packaged = project("Stock tracker | Docker | GitHub", "Containerized the application for local tests.")
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "cloud-devops", packaged))["containers/docker"], "mentioned")

    def test_pdf_embedding_layers_and_model_metrics_are_transferable_only_to_related_topics(self):
        blocks = _blocks((line, 1, None, 1) for line in (
            "PROJECTS", "Review classifier | Python | GitHub",
            "\uf0b7 Trained a classifier with",
            "embedding layers.",
            "\uf0b7 Evaluated classifier accuracy using cross-validation.",
            "\uf0b7 Trained models using a linear baseline, decision trees, a nearest-neighbor classifier, and a random forest, then measured classification accuracy.",
        ))
        rag = evaluate_contextual_candidate("ai-ml:rag", blocks)
        self.assertEqual(relationships(rag)["retrieval/embeddings"], "transferable")
        self.assertEqual(relationships(rag)["eval/retrieval-relevance"], "unknown")
        self.assertEqual(relationships(rag)["eval/groundedness"], "unknown")
        applied = evaluate_contextual_candidate("ai-ml:applied-ai", blocks)
        self.assertEqual(relationships(applied)["evaluation/output-quality"], "transferable")
        ml = evaluate_contextual_candidate("ai-ml:ml", blocks)
        self.assertEqual(relationships(ml)["evaluation/evaluation-metrics"], "direct")

    def test_local_and_mocked_provider_with_identical_facts_produce_identical_conclusions(self):
        blocks = project("Market assistant | Python, Groq | GitHub",
                         "Designed a financial workflow.",
                         "Implemented a reporting service.",
                         "Integrated a language model to generate summaries.")
        local = evaluate_contextual_candidate("ai-ml:rag", blocks)
        extractor, client = mock_extractor(local.profile.model_dump_json())
        remote = evaluate_contextual_candidate("ai-ml:rag", blocks, extractor)
        self.assertEqual(remote.source, "contextual")
        self.assertEqual(remote.assessment, local.assessment)
        self.assertEqual(remote.project, local.project)
        client.chat.completions.create.assert_called_once()

    def test_provider_must_have_relevant_evidence_even_if_unfamiliar_tool_is_grounded(self):
        blocks = project("Market assistant | GitHub", "Integrated NovelModel with an external search service.")
        local = evaluate_contextual_candidate("ai-ml:rag", blocks)
        entry = local.profile.projects[0]
        ref = entry.activities[0].evidence
        unfamiliar = TechnologyAssociation(name="NovelModel", evidence=EvidenceRef(block_id=ref.block_id,
            excerpt="NovelModel"), activity=ref, relationship="inline")
        profile = local.profile.model_copy(update={"projects": (entry.model_copy(update={"technologies": (unfamiliar,)}),)})
        extractor, _ = mock_extractor(profile.model_dump_json())
        result = evaluate_contextual_candidate("ai-ml:rag", blocks, extractor)
        self.assertEqual(result.source, "contextual")
        self.assertEqual(relationships(result)["llm/llm-api"], "unknown")
        self.assertEqual(relationships(result)["rag/retrieval-augmented-generation"], "unknown")

    def test_inline_model_api_evidence_can_identify_a_project_without_a_stack_heading(self):
        blocks = project("Integrated Gemini with a research application and generated summaries.")
        result = evaluate_contextual_candidate("ai-ml:rag", blocks)
        self.assertEqual(relationships(result)["llm/llm-api"], "direct")
        self.assertIsNotNone(result.project)

    def test_rag_bridge_must_specify_vector_origin_and_share_the_project(self):
        for separate, vector_origin in ((False, False), (True, True), (False, True)):
            with self.subTest(separate=separate, vector_origin=vector_origin):
                scoped = ["Handbook search | GitHub", "Queried a vector index for relevant passages."]
                if separate:
                    scoped.append("Independent question answerer | GitHub")
                origin = "vector-retrieved passages" if vector_origin else "retrieved passages"
                scoped.append(f"Built the answer generator and fed {origin} into the language model.")
                result = evaluate_contextual_candidate("ai-ml:rag", project(*scoped))
                expected = "direct" if not separate and vector_origin else "unknown"
                self.assertEqual(relationships(result)["rag/retrieval-augmented-generation"], expected)
