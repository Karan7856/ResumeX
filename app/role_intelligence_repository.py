"""Transactional persistence services for isolated role intelligence."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.jd_role_classifier import JDRoleClassification, classification_cache_fingerprint
from app.jd_role_inputs import JDEvidencePacket
from app.role_intelligence_store import connect, current_schema_version
from app.role_taxonomy import RoleTaxonomySnapshot


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stable_id(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


class RoleIntelligenceRepository:
    """Repository bound to an explicitly supplied, already initialized DB path."""

    def __init__(self, database_path: Path | str):
        self.database_path = Path(database_path)
        if not self.database_path.exists():
            raise FileNotFoundError("Role-intelligence database must be explicitly initialized first")
        if current_schema_version(self.database_path) < 2:
            raise RuntimeError("Role-intelligence database migration 2 is required")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = connect(self.database_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def save_source(self, packet: JDEvidencePacket) -> str:
        with self.transaction() as c:
            return self._save_source(c, packet)

    @staticmethod
    def _save_source(c: sqlite3.Connection, packet: JDEvidencePacket) -> str:
        existing = c.execute("SELECT document_id FROM source_documents WHERE relative_path=? AND source_content_hash=?", (packet.relative_path, packet.source_content_hash)).fetchone()
        doc_id = existing["document_id"] if existing else packet.document_id
        c.execute("""INSERT OR IGNORE INTO source_documents
                (document_id,relative_path,source_filename,source_content_hash,extraction_version,record_category,job_related,source_context,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""", (doc_id, packet.relative_path, packet.source_filename, packet.source_content_hash, packet.extraction_version, packet.record_category, int(packet.job_related), packet.source_context, _now()))
        c.execute("""INSERT OR IGNORE INTO source_extractions
                (document_id,extraction_version,record_category,job_related,source_context,created_at) VALUES(?,?,?,?,?,?)""",
                (doc_id, packet.extraction_version, packet.record_category, int(packet.job_related), packet.source_context, _now()))
        row = c.execute("SELECT source_context,record_category,job_related FROM source_extractions WHERE document_id=? AND extraction_version=?", (doc_id, packet.extraction_version)).fetchone()
        if tuple(row) != (packet.source_context, packet.record_category, int(packet.job_related)):
            raise ValueError("Conflicting source extraction for an existing document/version")
        return doc_id

    def create_taxonomy_version(self, version: str, *, parent_version: str | None = None, notes: str = "") -> None:
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO taxonomy_versions(taxonomy_version,status,parent_version,created_at,notes) VALUES(?, 'draft', ?, ?, ?)", (version, parent_version, _now(), notes))
            if parent_version:
                c.execute("INSERT OR IGNORE INTO role_definitions SELECT role_id, ?, role_name, role_category, description, core_responsibilities_json, distinguishing_skills_json FROM role_definitions WHERE taxonomy_version=?", (version, parent_version))
                c.execute("INSERT OR IGNORE INTO role_edges SELECT parent_role_id,child_role_id,relationship,? FROM role_edges WHERE taxonomy_version=?", (version, parent_version))

    def save_taxonomy_snapshot(self, snapshot: RoleTaxonomySnapshot, *, status: str = "draft") -> None:
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO taxonomy_versions(taxonomy_version,status,created_at) VALUES(?,?,?)", (snapshot.taxonomy_version, status, _now()))
            for role in snapshot.roles:
                c.execute("INSERT OR IGNORE INTO role_nodes(role_id,node_type,lifecycle_status,created_at) VALUES(?,?,?,?)", (role.role_id, role.node_type, role.lifecycle_status, _now()))
                c.execute("INSERT OR IGNORE INTO role_definitions VALUES(?,?,?,?,?,?,?)", (role.role_id, snapshot.taxonomy_version, role.role_name, role.role_category, role.description, json.dumps(role.core_responsibilities), json.dumps(role.distinguishing_skills)))
            for edge in snapshot.relationships:
                c.execute("INSERT OR IGNORE INTO role_edges VALUES(?,?,?,?)", (edge.parent_role_id, edge.child_role_id, edge.relationship, snapshot.taxonomy_version))

    def create_run(self, run_id: str, *, model_name: str, prompt_version: str, taxonomy_version: str, extraction_version: str, schema_version: str, status: str = "pending") -> None:
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO classification_runs(run_id,model_name,prompt_version,taxonomy_version,extraction_version,schema_version,status,started_at) VALUES(?,?,?,?,?,?,?,?)", (run_id, model_name, prompt_version, taxonomy_version, extraction_version, schema_version, status, _now()))
            row = c.execute("SELECT model_name,prompt_version,taxonomy_version,extraction_version,schema_version FROM classification_runs WHERE run_id=?", (run_id,)).fetchone()
            if tuple(row) != (model_name, prompt_version, taxonomy_version, extraction_version, schema_version):
                raise ValueError("Run ID already exists with different classifier configuration")

    def set_run_status(self, run_id: str, status: str, error_summary: str | None = None) -> None:
        if status not in {"pending", "running", "completed", "partial", "failed"}:
            raise ValueError("Invalid run status")
        with self.transaction() as c:
            c.execute("UPDATE classification_runs SET status=?, error_summary=?, completed_at=CASE WHEN ? IN ('completed','partial','failed') THEN ? ELSE completed_at END WHERE run_id=?", (status, error_summary, status, _now(), run_id))
            if c.execute("SELECT changes()").fetchone()[0] != 1:
                raise KeyError(run_id)

    def mark_run_interrupted(self, run_id: str, note: str) -> None:
        """Mark a live run interrupted without changing any of its result rows."""
        if not note.strip():
            raise ValueError("An interruption note is required")
        with self.transaction() as c:
            row = c.execute("SELECT status,recovery_status FROM classification_runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            if row["recovery_status"] == "interrupted":
                return
            if row["status"] != "running":
                raise ValueError("Only a running classification run can be marked interrupted")
            c.execute("""UPDATE classification_runs SET status='partial', recovery_status='interrupted',
                recovery_note=?, interrupted_at=?, completed_at=?, error_summary=? WHERE run_id=?""",
                (note, _now(), _now(), "Run interrupted; existing attempts and outcomes preserved.", run_id))

    def get_cached_classification(self, packet: JDEvidencePacket, *, model_name: str, prompt_version: str, taxonomy_version: str, schema_version: str):
        fp = classification_cache_fingerprint(packet, model_name=model_name, prompt_version=prompt_version, taxonomy_version=taxonomy_version, schema_version=schema_version)
        with self.transaction() as c:
            row = c.execute("SELECT j.* FROM jd_classifications j JOIN source_documents d ON d.document_id=j.document_id JOIN source_extractions e ON e.document_id=d.document_id WHERE d.source_content_hash=? AND e.extraction_version=? AND j.cache_fingerprint=? AND j.status='classified' ORDER BY j.created_at LIMIT 1", (packet.source_content_hash, packet.extraction_version, fp)).fetchone()
        return (fp, JDRoleClassification.model_validate_json(row["validated_payload_json"])) if row else (fp, None)

    def save_classification(self, packet: JDEvidencePacket, run_id: str, result: JDRoleClassification) -> str:
        with self.transaction() as c:
            doc_id = self._save_source(c, packet)
            run = c.execute("SELECT * FROM classification_runs WHERE run_id=?", (run_id,)).fetchone()
            if run is None:
                raise KeyError(run_id)
            if run["extraction_version"] != packet.extraction_version:
                raise ValueError("Packet extraction version does not match run")
            fp = classification_cache_fingerprint(packet, model_name=run["model_name"], prompt_version=run["prompt_version"], taxonomy_version=run["taxonomy_version"], schema_version=run["schema_version"])
            cid = _stable_id(doc_id, fp)
            payload = result.model_dump_json()
            old = c.execute("SELECT classification_id,validated_payload_json FROM jd_classifications WHERE document_id=? AND cache_fingerprint=?", (doc_id, fp)).fetchone()
            if old:
                if old["validated_payload_json"] != payload:
                    raise ValueError("Conflicting classification payload for immutable cache fingerprint")
                cid = old["classification_id"]
            else:
                classification_status = "classified" if result.classification_status == "classified" else "needs_review"
                c.execute("INSERT INTO jd_classifications VALUES(?,?,?,?,?,?,?, ?,NULL)", (cid, doc_id, run_id, fp, result.original_title, payload, classification_status, _now()))
                for index, a in enumerate(result.assignments):
                    mention_id = None
                    if a.decision == "proposed_role":
                        mention_id = _stable_id(cid, str(index), a.proposed_role_name or "")
                        c.execute("INSERT INTO role_candidate_mentions VALUES(?,?,?,?,?,?,?,?,?)", (mention_id,cid,a.proposed_role_name,a.proposed_role_category,a.proposed_role_description,json.dumps(a.core_responsibilities),json.dumps(a.distinguishing_skills),json.dumps([q.model_dump() for q in a.supporting_evidence]),_now()))
                    role_id = a.role_id if a.decision == "existing_role" else None
                    if role_id:
                        valid = c.execute("SELECT 1 FROM role_nodes n JOIN role_definitions d ON d.role_id=n.role_id WHERE n.role_id=? AND n.lifecycle_status='approved' AND n.node_type<>'family' AND d.taxonomy_version=?", (role_id,run["taxonomy_version"])).fetchone()
                        if not valid:
                            raise ValueError("Assignment refers to a role not assignable in the run taxonomy")
                    aid = _stable_id(cid,"assignment",str(index))
                    assignment_type = getattr(a, "assignment_type", None) or "primary"
                    match_status = {"existing_role":"matched_existing","proposed_role":"proposed_new","unresolved":"needs_review"}[a.decision]
                    assignment_name = a.role_name if a.decision == "existing_role" else (a.proposed_role_name if a.decision == "proposed_role" else None)
                    c.execute("INSERT INTO role_assignments VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (aid,cid,assignment_type,match_status,role_id,mention_id,assignment_name,a.confidence,json.dumps(a.core_responsibilities),json.dumps(a.required_skills),json.dumps(a.preferred_skills),json.dumps([q.model_dump() for q in a.supporting_evidence])))
            c.execute("INSERT OR IGNORE INTO classification_run_items VALUES(?,?,?,?,?)", (run_id,doc_id,cid,0,_now()))
            return cid

    def register_cache_hit(self, run_id: str, packet: JDEvidencePacket, *, model_name: str, prompt_version: str, taxonomy_version: str, schema_version: str) -> str | None:
        with self.transaction() as c:
            doc_id = self._save_source(c, packet)
            fp = classification_cache_fingerprint(packet,model_name=model_name,prompt_version=prompt_version,taxonomy_version=taxonomy_version,schema_version=schema_version)
            row = c.execute("SELECT j.classification_id FROM jd_classifications j JOIN source_documents d ON d.document_id=j.document_id JOIN source_extractions e ON e.document_id=d.document_id WHERE d.source_content_hash=? AND e.extraction_version=? AND j.cache_fingerprint=? AND j.status='classified' ORDER BY j.created_at LIMIT 1",(packet.source_content_hash,packet.extraction_version,fp)).fetchone()
            if not row:
                return None
            c.execute("INSERT OR IGNORE INTO classification_run_items VALUES(?,?,?,?,?)",(run_id,doc_id,row["classification_id"],1,_now()))
            return row["classification_id"]

    def record_llm_call(self, *, run_id: str, packet: JDEvidencePacket, attempt: int, status: str, prompt_tokens: int | None = None, completion_tokens: int | None = None, total_tokens: int | None = None, error_code: str | None = None) -> None:
        if status not in {"success", "api_error", "invalid_response"}:
            raise ValueError("Invalid LLM call status")
        with self.transaction() as c:
            doc_id = self._save_source(c, packet)
            event_id = _stable_id(run_id, doc_id, str(attempt))
            values = (run_id, doc_id, attempt, status, prompt_tokens, completion_tokens, total_tokens, error_code)
            old = c.execute("SELECT run_id,document_id,attempt,status,prompt_tokens,completion_tokens,total_tokens,error_code FROM llm_call_events WHERE event_id=?", (event_id,)).fetchone()
            if old:
                if tuple(old) != values:
                    raise ValueError("Conflicting LLM call event for immutable attempt")
                return
            c.execute("INSERT INTO llm_call_events VALUES(?,?,?,?,?,?,?,?,?,?)", (event_id, run_id, doc_id, attempt, status, prompt_tokens, completion_tokens, total_tokens, error_code, _now()))

    def record_attempt_diagnostic(self, *, run_id: str, packet: JDEvidencePacket, attempt: int, metadata: dict, repair_of_attempt_id: str | None = None) -> str:
        """Persist exact model response and sanitized validation metadata, never request headers/secrets."""
        with self.transaction() as c:
            doc_id = self._save_source(c, packet)
            run = c.execute("SELECT model_name,prompt_version,taxonomy_version,schema_version FROM classification_runs WHERE run_id=?", (run_id,)).fetchone()
            if not run:
                raise KeyError(run_id)
            attempt_id = _stable_id(run_id, doc_id, "attempt", str(attempt))
            status = "api_error" if metadata.get("status") == "api_error" else "response"
            safe_metadata = {k: metadata.get(k) for k in ("response_id","response_model","finish_reason","prompt_tokens","completion_tokens","total_tokens","error_code","http_status","retryable","api_error_body") if metadata.get(k) is not None}
            record = (attempt_id,run_id,doc_id,attempt,run["model_name"],run["prompt_version"],run["taxonomy_version"],run["schema_version"],status,metadata.get("response_text"),json.dumps(safe_metadata,sort_keys=True),metadata.get("error_category"),json.dumps(metadata.get("validation_errors",[]),ensure_ascii=False,sort_keys=True),repair_of_attempt_id)
            old = c.execute("SELECT attempt_id,run_id,document_id,attempt,model_name,prompt_version,taxonomy_version,schema_version,status,response_text,response_metadata_json,error_category,validation_errors_json,repair_of_attempt_id FROM classification_attempt_diagnostics WHERE attempt_id=?",(attempt_id,)).fetchone()
            if old:
                if tuple(old) != record:
                    raise ValueError("Conflicting diagnostic for an immutable classifier attempt")
                return attempt_id
            c.execute("INSERT INTO classification_attempt_diagnostics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(*record,_now()))
            return attempt_id

    def record_classification_outcome(self, *, run_id: str, packet: JDEvidencePacket, status: str, reason: str, attempts: int, classification_id: str | None = None) -> None:
        if not packet.job_related:
            raise ValueError("Classification outcomes are only for job-related records")
        if status not in {"classified","ambiguous","unresolved","failed"}:
            raise ValueError("Invalid classification outcome")
        with self.transaction() as c:
            doc_id = self._save_source(c, packet)
            values=(run_id,doc_id,classification_id,packet.original_title,status,reason,attempts)
            old=c.execute("SELECT run_id,document_id,classification_id,original_title,status,reason,attempts FROM classification_outcomes WHERE run_id=? AND document_id=?",(run_id,doc_id)).fetchone()
            if old:
                if tuple(old) != values: raise ValueError("Conflicting outcome for immutable run/document")
                return
            c.execute("INSERT INTO classification_outcomes VALUES(?,?,?,?,?,?,?,?)",(*values,_now()))
