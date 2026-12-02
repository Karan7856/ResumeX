import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from app.jd_role_inputs import load_jd_evidence_csv, prepare_jd_evidence


class JDRoleInputTests(unittest.TestCase):
    def test_builds_stable_source_link_and_removes_company_section(self):
        source = (
            "Software Engineer Intern\nJob Profile Details:\n"
            "Responsibilities\nBuild and maintain API services.\n"
            "Skills Required: Python and SQL\nCompany Information\n"
            "Acme has more than 40 years in the industry."
        )
        digest = hashlib.sha256(source.encode()).hexdigest()
        row = {
            "source_filename": "role.htm", "relative_path": "nested/role.htm",
            "source_sha256": digest, "source_text": source, "job_related": "True",
            "record_category": "one_year_internship", "original_title": "Software Engineer Intern",
            "original_titles": '["Software Engineer Intern"]', "company": "Acme",
            "required_skills": '["Python"]', "preferred_skills": '["SQL"]',
            "unclassified_skills": '["Docker"]',
        }
        packet = prepare_jd_evidence(row)
        self.assertEqual(packet.source_content_hash, digest)
        self.assertEqual(packet.relative_path, "nested/role.htm")
        self.assertIn("Build and maintain API services", packet.source_context)
        self.assertNotIn("40 years", packet.source_context)
        self.assertEqual(packet.heuristic_skill_mentions, ["Docker", "Python", "SQL"])
        self.assertEqual(packet.document_id, prepare_jd_evidence(row).document_id)

    def test_non_job_rows_are_excluded_by_default_but_can_be_inspected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "extracted.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "source_filename", "relative_path", "source_text", "job_related",
                    "record_category", "original_titles", "source_sha256",
                ])
                writer.writeheader()
                for name, is_job in (("job.htm", "True"), ("event.htm", "False")):
                    text = f"Job Profile Details:\nThis is sufficient source text for {name}."
                    writer.writerow({
                        "source_filename": name, "relative_path": name, "source_text": text,
                        "job_related": is_job, "record_category": "example",
                        "original_titles": "[]", "source_sha256": hashlib.sha256(text.encode()).hexdigest(),
                    })
            self.assertEqual([x.source_filename for x in load_jd_evidence_csv(path)], ["job.htm"])
            self.assertEqual(len(load_jd_evidence_csv(path, job_related_only=False)), 2)

    def test_invalid_hash_or_missing_path_is_rejected(self):
        with self.assertRaises(ValueError):
            prepare_jd_evidence({"source_text": "some source text", "relative_path": "a.htm", "source_sha256": "bad"})
        with self.assertRaises(ValueError):
            prepare_jd_evidence({"source_text": "some source text"})


if __name__ == "__main__":
    unittest.main()
