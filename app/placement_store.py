"""SQLite store for placement documents and extracted postings (Phase 1).

Relationship kept intact: notice document -> company -> original posting ->
original title -> requirements -> exact source quote. Every LLM attempt (with
Groq's finish_reason) and every rejected or moved requirement is kept for review.
No role consolidation or frequency statistics live here (Phase 2).

Requirement labels:
* applicability: role (tied to one posting), all_roles (the notice says it
  applies to every role; stored ONCE, never copied per role), unattributed.
* specificity: specific, soft_skill or generic, derived deterministically;
  original wording, category and strength are never changed.

This is a separate file from the old web database; it is created only when
initialize() is called with an explicit path.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
import json
import sqlite3
import uuid
from pathlib import Path

SCHEMA_VERSION = 5
EXTRACTION_STATUSES = ("complete", "incomplete", "needs_review", "failed")
SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_info (version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    file_name TEXT NOT NULL, relative_path TEXT NOT NULL, format TEXT NOT NULL,
    sha256 TEXT NOT NULL, size INTEGER NOT NULL, status TEXT NOT NULL, error TEXT,
    page_title TEXT, page_category TEXT NOT NULL, is_job_related INTEGER NOT NULL,
    company TEXT, header_titles_json TEXT NOT NULL, batch_line TEXT, location TEXT,
    fields_json TEXT NOT NULL, apply_before_date TEXT, skills_box_json TEXT NOT NULL,
    job_profile TEXT NOT NULL, role_sections_json TEXT NOT NULL, text TEXT NOT NULL,
    flags_json TEXT NOT NULL, ingested_at TEXT NOT NULL,
    UNIQUE (relative_path, sha256)
);
CREATE TABLE IF NOT EXISTS extraction_runs (
    id TEXT PRIMARY KEY, mode TEXT NOT NULL, model TEXT NOT NULL, prompt_version TEXT NOT NULL,
    schema_version TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS extraction_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES extraction_runs(id), document_id TEXT NOT NULL REFERENCES documents(id),
    attempt INTEGER NOT NULL, status TEXT NOT NULL, error_category TEXT, http_status INTEGER,
    prompt_tokens INTEGER, completion_tokens INTEGER, response_text TEXT, validation_errors_json TEXT,
    created_at TEXT NOT NULL, finish_reason TEXT
);
CREATE TABLE IF NOT EXISTS document_extractions (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES extraction_runs(id), document_id TEXT NOT NULL REFERENCES documents(id),
    status TEXT NOT NULL CHECK (status IN ('complete', 'incomplete', 'needs_review', 'failed', 'succeeded')),
    attribution_mode TEXT, company_extracted TEXT, uncertainties_json TEXT NOT NULL,
    flags_json TEXT NOT NULL, failure_category TEXT, created_at TEXT NOT NULL,
    completeness_json TEXT NOT NULL DEFAULT '{}',
    review_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (run_id, document_id)
);
CREATE TABLE IF NOT EXISTS postings (
    id TEXT PRIMARY KEY,
    extraction_id TEXT NOT NULL REFERENCES document_extractions(id),
    document_id TEXT NOT NULL REFERENCES documents(id),
    company TEXT, original_title TEXT NOT NULL, title_verified INTEGER NOT NULL,
    role_type TEXT NOT NULL CHECK (role_type IN ('technical', 'non_technical', 'unclear')),
    catalogue_eligible INTEGER NOT NULL, needs_review INTEGER NOT NULL, review_reasons_json TEXT NOT NULL,
    position INTEGER NOT NULL,
    model_role_type TEXT
);
CREATE TABLE IF NOT EXISTS role_type_overrides (
    document_id TEXT NOT NULL REFERENCES documents(id),
    original_title TEXT NOT NULL,
    role_type TEXT NOT NULL CHECK (role_type IN ('technical', 'non_technical', 'unclear')),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (document_id, original_title)
);
CREATE TABLE IF NOT EXISTS requirements (
    id TEXT PRIMARY KEY,
    extraction_id TEXT NOT NULL REFERENCES document_extractions(id),
    document_id TEXT NOT NULL REFERENCES documents(id),
    posting_id TEXT REFERENCES postings(id),
    scope TEXT NOT NULL CHECK (scope IN ('role', 'shared')),
    skill_text TEXT NOT NULL, category TEXT NOT NULL,
    strength TEXT NOT NULL, strength_as_extracted TEXT NOT NULL,
    quote TEXT NOT NULL, source_section TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('accepted', 'rejected')),
    flags_json TEXT NOT NULL,
    specificity TEXT CHECK (specificity IN ('specific', 'soft_skill', 'generic', 'language')),
    applicability TEXT CHECK (applicability IN ('role', 'unattributed', 'all_roles')),
    CHECK ((scope = 'role') = (posting_id IS NOT NULL)),
    CHECK ((scope = 'role') = (applicability = 'role'))
);
CREATE TABLE IF NOT EXISTS posting_details (
    id TEXT PRIMARY KEY,
    posting_id TEXT NOT NULL REFERENCES postings(id),
    kind TEXT NOT NULL CHECK (kind IN ('responsibility', 'experience', 'education')),
    text TEXT NOT NULL, quote TEXT NOT NULL, source_section TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('accepted', 'rejected')), flags_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS current_extractions (
    document_id TEXT PRIMARY KEY REFERENCES documents(id),
    extraction_id TEXT NOT NULL REFERENCES document_extractions(id),
    selected_at TEXT NOT NULL, reason TEXT NOT NULL
);
-- Phase 2: consolidation and consensus. Derived tables are rebuilt by app.placement_catalogue;
-- role_assignment_reviews holds human decisions and is never rebuilt or deleted.
CREATE TABLE IF NOT EXISTS role_categories (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, family TEXT NOT NULL, description TEXT NOT NULL,
    lifecycle TEXT NOT NULL CHECK (lifecycle IN ('proposed', 'human_approved'))
);
CREATE TABLE IF NOT EXISTS role_assignment_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL REFERENCES documents(id), original_title TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('assign', 'hold', 'exclude')),
    category_id TEXT REFERENCES role_categories(id), reviewer TEXT NOT NULL, reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK ((decision = 'assign') = (category_id IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS catalogue_builds (
    id TEXT PRIMARY KEY, built_at TEXT NOT NULL, rules_version TEXT NOT NULL, summary_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS role_assignments (
    posting_id TEXT PRIMARY KEY REFERENCES postings(id),
    build_id TEXT NOT NULL REFERENCES catalogue_builds(id),
    document_id TEXT NOT NULL REFERENCES documents(id), company_key TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('assigned', 'held_for_review', 'excluded', 'unresolved')),
    category_id TEXT REFERENCES role_categories(id), suggested_category_id TEXT REFERENCES role_categories(id),
    method TEXT NOT NULL, reasons_json TEXT NOT NULL, evidence_json TEXT NOT NULL,
    review_status TEXT NOT NULL CHECK (review_status IN ('unreviewed', 'human_decision')),
    CHECK ((state = 'assigned') = (category_id IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS category_stats (
    category_id TEXT PRIMARY KEY REFERENCES role_categories(id),
    build_id TEXT NOT NULL REFERENCES catalogue_builds(id),
    companies INTEGER NOT NULL, usable_companies INTEGER NOT NULL, opportunities INTEGER NOT NULL,
    postings INTEGER NOT NULL, sample_label TEXT NOT NULL, provisional INTEGER NOT NULL,
    provisional_reasons_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS skill_consensus (
    category_id TEXT NOT NULL REFERENCES role_categories(id), skill_key TEXT NOT NULL,
    build_id TEXT NOT NULL REFERENCES catalogue_builds(id),
    skill_name TEXT NOT NULL,
    skill_group TEXT NOT NULL CHECK (skill_group IN ('technical', 'soft_skill', 'language', 'general')),
    required_companies INTEGER NOT NULL, preferred_companies INTEGER NOT NULL,
    mentioned_companies INTEGER NOT NULL, any_companies INTEGER NOT NULL, usable_companies INTEGER NOT NULL,
    consensus_class TEXT NOT NULL,
    PRIMARY KEY (category_id, skill_key)
);
CREATE TABLE IF NOT EXISTS skill_company_evidence (
    category_id TEXT NOT NULL REFERENCES role_categories(id), skill_key TEXT NOT NULL,
    company_key TEXT NOT NULL, strongest_strength TEXT NOT NULL,
    strengths_json TEXT NOT NULL, requirement_ids_json TEXT NOT NULL,
    PRIMARY KEY (category_id, skill_key, company_key),
    FOREIGN KEY (category_id, skill_key) REFERENCES skill_consensus(category_id, skill_key)
);
CREATE INDEX IF NOT EXISTS requirements_by_posting ON requirements(posting_id);
CREATE INDEX IF NOT EXISTS postings_by_document ON postings(document_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(path: Path | str) -> sqlite3.Connection:
    connection = sqlite3.connect(Path(path), timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def transaction(path):
    connection = connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _migrate_v1_to_v2(db) -> None:
    """Add finish_reason, completeness, specificity and applicability; widen statuses.

    Existing pilot rows are kept: legacy 'succeeded' stays valid, and the new
    requirement labels are derived deterministically from stored values.
    """
    from app.placement_extraction import classify_specificity

    db.execute("ALTER TABLE extraction_attempts ADD COLUMN finish_reason TEXT")
    rows = db.execute("SELECT * FROM requirements").fetchall()
    # Keep other tables' REFERENCES clauses pointing at the original names while renaming.
    db.execute("PRAGMA legacy_alter_table = ON")
    db.execute("ALTER TABLE requirements RENAME TO requirements_v1")
    db.execute("DROP INDEX IF EXISTS requirements_by_posting")
    db.execute("ALTER TABLE document_extractions RENAME TO document_extractions_v1")
    db.execute("PRAGMA legacy_alter_table = OFF")
    for statement in SCHEMA.split(";"):
        if "document_extractions (" in statement or "requirements (" in statement or "requirements_by_posting" in statement:
            db.execute(statement)
    db.execute("INSERT INTO document_extractions (id, run_id, document_id, status, attribution_mode, company_extracted, "
               "uncertainties_json, flags_json, failure_category, created_at) SELECT id, run_id, document_id, status, "
               "attribution_mode, company_extracted, uncertainties_json, flags_json, failure_category, created_at "
               "FROM document_extractions_v1")
    for row in rows:
        flags = json.loads(row["flags_json"])
        applicability = "role" if row["scope"] == "role" else (
            "all_roles" if "explicitly_applies_to_all_roles" in flags else "unattributed")
        db.execute("INSERT INTO requirements (id, extraction_id, document_id, posting_id, scope, skill_text, category, "
                   "strength, strength_as_extracted, quote, source_section, status, flags_json, specificity, "
                   "applicability) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (row["id"], row["extraction_id"], row["document_id"], row["posting_id"], row["scope"],
                    row["skill_text"], row["category"], row["strength"], row["strength_as_extracted"], row["quote"],
                    row["source_section"], row["status"], row["flags_json"],
                    classify_specificity(row["skill_text"]), applicability))
    if db.execute("SELECT COUNT(*) FROM requirements").fetchone()[0] != len(rows):
        raise RuntimeError("Requirement row count changed during migration; rolled back.")
    db.execute("DROP TABLE requirements_v1")
    db.execute("DROP TABLE document_extractions_v1")
    db.execute("ALTER TABLE postings ADD COLUMN model_role_type TEXT")  # v1 postings predate this column
    db.execute("UPDATE postings SET model_role_type = role_type")


def _columns(db, table) -> set:
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}


def _migrate_v2_to_v3(db) -> None:
    """Add review reasons, the model's original role type, overrides and the 'language' label.

    Requirements are rebuilt (SQLite cannot widen a CHECK in place) and their
    specificity is re-derived with the current rules; every row is kept.
    """
    from app.placement_extraction import classify_specificity

    if "review_json" not in _columns(db, "document_extractions"):
        db.execute("ALTER TABLE document_extractions ADD COLUMN review_json TEXT NOT NULL DEFAULT '{}'")
    if "model_role_type" not in _columns(db, "postings"):
        db.execute("ALTER TABLE postings ADD COLUMN model_role_type TEXT")
        db.execute("UPDATE postings SET model_role_type = role_type")
    for statement in SCHEMA.split(";"):
        if "role_type_overrides (" in statement:
            db.execute(statement)
    rows = db.execute("SELECT * FROM requirements").fetchall()
    db.execute("PRAGMA legacy_alter_table = ON")
    db.execute("ALTER TABLE requirements RENAME TO requirements_v2")
    db.execute("DROP INDEX IF EXISTS requirements_by_posting")
    db.execute("PRAGMA legacy_alter_table = OFF")
    for statement in SCHEMA.split(";"):
        if "requirements (" in statement or "requirements_by_posting" in statement:
            db.execute(statement)
    for row in rows:
        db.execute("INSERT INTO requirements (id, extraction_id, document_id, posting_id, scope, skill_text, category, "
                   "strength, strength_as_extracted, quote, source_section, status, flags_json, specificity, "
                   "applicability) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (row["id"], row["extraction_id"], row["document_id"], row["posting_id"], row["scope"],
                    row["skill_text"], row["category"], row["strength"], row["strength_as_extracted"], row["quote"],
                    row["source_section"], row["status"], row["flags_json"],
                    classify_specificity(row["skill_text"]), row["applicability"]))
    if db.execute("SELECT COUNT(*) FROM requirements").fetchone()[0] != len(rows):
        raise RuntimeError("Requirement row count changed during migration; rolled back.")
    db.execute("DROP TABLE requirements_v2")


def _migrate_v3_to_v4(db) -> None:
    """Add the explicit 'current extraction' pointer per document (additive; nothing is removed).

    Initial choice: the newest non-failed extraction, else the newest failed one.
    """
    for statement in SCHEMA.split(";"):
        if "current_extractions (" in statement:
            db.execute(statement)
    now = _now()
    for row in db.execute("SELECT DISTINCT document_id FROM document_extractions").fetchall():
        chosen = db.execute("SELECT id FROM document_extractions WHERE document_id=? "
                            "ORDER BY (status='failed'), created_at DESC LIMIT 1", (row[0],)).fetchone()
        db.execute("INSERT INTO current_extractions VALUES (?,?,?,?)",
                   (row[0], chosen[0], now, "migration_v4_latest_non_failed"))


PHASE2_TABLES = ("role_categories (", "role_assignment_reviews (", "catalogue_builds (", "role_assignments (",
                 "category_stats (", "skill_consensus (", "skill_company_evidence (")


def _migrate_v4_to_v5(db) -> None:
    """Add the Phase 2 consolidation and consensus tables (additive)."""
    for statement in SCHEMA.split(";"):
        if any(table in statement for table in PHASE2_TABLES):
            db.execute(statement)


def initialize(path: Path | str) -> None:
    """Create the store, or upgrade a v1 store in one transaction (rolled back on any error)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = connect(path)
    connection.isolation_level = None
    try:
        exists = connection.execute("SELECT 1 FROM sqlite_master WHERE name='schema_info'").fetchone()
        row = connection.execute("SELECT version FROM schema_info").fetchone() if exists else None
        if row is None:
            connection.executescript(SCHEMA)
            connection.execute("INSERT INTO schema_info (version) VALUES (?)", (SCHEMA_VERSION,))
            return
        if row["version"] == SCHEMA_VERSION:
            return
        if row["version"] not in (1, 2, 3, 4):
            raise RuntimeError(f"Placement catalogue schema {row['version']} is not supported by this version.")
        connection.execute("PRAGMA foreign_keys = OFF")  # tables are rebuilt; checked before commit
        connection.execute("BEGIN IMMEDIATE")
        try:
            if row["version"] == 1:
                _migrate_v1_to_v2(connection)
            if row["version"] <= 2:
                _migrate_v2_to_v3(connection)
            if row["version"] <= 3:
                _migrate_v3_to_v4(connection)
            _migrate_v4_to_v5(connection)
            connection.execute("UPDATE schema_info SET version=?", (SCHEMA_VERSION,))
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Placement catalogue migration found broken references; rolled back.")
            connection.execute("COMMIT")
        except Exception:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
    finally:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.close()


