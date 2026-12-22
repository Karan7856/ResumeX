import tempfile
import copy
import json
import unittest
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import api
from app.placement_documents import read_document
from app.placement_catalogue_reader import (
    ROOT, PlacementCatalogue, bind_choices, criterion_index, evidence_preview, scoring_status,
)
from app.placement_review_store import (
    ReviewConflict, ReviewStore, check_decision, evidence_id, restore_backup, verify_source,
)


@unittest.skipUnless((api.ROOT / "outputs/placement_intelligence/phase-f/build-manifest.json").is_file(),
                     "Authorized placement publication is not installed")
class PlacementReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ReviewStore(Path(temp.name) / "review.sqlite3")
        mock = patch.object(api, "review_store", return_value=self.store)
        mock.start()
        self.addCleanup(mock.stop)
        env = patch.dict("os.environ", {"RESUMEX_REVIEW_MODE": "local", "RESUMEX_REVIEW_TOKEN": "t" * 32,
                                        "RESUMEX_REVIEWER_ID": "configured-reviewer"})
        env.start()
        self.addCleanup(env.stop)
        self.headers = {"Authorization": "Bearer " + "t" * 32}
        self.client = TestClient(api.app, client=("127.0.0.1", 55555))
        self.catalogue = copy.copy(api.placement_catalogue())
        self.role, template = next(iter(self.catalogue.observations.items()))
        notice_id = template[0]["notice_id"]
        self.catalogue.notices = dict(self.catalogue.notices)
        notice = dict(self.catalogue.notices[notice_id])
        root = Path(temp.name)
        folder = root / "job_descriptions/portal_2027"
        folder.mkdir(parents=True)
        self.catalogue.source_root = folder
        source = folder / "fixture.htm"
        self.quotes = ["Python is required.", "SQL is mandatory.", "Docker is required.",
                       "Python is required; Docker appears in an example.", "Java or Kotlin is required."]
        source.write_text("".join(f"<section><p>{quote}</p></section>" for quote in self.quotes))
        doc = read_document(source, folder)
        notice["source_identity"] = {"filename": source.name, "sha256": doc.sha256}
        self.catalogue.notices[notice_id] = notice
        self.rows = []
        for index, (skill, quote) in enumerate(zip(("Python", "SQL", "Docker"), self.quotes)):
            line = doc.text.splitlines().index(quote) + 1
            self.rows.append({**template[0], "normalized_skill": skill, "raw_text": skill,
                              "strength": "required", "role_attribution_confidence": "explicit",
                              "use": "competency", "skill_interpretation_status": "provisional",
                              "upstream_category": "tool", "relationship": "independent",
                              "alternative_group_id": None, "alternative_branch": None, "approval_hold": None,
                              "observation_id": str(index), "source_sha256": doc.sha256,
                              "citations": [{"start_line": line, "end_line": line, "quote": quote}]})
        self.catalogue.observations = {self.role: self.rows}
        self.catalogue.criteria = {self.role: criterion_index(self.rows)}
        for mock in (patch.object(api, "ROOT", root), patch.object(api, "placement_catalogue", return_value=self.catalogue)):
            mock.start()
            self.addCleanup(mock.stop)
        self.url = "/api/placement/review/roles/" + self.role

    def post(self, row, decision="approved", strength="required", revision=None, headers=None, **overrides):
        return self.client.post(self.url + "/evidence/" + evidence_id(row),
                                headers=self.headers if headers is None else headers,
                                json={"decision": decision, "approved_strength": strength,
                                      "reason": "Checked the source quote.", "expected_revision": revision,
                                      "publication_id": self.catalogue.publication_id, **overrides})

    def test_authorization_and_review_identity(self):
        self.assertEqual(self.post(self.rows[0], headers={}).status_code, 401)
        self.assertFalse(self.store.path.exists())
        detail = self.client.get(self.url, headers=self.headers)
        self.assertGreater(detail.json()["counts"]["not_yet_reviewed"], 0)
        self.assertFalse(self.store.path.exists())
        self.assertEqual(self.post(self.rows[0]).json()["reviewer"], "configured-reviewer")
        with patch.dict("os.environ", {"RESUMEX_REVIEW_MODE": ""}):
            self.assertEqual(self.post(self.rows[0]).status_code, 404)
        remote = TestClient(api.app, client=("203.0.113.5", 55555))
        self.assertEqual(remote.get(self.url, headers=self.headers).status_code, 404)
        self.assertEqual(remote.get(self.url, headers={**self.headers, "X-Forwarded-For": "127.0.0.1"}).status_code, 404)
        self.assertEqual(self.client.get(self.url, headers={**self.headers, "Forwarded": "for=127.0.0.1"}).status_code, 404)

    def test_history_duplicate_and_scoring_recalculation(self):
        events = []
        for row in self.rows:
            response = self.post(row)
            self.assertEqual(response.status_code, 200, response.text)
            events.append(response.json())
        student = "/api/placement/roles/" + self.role
        score = self.client.get(student).json()["scoring"]
        self.assertTrue(score["meets_evidence_policy"])
        self.assertFalse(score["enabled"])
        self.assertEqual(self.post(self.rows[0]).status_code, 409)
        self.assertEqual(self.post(self.rows[0], revision=events[0]["revision"]).status_code, 409)
        rejected = self.post(self.rows[0], "rejected", None, events[0]["revision"]).json()
        self.assertFalse(self.client.get(student).json()["scoring"]["meets_evidence_policy"])
        self.assertEqual(self.post(self.rows[0], "needs_clarification", None, rejected["revision"]).status_code, 200)
        exported = self.client.get("/api/placement/review/export", headers=self.headers).json()["decisions"]
        self.assertEqual([r["decision"] for r in exported], ["approved"] * 3 + ["rejected", "needs_clarification"])
        self.assertNotIn("configured-reviewer", self.client.get(student).text)

    def test_stable_identifier_strength_correction_and_hash_integrity(self):
        row = self.rows[0]
        self.assertEqual(evidence_id(row), evidence_id({**row, "observation_id": "reordered"}))
        self.assertNotEqual(evidence_id(row), evidence_id({**row, "source_sha256": "changed"}))
        sample = {**row, "raw_text": "Python", "strength": "mentioned", "citations": [{"quote": "Python is preferred."}]}
        check_decision(sample, "approved", "preferred")
        with self.assertRaises(ValueError):
            check_decision(sample, "approved", "required")
        with self.assertRaises(ReviewConflict):
            verify_source(api.ROOT / "job_descriptions/portal_2027",
                          self.catalogue.notices[row["notice_id"]], {**row, "source_sha256": "changed"})

    def test_alternative_counts_only_after_all_branches_are_approved(self):
        first = {**self.rows[0], "alternative_group_id": "one", "relationship": "alternative",
                 "alternative_branch": "a", "evidence_review_status": "human_approved"}
        second = {**self.rows[1], "alternative_group_id": "one", "relationship": "alternative",
                  "alternative_branch": "b"}
        notice = self.catalogue.notices[first["notice_id"]]
        rows = [first, second]
        for expected_count in (0, 1):
            sections, _ = evidence_preview(rows, notice)
            self.assertEqual(len(sections["required"]), 1)
            score = scoring_status("human_approved", sections["required"])
            self.assertEqual(score["approved_required_criteria"], expected_count)
            rows[1] = {**second, "evidence_review_status": "human_approved"}

    def test_strength_cue_belongs_to_the_reviewed_skill(self):
        row = {**self.rows[0], "raw_text": "Docker", "normalized_skill": "Docker", "strength": "mentioned"}
        for quote in ("Python is required; Docker appears in an example.",
                      "Docker is mentioned. Python is mandatory.", "Required: Python or Docker",
                      "Tools such as Docker are required.", "Docker is not required."):
            with self.subTest(quote=quote), self.assertRaises(ValueError):
                check_decision({**row, "citations": [{"quote": quote}]}, "approved", "required")
        self.assertEqual(check_decision({**row, "citations": [{"quote": "Docker is required."}]},
                                        "approved", "required"), "Docker is required.")

    def test_overlap_and_nonrequired_evidence_cannot_inflate_readiness(self):
        def slot(*labels):
            return {"human_review_status": "human_approved",
                    "branches": [[{"label": label}] for label in labels]}
        score = scoring_status(None, [slot("Java"), slot("Java", "Kotlin"), slot("Java", "Scala")])
        self.assertEqual(score["approved_required_criteria"], 1)
        original = self.rows[0]
        for strength in ("preferred", "mentioned"):
            row = {**original, "strength": strength, "evidence_review_status": "human_approved"}
            sections, _ = evidence_preview([row], self.catalogue.notices[row["notice_id"]])
            self.assertFalse(sections["required"])

    def test_stale_publication_and_backup_round_trip(self):
        row = self.rows[0]
        source = verify_source(self.catalogue.source_root, self.catalogue.notices[row["notice_id"]], row)
        old = self.store.record(row, "fixture", "approved", "required", "Prior publication",
                                None, "a" * 64, source=source)
        self.assertEqual(self.post(row, publication_id="a" * 64, revision=old["revision"]).status_code, 409)
        detail = self.client.get(self.url, headers=self.headers).json()
        self.assertTrue(detail["stale_history"])
        student = "/api/placement/roles/" + self.role
        current = self.client.get(student).json()
        self.assertEqual(current["stale_review_decisions"], 1)
        self.assertEqual(current["scoring"]["approved_required_criteria"], 0)
        fresh = self.post(row, revision=old["revision"])
        self.assertEqual(fresh.status_code, 200, fresh.text)
        exported = self.client.get("/api/placement/review/export", headers=self.headers).json()
        corrupt = {**exported, "count": exported["count"] + 1}
        target = self.store.path.with_name("restored.sqlite3")
        with self.assertRaises(ValueError):
            restore_backup(corrupt, target)
        self.assertFalse(target.exists())
        restore_backup(exported, target)
        restored = ReviewStore(target)
        self.assertEqual(restored.export(), exported)
        self.assertEqual(restored.history(self.role), self.store.history(self.role))
        with closing(sqlite3.connect(target)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        latest = restored.record(row, "fixture", "rejected", None, "New decision",
                                 fresh.json()["revision"], self.catalogue.publication_id)
        self.assertEqual(latest["revision"], fresh.json()["revision"] + 1)

    def test_authentic_source_cannot_authorize_unsupported_upstream_strength(self):
        row = self.rows[2]
        row["citations"] = [{"start_line": 4, "end_line": 4, "quote": self.quotes[3]}]
        verify_source(api.ROOT / "job_descriptions/portal_2027", self.catalogue.notices[row["notice_id"]], row)
        self.assertEqual(self.post(row).status_code, 422)
        self.assertFalse(self.store.path.exists())

    def test_all_strengths_require_specific_support(self):
        for strength, quote, allowed in [
            ("required", "Docker is required.", True),
            ("preferred", "Preferred skills:\n- Docker", True),
            ("mentioned", "Our team uses Docker.", True),
            ("mentioned", "Docker is mandatory.", False),
            ("required", "Required skills:\nExamples: Docker", False),
            ("preferred", "Docker could be useful.", False),
            ("required", "Docker is preferred. SQL is required.", False),
        ]:
            row = {**self.rows[2], "strength": strength, "citations": [{"quote": quote}]}
            with self.subTest(quote=quote):
                if allowed:
                    self.assertEqual(check_decision(row, "approved", strength), quote)
                else:
                    with self.assertRaises(ValueError):
                        check_decision(row, "approved", strength)

    def test_choice_integrity_on_write_and_history_reload(self):
        for branches, reason in [((None, "k"), "missing_branch_id"), (("j", "j"), "duplicate_branch_id"),
                                 (("j", "\t"), "malformed_branch_id"), (("j", "k"), None)]:
            with self.subTest(branches=branches):
                rows = [{**self.rows[0], "raw_text": skill, "normalized_skill": skill,
                         "observation_id": skill, "alternative_group_id": reason or "languages", "alternative_branch": branch,
                         "relationship": "alternative", "citations": [{"start_line": 5, "end_line": 5,
                                                                       "quote": self.quotes[4]}]}
                        for branch, skill in zip(branches, ("Java", "Kotlin"))]
                bind_choices(rows)
                self.catalogue.observations[self.role] = rows
                self.catalogue.criteria[self.role] = criterion_index(rows)
                self.assertEqual(rows[0]["approval_hold"], reason)
                if reason:
                    self.assertEqual(self.post(rows[0]).status_code, 422)
                    payload = {"decision": "approved", "approved_strength": "required", "alternative_branch": "fixed",
                               "reason": "fixture", "publication_id": self.catalogue.publication_id, "expected_revision": None}
                    self.assertEqual(self.client.post(self.url + "/evidence/" + evidence_id(rows[0]),
                                                       headers=self.headers, json=payload).status_code, 422)
                    with closing(sqlite3.connect(self.store.path)) as db, db:
                        if not db.execute("PRAGMA user_version").fetchone()[0]:
                            self.store._create(db)
                        for row in rows:
                            eid = evidence_id(row)
                            event = {"schema_version": 2, "publication_id": self.catalogue.publication_id,
                                     "evidence_id": eid, "decision": "approved", "approved_strength": "required",
                                     "strength_support_quote": self.quotes[4]}
                            db.execute("INSERT INTO decisions(role_id,evidence_id,payload) VALUES (?,?,?)",
                                       (self.role, eid, json.dumps(event)))
                    review = self.client.get(self.url, headers=self.headers).json()
                    self.assertTrue(all(item["status"] == "held" and item["history"] for item in review["items"]))
                else:
                    for i, row in enumerate(rows):
                        self.assertEqual(self.post(row).status_code, 200)
                        score = self.catalogue.detail(self.role, self.store.history(self.role))["scoring"]
                        self.assertEqual(score["approved_required_criteria"], i)
                score = self.catalogue.detail(self.role, ReviewStore(self.store.path).history(self.role))["scoring"]
                self.assertEqual(score["approved_required_criteria"], 0 if reason else 1)

    def test_conflicting_choices_and_unverified_history(self):
        first = {**self.rows[0], "alternative_group_id": "choice", "alternative_branch": "a",
                 "relationship": "alternative"}
        second = {**first, "alternative_branch": "b"}
        bind_choices([first, second])
        self.assertEqual(first["approval_hold"], "conflicting_choice_definition")
        for group, reason in [(None, "missing_group_id"), (" ", "missing_group_id"), ("!?", "malformed_group_id"), (["bad"], "malformed_group_id")]:
            rows = [{**first, "alternative_group_id": group}, {**second, "alternative_group_id": group}]
            bind_choices(rows)
            self.assertTrue(all(r["approval_hold"] == reason for r in rows))
        row = self.rows[0]
        event = {"publication_id": self.catalogue.publication_id, "schema_version": 2, "decision": "approved",
                 "approved_strength": "required", "evidence_id": evidence_id(row), "strength_support_quote": None}
        self.assertEqual(self.catalogue.detail(self.role, [event])["scoring"]["approved_required_criteria"], 0)
        with self.assertRaises(ValueError):
            check_decision({**row, "normalized_skill": "Docker"}, "approved", "required")

    def context_fixture(self, html, quote, skill="Jenkins", strength="required"):
        folder = self.catalogue.source_root
        path = folder / "context.htm"
        path.write_text(html, encoding="utf-8")
        doc = read_document(path, folder)
        line = doc.text.splitlines().index(quote) + 1
        row = {**self.rows[0], "raw_text": skill, "normalized_skill": skill, "strength": strength,
               "source_sha256": doc.sha256, "citations": [{"start_line": line, "end_line": line, "quote": quote}]}
        self.catalogue.notices[row["notice_id"]]["source_identity"] = {"filename": path.name, "sha256": doc.sha256}
        self.catalogue.observations[self.role] = [row]
        self.catalogue.criteria[self.role] = criterion_index([row])
        return row

    def test_context_holds_example_sections_and_conflicts(self):
        for html in (
            "<p>Illustrative sample posting (example only)</p><p>Jenkins is required.</p><p>End of example</p>",
            "<h2>Requirements</h2><h3>Example projects</h3><ul><li>Jenkins is required.</li></ul>",
            "<h2>Requirements</h2><h3>DevOps tools (examples only)</h3><p>Jenkins is required.</p>",
            "<h2>Requirements</h2><p>For example:</p><ul><li>Jenkins is required.</li></ul>",
            "<h2>Illustrative requirements</h2><h3>Requirements</h3><p>Jenkins is required.</p>",
            "<h2>Preferred skills</h2><p>Jenkins is required.</p>",
            "<h2>Requirements</h2><p>Jenkins is required.<br>Jenkins is optional for this role.</p>",
            "<h2>Requirements</h2><p>Jenkins is required.<br>This is only an example.</p>",
            "<h2>Requirements</h2><p>Jenkins is required.</p><p>Jenkins is not required for this posting.</p>",
            "<h2>Requirements</h2><p>Jenkins is required.</p><p>Jenkins is required only for this example.</p>",
            "<h2>Requirements</h2><blockquote><p>Jenkins is required.</p></blockquote>",
            # The visible-text convention collapses consecutive identical lines even across sections.
            "<h2>Requirements</h2><p>Jenkins is required.</p><section><blockquote>"
            "<p>Jenkins is required.</p></blockquote></section>",
        ):
            with self.subTest(html=html):
                row = self.context_fixture(html, "Jenkins is required.")
                response = self.post(row)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn("Source context", response.json()["detail"])
                self.assertFalse(self.store.path.exists())

    def test_context_retains_explicit_strengths(self):
        for heading, skill, quote, strength in (
            ("Requirements", "Jenkins", "Jenkins is required.", "required"),
            ("Preferred skills", "Redis", "Redis is preferred.", "preferred"),
            ("Tech stack", "Git", "We use Git.", "mentioned"),
        ):
            with self.subTest(skill=skill):
                row = self.context_fixture(
                    f"<section><h2>{heading}</h2><p>Role details for this job.</p><ul><li>{quote}</li></ul></section>",
                    quote, skill, strength)
                if strength != "required":
                    self.assertEqual(self.post(row).status_code, 422)
                response = self.post(row, strength=strength)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["strength_support_quote"], quote)
                score = self.client.get("/api/placement/roles/" + self.role).json()["scoring"]
                self.assertEqual(score["approved_required_criteria"], int(strength == "required"))
                self.assertFalse(score["enabled"])

    def test_context_cannot_be_supplied_by_client_and_filters_historical_approval(self):
        row = self.context_fixture("<h2>Examples</h2><p>Jenkins is required.</p>", "Jenkins is required.")
        self.assertEqual(self.post(row, source_context="Requirements").status_code, 422)
        self.assertEqual(self.post(row, strength_support_quote="Jenkins is required.").status_code, 422)
        self.assertFalse(self.store.path.exists())
        eid = evidence_id(row)
        event = {"schema_version": 2, "publication_id": self.catalogue.publication_id,
                 "decision": "approved", "approved_strength": "required", "evidence_id": eid,
                 "strength_support_quote": "Jenkins is required."}
        with closing(sqlite3.connect(self.store.path)) as db, db:
            self.store._create(db)
            db.execute("INSERT INTO decisions(role_id,evidence_id,payload) VALUES (?,?,?)",
                       (self.role, eid, json.dumps(event)))
        reviewer = self.client.get(self.url, headers=self.headers).json()["items"][0]
        self.assertEqual(reviewer["approval_hold"], "source_context_requires_clarification")
        self.assertEqual(reviewer["history"][0]["decision"], "approved")
        score = self.client.get("/api/placement/roles/" + self.role).json()["scoring"]
        self.assertEqual(score["approved_required_criteria"], 0)

    def test_governed_bullets_and_boundaries_via_api(self):
        for html, quote, requested, status in (
            ("<h2>Required skills</h2><ul><li>Basic knowledge of Jenkins.</li></ul>",
             "Basic knowledge of Jenkins.", "required", 200),
            ("<p><strong>Preferred skills</strong></p><ul><li>Proficiency in Jenkins.</li></ul>",
             "Proficiency in Jenkins.", "preferred", 200),
            ("<h2>Preferred skills</h2><ul><li>Jenkins</li></ul>", "Jenkins", "required", 422),
            ("<h2>Skills</h2><ul><li>Jenkins</li></ul>", "Jenkins", "required", 422),
            ("<h2>Examples</h2><ul><li>Jenkins</li></ul>", "Jenkins", "required", 422),
            ("<h2>Requirements</h2><ul><li>Examples:<ul><li>Jenkins</li></ul></li></ul>",
             "Jenkins", "required", 422),
            ("<h2>Required skills</h2><p>Jenkins</p>", "Jenkins", "required", 422),
            ("<h2>Required skills</h2><p>Benefits follow.</p><ul><li>Jenkins</li></ul>",
             "Jenkins", "required", 422),
            ("<h2>Preferred skills</h2><h3>Required skills</h3><ul><li>Jenkins</li></ul>",
             "Jenkins", "required", 422),
            ("<h2>Required skills</h2><ul><li>Python</li></ul><p>Jenkins</p>",
             "Jenkins", "required", 422),
            ("<h2>Required skills</h2><ul><li>Python</li></ul><ul><li>Jenkins</li></ul>",
             "Jenkins", "required", 422),
            ("<h2>Required skills</h2><ul><li>Python<p>Jenkins</p></li></ul>",
             "Jenkins", "required", 422),
            ("<p><strong>Required skills</strong><br>** Python<br><br>** Jenkins</p>",
             "** Jenkins", "required", 422),
            ("<h2>Required skills</h2><ul><li>Python, such as Jenkins</li></ul>",
             "Python, such as Jenkins", "required", 422),
            ("<h2>Required skills</h2><ul><li>Jenkins (good-have)</li></ul>",
             "Jenkins (good-have)", "required", 422),
            ("<h2>Required skills</h2><ul><li>Jenkins or Python</li></ul>",
             "Jenkins or Python", "required", 422),
        ):
            with self.subTest(html=html, requested=requested):
                row = self.context_fixture(html, quote)
                response = self.post(row, strength=requested)
                self.assertEqual(response.status_code, status, response.text)

    def test_shortlisted_original_bullets_via_api_with_temporary_ledger(self):
        published = PlacementCatalogue(ROOT)
        cases = (
            ("PLATINUMRX", "Frontend Intern", {"JavaScript": 50, "React": 51, "Git": 53}, 200),
            ("BATTERY SMART", "Data Engineer", {"SQL": 87, "Python": 88, "ETL": 90}, 200),
            ("XENO", "AI Native Data Analyst Intern",
             {"SQL": 26, "Query performance diagnosis": 27, "Communication": 28}, 200),
            ("ATI MOTORS", "Software Testing Intern", {"Python": 83, "SDLC": 86, "Debugging": 87}, 200),
            ("TREVEL", "UI/UX Designer- Intern", {"Figma": 36, "Design systems": 37, "Visual design fundamentals": 39}, 422),
        )
        for company, title, expected_lines, status in cases:
            with self.subTest(company=company):
                role_id = next(key for key, role in published.roles.items()
                               if published.role_summary(role)["company"] == company and role["original_title"].startswith(title))
                rows = [r for r in published.observations[role_id]
                        if r["strength"] == "required" and r["normalized_skill"] in expected_lines]
                self.assertEqual(len(rows), 3)
                notice = published.notices[published.roles[role_id]["notice_id"]]
                filename = notice["source_identity"]["filename"]
                (self.catalogue.source_root / filename).write_bytes((published.source_root / filename).read_bytes())
                # Keep the exact source and citations while routing writes to the test fixture.
                fixture_notice = self.rows[0]["notice_id"]
                self.catalogue.notices[fixture_notice] = notice
                rows = [{**row, "notice_id": fixture_notice, "role_ref": self.role} for row in rows]
                self.catalogue.observations[self.role] = rows
                self.catalogue.criteria[self.role] = criterion_index(rows)
                for row in rows:
                    response = self.post(row)
                    self.assertEqual(response.status_code, status, response.text)
                    if status == 200:
                        citation = next(ref for ref in row["citations"]
                                        if ref["start_line"] == expected_lines[row["normalized_skill"]])
                        self.assertEqual(response.json()["strength_support_quote"], citation["quote"])
                score = self.client.get("/api/placement/roles/" + self.role).json()["scoring"]
                self.assertEqual(score["approved_required_criteria"], 3 if status == 200 else 0)
                self.assertFalse(score["enabled"])
