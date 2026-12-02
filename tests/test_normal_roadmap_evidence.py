from unittest import TestCase

from app.contextual_personalization import contextual_roadmap_learning
from test_analysis import make_docx


def learning(role, lines):
    return contextual_roadmap_learning(role, make_docx(lines), ".docx", {})


class NormalRoadmapEvidenceTests(TestCase):
    def test_nlp_outcomes_support_reuse_and_keep_advanced_gaps(self):
        result = learning("ai-ml:nlp", [
            "PROJECTS", "Comment moderation | GitHub",
            "Preprocessed textual data with word indexing and sequence padding.",
            "Developed a sentiment analysis model to categorize customer messages as positive or negative.",
            "Tested model predictions on custom sentences.",
        ])
        normal = result["normal_roadmap"]
        topics = normal["contextual_topics"]
        self.assertEqual(topics["text/tokenization"]["relationship"], "direct")
        self.assertEqual(topics["tasks/text-classification"]["relationship"], "direct")
        self.assertEqual(topics["evaluation/evaluation-metrics"]["relationship"], "transferable")
        self.assertEqual(normal["project"]["title"], "Comment moderation")
        self.assertIn("pretrained transformer", normal["project"]["upgrade_check"])
        for skill in ("adaptation/held-out-evaluation", "adaptation/fine-tuning",
                      "transformers/hugging-face", "transformers/attention", "tasks/labeled-data",
                      "evaluation/cross-validation"):
            self.assertNotIn(skill, topics)
            self.assertEqual(result["contextual_topics"][skill]["relationship"], "unknown")

    def test_nlp_rejects_exposure_plans_and_cross_project_evaluation(self):
        for lines in [
            ["SKILLS", "Tokenization, word indexing, text classification, Hugging Face."],
            ["CERTIFICATIONS", "Trained a sentiment classifier and tokenized customer messages."],
            ["PROJECTS", "Sentiment tutorial project | GitHub", "Trained a sentiment classifier."],
            ["PROJECTS", "Sentiment tool (planned) | GitHub", "Trained a sentiment classifier."],
            ["PROJECTS", "Sentiment tool | GitHub", "Did not train a sentiment classifier.",
             "Planned to tokenize customer messages."],
            ["PROJECTS", "Community garden | GitHub", "Built a community garden and listed text classification."],
        ]:
            with self.subTest(lines=lines):
                self.assertNotIn("normal_roadmap", learning("ai-ml:nlp", lines))
        result = learning("ai-ml:nlp", [
            "PROJECTS", "Bike forecasting | GitHub", "Evaluated model predictions on local bike traffic.",
            "Comment moderation | GitHub",
            "Developed a sentiment analysis model to classify customer messages as positive or negative.",
        ])
        self.assertNotIn("evaluation/evaluation-metrics", result["normal_roadmap"]["contextual_topics"])

    def test_full_stack_signals_stay_with_the_validated_project(self):
        result = learning("full-stack", [
            "PROJECTS", "Inventory portal | GitHub",
            "Integrated REST APIs with PostgreSQL and interactive React dashboards.",
            "Handled structured responses from the inventory service.",
            "Deployed the application using Docker.",
            "Local demo | GitHub", "Built a React dashboard for inventory.",
            "Tech stack: React, PostgreSQL, FastAPI, Docker",
        ])
        projects = result["full_stack_preparation"]["projects"]
        scoped = result["normal_roadmap"]["project_topics"]
        self.assertEqual(set(scoped), {projects[0]["sourceId"]})
        evidence = scoped[projects[0]["sourceId"]]
        self.assertEqual(set(evidence), {"integration/client-api", "frontend/component-state",
                                         "database/persistence", "apis/json", "deploy/release"})
        self.assertTrue(all(item["relationship"] == "transferable" for item in evidence.values()))

    def test_analyst_transfer_keeps_specific_data_and_sql_gaps(self):
        result = learning("data-analyst", [
            "PROJECTS", "Loan reporting | GitHub",
            "Designed an interactive Power BI dashboard and tracked loan KPIs.",
            "Compared risk across customer segments.",
            "Loan forecasting | GitHub",
            "Preprocessed data using feature engineering, encoding and exploratory data analysis.",
            "SKILLS", "MySQL, Excel, pivot tables",
        ])
        topics = result["normal_roadmap"]["contextual_topics"]
        self.assertEqual(set(topics), {"analysis/trend-analysis", "cleaning/data-validation"})
        self.assertTrue(all(item["relationship"] == "transferable" for item in topics.values()))