def document_id(document) -> str:
    return f"{document.sha256[:16]}-{uuid.uuid5(uuid.NAMESPACE_URL, document.relative_path).hex[:12]}"


def save_documents(path, documents) -> dict:
    """Insert documents not yet stored (same path and content). Existing rows are left unchanged."""
    inserted = skipped = 0
    with transaction(path) as db:
        for document in documents:
            data = asdict(document)
            try:
                db.execute(
                    "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (document_id(document), document.file_name, document.relative_path, document.format,
                     document.sha256, document.size, document.status, document.error, document.page_title,
                     document.page_category, int(document.is_job_related), document.company,
                     json.dumps(document.header_titles, ensure_ascii=False), document.batch_line, document.location,
                     json.dumps(document.fields, ensure_ascii=False), document.apply_before_date,
                     json.dumps(document.skills_box, ensure_ascii=False), document.job_profile,
                     json.dumps(data["role_sections"], ensure_ascii=False), document.text,
                     json.dumps(document.flags), _now()))
                inserted += 1
            except sqlite3.IntegrityError:
                skipped += 1
    return {"inserted": inserted, "already_stored": skipped}


def create_run(path, *, mode, model, prompt_version, schema_version) -> str:
    run_id = f"{mode}-{uuid.uuid4().hex[:12]}"
    with transaction(path) as db:
        db.execute("INSERT INTO extraction_runs VALUES (?,?,?,?,?,?,NULL,'running')",
                   (run_id, mode, model, prompt_version, schema_version, _now()))
    return run_id


