import tempfile
import unittest
from pathlib import Path

from app.job_description_loader import load_job_description


class LoadJobDescriptionTests(unittest.TestCase):
    def temporary_directory(self):
        return tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)

    def test_valid_content_returns_trimmed_text(self):
        with self.temporary_directory() as directory:
            path = Path(directory) / "job.txt"
            path.write_text("  Software Developer role\n", encoding="utf-8")

            self.assertEqual(load_job_description(path), "Software Developer role")

    def test_missing_file_raises_clear_error(self):
        with self.temporary_directory() as directory:
            path = Path(directory) / "missing.txt"

            with self.assertRaises(FileNotFoundError) as error:
                load_job_description(path)
            self.assertIn(f"Job description file not found: {path}", str(error.exception))

    def test_empty_file_raises_value_error(self):
        with self.temporary_directory() as directory:
            path = Path(directory) / "empty.txt"
            path.write_text("", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Job description file is empty"):
                load_job_description(path)

    def test_whitespace_only_file_raises_value_error(self):
        with self.temporary_directory() as directory:
            path = Path(directory) / "whitespace.txt"
            path.write_text(" \n\t ", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Job description file is empty"):
                load_job_description(path)


if __name__ == "__main__":
    unittest.main()
