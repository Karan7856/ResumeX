"""Coverage and evidence safeguards for the Phase 2B-C shadow mapper."""
import csv
from pathlib import Path
from unittest import TestCase

from app.capability_reasoning import COMPOSED_DIRECT, DIRECT_REQUIREMENTS, RELATIONSHIP_REQUIREMENTS, TRANSFER_REQUIREMENTS
from app.competency_requirements import COMPETENCY_ALIASES, MANUAL_ASSESSMENT, REQUIREMENTS
from app.contextual_personalization import COMPETENCY_REQUIREMENTS, _curriculum, evaluate_contextual_candidate
from app.profile_matching import DEFINITIONS
from test_capability_reasoning import project, relationships
from test_contextual_extractor import mock_extractor


# One deliberately incomplete comparison for every evidence family.
FAMILY_CASES = (
    ("sql", "data-engineer", "sql/join",
     "Queried orders with a SQL JOIN between tables.", "Queried SQL records in a database.", "unknown"),
    ("api_reliability", "backend", "apis/error-handling",
     "Implemented error handling for the inventory API.", "Implemented REST endpoints for orders.", "unknown"),
    ("verification", "qa", "automation/selenium",
     "Automated browser tests using Playwright with assertions for the checkout flow.",
     "Used Playwright for browser navigation.", "unknown"),
    ("data_quality", "data-analyst", "cleaning/missing-values",
     "Imputed missing values in the customer dataset.", "Deduplicated records in the customer dataset.", "unknown"),
    ("data_pipeline", "data-engineer", "pipelines/etl",
     "Built an ETL pipeline that extracted data, transformed records and loaded the warehouse.",
     "Built an ingestion pipeline that extracted records from an API.", "unknown"),
    ("analysis", "data-analyst", "dashboards/filters",
     "Implemented filters in a Power BI dashboard.", "Built a dashboard for reporting sales KPIs.", "transferable"),
    ("infrastructure", "cloud-devops", "monitoring/alerts",
     "Configured alerts using an error-rate threshold for monitoring.", "Implemented logging for service errors.", "unknown"),
    ("version_release", "cloud-devops", "cicd/ci-cd",
     "Configured CI/CD to build a service, run tests, and deploy to staging.",
     "Deployed the service using Docker.", "unknown"),
    ("web_ui", "frontend", "frameworks/components",
     "Built reusable components for a React interface.", "Built a frontend app using React.", "transferable"),
    ("sales", "sales", "prospecting/lead-qualification",
     "Qualified prospects using criteria for budget and fit.",
     "Logged prospects in a HubSpot CRM account list.", "unknown"),
    ("llm_context", "ai-ml:applied-ai", "llm/prompt-design",
     "Wrote prompt templates for an LLM classification prototype.",
     "Integrated a language model API for customer support.", "transferable"),
    ("provenance", "ai-ml:rag", "rag/source-citations",
     "Generated cited answers linked to retrieved passages.",
     "Implemented vector search for retrieved passages.", "unknown"),
    ("agents", "ai-ml:agents", "state/checkpoints",
     "Implemented checkpoints so the agent resumed failed workflows.",
     "Built an assistant using LangGraph.", "unknown"),
    ("modeling", "ai-ml:voice", "evaluation/word-error-rate",
     "Computed word error rate against reference transcripts.",
     "Evaluated classifier accuracy on image predictions.", "unknown"),
)


