import json
import unittest
from pathlib import Path

from pydantic import ValidationError

from app.comparison_result import MatchDetails, parse_match_result


FIXTURE_DIRECTORY = Path(__file__).resolve().parent / "fixtures"


def load_fixture(name):
    return json.loads((FIXTURE_DIRECTORY / name).read_text(encoding="utf-8"))


class ComparisonResultTests(unittest.TestCase):
    def test_canonical_fixture_validates(self):
        result = parse_match_result(
            json.dumps(load_fixture("comparison_result_canonical.json"))
        )

        self.assertEqual(result.details.candidate_name, "Jordan Example")
        self.assertEqual(result.details.final_verdict, "Strong match")
        self.assertEqual(result.score, 87.5)

    def test_alias_fixture_normalizes_to_canonical_fields(self):
        result = parse_match_result(
            json.dumps(load_fixture("comparison_result_aliases.json"))
        )

        self.assertEqual(result.details.candidate_name, "Taylor Example")
        self.assertEqual(
            result.details.final_verdict,
            "Potential match; experience is unclear",
        )
        self.assertEqual(result.details.overall_match_percentage, 62)
        self.assertIsNone(result.details.experience_requirement_met)
        self.assertNotIn("name", result.details.model_dump())
        self.assertNotIn("verdict", result.details.model_dump())

    def test_score_must_be_between_zero_and_one_hundred(self):
        payload = load_fixture("comparison_result_canonical.json")

        for invalid_score in (-0.1, 100.1):
            with self.subTest(score=invalid_score):
                payload["score"] = invalid_score
                payload["details"]["overall_match_percentage"] = invalid_score
                with self.assertRaises(ValidationError):
                    parse_match_result(json.dumps(payload))

    def test_missing_required_detail_is_rejected(self):
        payload = load_fixture("comparison_result_canonical.json")
        del payload["details"]["matching_skills"]

        with self.assertRaises(ValidationError):
            parse_match_result(json.dumps(payload))

    def test_unknown_experience_status_is_explicit_null(self):
        details = MatchDetails.model_validate(
            load_fixture("comparison_result_aliases.json")["details"]
            | {"overall_match_percentage": 62}
        )

        self.assertIsNone(details.experience_requirement_met)

    def test_conflicting_alias_values_are_rejected(self):
        payload = load_fixture("comparison_result_canonical.json")
        payload["details"]["name"] = "A different candidate"

        with self.assertRaises(ValidationError):
            parse_match_result(json.dumps(payload))

    def test_outer_score_must_match_detail_percentage(self):
        payload = load_fixture("comparison_result_canonical.json")
        payload["score"] = 86

        with self.assertRaises(ValidationError):
            parse_match_result(json.dumps(payload))

    def test_missing_outer_score_is_rejected(self):
        payload = load_fixture("comparison_result_canonical.json")
        del payload["score"]

        with self.assertRaises(ValidationError):
            parse_match_result(json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
