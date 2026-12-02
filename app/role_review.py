"""Human-review exports and explicit concept decision recording."""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from app.role_intelligence_repository import RoleIntelligenceRepository


def export_human_review(repository: RoleIntelligenceRepository, output_path: Path | str, *, batch_id: str) -> int:
    """Write one review row per proposed role mention with source and comparison evidence."""
    with repository.transaction() as c:
        rows = c.execute("""SELECT rc.concept_id,rc.proposed_name,rc.lifecycle_status,
            m.candidate_name,m.description,m.responsibilities_json,m.distinguishing_skills_json,m.evidence_json,
            d.relative_path,d.source_filename,j.original_title,
            (SELECT cc.recommendation FROM concept_sources cs JOIN consolidation_comparisons cc
             ON cc.batch_id=rc.batch_id AND (cc.mention_a_id=cs.mention_id OR cc.mention_b_id=cs.mention_id)
             WHERE cs.concept_id=rc.concept_id ORDER BY cc.created_at LIMIT 1) AS recommendation,
            (SELECT cc.rationale FROM concept_sources cs JOIN consolidation_comparisons cc
             ON cc.batch_id=rc.batch_id AND (cc.mention_a_id=cs.mention_id OR cc.mention_b_id=cs.mention_id)
             WHERE cs.concept_id=rc.concept_id ORDER BY cc.created_at LIMIT 1) AS rationale
            FROM role_concepts rc JOIN concept_sources cs ON cs.concept_id=rc.concept_id
            JOIN role_candidate_mentions m ON m.mention_id=cs.mention_id
            JOIN jd_classifications j ON j.classification_id=m.classification_id
            JOIN source_documents d ON d.document_id=j.document_id
            WHERE rc.batch_id=? AND rc.lifecycle_status='pending_review'
            ORDER BY rc.proposed_name,d.source_filename""",(batch_id,)).fetchall()
    path=Path(output_path); path.parent.mkdir(parents=True,exist_ok=True)
    fields=["concept_id","original_title","candidate_role_title","proposed_role","responsibilities","distinguishing_skills","supporting_evidence","source_jd","consolidation_recommendation","recommendation_rationale","review_status"]
    with path.open("w",encoding="utf-8-sig",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=fields); writer.writeheader()
        for r in rows:
            writer.writerow({"concept_id":r["concept_id"],"original_title":r["original_title"],"candidate_role_title":r["candidate_name"],"proposed_role":r["proposed_name"],"responsibilities":r["responsibilities_json"],"distinguishing_skills":r["distinguishing_skills_json"],"supporting_evidence":r["evidence_json"],"source_jd":r["relative_path"],"consolidation_recommendation":r["recommendation"] or "uncertain","recommendation_rationale":r["rationale"] or "No pairwise evidence; review as an individual candidate.","review_status":r["lifecycle_status"]})
    return len(rows)


class RoleReviewService:
    def __init__(self, repository: RoleIntelligenceRepository):
        self.repository=repository

    def decide(self, *, concept_id: str, reviewer_id: str, decision: str, rationale: str, selected_role_id: str | None = None, taxonomy_version: str | None = None, stable_role_id: str | None = None) -> str:
        """Record an explicit decision; approval creates/promotes a reviewed role only."""
        if not reviewer_id.strip() or not rationale.strip(): raise ValueError("Reviewer and rationale are required")
        if decision not in {"approve_new_role","reject","approve_match"}: raise ValueError("Decision must be approve_new_role, reject or approve_match")
        if decision=="approve_match" and not selected_role_id: raise ValueError("approve_match requires selected_role_id")
        now=datetime.now(timezone.utc).isoformat()
        with self.repository.transaction() as c:
            concept=c.execute("SELECT * FROM role_concepts WHERE concept_id=?",(concept_id,)).fetchone()
            if not concept: raise KeyError(concept_id)
            if concept["lifecycle_status"]!="pending_review": raise ValueError("Only pending concepts can receive a first decision")
            if decision=="reject":
                c.execute("UPDATE role_concepts SET lifecycle_status='rejected' WHERE concept_id=?",(concept_id,))
            elif decision=="approve_match":
                approved=c.execute("SELECT 1 FROM role_nodes WHERE role_id=? AND lifecycle_status='approved' AND node_type<>'family'",(selected_role_id,)).fetchone()
                if not approved: raise ValueError("Selected role must be an approved canonical role or subrole")
                c.execute("UPDATE role_concepts SET lifecycle_status='related',promoted_role_id=? WHERE concept_id=?",(selected_role_id,concept_id))
            else:
                if not stable_role_id or not taxonomy_version: raise ValueError("Approval requires stable_role_id and taxonomy_version")
                if not c.execute("SELECT 1 FROM taxonomy_versions WHERE taxonomy_version=?",(taxonomy_version,)).fetchone(): raise ValueError("Unknown taxonomy version")
                c.execute("INSERT INTO role_nodes(role_id,node_type,lifecycle_status,created_at,promoted_at) VALUES(?,'canonical_role','approved',?,?)",(stable_role_id,now,now))
                c.execute("INSERT INTO role_definitions VALUES(?,?,?,?,?,?,?)",(stable_role_id,taxonomy_version,concept["proposed_name"],concept["role_category"],concept["description"],concept["responsibilities_json"],concept["distinguishing_skills_json"]))
                c.execute("UPDATE role_concepts SET lifecycle_status='approved',promoted_role_id=? WHERE concept_id=?",(stable_role_id,concept_id))
            review_id=__import__("hashlib").sha256(f"{concept_id}\n{reviewer_id}\n{decision}\n{now}".encode()).hexdigest()
            c.execute("INSERT INTO human_reviews VALUES(?,NULL,?,?,?,?,?,?)",(review_id,concept_id,reviewer_id,decision,selected_role_id if decision=="approve_match" else (stable_role_id if decision=="approve_new_role" else None),rationale,now))
            return review_id
