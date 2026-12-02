import json
import unittest
from types import SimpleNamespace

from app.resume_parser import (
    MODEL_NAME,
    final_score,
    parse_job_requirements,
    parse_resume,
)
from app.scoring import score_candidate


class FakeCompletions:
    def __init__(self, response_contents):
        self.response_contents = iter(response_contents)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        content = next(self.response_contents)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )


class LlmSettingsTests(unittest.TestCase):
    def test_extraction_and_qualitative_calls_use_temperature_zero(self):
        completions = FakeCompletions(
            [
                json.dumps(
                    {
                        "role": "Developer",
                        "required_skills": ["Python"],
                        "preferred_skills": [],
                        "minimum_experience": 2,
                        "education_requirements": [],
                        "responsibilities": [],
                    }
                ),
                json.dumps(
                    {
                        "name": "Casey Example",
                        "total_experience_years": 3,
                        "skills": ["Python"],
                        "experiences": [],
                        "education": None,
                        "projects": [],
                        "certifications": [],
                    }
                ),
                json.dumps(
                    {
                        "final_verdict": "Supported by the available evidence.",
                        "explanation": "Python and the stated experience are present.",
                    }
                ),
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(completions=completions)
        )

        job = parse_job_requirements("Python developer", client, MODEL_NAME)
        resume = parse_resume("Python experience", client, MODEL_NAME)
        score = score_candidate(job.model_dump(), resume.model_dump())
        result = final_score(job, resume, score, client, MODEL_NAME)

        self.assertEqual([request["temperature"] for request in completions.requests], [0, 0, 0])
        self.assertEqual(result.score, 100.0)
        self.assertEqual(result.details.matching_required_skills, ["Python"])
        self.assertEqual(result.details.skill_matches[0].resume_evidence, "Python")
        self.assertEqual(result.details.skill_matches[0].match_method, "exact")
        self.assertEqual(result.details.unconfirmed_required_skills, [])
        self.assertEqual(result.details.experience_requirement_met, True)
        qualitative_prompt = completions.requests[2]["messages"][0]["content"]
        self.assertIn("Matching required skills: ['Python']", qualitative_prompt)
        self.assertIn("deterministic evidence summary as authoritative", qualitative_prompt)
        self.assertNotIn("CANDIDATE RESUME:", qualitative_prompt)


if __name__ == "__main__":
    unittest.main()
