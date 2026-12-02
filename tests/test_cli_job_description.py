import tempfile
import unittest
from pathlib import Path

from app.job_description_cli import parse_job_description


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class JobDescriptionCliTests(unittest.TestCase):

    def test_custom_file_is_selected_and_trimmed(self):
        with tempfile.TemporaryDirectory(dir=PROJECT_ROOT / "tests") as directory:
            path = Path(directory) / "custom.txt"
            path.write_text("  Custom role description\n", encoding="utf-8")

            self.assertEqual(
                parse_job_description(["--job-description", str(path)]),
                "Custom role description",
            )

    def test_missing_custom_file_is_reported_as_cli_error(self):
        with tempfile.TemporaryDirectory(dir=PROJECT_ROOT / "tests") as directory:
            path = Path(directory) / "missing.txt"

            with self.assertRaises(SystemExit) as error:
                parse_job_description(["--job-description", str(path)])

        self.assertEqual(error.exception.code, 2)

    def test_empty_custom_file_is_reported_as_cli_error(self):
        with tempfile.TemporaryDirectory(dir=PROJECT_ROOT / "tests") as directory:
            path = Path(directory) / "empty.txt"
            path.write_text(" \n\t", encoding="utf-8")

            with self.assertRaises(SystemExit) as error:
                parse_job_description(["--job-description", str(path)])

        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