class CompetencyExpansionTests(TestCase):
    def test_every_approved_instance_is_explicit_and_every_rule_has_a_valid_binding(self):
        approved = [key for role in DEFINITIONS for key in _curriculum(role)[1]]
        self.assertEqual(len(approved), 254)
        self.assertEqual(len(DEFINITIONS), 17)
        self.assertEqual(set(approved), COMPETENCY_REQUIREMENTS.keys() | MANUAL_ASSESSMENT.keys())
        self.assertFalse(COMPETENCY_REQUIREMENTS.keys() & MANUAL_ASSESSMENT.keys())
        self.assertEqual(len(COMPETENCY_ALIASES), sum(len(rule.topics) for rule in REQUIREMENTS))
        self.assertEqual(sum(key in COMPETENCY_REQUIREMENTS for key in approved), 247)
        self.assertEqual(sum(key in MANUAL_ASSESSMENT for key in approved), 7)
        direct = DIRECT_REQUIREMENTS.keys() | COMPOSED_DIRECT.keys() | {
            item.capability for item in RELATIONSHIP_REQUIREMENTS
        } | set(COMPETENCY_ALIASES.values())
        self.assertLessEqual(set(COMPETENCY_REQUIREMENTS.values()), direct | TRANSFER_REQUIREMENTS.keys())
        self.assertLessEqual({rule.transfer_from for rule in REQUIREMENTS if rule.transfer_from}, direct)
        path = Path(__file__).resolve().parents[1] / "docs/phase-2b-c-competency-inventory.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 254)
        inventory = {(row["role_id"], row["competency_id"]):
                     (row["mapping_status"], row["reusable_requirement"]) for row in rows}
        expected = {(role, key): ("mapped", COMPETENCY_REQUIREMENTS[key]) if key in COMPETENCY_REQUIREMENTS
                    else ("manual_assessment", "human_review")
                    for role in DEFINITIONS for key in _curriculum(role)[1]}
        self.assertEqual(inventory, expected)
        self.assertTrue(all(row["direct_conditions"] and row["transferable_conditions"]
                            and row["unsupported_inference_restrictions"] for row in rows))

    def test_each_family_has_direct_evidence_and_rejects_partial_or_unrelated_claims(self):
        self.assertEqual({case[0] for case in FAMILY_CASES}, {rule.family for rule in REQUIREMENTS})
        for family, role, key, positive, partial, expected in FAMILY_CASES:
            with self.subTest(family=family):
                valid = evaluate_contextual_candidate(role, project("Work sample | GitHub", positive))
                self.assertEqual(relationships(valid)[key], "direct")
                missing = evaluate_contextual_candidate(role, project("Work sample | GitHub", partial))
                self.assertEqual(relationships(missing)[key], expected)
                self.assertTrue(next(item for item in valid.assessment.competencies
                                     if item.competency_id == key).evidence)

    def test_planned_negated_listed_and_disconnected_facts_do_not_become_direct(self):
        blocks = project(
            "Skills: Selenium, Docker, SQL, Playwright",
            "PROJECTS",
            "Future checkout test | GitHub",
            "Planned to automate browser tests with Selenium and assertions.",
            "Worked on database design.",
            "Other project | GitHub",
            "Automated browser tests using Selenium with assertions for checkout.",
            "Did not use Selenium for automated tests.",
            "Runtime project | GitHub",
            "Deployed an application using Docker.",
            "Wrote SQL queries to retrieve inventory records.",
            "Separate project | GitHub",
            "Created an index for a book with headings and references.",
        )
        qa = relationships(evaluate_contextual_candidate("qa", blocks))
        self.assertEqual(qa["automation/selenium"], "unknown")
        cloud = relationships(evaluate_contextual_candidate("cloud-devops", blocks))
        self.assertEqual(cloud["containers/docker"], "direct")
        self.assertEqual(cloud["cicd/ci-cd"], "unknown")
        backend = relationships(evaluate_contextual_candidate("backend", blocks))
        self.assertEqual(backend["databases/sql"], "direct")
        self.assertEqual(backend["databases/indexing"], "unknown")

    def test_advanced_capabilities_require_distinct_proof_and_manual_topics_remain_unknown(self):
        blocks = project("Work sample | GitHub",
                         "Integrated LangChain with Gemini and external APIs.",
                         "Trained a model using PyTorch on a dataset of labeled images.",
                         "Negotiated a deal with the customer.")
        rag = relationships(evaluate_contextual_candidate("ai-ml:rag", blocks))
        self.assertEqual(rag["llm/llm-api"], "direct")
        self.assertEqual(rag["rag/retrieval-augmented-generation"], "unknown")
        ml = relationships(evaluate_contextual_candidate("ai-ml:ml", blocks))
        self.assertEqual(ml["training/model-training"], "direct")
        self.assertEqual(ml["evaluation/evaluation-metrics"], "unknown")
        sales = evaluate_contextual_candidate("sales", blocks)
        negotiation = next(item for item in sales.assessment.competencies if item.competency_id == "pitching/negotiation")
        self.assertEqual(negotiation.relationship, "unknown")
        self.assertEqual(negotiation.uncertainty, "manual_assessment_required")

    def test_another_tool_stack_keeps_the_same_requirements_and_provider_equivalence(self):
        for tool in ("Selenium", "Playwright", "Cypress"):
            with self.subTest(tool=tool):
                blocks = project(f"Browser checks | {tool} | GitHub",
                                 f"Automated browser tests with {tool} with assertions for the inventory flow.")
                local = evaluate_contextual_candidate("qa", blocks)
                self.assertEqual(relationships(local)["automation/selenium"], "direct")
                self.assertIsNotNone(local.project)
                mocked, client = mock_extractor(local.profile.model_dump_json())
                remote = evaluate_contextual_candidate("qa", blocks, mocked)
                self.assertEqual(remote.source, "contextual")
                self.assertEqual(remote.assessment, local.assessment)
                self.assertEqual(remote.project, local.project)
                client.chat.completions.create.assert_called_once()

    def test_similarly_named_capabilities_keep_their_own_requirements(self):
        blocks = project("Data workflow | GitHub",
                         "Configured retries for failed Airflow data jobs.",
                         "Evaluated a pretrained model on a labeled dataset.")
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "data-engineer", blocks))["orchestration/retries"], "direct")
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "ai-ml:agents", blocks))["state/retries"], "unknown")
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "ai-ml:ml", blocks))["training/model-training"], "unknown")

    def test_independent_assertions_cannot_supply_the_missing_action_or_context(self):
        blocks = project("Work sample | GitHub",
                         "Automated browser tests with assertions for checkout and listed Selenium.",
                         "Implemented error handling for a file reader and then deployed an API.")
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "qa", blocks))["automation/selenium"], "unknown")
        self.assertEqual(relationships(evaluate_contextual_candidate(
            "backend", blocks))["apis/error-handling"], "unknown")
