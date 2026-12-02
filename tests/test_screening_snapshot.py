import unittest
from pathlib import Path
import tempfile
from unittest.mock import Mock
from unittest.mock import patch

from app.screening_snapshot import (
    load_snapshot,
    make_candidate_snapshot,
    new_screening_snapshot,
    rank_snapshot,
    save_snapshot,
)
import app.resume_parser as resume_parser


JOB = {
    "role": "Developer",
    "required_skills": ["Python"],
    "preferred_skills": [],
    "minimum_experience": None,
    "education_requirements": [],
    "responsibilities": [],
}


class ScreeningSnapshotTests(unittest.TestCase):
    def _candidate(self, name, skills):
        return make_candidate_snapshot(
            name.casefold(), name, JOB, {"skills": skills, "education": None}
        )

    def test_saved_snapshot_ranks_repeatably_without_groq(self):
        snapshot = new_screening_snapshot(
            JOB,
            [self._candidate("Zulu", ["Python"]), self._candidate("Alpha", ["Python"])],
        )
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = save_snapshot(snapshot, Path(directory))
            loaded = load_snapshot(path)
            groq_client = Mock()

            first = rank_snapshot(loaded)
            second = rank_snapshot(load_snapshot(path))

        self.assertEqual([item["score"] for item in first], [100.0, 100.0])
        self.assertEqual([item["candidate_id"] for item in first], ["alpha", "zulu"])
        self.assertEqual(first, second)
        groq_client.assert_not_called()

    def test_changed_evidence_changes_score_from_saved_input(self):
        supported = self._candidate("Casey", ["Python"])
        unknown = self._candidate("Casey", None)

        self.assertEqual(supported["score"], 100.0)
        self.assertEqual(unknown["score"], 0.0)
        snapshot = new_screening_snapshot(JOB, [unknown])
        self.assertEqual(rank_snapshot(snapshot)[0]["score"], 0.0)

    def test_snapshot_contains_inputs_rubric_and_run_metadata(self):
        candidate = self._candidate("Casey", ["Python"])
        snapshot = new_screening_snapshot(JOB, [candidate])

        self.assertTrue(snapshot["run_id"])
        self.assertTrue(snapshot["created_at"])
        self.assertEqual(snapshot["scoring_rubric_version"], "equal-item-v1")
        self.assertEqual(candidate["job_requirements"], JOB)
        self.assertEqual(candidate["resume_evidence"]["skills"], ["Python"])
        self.assertEqual(candidate["score"], 100.0)
        self.assertEqual(candidate["assessment"]["skill_matches"][0]["canonical_skill"], "Python")
        self.assertEqual(candidate["assessment"]["skill_matches"][0]["match_method"], "exact")

    def test_plain_cli_ranks_latest_saved_snapshot_without_reextracting(self):
        snapshot = new_screening_snapshot(
            JOB,
            [self._candidate("Casey", ["Python"])],
        )
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            save_snapshot(snapshot, Path(directory))
            with (
                patch.object(resume_parser, "DEFAULT_SNAPSHOT_DIRECTORY", Path(directory)),
                patch.object(resume_parser, "read_resume") as read_resume,
                patch.object(resume_parser, "parse_resume") as parse_resume,
                patch("builtins.print"),
            ):
                ranked = resume_parser.run_screening([])

        read_resume.assert_not_called()
        parse_resume.assert_not_called()
        self.assertEqual([item["candidate_id"] for item in ranked], ["casey"])
        self.assertEqual(ranked[0]["score"], 100.0)


if __name__ == "__main__":
    unittest.main()
