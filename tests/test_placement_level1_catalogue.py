import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from app.placement_documents import read_document
from app.placement_level1_catalogue import _engagement, _title_records, build_catalogue, validate_catalogue


def page(company, titles, salary="5 LPA", include_fields=True):
    fields = ""
    if include_fields:
        fields = ("<h6>Eligibility</h6><div>Current 60 Percent</div>"
                  f"<h6>Salary Package</h6><div>{salary}</div>"
                  "<h6>Apply Before</h6><div>Sep 8 2026 10:00AM</div>")
    return f"""<html><head><title>ON CAMPUS Drive - {company}</title></head><body>
    <h2>{company}-{titles}</h2><p>CSE/IT 2027 batch</p><p>Chennai</p>{fields}
    <strong>Job Profile Details:</strong><br>Build APIs with Python.<br>
    <strong>Skills Required:</strong><br>Python, SQL<br><h2>Selection Process</h2></body></html>"""


class Level1CatalogueTests(unittest.TestCase):
    def test_exact_title_regressions(self):
        source = Path(__file__).resolve().parents[1] / "job_descriptions" / "portal_2027"
        if not source.is_dir():
            self.skipTest("Authorized portal HTML is not installed")
        for filename, quote in (
            ("aG9gdCM5tlqKt_HGSSDC4g==.htm", "AI/ ML"),
            ("aZnt5jPi1DDQ08iBYH9Kng==.htm", "Product Intern"),
            ("hkFg9TggHCw7dm_WwvLspA==.htm", "INTERN"),
        ):
            with self.subTest(filename=filename):
                doc = read_document(source / filename, source)
                locator = _title_records(doc)[0][0]["source_locator"]
                self.assertEqual((locator["line_start"], locator["quote"]), (3, quote))

    def test_drive_mode_and_conditional_conversion(self):
        path = self.source / "a.htm"
        path.write_text(page("ACME", "Engineer").replace(
            "Build APIs with Python.", "Employment Type: Full-Time<br>PPO subject to performance"),
            encoding="utf8")
        doc = read_document(path, self.source)
        result = _engagement(doc, _title_records(doc)[0])
        self.assertEqual(result["recruitment_mode"], "on-campus")
        self.assertEqual(result["engagement_type"], "full-time")
        self.assertEqual(result["conversion_terms"][0]["condition_status"], "explicit")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def inventory(self, names):
        notices = []
        for name in names:
            raw = (self.source / name).read_bytes()
            notices.append({"notice_id": hashlib.sha256(("id:" + name).encode()).hexdigest(),
                            "source_filename": name, "source_hash": hashlib.sha256(raw).hexdigest(),
                            "processing_status": "pending", "validation_status": "pending"})
        path = self.root / "inventory.json"
        path.write_text(json.dumps({"notices": notices}), encoding="utf-8")
        return path

    def test_identity_hash_and_multi_role_header(self):
        (self.source / "a.htm").write_text(page("ACME", "Data Analyst / Data Engineer"), encoding="utf-8")
        inv = self.inventory(["a.htm"])
        out = self.root / "out"
        build_catalogue(source_root=self.source, inventory_path=inv, output_dir=out)
        record = json.loads((out / "catalogue.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(record["source_identity"]["filename"], "a.htm")
        self.assertEqual(record["titles"]["portal_header_raw"], ["Data Analyst", "Data Engineer"])
        self.assertIn("Data Analyst / Data Engineer", record["titles"]["portal_header_text"])
        self.assertEqual(record["fields"]["salary_package"]["status"], "raw_only")
        self.assertEqual(json.loads((out / "validation-report.json").read_text())["summary"]["errors"], 0)

    def test_body_referenced_and_ambiguous_salary_are_preserved(self):
        (self.source / "a.htm").write_text(page("ACME", "Intern", "Refer below (check JD)"), encoding="utf-8")
        inv = self.inventory(["a.htm"])
        out = self.root / "out"
        build_catalogue(source_root=self.source, inventory_path=inv, output_dir=out)
        record = json.loads((out / "catalogue.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(record["fields"]["salary_package"]["status"], "body_referenced")
        (self.source / "a.htm").write_text(page("ACME", "Intern", "₹5 LPA + variable bonus"), encoding="utf-8")
        inv = self.inventory(["a.htm"])
        build_catalogue(source_root=self.source, inventory_path=inv, output_dir=out)
        record = json.loads((out / "catalogue.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(record["fields"]["salary_package"]["status"], "ambiguous")

    def test_missing_fields_are_explicit(self):
        (self.source / "a.htm").write_text(page("ACME", "Engineer", include_fields=False), encoding="utf-8")
        inv = self.inventory(["a.htm"])
        out = self.root / "out"
        build_catalogue(source_root=self.source, inventory_path=inv, output_dir=out)
        record = json.loads((out / "catalogue.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(record["fields"]["salary_package"]["status"], "missing")
        self.assertEqual(record["fields"]["eligibility"]["status"], "missing")

    def test_hash_mismatch_is_reported(self):
        (self.source / "a.htm").write_text(page("ACME", "Engineer"), encoding="utf-8")
        inv = self.inventory(["a.htm"])
        entry = json.loads(inv.read_text())
        records = [{"notice_id": entry["notices"][0]["notice_id"],
                    "source_identity": {"filename": "a.htm", "sha256": "0" * 64}}]
        result = validate_catalogue(records, self.source, entry["notices"])
        self.assertTrue(any(e["type"] == "identity_set_mismatch" for e in result["errors"]))
        self.assertTrue(any(e["type"] == "hash_mismatch" for e in result["errors"]))

    def test_catalogue_content_is_reproducible(self):
        (self.source / "a.htm").write_text(page("ACME", "Engineer"), encoding="utf-8")
        inv = self.inventory(["a.htm"])
        first, second = self.root / "one", self.root / "two"
        build_catalogue(source_root=self.source, inventory_path=inv, output_dir=first)
        build_catalogue(source_root=self.source, inventory_path=inv, output_dir=second)
        self.assertEqual((first / "catalogue.jsonl").read_bytes(), (second / "catalogue.jsonl").read_bytes())
        self.assertEqual((first / "company-identity-mapping.json").read_bytes(),
                         (second / "company-identity-mapping.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