def finish_run(path, run_id, status) -> None:
    with transaction(path) as db:
        db.execute("UPDATE extraction_runs SET finished_at=?, status=? WHERE id=?", (_now(), status, run_id))


def record_attempt(path, *, run_id, document_id, attempt, status, error_category=None, http_status=None,
                   prompt_tokens=None, completion_tokens=None, response_text=None, validation_errors=None,
                   finish_reason=None) -> None:
    with transaction(path) as db:
        db.execute(
            "INSERT INTO extraction_attempts (run_id, document_id, attempt, status, error_category, http_status, "
            "finish_reason, prompt_tokens, completion_tokens, response_text, validation_errors_json, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, document_id, attempt, status, error_category, http_status, finish_reason, prompt_tokens,
             completion_tokens, response_text, json.dumps(validation_errors or [], ensure_ascii=False), _now()))


def save_extraction(path, *, run_id, document_id, result, reason="new_extraction") -> str:
    """Persist one validated page extraction (app.placement_extraction.PageResult).

    It becomes the document's current extraction unless it failed while a
    non-failed one already exists (a failure never hides usable evidence).
    """
    if result.status not in EXTRACTION_STATUSES:
        raise ValueError(f"Unknown extraction status {result.status!r}")
    extraction_id = uuid.uuid4().hex
    with transaction(path) as db:
        _apply_role_type_overrides(db, document_id, result)
        db.execute("INSERT INTO document_extractions (id, run_id, document_id, status, attribution_mode, "
                   "company_extracted, uncertainties_json, flags_json, failure_category, created_at, completeness_json, "
                   "review_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (extraction_id, run_id, document_id, result.status, result.attribution_mode, result.company,
                    json.dumps(result.uncertainties, ensure_ascii=False), json.dumps(result.flags),
                    result.failure_category, _now(), json.dumps(result.completeness, ensure_ascii=False),
                    json.dumps(result.review, ensure_ascii=False)))
        posting_ids = {}
        for position, posting in enumerate(result.postings):
            posting_id = uuid.uuid4().hex
            posting_ids[position] = posting_id
            db.execute("INSERT INTO postings (id, extraction_id, document_id, company, original_title, title_verified, "
                       "role_type, catalogue_eligible, needs_review, review_reasons_json, position, model_role_type) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (posting_id, extraction_id, document_id, posting.company, posting.original_title,
                        int(posting.title_verified), posting.role_type, int(posting.catalogue_eligible),
                        int(posting.needs_review), json.dumps(posting.review_reasons), position,
                        getattr(posting, "model_role_type", None) or posting.role_type))
            for detail in posting.details:
                db.execute("INSERT INTO posting_details VALUES (?,?,?,?,?,?,?,?)",
                           (uuid.uuid4().hex, posting_id, detail.kind, detail.text, detail.quote,
                            detail.source_section, detail.status, json.dumps(detail.flags)))
        for requirement in result.requirements:
            posting_id = posting_ids[requirement.posting_index] if requirement.scope == "role" else None
            db.execute("INSERT INTO requirements (id, extraction_id, document_id, posting_id, scope, skill_text, "
                       "category, strength, strength_as_extracted, quote, source_section, status, flags_json, "
                       "specificity, applicability) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (uuid.uuid4().hex, extraction_id, document_id, posting_id, requirement.scope,
                        requirement.skill_text, requirement.category, requirement.strength,
                        requirement.strength_as_extracted, requirement.quote, requirement.source_section,
                        requirement.status, json.dumps(requirement.flags), requirement.specificity,
                        requirement.applicability))
        current = db.execute("SELECT e.status FROM current_extractions c JOIN document_extractions e "
                             "ON e.id = c.extraction_id WHERE c.document_id=?", (document_id,)).fetchone()
        if current is None or result.status != "failed" or current["status"] == "failed":
            db.execute("INSERT INTO current_extractions VALUES (?,?,?,?) ON CONFLICT (document_id) DO UPDATE SET "
                       "extraction_id=excluded.extraction_id, selected_at=excluded.selected_at, reason=excluded.reason",
                       (document_id, extraction_id, _now(), reason))
    return extraction_id


