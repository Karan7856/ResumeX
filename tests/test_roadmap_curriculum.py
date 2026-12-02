import unittest
from app.profile_matching import DEFINITIONS, WEIGHTS, score_text
from app.roadmap_curriculum import curriculum


class CurriculumTests(unittest.TestCase):
    def test_each_role_and_all_competencies(self):
        self.assertEqual(len(DEFINITIONS), 17)
        for role, definitions in DEFINITIONS.items():
            with self.subTest(role=role):
                stages = curriculum(role, definitions)
                self.assertTrue(6 <= len(stages) <= 10)
                self.assertEqual({s["criterion_id"] for s in stages if s["criterion_id"]}, set(WEIGHTS[role]))
                example = "\n".join("I tested " + skill["options"][0] + " on sample records."
                                    for stage in stages for skill in stage["skills"])
                for text, expected in [(example, "applied"), ("unrelated activity", "missing")]:
                    result = score_text(role, text)
                    self.assertEqual(result["score"], sum(c["points"] for c in result["criteria"]))
                    for stage in result["roadmap"]:
                        for skill in stage["skills"]:
                            self.assertEqual(skill["status"], expected, skill)

    def test_partial_and_alternative(self):
        r = score_text("frontend", "Built React screens for our school.\nSkills: props")
        skills = next(s["skills"] for s in r["roadmap"] if s["id"] == "frameworks")
        self.assertEqual([s["status"] for s in skills], ["applied","missing","listed"])

    def test_unscored_supplement(self):
        r = score_text("ai-ml:agents", "Built RAG over handbooks for students.")
        self.assertEqual(r["score"], 0)
        stage = next(s for s in r["roadmap"] if s["id"] == "rag")
        self.assertIsNone(stage["criterion_id"])
        self.assertEqual(stage["skills"][0]["status"], "applied")

    def test_agent_core_sequence_does_not_require_retrieval_specialization(self):
        stages = curriculum("ai-ml:agents", DEFINITIONS["ai-ml:agents"])
        self.assertEqual([stage["id"] for stage in stages],
                         ["apis", "llm", "tools", "rag", "workflow", "state", "eval", "deployment"])
        by_id = {stage["id"]: stage for stage in stages}
        self.assertEqual(by_id["rag"]["priority"], "Recommended")
        self.assertEqual(by_id["deployment"]["prerequisites"], ["eval"])
        self.assertEqual(by_id["eval"]["prerequisites"], ["state"])
        for stage in stages:
            if stage["priority"] == "Essential":
                self.assertTrue(all(by_id[key]["priority"] == "Essential" for key in stage["prerequisites"]))
        self.assertIsNone(by_id["deployment"]["criterion_id"])
        self.assertIsNone(by_id["rag"]["criterion_id"])

    def test_release_and_classifier_foundations_are_core_learning_only(self):
        for role, stage, dependent in [
            ("ai-ml:nlp", "evaluation", "adaptation"),
            ("ai-ml:mlops", "cicd", "delivery"),
        ]:
            with self.subTest(role=role):
                by_id = {item["id"]: item for item in curriculum(role, DEFINITIONS[role])}
                self.assertEqual(by_id[stage]["priority"], "Essential")
                self.assertEqual(by_id[stage]["source"], "Learning prerequisite")
                self.assertIsNone(by_id[stage]["criterion_id"])
                self.assertIn(stage, by_id[dependent]["prerequisites"])
                self.assertLess(by_id[stage]["number"], by_id[dependent]["number"])
