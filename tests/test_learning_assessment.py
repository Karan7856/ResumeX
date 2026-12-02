import unittest

from app.profile_matching import DEFINITIONS, score_text


REFERENCE = """Skills: Python, Pandas, NumPy, EDA and MySQL.
Preprocessed 4,000+ loan records.
Built an interactive Power BI dashboard for Lending Club covering 38K+ loan records, with DAX and data modeling.
Tracked KPI metrics and analyzed regional and temporal trends to communicate business insights."""


RECENT_ANALYST = """Performed data cleaning and exploratory data analysis using Pandas and NumPy on retail transactions.
Created visualizations for a retail analysis project.
Analyzed sales trends across regions and over time."""


class LearningAssessmentTests(unittest.TestCase):
    def test_analyst_reference_preserves_score_and_advanced_sql_gaps(self):
        result = score_text("data-analyst", REFERENCE)
        self.assertEqual(result["score"], 62.5)
        self.assertEqual([row["status"] for row in result["criteria"]],
                         ["listed", "missing", "listed", "applied", "applied", "listed"])
        learning = result["learning"]
        self.assertEqual(learning["project"]["kind"], "dashboard")
        self.assertEqual(set(learning["diagnostics"]), {
            "cleaning/data-validation", "cleaning/missing-values", "cleaning/deduplication",
            "analysis/trend-analysis", "dashboards/dashboards", "dashboards/filters", "sql/sql",
        })

    def test_non_project_profiles_do_not_trigger_portfolio_reuse(self):
        for text in [
            "", "Built a community garden and watched a Power BI lecture.",
            "Skills: Power BI, interactive dashboard, DAX, Excel, SQL.",
            "Skills: Built an interactive Power BI dashboard.",
            "Planned to build an interactive Power BI dashboard.",
            "My teammate built an interactive Power BI dashboard.",
        ]:
            with self.subTest(text=text):
                learning = score_text("data-analyst", text)["learning"]
                self.assertFalse(learning["diagnostics"])
                self.assertIsNone(learning["project"])
                if text.startswith("Skills: Built"):
                    self.assertEqual(learning["listed_only"], ["dashboards/power-bi"])

    def test_mysql_mention_only_checks_sql_basics(self):
        diagnosis = score_text("data-analyst", "Skills: MySQL.")["learning"]
        self.assertEqual(set(diagnosis["diagnostics"]), {"sql/sql"})
        self.assertIsNone(diagnosis["project"])

    def test_practical_context_across_roles_is_bounded(self):
        for role, text, topic in [
            ("backend", "Built Spring Boot services for school registration.", "language/language"),
            ("ai-ml:ml", "Implemented sklearn pipelines for forecasts.", "python/python"),
            ("ai-ml:rag", "Built a RAG pipeline for handbook questions.", "rag/retrieval-augmented-generation"),
        ]:
            result = score_text(role, text)
            stage, _, skill = topic.partition("/")
            stage_topics = {item["id"]: item["status"] for item in next(
                item["skills"] for item in result["roadmap"] if item["id"] == stage)}
            if skill not in stage_topics:
                skill = next(iter(stage_topics))
            self.assertTrue(stage_topics[skill] == "applied" or stage + "/" + skill in result["learning"]["diagnostics"])

    def test_all_role_responses_include_learning_context_without_spurious_matches(self):
        for role in DEFINITIONS:
            with self.subTest(role=role):
                result = score_text(role, "Built a model railway for a community arts exhibit.")
                self.assertFalse(result["learning"]["diagnostics"])
                self.assertIsNone(result["learning"]["project"])


    def test_recent_analyst_project_checks_adjacent_competencies(self):
        result = score_text("data-analyst", RECENT_ANALYST)
        self.assertEqual(result["score"], 10)
        self.assertEqual(result["learning"]["project"]["kind"], "analysis")
        checks = result["learning"]["diagnostics"]
        self.assertTrue({"cleaning/data-validation", "cleaning/missing-values",
                         "cleaning/deduplication", "analysis/trend-analysis", "analysis/kpi"} <= checks.keys())
        self.assertFalse({"sql/join", "sql/group-by", "dashboards/power-bi"} & checks.keys())

    def test_parent_and_artifact_relationships_are_configured(self):
        from app.learning_assessment import PROJECT_RELATIONSHIPS

        self.assertEqual(set(PROJECT_RELATIONSHIPS), set(DEFINITIONS))
        for role, targets in PROJECT_RELATIONSHIPS.items():
            result = score_text(role, "")
            topics = {stage["id"] + "/" + skill["id"]
                      for stage in result["roadmap"] for skill in stage["skills"]}
            self.assertTrue(set(targets) <= topics, (role, set(targets) - topics))
        applied_cleaning = score_text("data-analyst", "Implemented data cleaning for retail transactions.")
        self.assertEqual(set(applied_cleaning["learning"]["diagnostics"]), {
            "cleaning/data-validation", "cleaning/missing-values", "cleaning/deduplication",
        })