def current_extraction_statuses(path) -> dict:
    """{document_id: status of its current extraction}."""
    with transaction(path) as db:
        return {row[0]: row[1] for row in db.execute(
            "SELECT c.document_id, e.status FROM current_extractions c "
            "JOIN document_extractions e ON e.id = c.extraction_id")}


def set_role_type_override(path, *, document_id, original_title, role_type, reason) -> None:
    """Record a reviewer's role-type decision. The model's own value stays in postings.model_role_type."""
    if not reason or not reason.strip():
        raise ValueError("A reason is required for a role-type override.")
    with transaction(path) as db:
        db.execute("INSERT INTO role_type_overrides VALUES (?,?,?,?,?) ON CONFLICT (document_id, original_title) "
                   "DO UPDATE SET role_type=excluded.role_type, reason=excluded.reason, created_at=excluded.created_at",
                   (document_id, original_title, role_type, reason.strip(), _now()))


def _apply_role_type_overrides(db, document_id, result) -> None:
    """Apply recorded overrides before saving; never silently: a review reason is added."""
    from app.placement_extraction import REVIEW_REASONS

    overrides = {row["original_title"]: row for row in
                 db.execute("SELECT * FROM role_type_overrides WHERE document_id=?", (document_id,))}
    for posting in result.postings:
        override = overrides.get(posting.original_title)
        if override is None:
            continue
        posting.model_role_type = posting.role_type
        posting.role_type = override["role_type"]
        posting.catalogue_eligible = override["role_type"] == "technical"
        if override["role_type"] == "unclear" and "role_type_pending_human_review" not in posting.review_reasons:
            posting.review_reasons.append("role_type_pending_human_review")
            posting.needs_review = True
            result.review.setdefault("review", []).append({
                "code": "role_type_pending_human_review",
                "explanation": f"{REVIEW_REASONS['role_type_pending_human_review']} ({posting.original_title}: "
                               f"{override['reason']})"})
            if result.status == "complete":
                result.status = "needs_review"


def load_document_rows(path, *, job_related_only=True) -> list[sqlite3.Row]:
    with transaction(path) as db:
        query = "SELECT * FROM documents" + (" WHERE is_job_related = 1 AND status = 'read'" if job_related_only else "")
        return db.execute(query + " ORDER BY relative_path").fetchall()
