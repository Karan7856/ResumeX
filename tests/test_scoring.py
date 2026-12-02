import unittest

from app.resume_parser import Experience, JobD, Resume
from app.scoring import experience_requirement_status, score_candidate


class ScoringTests(unittest.TestCase):
    def test_pydantic_resume_evidence_includes_nested_experience_skills(self):
        job = JobD(
            role="Developer",
            required_skills=["Python", "Java"],
            preferred_skills=[],
            minimum_experience=3,
            education_requirements=["B.Sc. Computer Science"],
            responsibilities=[],
        )
        resume = Resume(
            skills=None,
            experiences=[Experience(skills_used=["Python programming"])],
            education=["Bachelor of Science in CS"],
            total_experience_years=3,
        )

        result = score_candidate(job.model_dump(), resume.model_dump())

        self.assertEqual(result.matching_required_skills, ("Python",))
        self.assertEqual(result.unconfirmed_required_skills, ("Java",))
        self.assertEqual(result.score, 75.0)
        self.assertEqual(result.evidence_coverage, 75.0)

    def test_named_skills_match_common_wording_and_punctuation_variants(self):
        result = score_candidate(
            {
                "required_skills": [
                    "Python programming language, Java",
                    "Git version-control",
                    "MySQL database",
                ],
                "preferred_skills": [],
                "minimum_experience": None,
                "education_requirements": [],
            },
            {
                "skills": ["PYTHON, Java programming", "Git", "My SQL"],
                "experiences": [{"skills_used": ["MySQL DB"]}],
                "total_experience_years": None,
                "education": None,
            },
        )

        self.assertEqual(result.score, 100.0)
        self.assertEqual(result.evidence_coverage, 100.0)
        self.assertEqual(
            result.matching_required_skills,
            (
                "Python programming language",
                "Java",
                "Git version-control",
                "MySQL database",
            ),
        )
        self.assertEqual(result.unconfirmed_required_skills, ())

    def test_javascript_and_database_aliases_match(self):
        result = score_candidate(
            {
                "required_skills": ["JavaScript", "PostgreSQL"],
                "preferred_skills": [],
                "minimum_experience": None,
                "education_requirements": [],
            },
            {"skills": ["JS", "Postgres"], "education": None},
        )

        self.assertEqual(result.score, 100.0)
        self.assertEqual(result.matching_required_skills, ("JavaScript", "PostgreSQL"))

    def test_or_skill_requirement_is_satisfied_by_either_alternative(self):
        result = score_candidate(
            {
                "required_skills": ["Python OR Java"],
                "preferred_skills": [],
                "minimum_experience": None,
                "education_requirements": [],
            },
            {"skills": ["Java"], "education": None},
        )

        self.assertEqual(result.score, 100.0)
        self.assertEqual(result.matching_required_skills, ("Java",))
        self.assertEqual(result.unconfirmed_required_skills, ())

    def test_absent_skill_is_unconfirmed_even_with_other_skills_extracted(self):
        result = score_candidate(
            {
                "required_skills": ["Python"],
                "preferred_skills": [],
                "minimum_experience": None,
                "education_requirements": [],
            },
            {"skills": ["Java"], "education": None},
        )

        self.assertEqual(result.matching_required_skills, ())
        self.assertEqual(result.unconfirmed_required_skills, ("Python",))
        self.assertEqual(result.score, 0.0)
        self.assertEqual(result.evidence_coverage, 0.0)

    def test_skills_in_structured_experience_and_project_text_are_recognized(self):
        result = score_candidate(
            {
                "required_skills": ["Python", "Java", "Git", "MySQL"],
                "preferred_skills": [],
                "minimum_experience": None,
                "education_requirements": [],
            },
            {
                "skills": None,
                "experiences": [
                    {"description": "Built services using Python and Java."}
                ],
                "projects": ["Used Git for version control and MySQL as the database."],
            },
        )

        self.assertEqual(result.score, 100.0)
        self.assertEqual(result.evidence_coverage, 100.0)
        self.assertEqual(result.matching_required_skills, ("Python", "Java", "Git", "MySQL"))

    def test_negated_skill_mention_is_not_confirmed(self):
        result = score_candidate(
            {
                "required_skills": ["Python"],
                "preferred_skills": [],
                "minimum_experience": None,
                "education_requirements": [],
            },
            {
                "skills": None,
                "experiences": [{"description": "Not experienced with Python."}],
            },
        )

        self.assertEqual(result.matching_required_skills, ())
        self.assertEqual(result.unconfirmed_required_skills, ("Python",))
        self.assertEqual(result.score, 0.0)

    def test_identical_normalized_inputs_produce_identical_scores(self):
        job = {
            "required_skills": ["Python", "SQL"],
            "preferred_skills": ["Docker"],
            "minimum_experience": 4,
            "education_requirements": ["BSc Computer Science"],
        }
        evidence = {
            "skills": ["python", "Docker"],
            "total_experience_years": 5,
            "education": ["BSc Computer Science"],
        }

        first = score_candidate(job, evidence)
        second = score_candidate(job, evidence)

        self.assertEqual(first, second)
        self.assertEqual(first.score, 80.0)
        self.assertEqual(first.evidence_coverage, 80.0)

    def test_equal_item_rubric_and_score_boundaries(self):
        job = {
            "required_skills": ["Python", "SQL"],
            "preferred_skills": ["Docker"],
            "minimum_experience": 4,
            "education_requirements": ["BSc Computer Science"],
        }
        partially_supported = score_candidate(
            job,
            {
                "skills": ["Python"],
                "total_experience_years": 5,
                "education": ["BSc Computer Science"],
            },
        )
        fully_supported = score_candidate(
            job,
            {
                "skills": ["Python", "SQL", "Docker"],
                "total_experience_years": 5,
                "education": ["BSc Computer Science"],
            },
        )

        self.assertEqual(partially_supported.score, 60.0)
        self.assertEqual(fully_supported.score, 100.0)
        self.assertGreaterEqual(partially_supported.score, 0)
        self.assertLessEqual(partially_supported.score, 100)

    def test_unknown_evidence_is_not_reported_as_missing(self):
        result = score_candidate(
            {
                "required_skills": ["Python"],
                "preferred_skills": [],
                "minimum_experience": 3,
                "education_requirements": ["BSc Computer Science"],
            },
            {
                "skills": None,
                "total_experience_years": None,
                "education": None,
            },
        )

        self.assertEqual(result.score, 0.0)
        self.assertEqual(result.evidence_coverage, 0.0)
        self.assertEqual(result.matching_skills, ())
        self.assertEqual(result.unconfirmed_skills, ("Python",))
        self.assertEqual(
            result.unconfirmed_education_requirements,
            ("BSc Computer Science",),
        )
        self.assertIsNone(result.experience_requirement_met)

    def test_experience_has_met_not_met_and_unknown_states(self):
        self.assertIs(experience_requirement_status(3, 4), True)
        self.assertIs(experience_requirement_status(3, 2), False)
        self.assertIs(experience_requirement_status(3, None), None)
        self.assertIs(experience_requirement_status(None, 4), None)

    def test_education_alias_and_missing_experience_evidence(self):
        result = score_candidate(
            {
                "required_skills": [],
                "preferred_skills": [],
                "minimum_experience": 3,
                "education_requirements": ["BSc Computer Science"],
            },
            {
                "skills": None,
                "education": ["Bachelor of Science in CS"],
                "total_experience_years": None,
            },
        )

        self.assertEqual(result.matching_education_requirements, ("Bachelor of Science in CS",))
        self.assertEqual(result.unconfirmed_education_requirements, ())
        self.assertEqual(result.experience_requirement_met, None)
        self.assertEqual(result.score, 50.0)
        self.assertEqual(result.evidence_coverage, 50.0)

    def test_required_preferred_education_and_experience_remain_distinct(self):
        result = score_candidate(
            {
                "required_skills": ["Python"],
                "preferred_skills": ["Git"],
                "minimum_experience": 5,
                "education_requirements": ["BSc Computer Science"],
            },
            {
                "skills": ["Python"],
                "education": None,
                "total_experience_years": 3,
            },
        )

        self.assertEqual(result.matching_required_skills, ("Python",))
        self.assertEqual(result.unconfirmed_preferred_skills, ("Git",))
        self.assertEqual(result.unconfirmed_education_requirements, ("BSc Computer Science",))
        self.assertIs(result.experience_requirement_met, False)
        self.assertEqual(result.score, 25.0)
        self.assertEqual(result.evidence_coverage, 50.0)

    def test_no_explicit_requirements_returns_unavailable_score(self):
        result = score_candidate(
            {
                "required_skills": [],
                "preferred_skills": [],
                "minimum_experience": None,
                "education_requirements": [],
            },
            {"skills": None, "total_experience_years": None, "education": None},
        )

        self.assertIsNone(result.score)
        self.assertEqual(result.evidence_coverage, 0.0)
        self.assertEqual(result.unconfirmed_skills, ())

    def test_criterion_trace_separates_match_unknown_and_not_met(self):
        result = score_candidate(
            {
                "required_skills": ["Python", "Java"],
                "preferred_skills": [],
                "minimum_experience": 5,
                "education_requirements": [],
            },
            {"skills": ["Python"], "total_experience_years": 2},
        )
        self.assertEqual(
            [(item.criterion, item.status) for item in result.criterion_results],
            [("Python", "matched"), ("Java", "unknown"), ("At least 5 years", "not_met")],
        )
        self.assertEqual(result.score, 33.33)

    def test_wordy_job_criteria_match_direct_python_and_git_evidence(self):
        result = score_candidate(
            {
                "required_skills": [
                    "Solid Python",
                    "Comfortable with Git and pull requests",
                ],
                "preferred_skills": [],
                "minimum_experience": None,
                "education_requirements": [],
            },
            {"skills": ["Python", "Git"], "education": None},
        )
        self.assertEqual(
            result.matching_required_skills,
            ("Solid Python", "Comfortable with Git"),
        )
        self.assertEqual(result.unconfirmed_required_skills, ("pull requests",))
        self.assertEqual(result.score, 66.67)

    def test_configured_aliases_preserve_equal_weight_example_score(self):
        job = {
            "required_skills": ["Python", "React", "Node.js", "PostgreSQL", "FastAPI"],
            "preferred_skills": [], "minimum_experience": None,
            "education_requirements": [],
        }
        partial = score_candidate(job, {
            "skills": ["PYTHON", "React.js", "NodeJS", "SQL", "Django"],
            "education": None,
        })
        complete = score_candidate(job, {
            "skills": ["Python", "React.js", "NodeJS", "Postgres", "Fast API"],
            "education": None,
        })
        self.assertEqual(partial.score, 60.0)
        self.assertEqual(partial.matching_required_skills, ("Python", "React", "Node.js"))
        self.assertEqual(partial.unconfirmed_required_skills, ("PostgreSQL", "FastAPI"))
        self.assertEqual(complete.score, 100.0)
        self.assertEqual(
            [(item.required_skill, item.resume_evidence, item.match_method)
             for item in partial.skill_matches],
            [("Python", "PYTHON", "exact"),
             ("React", "React.js", "alias"),
             ("Node.js", "NodeJS", "alias")],
        )

    def test_duplicate_requirements_and_evidence_count_once(self):
        result = score_candidate(
            {"required_skills": ["Python", "PYTHON", "React", "React.js"],
             "preferred_skills": [], "minimum_experience": None,
             "education_requirements": []},
            {"skills": ["Python", "Python", "React.js", "React"], "education": None},
        )
        self.assertEqual(result.score, 100.0)
        self.assertEqual(len(result.matching_required_skills), 2)
        self.assertEqual(len(result.skill_matches), 2)


if __name__ == "__main__":
    unittest.main()
