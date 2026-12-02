"""Evidence-based, deterministic dataset-wide candidate mention comparison.

Recommendations remain pending human review. This module never approves or
merges taxonomy roles and uses responsibilities as its primary signal.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from itertools import combinations

from app.role_intelligence_repository import RoleIntelligenceRepository


def _terms(text: str) -> set[str]:
    ignored = {"the", "and", "for", "with", "from", "into", "using", "will", "work", "role", "team", "this", "that", "have", "has", "their", "your", "are", "our", "you", "who"}
    return {x for x in re.findall(r"[a-z][a-z0-9+#.]{2,}", text.casefold()) if x not in ignored}


def _similarity(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def consolidate_candidate_mentions(repository: RoleIntelligenceRepository, source_run_id: str, *, batch_id: str, model_name: str = "deterministic-review", prompt_version: str = "responsibility-jaccard-v1", taxonomy_version: str) -> list[str]:
    """Compare all proposed mentions in the run, persist evidence, and make pending concepts.

    Lexical similarity is a review aid rather than a semantic model. Ambiguous pairs
    remain uncertain; no pair receives an automatic approval.
    """
    now = datetime.now(timezone.utc).isoformat()
    with repository.transaction() as c:
        c.execute("INSERT OR IGNORE INTO consolidation_batches VALUES(?,?,?,?,?,?,?,NULL)", (batch_id,source_run_id,model_name,prompt_version,taxonomy_version,"pending",now))
        batch = c.execute("SELECT source_run_id,taxonomy_version FROM consolidation_batches WHERE batch_id=?",(batch_id,)).fetchone()
        if not batch or (batch["source_run_id"],batch["taxonomy_version"]) != (source_run_id,taxonomy_version):
            raise ValueError("Batch ID already exists with different configuration")
        rows = c.execute("""SELECT m.*,j.document_id,d.relative_path,d.source_filename
            FROM role_candidate_mentions m JOIN jd_classifications j ON j.classification_id=m.classification_id
            JOIN source_documents d ON d.document_id=j.document_id
            WHERE j.run_id=? OR EXISTS (SELECT 1 FROM classification_run_items ri WHERE ri.run_id=? AND ri.classification_id=j.classification_id)
            ORDER BY m.mention_id""",(source_run_id,source_run_id)).fetchall()
        mentions = [dict(row) for row in rows]
        responsibility_terms = {m["mention_id"]:_terms(" ".join(json.loads(m["responsibilities_json"]))) for m in mentions}
        skill_terms = {m["mention_id"]:_terms(" ".join(json.loads(m["distinguishing_skills_json"]))) for m in mentions}
        pairs = {}
        for left,right in combinations(mentions,2):
            a,b=left["mention_id"],right["mention_id"]
            rs=_similarity(responsibility_terms[a],responsibility_terms[b]); ss=_similarity(skill_terms[a],skill_terms[b])
            if rs >= .42:
                rec="same_concept"; rationale="Responsibilities show substantial lexical overlap; compare as a possible same-work concept."
            elif rs >= .16 or ss >= .45:
                rec="related_but_distinct"; rationale="Some responsibility or skill overlap exists, while evidence does not establish the same work concept."
            else:
                rec="uncertain"; rationale="Available text overlap is insufficient to establish equivalence or a meaningful distinction."
            ev={"source_a":{"document_id":left["document_id"],"source_filename":left["source_filename"],"relative_path":left["relative_path"],"original_title":left["candidate_name"],"responsibilities":json.loads(left["responsibilities_json"]),"skills":json.loads(left["distinguishing_skills_json"])},"source_b":{"document_id":right["document_id"],"source_filename":right["source_filename"],"relative_path":right["relative_path"],"original_title":right["candidate_name"],"responsibilities":json.loads(right["responsibilities_json"]),"skills":json.loads(right["distinguishing_skills_json"])}}
            c.execute("INSERT OR IGNORE INTO consolidation_comparisons VALUES(?,?,?,?,?,?,?,?)",(batch_id,a,b,rec,rationale,json.dumps({"responsibility_jaccard":rs,"skill_jaccard":ss},sort_keys=True),json.dumps(ev,ensure_ascii=False,sort_keys=True),now))
            pairs[(a,b)]=rec
        # Complete-link clustering prevents transitive chains from silently combining distinct roles.
        clusters=[]
        for m in mentions:
            eligible=[cl for cl in clusters if all(pairs.get(tuple(sorted((m["mention_id"],x["mention_id"]))))=="same_concept" for x in cl)]
            if eligible: eligible[0].append(m)
            else: clusters.append([m])
        concept_ids=[]
        for cluster in clusters:
            mids=sorted(x["mention_id"] for x in cluster)
            concept_id=hashlib.sha256((batch_id+"\n"+"\n".join(mids)).encode()).hexdigest()
            concept_ids.append(concept_id)
            names=[]
            resp=[]; skills=[]
            for x in cluster:
                if x["candidate_name"] not in names: names.append(x["candidate_name"])
                resp += json.loads(x["responsibilities_json"]); skills += json.loads(x["distinguishing_skills_json"])
            proposed=names[0] if len(names)==1 else " / ".join(names[:3])
            c.execute("""INSERT OR IGNORE INTO role_concepts
                (concept_id,batch_id,proposed_name,role_category,description,responsibilities_json,distinguishing_skills_json,why_existing_roles_are_insufficient,parent_family_role_id,lifecycle_status,consolidated_from_count,promoted_role_id,created_at,proposed_family_name)
                VALUES(?,?,?,?,?,?,?,?,NULL,'pending_review',?,NULL,?,NULL)""",(concept_id,batch_id,proposed,cluster[0]["role_category"],"; ".join(resp[:8]),json.dumps(list(dict.fromkeys(resp))),json.dumps(list(dict.fromkeys(skills))),"Dataset-wide candidate mention cluster awaiting explicit human review.",len(cluster),now))
            for x in cluster:
                c.execute("INSERT OR IGNORE INTO concept_sources VALUES(?,?,?,?)",(concept_id,x["mention_id"],"same_concept" if len(cluster)>1 else "uncertain",x["evidence_json"]))
        c.execute("UPDATE consolidation_batches SET status='completed',completed_at=? WHERE batch_id=?",(now,batch_id))
        return concept_ids
