"""Full extraction: resumable extract-all, rate-limit pause, current-extraction pointer, legacy replay."""

import sqlite3

from app import placement_store as store
from app.placement_cli import pending_documents, replay_run, run_extraction
from app.placement_documents import scan_documents
from test_placement_phase1 import SINGLE_PROFILE, FakeClient, Fixture, RateLimit, portal_page, req, role, wire, write


class ExtractAllTests(Fixture):
    def setUp(self):
        super().setUp()
        self.source = self.root / "portal"; self.source.mkdir()
        for name, company in (("a.htm", "ACME"), ("b.htm", "BETA"), ("c.htm", "GAMMA")):
            write(self.source, name, portal_page(company=company, profile=SINGLE_PROFILE))
        self.db = self.root / "c.sqlite3"
        self.documents = scan_documents(self.source)
        store.initialize(self.db); store.save_documents(self.db, self.documents)

    def ok(self):
        return wire([role("Software Engineer", [req("Python", "Strong knowledge of Python and SQL.")])])

    def test_successful_notices_are_never_extracted_again(self):
        run_extraction(self.documents[:2], db=self.db, client=FakeClient(self.ok(), self.ok()), model="m",
                       mode="extract-all", sleep=lambda s: None)
        pending = pending_documents(self.db, self.documents)
        self.assertEqual([d.file_name for d in pending], ["c.htm"])
        client = FakeClient(self.ok())
        run_extraction(pending, db=self.db, client=client, model="m", mode="extract-all", sleep=lambda s: None)
        self.assertEqual((client.calls, pending_documents(self.db, self.documents)), (1, []))

    def test_persistent_rate_limit_pauses_without_marking_the_notice_failed(self):
        client = FakeClient(self.ok(), *[RateLimit() for _ in range(5)])
        run_id = run_extraction(self.documents, db=self.db, client=client, model="m", mode="extract-all",
                                sleep=lambda s: None)
        with store.transaction(self.db) as db:
            self.assertEqual(db.execute("SELECT status FROM extraction_runs WHERE id=?", (run_id,)).fetchone()[0],
                             "paused_rate_limited")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM document_extractions").fetchone()[0], 1)
        self.assertEqual([d.file_name for d in pending_documents(self.db, self.documents)], ["b.htm", "c.htm"])

    def test_permanent_failure_is_recorded_and_processing_continues(self):
        class BadRequest(Exception):
            status_code = 400
        run_extraction(self.documents, db=self.db, client=FakeClient(BadRequest(), self.ok(), self.ok()), model="m",
                       mode="extract-all", sleep=lambda s: None)
        statuses = store.current_extraction_statuses(self.db)
        self.assertEqual(sorted(v == "failed" for v in statuses.values()), [False, False, True])
        self.assertEqual([d.file_name for d in pending_documents(self.db, self.documents)], ["a.htm"])

    def test_a_failure_never_replaces_a_usable_current_extraction(self):
        class BadRequest(Exception):
            status_code = 400
        document = self.documents[:1]
        run_extraction(document, db=self.db, client=FakeClient(self.ok()), model="m", mode="x", sleep=lambda s: None)
        run_extraction(document, db=self.db, client=FakeClient(BadRequest()), model="m", mode="x", sleep=lambda s: None)
        self.assertNotIn("failed", store.current_extraction_statuses(self.db).values())

    def test_legacy_attempt_at_the_old_limit_is_replayed_as_truncated(self):
        run_id = run_extraction(self.documents[:2], db=self.db, client=FakeClient(self.ok(), self.ok()), model="m",
                                mode="pilot", sleep=lambda s: None)
        with store.transaction(self.db) as db:  # simulate pre-v2 rows: no finish_reason recorded
            db.execute("UPDATE extraction_attempts SET finish_reason=NULL")
            db.execute("UPDATE extraction_attempts SET completion_tokens=3072 WHERE id=1")
        replay = replay_run(self.db, run_id, self.documents, files=["a.htm", "b.htm"])
        with store.transaction(self.db) as db:
            rows = dict(db.execute("SELECT d.file_name, e.status FROM document_extractions e JOIN documents d "
                                   "ON d.id=e.document_id WHERE e.run_id=?", (replay,)).fetchall())
        self.assertEqual(rows["a.htm"], "incomplete"); self.assertNotIn(rows["b.htm"], ("incomplete", "failed"))
        # the earlier usable extraction is replaced only by a non-failed replay (incomplete is not 'failed')
        self.assertIn("incomplete", store.current_extraction_statuses(self.db).values())

    def test_replay_file_filter(self):
        run_id = run_extraction(self.documents[:2], db=self.db, client=FakeClient(self.ok(), self.ok()), model="m",
                                mode="pilot", sleep=lambda s: None)
        replay = replay_run(self.db, run_id, self.documents, files=["b.htm"])
        with store.transaction(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM document_extractions WHERE run_id=?",
                                        (replay,)).fetchone()[0], 1)

    def test_v3_store_upgrades_to_v4_with_current_pointer(self):
        run_extraction(self.documents[:1], db=self.db, client=FakeClient(self.ok()), model="m", mode="x",
                       sleep=lambda s: None)
        connection = sqlite3.connect(self.db)
        with connection:
            connection.execute("DROP TABLE current_extractions")
            connection.execute("UPDATE schema_info SET version=3")
        connection.close()
        store.initialize(self.db)
        with store.transaction(self.db) as db:
            self.assertEqual(db.execute("SELECT version FROM schema_info").fetchone()[0], store.SCHEMA_VERSION)
            self.assertIsNotNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='skill_consensus'").fetchone())
            self.assertEqual(db.execute("SELECT reason FROM current_extractions").fetchone()[0],
                             "migration_v4_latest_non_failed")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
