import unittest
from pathlib import Path

from app import placement_intelligence_phase_f as phase


def item(company="A", skill="Java", strength="required", group=None):
    return {"company_key": company, "normalized_skill": skill, "strength": strength,
            "alternative_group_id": group, "use": "competency", "role_ref": "role-1",
            "skill_interpretation_status": "provisional", "countable_standalone": not group}


@unittest.skipUnless((Path(__file__).resolve().parents[1] / "outputs/placement_cohort_selection/selection-manifest-v1.json").is_file(),
                     "Authorized Phase D/E inputs are not installed")
class PhaseFTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = Path(__file__).resolve().parents[1]
        cls.docs, cls.inputs = phase.context(cls.base)

    def test_distinct_company_and_strength(self):
        rows = [item(), item(), item("B"), item(strength="mentioned"), item(strength="preferred")]
        self.assertEqual(phase.company_counts(rows), {
            ("Java", "required"): {"A", "B"}, ("Java", "mentioned"): {"A"},
            ("Java", "preferred"): {"A"}})

    def test_alternative_is_one_slot(self):
        rows = [item(group="one"), item(skill="Kotlin", group="one")]
        groups, appearances = phase.alternative_counts(rows)
        self.assertEqual(set(groups), {(("Java", "Kotlin"), "required")})
        self.assertEqual(set(appearances), {("Java", "required"), ("Kotlin", "required")})
        self.assertFalse(phase.company_counts(rows))

    def test_similar_titles_different_duties(self):
        title = "Backend / DevOps Engineer"
        self.assertEqual(phase.classify(title, [{"quote": "Develop API endpoints"}])[1], "backend")
        self.assertEqual(phase.classify(title, [{"quote": "Deploy Kubernetes workloads"}])[1], "devops")
        self.assertIsNone(phase.classify(title, [])[1])

    def test_strict_majority_and_small_denominator(self):
        self.assertFalse(phase.ratio(5, 10)["common"])
        self.assertTrue(phase.ratio(6, 10)["common"])
        self.assertIsNone(phase.ratio(2, 2)["percentage"])

    def test_partial_and_unresolved_excluded(self):
        roles = [{"status": "assigned", "company_key": k, "extraction_completeness": "completed",
                  "usable_strengths": ["required"]} for k in ("A", "B", "C")]
        roles += [{**roles[0], "company_key": "D", "extraction_completeness": "partial"},
                  {**roles[0], "company_key": "E", "usable_strengths": []}]
        result = phase.family_comparison(roles, "required", {"A", "B", "D", "E"})
        self.assertEqual((result["numerator"], result["denominator"]), (2, 3))

    def test_quote_and_locator_exactness(self):
        self.assertEqual(phase.evidence(["A or B"], [{"line": 1, "quote": "A or B"}])[0]["quote"], "A or B")
        with self.assertRaises(ValueError):
            phase.evidence(["A or B"], [{"line": 1, "quote": "A and B"}])

    def test_cohort_membership_titles_evidence_and_determinism(self):
        before = phase.fingerprints(self.inputs)
        first = phase.reports(self.docs, True)
        docs, inputs = phase.context(self.base)
        self.assertEqual(phase.encode(first), phase.encode(phase.reports(docs, True)))
        self.assertEqual(before, phase.fingerprints(inputs))
        members = first["role-family-membership"]["members"]
        self.assertEqual(len(set((r["notice_id"], r["role_ref"]) for r in members)), len(members))
        original = [(r["notice_id"], role["original_title"] if isinstance(role, dict) else role[0])
                    for r, a, _, _ in docs for role in a["roles"]]
        self.assertEqual(original, [(r["notice_id"], r["original_title"]) for r in members])
        sources = {r["notice_id"]: (r["source_sha256"], lines) for r, _, lines, _ in docs}
        for row in first["company-skill-evidence"]["observations"]:
            sha, lines = sources[row["notice_id"]]
            self.assertEqual(sha, row["source_sha256"])
            for citation in row["citations"]:
                self.assertEqual(citation, phase.quote(lines, citation["start_line"], citation["end_line"]))
