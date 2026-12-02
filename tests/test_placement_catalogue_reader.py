import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import api
from app.placement_catalogue_reader import (
    CatalogueUnavailable, PHASE_F, ROOT, PlacementCatalogue, evidence_preview, scoring_status,
)
from app.placement_documents import read_document
from app.placement_review_store import ReviewStore


@unittest.skipUnless((ROOT / PHASE_F / "build-manifest.json").is_file(),
                     "Authorized placement publication is not installed")
class PlacementReadinessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        store = patch.object(api, "review_store", return_value=ReviewStore(Path(temp.name) / "review.sqlite3"))
        store.start()
        cls.addClassCleanup(store.stop)
        cls.client = TestClient(api.app)
        cls.catalogue = PlacementCatalogue(ROOT)

    def test_listing_includes_only_assigned_provisional_roles(self):
        response = self.client.get("/api/placement/roles")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "provisional_pending_human_review")
        families = body["families"]
        self.assertEqual(len(families), 14)
        self.assertEqual(sum(len(f["roles"]) for f in families), 51)
        self.assertTrue(all(r["company"] and r["original_title"] for f in families for r in f["roles"]))
        members = json.loads((ROOT / PHASE_F / "role-family-membership.json").read_bytes())["members"]
        hidden = next(r for r in members if r["status"] == "held_for_review")
        self.assertEqual(self.client.get("/api/placement/roles/" + hidden["role_ref"]).status_code, 404)

    def test_detail_review_coverage_and_source_quote(self):
        role_id = next(iter(self.catalogue.roles))
        response = self.client.get("/api/placement/roles/" + role_id)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["human_review_status"], "awaiting_human_review")
        self.assertFalse(body["coverage"]["complete_requirement_list"])
        self.assertFalse(body["scoring"]["enabled"])
        self.assertEqual(body["scoring"]["approved_required_criteria"], 0)
        citation = body["title_evidence"][0]
        root = ROOT / "job_descriptions/portal_2027"
        doc = read_document(root / citation["source_filename"], root)
        self.assertEqual(doc.sha256, citation["source_sha256"])
        self.assertEqual(citation["quote"], "\n".join(doc.text.splitlines()[
            citation["start_line"] - 1:citation["end_line"]]))
        self.assertNotIn(str(ROOT), response.text)

    def test_catalogue_unavailable_sanitizes_error(self):
        with patch.object(api, "placement_catalogue", side_effect=CatalogueUnavailable("private/path")):
            response = self.client.get("/api/placement/roles")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private/path", response.text)

    def test_scoring_requires_three_distinct_approved_slots(self):
        required = [{"human_review_status": "human_approved", "branches": [[{"label": skill}]]}
                    for skill in ("Java", "Python", "SQL")]
        self.assertFalse(scoring_status("awaiting_human_review", required)["meets_evidence_policy"])
        self.assertFalse(scoring_status("human_approved", required[:2])["meets_evidence_policy"])
        self.assertFalse(scoring_status("human_approved", [required[0]] * 3)["meets_evidence_policy"])
        result = scoring_status("human_approved", required)
        self.assertTrue(result["meets_evidence_policy"])
        self.assertFalse(result["enabled"])

    def test_or_group_and_strength_are_preserved(self):
        row = {"notice_id": "notice", "source_sha256": "sha", "normalized_skill": "Java",
               "observation_id": "one", "strength": "required", "alternative_group_id": "choice",
               "alternative_branch": "one", "relationship": "alternative", "use": "competency",
               "skill_interpretation_status": "provisional", "role_attribution_confidence": "explicit",
               "upstream_category": "language", "human_review_status": "human_approved",
               "citations": [{"start_line": 2, "end_line": 2, "quote": "Java or Kotlin"}]}
        notice = {"source_identity": {"filename": "example.htm"}, "reader": {"location_convention": "visible lines"}}
        kotlin = {**row, "normalized_skill": "Kotlin", "observation_id": "two", "alternative_branch": "two"}
        examples = {**row, "observation_id": "example", "normalized_skill": "Example", "use": "example",
                    "strength": "mentioned", "alternative_group_id": None}
        degree = {**row, "observation_id": "degree", "normalized_skill": "Degree", "alternative_group_id": None,
                  "relationship": "independent", "upstream_category": "education"}
        sections, withheld = evidence_preview([row, kotlin, degree, examples], notice)
        self.assertEqual(len(sections["required"]), 1)
        slot = sections["required"][0]
        self.assertEqual(slot["relationship"], "or")
        self.assertEqual([[o["label"] for o in b] for b in slot["branches"]], [["Java"], ["Kotlin"]])
        self.assertEqual(slot["human_review_status"], "awaiting_human_review")
        self.assertEqual(len(sections["eligibility"]), 1)
        self.assertEqual(sections["mentioned"], [])
        self.assertEqual(withheld, 1)
        sections, withheld = evidence_preview([row, {**kotlin, "strength": "unresolved"}], notice)
        self.assertFalse(sections["required"])
        self.assertEqual(withheld, 2)
