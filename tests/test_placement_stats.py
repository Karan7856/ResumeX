"""Unit and API tests for deterministic campus placement package & role queries."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import placement_stats


HAS_API_STACK = all(importlib.util.find_spec(name) for name in ("fastapi", "multipart", "httpx"))


def _row(notice_id, company, titles, salary_raw, *, salary_status="ambiguous", body_refs=None, job_profile=""):
    return {
        "notice_id": notice_id,
        "company": {"raw": company, "normalized_company_key": company.lower().strip()},
        "titles": {
            "portal_header_raw": titles,
            "verified_role_postings": [],
        },
        "fields": {
            "salary_package": {
                "raw": salary_raw,
                "status": salary_status,
                "body_references": body_refs or [],
            },
            "job_profile": {"raw": job_profile},
        },
        "engagement_type": "full-time",
        "portal_category": "on_campus_drive",
    }


class PackageParserTests(unittest.TestCase):
    def test_simple_and_stipend_then_ctc(self):
        simple = placement_stats.parse_package_lpa({"raw": "CTC Rs. 12.5 LPA"})
        self.assertEqual((simple["min_lpa"], simple["max_lpa"], simple["package_status"]), (12.5, 12.5, "parsed_lpa"))

        combo = placement_stats.parse_package_lpa(
            {"raw": "Stipend Rs. 35,000 PM During 6 Months Internship Then CTC Rs. 14 LPA"}
        )
        self.assertEqual((combo["min_lpa"], combo["max_lpa"]), (14.0, 14.0))
        self.assertEqual(combo["stipend_monthly_inr"], 35000.0)
        self.assertEqual(combo["package_status"], "parsed_lpa")

    def test_strips_fixed_and_variable_breakdowns(self):
        parsed = placement_stats.parse_package_lpa(
            {"raw": "CTC Rs. 10 LPA Where Rs. 8 LPA Fixed and Rs. 2 LPA Variable"}
        )
        self.assertEqual((parsed["min_lpa"], parsed["max_lpa"]), (10.0, 10.0))

        paren = placement_stats.parse_package_lpa(
            {"raw": "CTC Rs. 16 LPA (12 LPA fixed + 4 LPA variable)"}
        )
        self.assertEqual((paren["min_lpa"], paren["max_lpa"]), (16.0, 16.0))

    def test_ranges_and_annual_inr_and_stipend_only(self):
        rng = placement_stats.parse_package_lpa(
            {"raw": "Stipend Rs. 25,000 PM To Rs. 40,000 PM During Internship Then CTC Rs. 8 LPA To CTC Rs. 12 LPA"}
        )
        self.assertEqual((rng["min_lpa"], rng["max_lpa"]), (8.0, 12.0))
        self.assertEqual(rng["stipend_monthly_inr"], 40000.0)

        annual = placement_stats.parse_package_lpa({"raw": "Salary: Rs. 9,50,000 per annum"})
        self.assertEqual((annual["min_lpa"], annual["max_lpa"]), (9.5, 9.5))

        stipend_only = placement_stats.parse_package_lpa({"raw": "Stipend Rs. 30,000 PM During 6 Months Internship (Check JD)"})
        self.assertIsNone(stipend_only["max_lpa"])
        self.assertEqual(stipend_only["stipend_monthly_inr"], 30000.0)
        self.assertEqual(stipend_only["package_status"], "stipend_only")

    def test_body_reference_fallback(self):
        parsed = placement_stats.parse_package_lpa(
            {
                "raw": "Refer Below (Check JD)",
                "status": "body_referenced",
                "body_references": [
                    {"quote": "CTC after Internship: 15 LPA"},
                    {"quote": "Stipend during Internship: 40k per month"},
                ],
            }
        )
        self.assertEqual((parsed["min_lpa"], parsed["max_lpa"]), (15.0, 15.0))
        self.assertEqual(parsed["stipend_monthly_inr"], 40000.0)

    def test_monthly_lacs_stipend_never_parses_as_annual_lpa(self):
        parsed = placement_stats.parse_package_lpa(
            {"raw": "Stipend Rs.1.25 Lacs Per Month Plus Benefits During 2 Months Internship Period (Check JD)"}
        )
        self.assertIsNone(parsed["min_lpa"])
        self.assertIsNone(parsed["max_lpa"])
        self.assertEqual(parsed["stipend_monthly_inr"], 125000.0)
        self.assertEqual(parsed["package_status"], "stipend_only")


class QueryPlacementStatsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.catalogue = Path(self.tmp.name) / "catalogue.jsonl"
        rows = [
            _row("n1", "Acme Labs", ["Software Development Engineer"], "CTC Rs. 18 LPA"),
            _row("n2", "Acme Labs", ["Data Analyst"], "CTC Rs. 10 LPA"),
            _row("n3", "Beta Systems", ["Backend Developer"], "CTC Rs. 12 LPA"),
            _row("n4", "Gamma AI", ["Gen AI Engineer"], "Stipend Rs. 35,000 PM During Internship Then CTC Rs. 15 LPA"),
            _row("n5", "Delta Corp", ["Data Analyst"], "Stipend Rs. 25,000 PM (Check JD)"),
            _row("n6", "Echo Tech", ["QA Engineer"], "CTC Rs. 6.5 LPA"),
            _row("n7", "Foxtrot Sec", ["Cybersecurity Analyst"], "CTC Rs. 11 LPA"),
        ]
        self.catalogue.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_above_vs_at_least_and_unique_company_counts(self):
        above_10 = placement_stats.query_placement_stats(min_lpa=10, strict_above=True, catalogue_path=self.catalogue)
        self.assertTrue(above_10["available"])
        self.assertEqual(above_10["unique_companies_count"], 4)
        self.assertEqual(above_10["matching_notices_count"], 4)

        at_least_10 = placement_stats.query_placement_stats(min_lpa=10, strict_above=False, catalogue_path=self.catalogue)
        self.assertEqual(at_least_10["matching_notices_count"], 5)
        # Acme Labs appears twice (18 LPA and 10 LPA), so unique count is still 4.
        self.assertEqual(at_least_10["unique_companies_count"], 4)

    def test_role_family_and_substring_queries(self):
        analysts = placement_stats.query_placement_stats(role_query="data analyst", catalogue_path=self.catalogue)
        self.assertEqual(analysts["unique_companies_count"], 2)
        self.assertEqual(analysts["package_summary"]["without_lpa_count"], 1)

        ai = placement_stats.query_placement_stats(role_query="ai/ml", min_lpa=12, catalogue_path=self.catalogue)
        self.assertEqual(ai["unique_companies_count"], 1)
        self.assertEqual(ai["companies"][0]["company"], "Gamma AI")

        cyber = placement_stats.query_placement_stats(role_query="cybersecurity", catalogue_path=self.catalogue)
        self.assertEqual(cyber["unique_companies_count"], 1)

    def test_missing_catalogue_returns_unavailable(self):
        missing = placement_stats.query_placement_stats(catalogue_path=Path(self.tmp.name) / "nope.jsonl")
        self.assertFalse(missing["available"])
        self.assertEqual(missing["error"], "placement_catalogue_unavailable")

    def test_sort_by_lowest_and_extreme_offers(self):
        lowest = placement_stats.query_placement_stats(sort_by="lowest", limit=2, catalogue_path=self.catalogue)
        self.assertEqual(lowest["filters_applied"]["sort_by"], "lowest")
        self.assertEqual(lowest["companies"][0]["company"], "Echo Tech")
        self.assertEqual(lowest["companies"][0]["min_lpa"], 6.5)
        self.assertEqual(lowest["package_summary"]["lowest_offers"][0]["company"], "Echo Tech")
        self.assertEqual(lowest["package_summary"]["highest_offers"][0]["company"], "Acme Labs")
        self.assertEqual(lowest["package_summary"]["highest_offers"][0]["max_lpa"], 18.0)

    def test_company_acronym_matching_and_coverage_note(self):
        tcs_row = _row("n8", "Tata Consultancy Services", ["System Engineer"], "CTC Rs. 7 LPA")
        cat2 = Path(self.tmp.name) / "cat2.jsonl"
        cat2.write_text(json.dumps(tcs_row), encoding="utf-8")

        found = placement_stats.query_placement_stats(company_query="TCS", catalogue_path=cat2)
        self.assertEqual(found["unique_companies_count"], 1)
        self.assertEqual(found["companies"][0]["company"], "Tata Consultancy Services")
        self.assertIsNone(found["coverage_note"])

        missing = placement_stats.query_placement_stats(company_query="Infosys", catalogue_path=cat2)
        self.assertEqual(missing["unique_companies_count"], 0)
        self.assertIn("Infosys", missing["coverage_note"])
        self.assertIn("does not mean", missing["coverage_note"])

    def test_auto_merges_new_html_notice_not_in_catalogue(self):
        html_dir = Path(self.tmp.name) / "portal_html"
        html_dir.mkdir()
        (html_dir / "tcs_new.htm").write_text(
            """<html><head><meta charset='utf-8'><title>ON CAMPUS Drive - TCS</title></head><body>
            <div><h2>TCS-Digital Software Engineer</h2><p>CSE 2027 batch</p><p>Bengaluru</p>
            <div><h4>Drive Code</h4><h5>OC.1.2027.99</h5></div></div>
            <div><h6>Salary Package</h6><div>CTC Rs. 7.09 LPA</div></div>
            <div><h6>Apply Before</h6><div>Dec 25 2026 10:00AM</div></div>
            <div><strong>Job Profile Details:</strong><br>Build backend APIs.</div>
            </body></html>""",
            encoding="utf-8",
        )
        res = placement_stats.query_placement_stats(
            company_query="TCS",
            catalogue_path=self.catalogue,
            extra_html_dir=html_dir,
        )
        self.assertEqual(res["unique_companies_count"], 1)
        self.assertEqual(res["companies"][0]["company"], "TCS")
        self.assertEqual(res["companies"][0]["max_lpa"], 7.09)
        # Repeated cached lookup returns identical results.
        res_warm = placement_stats.query_placement_stats(
            company_query="TCS",
            catalogue_path=self.catalogue,
            extra_html_dir=html_dir,
        )
        self.assertEqual(res_warm["unique_companies_count"], 1)
        self.assertEqual(res_warm["companies"], res["companies"])


@unittest.skipUnless(HAS_API_STACK, "install FastAPI, python-multipart, and httpx to run API tests")
class PlacementStatsApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app import api
        cls.api = api
        cls.client = TestClient(api.app)

    def test_stats_endpoint_returns_data_and_503_when_unavailable(self):
        sample_resp = {
            "available": True,
            "filters_applied": {"min_lpa": 10.0, "max_lpa": None, "strict_above": False, "role": None, "company": None, "min_stipend": None},
            "corpus_totals": {"total_notices": 1, "unique_companies": 1, "parsed_lpa_notices": 1, "stipend_only_notices": 0, "unparsed_salary_notices": 0},
            "matching_notices_count": 1,
            "unique_companies_count": 1,
            "package_summary": {"parsed_count": 1, "without_lpa_count": 0, "highest_lpa": 15.0, "lowest_lpa": 15.0, "median_lpa": 15.0, "average_lpa": 15.0},
            "package_buckets": [],
            "companies": [],
        }
        with patch.object(self.api.placement_stats, "query_placement_stats", return_value=sample_resp):
            ok = self.client.get("/api/placement/stats?min_lpa=10")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["unique_companies_count"], 1)

        with patch.object(self.api.placement_stats, "query_placement_stats", return_value={"available": False}):
            unavailable = self.client.get("/api/placement/stats")
        self.assertEqual(unavailable.status_code, 503)

        for qs in ("min_lpa=nan", "min_lpa=inf", "max_lpa=-inf", "min_stipend=nan"):
            with self.subTest(qs=qs):
                resp = self.client.get(f"/api/placement/stats?{qs}")
                self.assertEqual(resp.status_code, 422)

    def test_bundled_snapshot_fallback_and_privacy(self):
        import gzip
        import re

        snap = placement_stats.DEFAULT_SNAPSHOT
        self.assertTrue(snap.is_file(), "Expected bundled sanitized placement snapshot")

        with patch.object(placement_stats, "DEFAULT_CATALOGUE", Path(snap.parent / "__missing_catalogue__.jsonl")):
            all_res = placement_stats.query_placement_stats()
            self.assertTrue(all_res["available"])
            self.assertEqual(all_res["corpus_totals"]["total_notices"], 757)
            self.assertEqual(all_res["corpus_totals"]["unique_companies"], 564)

            tcs_res = placement_stats.query_placement_stats(company_query="TCS")
            self.assertEqual(tcs_res["unique_companies_count"], 1)

            low_res = placement_stats.query_placement_stats(sort_by="lowest", limit=3)
            self.assertEqual(low_res["package_summary"]["lowest_lpa"], 3.0)

        raw_text = gzip.open(snap, "rt", encoding="utf-8").read()
        self.assertEqual(re.findall(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", raw_text), [])
        self.assertEqual(re.findall(r"https?://\S+", raw_text, re.I), [])
        self.assertEqual(re.findall(r"\.html?\b", raw_text, re.I), [])
        self.assertEqual(re.findall(r"\b[6-9]\d{9}\b", raw_text), [])


if __name__ == "__main__":
    unittest.main()
