import unittest

from app.profile_matching import DEFINITIONS, rubric, score_text


class ProfileMatchingTests(unittest.TestCase):
    def test_each_role_has_a_complete_scorecard(self):
        self.assertEqual(len(DEFINITIONS), 17)
        for role_id in DEFINITIONS:
            with self.subTest(role_id=role_id):
                self.assertEqual(sum(c["weight"] for c in rubric(role_id)), 100)
                self.assertEqual(score_text(role_id, "unrelated material")["score"], 0)

    def test_application_earns_more_than_a_repeated_mention(self):
        self.assertEqual(score_text("data-analyst", "SQL, SQL")["score"], 12.5)
        result = score_text("data-analyst", "SQL\nQueried customer records using SQL for the operations team.")
        self.assertEqual(result["score"], 25)
        self.assertEqual(result["criteria"][0]["status"], "applied")

    def test_negation_and_generic_words(self):
        result = score_text("cloud-devops", "No experience in AWS. Monitored student attendance daily.")
        self.assertEqual(result["score"], 0)


    def test_inline_skill_list_does_not_inherit_unrelated_action(self):
        result = score_text("data-analyst", "Built a website, skills: SQL.")
        self.assertEqual(result["score"], 12.5)

    def test_negated_action_preserves_positive_evidence(self):
        result = score_text("data-engineer", "Built data pipelines and I have no experience with Snowflake.")
        self.assertEqual(result["score"], 25)
        self.assertEqual(score_text("data-engineer", "Never built data pipelines.")["score"], 0)
