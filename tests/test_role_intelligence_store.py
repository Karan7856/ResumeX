import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from app.role_intelligence_store import (
    current_schema_version,
    initialize_database,
)


@contextmanager
def open_db(path):
    connection = sqlite3.connect(path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


class RoleIntelligenceStoreTests(unittest.TestCase):
    def test_initializes_isolated_schema_and_migration_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "role_intelligence.sqlite3"
            self.assertEqual(current_schema_version(path), 0)
            self.assertEqual(initialize_database(path), 5)
            self.assertEqual(initialize_database(path), 5)
            self.assertEqual(current_schema_version(path), 5)
            with open_db(path) as db:
                names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertTrue({
                    "source_documents", "taxonomy_versions", "role_nodes", "role_definitions",
                    "role_edges", "classification_runs", "jd_classifications", "role_assignments",
                    "role_candidate_mentions", "consolidation_batches", "role_concepts",
                    "concept_sources", "human_reviews", "schema_migrations",
                    "llm_call_events", "classification_attempt_diagnostics", "classification_outcomes",
                }.issubset(names))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 5)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM role_nodes").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM role_concepts").fetchone()[0], 0)

    def test_schema_preserves_versions_and_optional_family_hierarchy_by_stable_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roles.sqlite3"
            initialize_database(path)
            with open_db(path) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("INSERT INTO taxonomy_versions VALUES ('tax-v1','draft',NULL,'2026-01-01T00:00:00Z','seed')")
                db.execute("INSERT INTO role_nodes VALUES ('family-ai','family','candidate','2026-01-01T00:00:00Z',NULL)")
                db.execute("INSERT INTO role_nodes VALUES ('role-ml','canonical_role','candidate','2026-01-01T00:00:00Z',NULL)")
                db.execute("""INSERT INTO role_definitions VALUES
                    ('family-ai','tax-v1','Artificial Intelligence','AI','AI family','[]','[]')""")
                db.execute("""INSERT INTO role_definitions VALUES
                    ('role-ml','tax-v1','Machine Learning Engineer','AI','Builds ML systems','[]','[]')""")
                db.execute("INSERT INTO role_edges VALUES ('family-ai','role-ml','contains','tax-v1')")
                db.execute("INSERT INTO taxonomy_versions VALUES ('tax-v2','draft','tax-v1','2026-01-02T00:00:00Z','definition revision')")
                db.execute("""INSERT INTO role_definitions VALUES
                    ('role-ml','tax-v2','ML Engineer','AI','Updated definition','[]','[]')""")
                names = [r[0] for r in db.execute("SELECT role_name FROM role_definitions WHERE role_id='role-ml' ORDER BY taxonomy_version")]
                self.assertEqual(names, ["Machine Learning Engineer", "ML Engineer"])

    def test_foreign_keys_reject_assignments_without_classification(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roles.sqlite3"
            initialize_database(path)
            with open_db(path) as db:
                db.execute("PRAGMA foreign_keys=ON")
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("""INSERT INTO role_assignments(
                        assignment_id,classification_id,assignment_type,match_status,
                        role_name,confidence,responsibilities_json,required_skills_json,
                        preferred_skills_json,evidence_json
                    ) VALUES ('a','missing','primary','needs_review','Role',0.5,'[]','[]','[]','[]')""")

    def test_assignment_state_requires_matching_role_or_candidate_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roles.sqlite3"
            initialize_database(path)
            with open_db(path) as db:
                db.execute("INSERT INTO taxonomy_versions VALUES ('tax-v1','draft',NULL,'2026-01-01T00:00:00Z','')")
                db.execute("""INSERT INTO classification_runs(
                    run_id,model_name,prompt_version,taxonomy_version,extraction_version,
                    schema_version,status,started_at,completed_at,error_summary
                ) VALUES ('run','model','prompt','tax-v1','extract','schema','completed','now','now',NULL)""")
                db.execute("""INSERT INTO source_documents VALUES
                    ('doc','a.htm','a.htm','hash','extract','category',1,'text','now')""")
                db.execute("""INSERT INTO jd_classifications VALUES
                    ('classification','doc','run','fingerprint','title','{}','classified','now',NULL)""")
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("""INSERT INTO role_assignments(
                        assignment_id,classification_id,assignment_type,match_status,
                        mention_id,role_name,confidence,responsibilities_json,
                        required_skills_json,preferred_skills_json,evidence_json
                    ) VALUES ('a','classification','primary','matched_existing','candidate','Role',0.5,'[]','[]','[]','[]')""")

    def test_migration_checksum_mismatch_fails_instead_of_silently_drifting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roles.sqlite3"
            initialize_database(path)
            with open_db(path) as db:
                db.execute("UPDATE schema_migrations SET checksum='tampered' WHERE version=1")
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                initialize_database(path)


if __name__ == "__main__":
    unittest.main()
