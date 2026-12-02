import json
import unittest
from pathlib import Path

from pydantic import ValidationError

from app.resume_parser import Resume


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "resume_optional_collections.json"


class ResumeOptionalCollectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    def test_null_empty_collection_fields_normalize_to_empty_lists(self):
        resume = Resume.model_validate(self.fixtures["null_collections"])

        self.assertEqual(resume.experiences, [])
        self.assertEqual(resume.projects, [])
        self.assertEqual(resume.certifications, [])
        self.assertIsNone(resume.skills)
        self.assertIsNone(resume.education)

    def test_omitted_collection_fields_default_to_empty_lists(self):
        resume = Resume.model_validate(self.fixtures["omitted_collections"])

        self.assertEqual(resume.experiences, [])
        self.assertEqual(resume.projects, [])
        self.assertEqual(resume.certifications, [])
        self.assertIsNone(resume.skills)
        self.assertIsNone(resume.education)

    def test_valid_nonempty_collections_are_preserved(self):
        resume = Resume.model_validate(self.fixtures["nonempty_collections"])

        self.assertEqual(resume.skills, ["Python"])
        self.assertEqual(resume.experiences[0].company, "Example Co")
        self.assertEqual(resume.experiences[0].skills_used, [])
        self.assertEqual(resume.education, ["BSc Computer Science"])
        self.assertEqual(resume.projects, ["Resume screening tool"])
        self.assertEqual(resume.certifications, ["Cloud Fundamentals"])

    def test_invalid_collection_types_still_fail_validation(self):
        for fixture_name in (
            "invalid_certifications_type",
            "invalid_experiences_type",
            "invalid_nested_skills_type",
        ):
            with self.subTest(fixture=fixture_name):
                with self.assertRaises(ValidationError):
                    Resume.model_validate(self.fixtures[fixture_name])


if __name__ == "__main__":
    unittest.main()
