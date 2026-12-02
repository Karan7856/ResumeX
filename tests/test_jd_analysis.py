import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from pypdf import PdfWriter

from app.jd_analysis import analyze_file, build_outputs, extract_text, normalize_title


class JobDescriptionAnalysisTests(unittest.TestCase):
    def test_html_extraction_and_portal_metadata(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp)
            path = root / "role.htm"
            path.write_text("""<!doctype html><html><head><title>ON CAMPUS Drive - Acme Corp</title>
                <style>.hidden { color: red }</style><script>alert('noise')</script></head>
                <body><nav>menu noise</nav><h2>Acme Corp-Software Engineer Intern</h2>
                <p><i class='fa fa-map-marker-alt'></i>Gurgaon</p>
                <h2>Job Profile</h2><h3>Responsibilities</h3><p>Build and maintain API services.</p>
                <h3>Required Qualifications</h3><p>Skills Required: Python and SQL</p>
                <p>Bachelor degree, 2 years experience</p><h2>Selection Process</h2></body></html>""", encoding="utf-8")
            row = analyze_file(path, root)
            self.assertEqual(row["company"], "Acme Corp")
            self.assertEqual(row["location"], "Gurgaon")
            self.assertEqual(row["original_titles"], ["Software Engineer Intern"])
            self.assertEqual(row["record_category"], "on_campus_drive")
            self.assertIn("Python", row["required_skills"])
            self.assertIn("Build and maintain API services.", row["responsibilities"])
            self.assertNotIn("alert", row["source_text"])
            self.assertNotIn("menu noise", row["source_text"])

    def test_html_missing_title_and_na_title_are_not_invented(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp)
            missing = root / "missing.html"
            missing.write_text("<html><body><p>Announcement content with enough text to parse.</p></body></html>", encoding="utf-8")
            na = root / "na.htm"
            na.write_text("<title>ON CAMPUS Drive - Acme</title><h2>Acme-NA</h2><p>Details with enough content for analysis.</p>", encoding="utf-8")
            self.assertEqual(analyze_file(missing, root)["original_titles"], [])
            row = analyze_file(na, root)
            self.assertEqual(row["original_titles"], [])
            self.assertIsNone(row["normalized_role"])

    def test_html_multiple_roles_preserve_each_title(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp)
            path = root / "multi.htm"
            path.write_text("<title>Full Term Internship - Acme</title><h2>Acme-Web Engineers (React / Next.js), Backend Engineers (Java Microservices)</h2><p>Role details long enough for extraction.</p>", encoding="utf-8")
            row = analyze_file(path, root)
            self.assertEqual(row["original_titles"], ["Web Engineers (React / Next.js)", "Backend Engineers (Java Microservices)"])
            self.assertIn("Backend Developer", row["normalized_roles"])

    def test_role_split_handles_slash_lists_without_splitting_technology_names(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp)
            path = root / "slash.htm"
            path.write_text("<title>One-year Internship - Acme</title><h2>Acme-AI Engineer Intern/ Software Engineer Intern, Web Engineer (React / Next.js)</h2><p>Role details enough for extraction.</p>", encoding="utf-8")
            row = analyze_file(path, root)
            self.assertEqual(row["original_titles"], ["AI Engineer Intern", "Software Engineer Intern", "Web Engineer (React / Next.js)"])
            self.assertIn("Software Engineer", row["normalized_roles"])

    def test_competitive_events_excluded_from_normal_role_counts(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp)
            (root / "event.htm").write_text("<title>COMPETETIVE EVENT - Acme</title><h2>Acme-Software Engineer</h2><p>Contest details enough to be readable.</p>", encoding="utf-8")
            (root / "job.htm").write_text("<title>ON CAMPUS Drive - Acme</title><h2>Acme-Software Engineer</h2><p>Role details enough to be readable.</p>", encoding="utf-8")
            report = build_outputs(root, root / "reports")
            self.assertEqual(report["competitive_events"], 1)
            self.assertEqual(report["role_jd_counts"], {"Software Engineer": 1})

    def test_empty_malformed_and_duplicate_html(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp)
            (root / "empty.html").write_text("", encoding="utf-8")
            (root / "malformed.htm").write_text("<title>One-year Internship - Acme<h2>Acme-Backend Developer<p>Malformed markup still has enough readable text for analysis.", encoding="utf-8")
            html = "<title>One-year Internship - Acme</title><h2>Acme-Backend Developer</h2><p>Same visible text for duplicate detection.</p>"
            (root / "a.htm").write_text(html, encoding="utf-8")
            (root / "b.html").write_text(html, encoding="utf-8")
            report = build_outputs(root, root / "reports")
            self.assertEqual(report["html_files_discovered"], 4)
            self.assertEqual(len(report["duplicate_files"]), 1)
            self.assertEqual(report["incomplete_files"], ["empty.html"])

    def test_txt_docx_and_pdf_extraction(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("Plain text JD", encoding="utf-8")
            doc = Document(); doc.add_paragraph("DOCX job description"); doc.save(root / "b.docx")
            writer = PdfWriter(); writer.add_blank_page(width=100, height=100); writer.write(root / "c.pdf")
            self.assertIn("Plain text", extract_text(root / "a.txt"))
            self.assertIn("DOCX job", extract_text(root / "b.docx"))
            self.assertEqual(extract_text(root / "c.pdf"), "")

    def test_normalization_is_conservative_and_distinguishes_roles(self):
        self.assertEqual(normalize_title("Python Backend Engineer")[0], "Python Backend Developer")
        self.assertNotEqual(normalize_title("Data Analyst")[0], normalize_title("Data Scientist")[0])
        self.assertTrue(normalize_title("Platform Reliability Specialist")[1])
        self.assertTrue(normalize_title("Intern")[1])

    def test_required_and_preferred_skills_and_frequency(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp); nested = root / "nested"; nested.mkdir()
            body = ("Python Backend Engineer\nRequired Qualifications\nPython, SQL, REST APIs\n"
                    "Preferred Qualifications\nDocker, AWS\nBachelor degree\n3+ years experience")
            (nested / "a.txt").write_text(body, encoding="utf-8")
            (root / "b.txt").write_text(body, encoding="utf-8")
            row = analyze_file(nested / "a.txt", root)
            self.assertIn("Python", row["required_skills"])
            self.assertIn("Docker", row["preferred_skills"])
            report = build_outputs(root, root / "out")
            analysis = json.loads((root / "out" / "role_analysis.json").read_text(encoding="utf-8"))
            self.assertEqual(len(report["duplicate_files"]), 1)
            role = analysis["Python Backend Developer"]
            self.assertEqual(role["jd_count"], 1)
            self.assertEqual(role["required_skill_frequency"][0]["percentage"], 100.0)

    def test_unreadable_and_incomplete_files_reported(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp); (root / "empty.txt").write_text(" ", encoding="utf-8")
            (root / "bad.pdf").write_bytes(b"not a pdf")
            report = build_outputs(root, root / "reports")
            self.assertEqual(report["files_discovered"], 2)
            self.assertIn("empty.txt", report["incomplete_files"])
            self.assertIn("bad.pdf", report["failed_files"])

    def test_unchanged_files_are_reused_from_cache(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            root = Path(tmp); (root / "jd.txt").write_text("Software Developer\n" + "x " * 30, encoding="utf-8")
            out = root / "reports"
            build_outputs(root, out)
            with patch("app.jd_analysis.analyze_file", side_effect=AssertionError("cache miss")):
                build_outputs(root, out)


if __name__ == "__main__":
    unittest.main()
