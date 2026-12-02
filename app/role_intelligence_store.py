"""Isolated SQLite schema and migration foundation for role intelligence.

Importing this module has no filesystem or database side effects. The database
is created only by initialize_database().
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_PATH = PROJECT_ROOT / "data" / "role_intelligence.sqlite3"


MIGRATIONS: dict[int, tuple[str, ...]] = {
    1: (
        """CREATE TABLE source_documents (
            document_id TEXT PRIMARY KEY,
            relative_path TEXT NOT NULL,
            source_filename TEXT NOT NULL,
            source_content_hash TEXT NOT NULL,
            extraction_version TEXT NOT NULL,
            record_category TEXT NOT NULL,
            job_related INTEGER NOT NULL CHECK (job_related IN (0,1)),
            source_context TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(relative_path, source_content_hash)
        )""",
        """CREATE TABLE taxonomy_versions (
            taxonomy_version TEXT PRIMARY KEY,
            status TEXT NOT NULL CHECK (status IN ('draft','review','approved','retired')),
            parent_version TEXT REFERENCES taxonomy_versions(taxonomy_version),
            created_at TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE role_nodes (
            role_id TEXT PRIMARY KEY,
            node_type TEXT NOT NULL CHECK (node_type IN ('family','canonical_role','specialized_subrole')),
            lifecycle_status TEXT NOT NULL CHECK (lifecycle_status IN ('candidate','approved','rejected','retired')),
            created_at TEXT NOT NULL,
            promoted_at TEXT
        )""",
        """CREATE TABLE role_definitions (
            role_id TEXT NOT NULL REFERENCES role_nodes(role_id),
            taxonomy_version TEXT NOT NULL REFERENCES taxonomy_versions(taxonomy_version),
            role_name TEXT NOT NULL,
            role_category TEXT NOT NULL,
            description TEXT NOT NULL,
            core_responsibilities_json TEXT NOT NULL,
            distinguishing_skills_json TEXT NOT NULL,
            PRIMARY KEY(role_id, taxonomy_version)
        )""",
        """CREATE TABLE role_edges (
            parent_role_id TEXT NOT NULL REFERENCES role_nodes(role_id),
            child_role_id TEXT NOT NULL REFERENCES role_nodes(role_id),
            relationship TEXT NOT NULL CHECK (relationship = 'contains'),
            taxonomy_version TEXT NOT NULL REFERENCES taxonomy_versions(taxonomy_version),
            PRIMARY KEY(parent_role_id, child_role_id, taxonomy_version),
            CHECK(parent_role_id <> child_role_id)
        )""",
        """CREATE TABLE classification_runs (
            run_id TEXT PRIMARY KEY,
            model_name TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            taxonomy_version TEXT NOT NULL REFERENCES taxonomy_versions(taxonomy_version),
            extraction_version TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending','running','completed','partial','failed')),
            started_at TEXT NOT NULL,
            completed_at TEXT,
            error_summary TEXT
        )""",
        """CREATE TABLE jd_classifications (
            classification_id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL REFERENCES source_documents(document_id),
            run_id TEXT NOT NULL REFERENCES classification_runs(run_id),
            cache_fingerprint TEXT NOT NULL,
            original_title TEXT,
            validated_payload_json TEXT,
            status TEXT NOT NULL CHECK (status IN ('classified','needs_review','invalid_response','api_error')),
            created_at TEXT NOT NULL,
            error_code TEXT,
            UNIQUE(document_id, cache_fingerprint)
        )""",
        """CREATE TABLE role_candidate_mentions (
            mention_id TEXT PRIMARY KEY,
            classification_id TEXT NOT NULL REFERENCES jd_classifications(classification_id),
            candidate_name TEXT NOT NULL,
            role_category TEXT NOT NULL,
            description TEXT NOT NULL,
            responsibilities_json TEXT NOT NULL,
            distinguishing_skills_json TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE role_assignments (
            assignment_id TEXT PRIMARY KEY,
            classification_id TEXT NOT NULL REFERENCES jd_classifications(classification_id),
            assignment_type TEXT NOT NULL CHECK (assignment_type IN ('primary','secondary')),
            match_status TEXT NOT NULL CHECK (match_status IN ('matched_existing','proposed_new','needs_review')),
            role_id TEXT REFERENCES role_nodes(role_id),
            mention_id TEXT REFERENCES role_candidate_mentions(mention_id),
            role_name TEXT,
            confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
            responsibilities_json TEXT NOT NULL,
            required_skills_json TEXT NOT NULL,
            preferred_skills_json TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            CHECK (
                (match_status = 'matched_existing' AND role_id IS NOT NULL AND mention_id IS NULL)
                OR (match_status = 'proposed_new' AND role_id IS NULL AND mention_id IS NOT NULL)
                OR (match_status = 'needs_review' AND role_id IS NULL)
            )
        )""",
        """CREATE TABLE consolidation_batches (
            batch_id TEXT PRIMARY KEY,
            source_run_id TEXT NOT NULL REFERENCES classification_runs(run_id),
            model_name TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            taxonomy_version TEXT NOT NULL REFERENCES taxonomy_versions(taxonomy_version),
            status TEXT NOT NULL CHECK (status IN ('pending','completed','failed')),
            created_at TEXT NOT NULL,
            completed_at TEXT
        )""",
        """CREATE TABLE role_concepts (
            concept_id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL REFERENCES consolidation_batches(batch_id),
            proposed_name TEXT NOT NULL,
            role_category TEXT NOT NULL,
            description TEXT NOT NULL,
            responsibilities_json TEXT NOT NULL,
            distinguishing_skills_json TEXT NOT NULL,
            why_existing_roles_are_insufficient TEXT NOT NULL,
            parent_family_role_id TEXT REFERENCES role_nodes(role_id),
            lifecycle_status TEXT NOT NULL CHECK (lifecycle_status IN ('pending_review','approved','rejected','related','superseded')),
            consolidated_from_count INTEGER NOT NULL CHECK (consolidated_from_count >= 1),
            promoted_role_id TEXT REFERENCES role_nodes(role_id),
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE concept_sources (
            concept_id TEXT NOT NULL REFERENCES role_concepts(concept_id),
            mention_id TEXT NOT NULL REFERENCES role_candidate_mentions(mention_id),
            recommendation TEXT NOT NULL CHECK (recommendation IN ('same_concept','distinct','uncertain')),
            evidence_json TEXT NOT NULL,
            PRIMARY KEY(concept_id, mention_id)
        )""",
        """CREATE TABLE human_reviews (
            review_id TEXT PRIMARY KEY,
            classification_id TEXT REFERENCES jd_classifications(classification_id),
            concept_id TEXT REFERENCES role_concepts(concept_id),
            reviewer_id TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('approve_match','approve_new_role','reject','revise','uncertain')),
            selected_role_id TEXT REFERENCES role_nodes(role_id),
            rationale TEXT NOT NULL,
            created_at TEXT NOT NULL,
            CHECK (classification_id IS NOT NULL OR concept_id IS NOT NULL)
        )""",
        "CREATE INDEX idx_source_documents_hash ON source_documents(source_content_hash)",
        "CREATE INDEX idx_classifications_document ON jd_classifications(document_id, created_at)",
        "CREATE INDEX idx_assignments_classification ON role_assignments(classification_id)",
        "CREATE INDEX idx_candidate_mentions_name ON role_candidate_mentions(candidate_name)",
        "CREATE INDEX idx_role_concepts_status ON role_concepts(lifecycle_status)",
    ),
    2: (
        """CREATE TABLE source_extractions (
            document_id TEXT NOT NULL REFERENCES source_documents(document_id),
            extraction_version TEXT NOT NULL,
            record_category TEXT NOT NULL,
            job_related INTEGER NOT NULL CHECK (job_related IN (0,1)),
            source_context TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY(document_id, extraction_version)
        )""",
        """INSERT INTO source_extractions(
            document_id, extraction_version, record_category, job_related, source_context, created_at
        ) SELECT document_id, extraction_version, record_category, job_related, source_context, created_at
          FROM source_documents""",
        """CREATE TABLE classification_run_items (
            run_id TEXT NOT NULL REFERENCES classification_runs(run_id),
            document_id TEXT NOT NULL REFERENCES source_documents(document_id),
            classification_id TEXT NOT NULL REFERENCES jd_classifications(classification_id),
            cache_hit INTEGER NOT NULL CHECK (cache_hit IN (0,1)),
            registered_at TEXT NOT NULL,
            PRIMARY KEY(run_id, document_id)
        )""",
        "ALTER TABLE concept_sources RENAME TO concept_sources_v1",
        """CREATE TABLE concept_sources (
            concept_id TEXT NOT NULL REFERENCES role_concepts(concept_id),
            mention_id TEXT NOT NULL REFERENCES role_candidate_mentions(mention_id),
            recommendation TEXT NOT NULL CHECK (recommendation IN ('same_concept','related_but_distinct','uncertain')),
            evidence_json TEXT NOT NULL,
            PRIMARY KEY(concept_id, mention_id)
        )""",
        """INSERT INTO concept_sources(concept_id, mention_id, recommendation, evidence_json)
          SELECT concept_id, mention_id,
                 CASE recommendation WHEN 'distinct' THEN 'related_but_distinct' ELSE recommendation END,
                 evidence_json FROM concept_sources_v1""",
        "DROP TABLE concept_sources_v1",
        "ALTER TABLE role_concepts ADD COLUMN proposed_family_name TEXT",
        """CREATE TABLE consolidation_comparisons (
            batch_id TEXT NOT NULL REFERENCES consolidation_batches(batch_id),
            mention_a_id TEXT NOT NULL REFERENCES role_candidate_mentions(mention_id),
            mention_b_id TEXT NOT NULL REFERENCES role_candidate_mentions(mention_id),
            recommendation TEXT NOT NULL CHECK (recommendation IN ('same_concept','related_but_distinct','uncertain')),
            rationale TEXT NOT NULL,
            metrics_json TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY(batch_id, mention_a_id, mention_b_id),
            CHECK (mention_a_id < mention_b_id)
        )""",
        "CREATE INDEX idx_extractions_version ON source_extractions(extraction_version)",
        "CREATE INDEX idx_run_items_classification ON classification_run_items(classification_id)",
        "CREATE INDEX idx_comparisons_batch ON consolidation_comparisons(batch_id)",
    ),
    3: (
        """CREATE TABLE llm_call_events (
            event_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES classification_runs(run_id),
            document_id TEXT NOT NULL REFERENCES source_documents(document_id),
            attempt INTEGER NOT NULL CHECK (attempt >= 1),
            status TEXT NOT NULL CHECK (status IN ('success','api_error','invalid_response')),
            prompt_tokens INTEGER CHECK (prompt_tokens IS NULL OR prompt_tokens >= 0),
            completion_tokens INTEGER CHECK (completion_tokens IS NULL OR completion_tokens >= 0),
            total_tokens INTEGER CHECK (total_tokens IS NULL OR total_tokens >= 0),
            error_code TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(run_id, document_id, attempt)
        )""",
        "CREATE INDEX idx_llm_events_run ON llm_call_events(run_id, status)",
    ),
    4: (
        """CREATE TABLE classification_attempt_diagnostics (
            attempt_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES classification_runs(run_id),
            document_id TEXT NOT NULL REFERENCES source_documents(document_id),
            attempt INTEGER NOT NULL CHECK (attempt >= 1),
            model_name TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            taxonomy_version TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('response','api_error')),
            response_text TEXT,
            response_metadata_json TEXT NOT NULL,
            error_category TEXT,
            validation_errors_json TEXT NOT NULL,
            repair_of_attempt_id TEXT REFERENCES classification_attempt_diagnostics(attempt_id),
            created_at TEXT NOT NULL,
            UNIQUE(run_id, document_id, attempt)
        )""",
        """CREATE TABLE classification_outcomes (
            run_id TEXT NOT NULL REFERENCES classification_runs(run_id),
            document_id TEXT NOT NULL REFERENCES source_documents(document_id),
            classification_id TEXT REFERENCES jd_classifications(classification_id),
            original_title TEXT,
            status TEXT NOT NULL CHECK (status IN ('classified','ambiguous','unresolved','failed')),
            reason TEXT NOT NULL,
            attempts INTEGER NOT NULL CHECK (attempts >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY(run_id, document_id)
        )""",
        "CREATE INDEX idx_attempt_diagnostics_document ON classification_attempt_diagnostics(document_id, run_id)",
        "CREATE INDEX idx_outcomes_status ON classification_outcomes(run_id, status)",
    ),
    5: (
        "ALTER TABLE classification_runs ADD COLUMN recovery_status TEXT CHECK (recovery_status IS NULL OR recovery_status IN ('interrupted','incomplete','recovered'))",
        "ALTER TABLE classification_runs ADD COLUMN recovery_note TEXT",
        "ALTER TABLE classification_runs ADD COLUMN interrupted_at TEXT",
    ),
}


def connect(database_path: Path | str = DEFAULT_DATABASE_PATH) -> sqlite3.Connection:
    """Open the dedicated role-intelligence database with foreign keys enabled."""
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


def _migration_checksum(statements: tuple[str, ...]) -> str:
    canonical = "\n".join(statement.strip() for statement in statements)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def initialize_database(database_path: Path | str = DEFAULT_DATABASE_PATH) -> int:
    """Apply outstanding migrations and return the current schema version.

    This explicit function creates the isolated database. Importing the module
    does not create folders or files. Existing applied migration checksums are
    verified so edits to historical migrations cannot silently drift schemas.
    """
    connection = connect(database_path)
    try:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                checksum TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )"""
        )
        connection.commit()
        applied = {
            int(row["version"]): str(row["checksum"])
            for row in connection.execute("SELECT version, checksum FROM schema_migrations")
        }
        known_versions = sorted(MIGRATIONS)
        if applied and max(applied) > max(known_versions, default=0):
            raise RuntimeError("Database schema is newer than this application")
        for version, statements in sorted(MIGRATIONS.items()):
            checksum = _migration_checksum(statements)
            if version in applied:
                if applied[version] != checksum:
                    raise RuntimeError(f"Applied migration {version} checksum does not match")
                continue
            connection.execute("BEGIN IMMEDIATE")
            try:
                for statement in statements:
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations(version, checksum, applied_at) VALUES (?, ?, ?)",
                    (version, checksum, datetime.now(timezone.utc).isoformat()),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return max(MIGRATIONS, default=0)
    finally:
        connection.close()


def current_schema_version(database_path: Path | str = DEFAULT_DATABASE_PATH) -> int:
    """Return applied schema version, or zero when the database is uninitialized."""
    path = Path(database_path)
    if not path.exists():
        return 0
    connection = connect(path)
    try:
        found = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        if not found:
            return 0
        row = connection.execute("SELECT MAX(version) AS version FROM schema_migrations").fetchone()
        return int(row["version"] or 0)
    finally:
        connection.close()
