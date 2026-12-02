"""Run a bounded, auditable Groq role-classification pilot from extracted JDs."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.jd_role_strict_classifier import (
    DEFAULT_MODEL_NAME, PROMPT_VERSION, SCHEMA_VERSION, MAX_TRANSIENT_RETRIES,
    RoleClassifierAPIError, RoleClassifierResponseError, classify_jd,
)
from app.jd_role_inputs import EXTRACTION_VERSION, JDEvidencePacket, load_jd_evidence_csv
from app.role_consolidation import consolidate_candidate_mentions
from app.role_intelligence_repository import RoleIntelligenceRepository
from app.role_intelligence_store import initialize_database
from app.role_review import export_human_review


PILOT_TAXONOMY_VERSION = "pilot-proposal-only-v1"
PILOT_PROMPT_VERSION = PROMPT_VERSION + "-pilot-proposal-only-v2"
QUALITY_TAXONOMY_VERSION = "pilot-proposal-only-v2"
QUALITY_PROMPT_VERSION = PROMPT_VERSION + "-quality-v3"
MAX_STRUCTURED_ATTEMPTS = MAX_TRANSIENT_RETRIES + 1


def _matches(packet: JDEvidencePacket, pattern: str) -> bool:
    return bool(re.search(pattern, (packet.original_title or "").casefold()))


def _matches_any_title(packet: JDEvidencePacket, pattern: str) -> bool:
    return bool(re.search(pattern, " ".join(packet.original_titles).casefold()))


def select_representative_packets(packets: list[JDEvidencePacket], limit: int = 18) -> list[JDEvidencePacket]:
    """Deterministic, diverse sample with explicit role-family and ambiguity strata."""
    if limit < 15 or limit > 20:
        raise ValueError("Pilot size must be between 15 and 20 records")
    quotas = [4,3,2,3,3,3]
    while sum(quotas) > limit:
        for i in (0,1,3,4,5):
            if quotas[i] > 2:
                quotas[i] -= 1
                break
    strata = [
        (r"\b(ai|artificial intelligence|machine learning|\bml\b|data science)\b", quotas[0]),
        (r"\bbackend\b|back-end", quotas[1]),
        (r"\bfrontend\b|front-end|ui developer", quotas[2]),
        (r"full[ -]?stack", quotas[3]),
        (r"\bdata (engineer|analyst|scientist|analytics)\b", quotas[4]),
        (r"^(intern|engineer|associate|analyst|trainee|technical|apprenticeship)\b|\b(intern|trainee)\b", quotas[5]),
    ]
    chosen: list[JDEvidencePacket] = []
    selected: set[str] = set()
    for pattern, quota in strata:
        candidates = [p for p in packets if p.document_id not in selected and _matches(p, pattern)]
        if len(candidates) < quota:
            primary_ids = {p.document_id for p in candidates}
            candidates += [p for p in packets if p.document_id not in selected and p.document_id not in primary_ids and _matches_any_title(p, pattern)]
        for packet in candidates[:quota]:
            chosen.append(packet); selected.add(packet.document_id)
    if len(chosen) < limit:
        # Fill only from job-related records, preferring distinct original titles.
        candidates = [p for p in packets if p.document_id not in selected]
        seen_titles = {p.original_title.casefold() for p in chosen if p.original_title}
        for packet in candidates:
            title = (packet.original_title or "").casefold()
            if title not in seen_titles or not title:
                chosen.append(packet); selected.add(packet.document_id)
                if title: seen_titles.add(title)
            if len(chosen) == limit: break
        if len(chosen) < limit:
            for packet in candidates:
                if packet.document_id not in selected:
                    chosen.append(packet); selected.add(packet.document_id)
                    if len(chosen) == limit: break
    if len(chosen) != limit:
        raise ValueError(f"Only {len(chosen)} eligible records are available for pilot size {limit}")
    return chosen


def _make_client():
    """Use the project's .env-backed Groq configuration without printing credentials."""
    from dotenv import load_dotenv
    from groq import Groq

    root = Path(__file__).resolve().parent.parent
    load_dotenv(root / ".env")
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("Groq is not configured; set GROQ_API_KEY in the project environment.")
    return Groq(api_key=key, max_retries=0, timeout=20.0)


def _classify_with_transient_retries(repository, *, run_id: str, packet: JDEvidencePacket,
                                     client, prompt_version: str, proposal_only: bool):
    """Retry only connection, rate-limit, and server failures; persist every request."""
    for attempt in range(1, MAX_STRUCTURED_ATTEMPTS + 1):
        metadata = {}
        try:
            result = classify_jd(
                packet, client, [], model=DEFAULT_MODEL_NAME, prompt_version=prompt_version,
                proposal_only=proposal_only, on_response_metadata=metadata.update,
            )
            repository.record_llm_call(
                run_id=run_id, packet=packet, attempt=attempt, status="success",
                prompt_tokens=metadata.get("prompt_tokens"), completion_tokens=metadata.get("completion_tokens"),
                total_tokens=metadata.get("total_tokens"),
            )
            repository.record_attempt_diagnostic(run_id=run_id, packet=packet, attempt=attempt, metadata=metadata)
            return result, metadata, attempt, None
        except RoleClassifierResponseError as exc:
            category = metadata.get("error_category", "semantic_validation")
            repository.record_llm_call(
                run_id=run_id, packet=packet, attempt=attempt, status="invalid_response",
                error_code=category, prompt_tokens=metadata.get("prompt_tokens"),
                completion_tokens=metadata.get("completion_tokens"), total_tokens=metadata.get("total_tokens"),
            )
            repository.record_attempt_diagnostic(run_id=run_id, packet=packet, attempt=attempt, metadata=metadata)
            return None, metadata, attempt, exc
        except RoleClassifierAPIError as exc:
            metadata.setdefault("error_category", exc.error_category)
            metadata.setdefault("http_status", exc.http_status)
            repository.record_llm_call(
                run_id=run_id, packet=packet, attempt=attempt, status="api_error",
                error_code=exc.error_category,
            )
            repository.record_attempt_diagnostic(run_id=run_id, packet=packet, attempt=attempt, metadata=metadata)
            if not exc.transient or attempt == MAX_STRUCTURED_ATTEMPTS:
                return None, metadata, attempt, exc
            time.sleep(min(0.5 * (2 ** (attempt - 1)), 2.0))
    raise AssertionError("bounded classifier retry loop did not terminate")


def export_pilot_review_csv(repository: RoleIntelligenceRepository, output_path: Path, *, run_id: str, batch_id: str) -> int:
    """Export each run assignment once with source, model evidence and one pairwise recommendation."""
    with repository.transaction() as c:
        rows=c.execute("""SELECT d.relative_path,d.source_filename,COALESCE(j.original_title,co.original_title) AS original_title,j.validated_payload_json,co.status AS outcome_status,co.reason AS outcome_reason,
            a.assignment_type,a.match_status,a.role_name,a.confidence,a.responsibilities_json,
            a.required_skills_json,a.preferred_skills_json,a.evidence_json,m.candidate_name,m.responsibilities_json AS mention_responsibilities_json,m.distinguishing_skills_json,
            rc.proposed_name,
            (SELECT cc.recommendation FROM consolidation_comparisons cc
             WHERE cc.batch_id=? AND (cc.mention_a_id=a.mention_id OR cc.mention_b_id=a.mention_id)
             LIMIT 1) AS recommendation,
            (SELECT cc.rationale FROM consolidation_comparisons cc
             WHERE cc.batch_id=? AND (cc.mention_a_id=a.mention_id OR cc.mention_b_id=a.mention_id)
             LIMIT 1) AS rationale
            FROM classification_outcomes co
            JOIN source_documents d ON d.document_id=co.document_id
            LEFT JOIN jd_classifications j ON j.classification_id=co.classification_id
            LEFT JOIN role_assignments a ON a.classification_id=co.classification_id
            LEFT JOIN concept_sources cs ON cs.mention_id=a.mention_id
                AND cs.concept_id IN (SELECT concept_id FROM role_concepts WHERE batch_id=?)
            LEFT JOIN role_concepts rc ON rc.concept_id=cs.concept_id
            LEFT JOIN role_candidate_mentions m ON m.mention_id=a.mention_id
            WHERE co.run_id=? ORDER BY d.source_filename,a.assignment_type,a.assignment_id""",(batch_id,batch_id,batch_id,run_id)).fetchall()
    output_path.parent.mkdir(parents=True,exist_ok=True)
    fields=["source_jd","original_title","classification_status","outcome_reason","assigned_role","proposed_role","assignment_type","match_status","listing_scope","listing_scope_reason","listing_scope_evidence","responsibilities","required_skills","preferred_skills","distinguishing_skills","skill_evidence","skills_not_specified_reason","supporting_evidence","confidence_uncalibrated","consolidation_recommendation","recommendation_rationale"]
    with output_path.open("w",encoding="utf-8-sig",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=fields); writer.writeheader()
        for row in rows:
            payload=json.loads(row["validated_payload_json"] or "{}")
            assigned=row["role_name"] or row["candidate_name"] or ""
            assignments=payload.get("assignments", [])
            assignment=next((a for a in assignments if (a.get("assignment_type") or "primary")== (row["assignment_type"] or "primary") and ((a.get("role_name") or a.get("proposed_role_name") or "")==assigned)),None)
            if assignment is None and len(assignments)==1: assignment=assignments[0]
            unresolved_reason=next((a.get("unresolved_reason") for a in assignments if a.get("decision")=="unresolved"),"")
            writer.writerow({"source_jd":row["relative_path"],"original_title":row["original_title"],"classification_status":row["outcome_status"] or payload.get("classification_status") or "unresolved","outcome_reason":row["outcome_reason"] or unresolved_reason or payload.get("classification_reason") or "","assigned_role":assigned,"proposed_role":row["proposed_name"] or assigned,"assignment_type":row["assignment_type"] or "primary","match_status":row["match_status"] or "needs_review","listing_scope":payload.get("listing_scope") or "ambiguous","listing_scope_reason":payload.get("listing_scope_reason") or "","listing_scope_evidence":json.dumps(payload.get("listing_scope_evidence",[]),ensure_ascii=False),"responsibilities":row["responsibilities_json"] if row["responsibilities_json"] not in (None,"[]") else (row["mention_responsibilities_json"] or "[]"),"required_skills":row["required_skills_json"] or "[]","preferred_skills":row["preferred_skills_json"] or "[]","distinguishing_skills":row["distinguishing_skills_json"] or "[]","skill_evidence":json.dumps((assignment or {}).get("skill_evidence",[]),ensure_ascii=False),"skills_not_specified_reason":(assignment or {}).get("skills_not_specified_reason") or "","supporting_evidence":row["evidence_json"] or json.dumps(payload.get("supporting_evidence",[]),ensure_ascii=False),"confidence_uncalibrated":row["confidence"] if row["confidence"] is not None else "","consolidation_recommendation":row["recommendation"] or "uncertain","recommendation_rationale":row["rationale"] or "No pairwise evidence; review classification individually."})
    return len(rows)


def pilot_usage_summary(repository: RoleIntelligenceRepository) -> dict:
    """Cumulative token/call accounting for pilot runs stored in this database."""
    with repository.transaction() as c:
        rows=c.execute("SELECT status,COUNT(*) AS calls,SUM(prompt_tokens) AS prompt_tokens,SUM(completion_tokens) AS completion_tokens,SUM(total_tokens) AS total_tokens FROM llm_call_events GROUP BY status").fetchall()
        classified=c.execute("SELECT COUNT(DISTINCT cache_fingerprint) FROM jd_classifications WHERE status='classified'").fetchone()[0]
    groups=[dict(r) for r in rows]
    prompt=sum(r["prompt_tokens"] or 0 for r in groups)
    completion=sum(r["completion_tokens"] or 0 for r in groups)
    return {
        "classified_unique_records": classified,
        "llm_call_events": sum(r["calls"] for r in groups),
        "calls_by_status": groups,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt+completion,
        "estimated_cost_usd": round(prompt*0.15/1_000_000 + completion*0.60/1_000_000, 8),
        "pricing_usd_per_million_tokens": {"input":0.15,"output":0.60},
        "pricing_source":"https://console.groq.com/docs/model/openai/gpt-oss-120b",
        "pricing_note":"Estimate uses published standard input/output rates and does not model account-specific credits or cached-token discounts.",
    }


def run_pilot(*, input_csv: Path, output_dir: Path, database_path: Path, limit: int = 18, client=None, request_interval_seconds: int | None = None) -> dict:
    """Run only the bounded sample and write outputs outside the source report folder."""
    packets = load_jd_evidence_csv(input_csv, job_related_only=True, extraction_version=EXTRACTION_VERSION)
    sample = select_representative_packets(packets, limit)
    output_dir.mkdir(parents=True, exist_ok=True)
    initialize_database(database_path)
    repository = RoleIntelligenceRepository(database_path)
    repository.create_taxonomy_version(PILOT_TAXONOMY_VERSION, notes="Empty proposal-only pilot catalog; no roles are pre-approved.")
    run_id = "pilot-" + uuid.uuid4().hex
    repository.create_run(run_id, model_name=DEFAULT_MODEL_NAME, prompt_version=PILOT_PROMPT_VERSION, taxonomy_version=PILOT_TAXONOMY_VERSION, extraction_version=EXTRACTION_VERSION, schema_version=SCHEMA_VERSION, status="running")
    live_client = client is None
    client = client or _make_client()
    request_interval_seconds = (35 if live_client else 0) if request_interval_seconds is None else request_interval_seconds
    last_live_request = None
    outcomes = []
    for packet in sample:
        fingerprint, cached = repository.get_cached_classification(packet, model_name=DEFAULT_MODEL_NAME, prompt_version=PILOT_PROMPT_VERSION, taxonomy_version=PILOT_TAXONOMY_VERSION, schema_version=SCHEMA_VERSION)
        if cached is not None:
            classification_id = repository.register_cache_hit(run_id, packet, model_name=DEFAULT_MODEL_NAME, prompt_version=PILOT_PROMPT_VERSION, taxonomy_version=PILOT_TAXONOMY_VERSION, schema_version=SCHEMA_VERSION)
            unresolved_reason=next((a.unresolved_reason for a in cached.assignments if a.decision=="unresolved"),None)
            repository.record_classification_outcome(run_id=run_id,packet=packet,status=cached.classification_status,reason=unresolved_reason or cached.listing_scope_reason or cached.classification_reason,attempts=0,classification_id=classification_id)
            outcomes.append({"packet": packet, "result": cached, "classification_id": classification_id, "status": "cache_hit", "fingerprint": fingerprint})
            continue
        if request_interval_seconds and last_live_request is not None:
            time.sleep(max(0, request_interval_seconds - (time.monotonic() - last_live_request)))
        last_live_request = time.monotonic()
        result, metadata, attempts, error = _classify_with_transient_retries(
            repository, run_id=run_id, packet=packet, client=client,
            prompt_version=PILOT_PROMPT_VERSION, proposal_only=True,
        )
        if result is not None:
            classification_id = repository.save_classification(packet, run_id, result)
            unresolved_reason=next((a.unresolved_reason for a in result.assignments if a.decision=="unresolved"),None)
            repository.record_classification_outcome(run_id=run_id,packet=packet,status=result.classification_status,reason=unresolved_reason or result.listing_scope_reason or result.classification_reason,attempts=attempts,classification_id=classification_id)
            outcomes.append({"packet": packet, "result": result, "classification_id": classification_id, "status": "classified", "fingerprint": fingerprint})
        else:
            failure_status = "api_error" if isinstance(error, RoleClassifierAPIError) else "invalid_response"
            category = metadata.get("error_category", "unknown")
            repository.record_classification_outcome(run_id=run_id,packet=packet,status="failed",reason=f"Classification failed: {category}",attempts=attempts)
            outcomes.append({"packet": packet, "result": None, "classification_id": None, "status": failure_status, "error_code": category})
    successful = [x for x in outcomes if x["result"] is not None]
    repository.set_run_status(run_id, "completed" if all(x["result"] for x in outcomes) else ("partial" if successful else "failed"))
    # Consolidation creates only pending review concepts; it does not modify taxonomy approval state.
    batch_id = "pilot-consolidation-" + uuid.uuid4().hex
    concepts = consolidate_candidate_mentions(repository, run_id, batch_id=batch_id, taxonomy_version=PILOT_TAXONOMY_VERSION)
    review_csv = output_dir / "pilot_human_review.csv"
    mention_review_csv = output_dir / "pilot_consolidation_review.csv"
    export_human_review(repository, mention_review_csv, batch_id=batch_id)
    review_rows=export_pilot_review_csv(repository,review_csv,run_id=run_id,batch_id=batch_id)
    summary = {
        "run_id": run_id, "batch_id": batch_id, "model_name": DEFAULT_MODEL_NAME,
        "prompt_version": PILOT_PROMPT_VERSION, "taxonomy_version": PILOT_TAXONOMY_VERSION,
        "extraction_version": EXTRACTION_VERSION, "schema_version": SCHEMA_VERSION,
        "selected_records": len(sample), "classified_records": sum(x["status"] == "classified" for x in outcomes),
        "cache_hits": sum(x["status"] == "cache_hit" for x in outcomes),
        "failed_records": [ {"source_filename": x["packet"].source_filename, "status": x["status"], "error_code": x.get("error_code")} for x in outcomes if x["result"] is None],
        "pending_concepts": len(concepts), "human_review_csv": str(review_csv.resolve()),
        "human_review_rows": review_rows,
        "consolidation_review_csv": str(mention_review_csv.resolve()),
        "database_path": str(database_path.resolve()), "records": [],
    }
    for x in outcomes:
        pkt=x["packet"]; result=x["result"]
        rec={"source_filename":pkt.source_filename,"original_title":pkt.original_title,"company":pkt.company,"status":x["status"],"classification_id":x["classification_id"]}
        if result:
            assignments=result.assignments
            rec["assignments"]=[{"decision":a.decision,"role_name":getattr(a,"role_name",None) or getattr(a,"proposed_role_name",None),"role_id":getattr(a,"role_id",None),"assignment_type":getattr(a,"assignment_type",None),"confidence":a.confidence,"responsibilities":a.core_responsibilities,"required_skills":a.required_skills,"preferred_skills":a.preferred_skills,"distinguishing_skills":a.distinguishing_skills,"classification_reason":a.classification_reason,"unresolved_reason":getattr(a,"unresolved_reason",None),"evidence":[q.model_dump() for q in a.supporting_evidence]} for a in assignments]
        summary["records"].append(rec)
    with repository.transaction() as c:
        usage=c.execute("SELECT status,COUNT(*) AS calls,SUM(prompt_tokens) AS prompt_tokens,SUM(completion_tokens) AS completion_tokens,SUM(total_tokens) AS total_tokens FROM llm_call_events WHERE run_id=? GROUP BY status",(run_id,)).fetchall()
    summary["api_usage"]=[dict(r) for r in usage]
    summary["cumulative_pilot_usage"]=pilot_usage_summary(repository)
    report_path=output_dir/"pilot_report.json"
    report_path.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    return summary


def run_quality_retest(*, input_csv: Path, previous_report: Path, output_dir: Path, database_path: Path, client=None, request_interval_seconds: int | None = None) -> dict:
    """Re-test prior validation failures and two multi-role examples in a new run/version."""
    old_report=json.loads(previous_report.read_text(encoding="utf-8"))
    failed_names={item["source_filename"] for item in old_report.get("failed_records",[]) if item.get("status")=="invalid_response"}
    multi_titles={"AI Developer / Programmer","Backend Engineer and IOT"}
    all_packets=load_jd_evidence_csv(input_csv,job_related_only=True,extraction_version=EXTRACTION_VERSION)
    selected=[p for p in all_packets if p.source_filename in failed_names or p.original_title in multi_titles]
    if len({p.source_filename for p in selected}) != len(failed_names)+2:
        missing=failed_names-{p.source_filename for p in selected}
        raise ValueError(f"Could not locate all requested retest sources: {sorted(missing)}")
    if len(selected)>10 or len(selected)<10:
        raise ValueError(f"Expected exactly 10 records (8 failed + 2 multi-role), found {len(selected)}")
    output_dir.mkdir(parents=True,exist_ok=True)
    initialize_database(database_path)
    repo=RoleIntelligenceRepository(database_path)
    repo.create_taxonomy_version(QUALITY_TAXONOMY_VERSION,notes="Versioned proposal-only pilot taxonomy; no unreviewed role concepts are approved.")
    run_id="quality-retest-"+uuid.uuid4().hex
    repo.create_run(run_id,model_name=DEFAULT_MODEL_NAME,prompt_version=QUALITY_PROMPT_VERSION,taxonomy_version=QUALITY_TAXONOMY_VERSION,extraction_version=EXTRACTION_VERSION,schema_version=SCHEMA_VERSION,status="running")
    live_client=client is None
    client=client or _make_client()
    interval=(35 if live_client else 0) if request_interval_seconds is None else request_interval_seconds
    last_request=None
    outcomes=[]
    for packet in selected:
        fingerprint,cached=repo.get_cached_classification(packet,model_name=DEFAULT_MODEL_NAME,prompt_version=QUALITY_PROMPT_VERSION,taxonomy_version=QUALITY_TAXONOMY_VERSION,schema_version=SCHEMA_VERSION)
        if cached is not None:
            cid=repo.register_cache_hit(run_id,packet,model_name=DEFAULT_MODEL_NAME,prompt_version=QUALITY_PROMPT_VERSION,taxonomy_version=QUALITY_TAXONOMY_VERSION,schema_version=SCHEMA_VERSION)
            status=cached.classification_status or "unresolved"
            unresolved_reason=next((a.unresolved_reason for a in cached.assignments if a.decision=="unresolved"),None)
            reason=unresolved_reason or cached.listing_scope_reason or cached.classification_reason
            repo.record_classification_outcome(run_id=run_id,packet=packet,status=status,reason=reason,attempts=0,classification_id=cid)
            outcomes.append({"packet":packet,"status":status,"attempts":0,"classification_id":cid,"cached":True})
            continue
        if interval and last_request is not None:
            time.sleep(max(0,interval-(time.monotonic()-last_request)))
        last_request=time.monotonic()
        result, metadata, calls, error = _classify_with_transient_retries(
            repo, run_id=run_id, packet=packet, client=client,
            prompt_version=QUALITY_PROMPT_VERSION, proposal_only=True,
        )
        error_category=metadata.get("error_category")
        if result is not None:
            cid=repo.save_classification(packet,run_id,result)
            status=result.classification_status or "unresolved"
            unresolved_reason=next((a.unresolved_reason for a in result.assignments if a.decision=="unresolved"),None)
            reason=unresolved_reason or result.listing_scope_reason or result.classification_reason
            repo.record_classification_outcome(run_id=run_id,packet=packet,status=status,reason=reason,attempts=calls,classification_id=cid)
            outcomes.append({"packet":packet,"status":status,"attempts":calls,"classification_id":cid,"cached":False})
        else:
            reason=f"Classification failed after {calls} attempt(s); final category: {error_category or 'unknown'}."
            repo.record_classification_outcome(run_id=run_id,packet=packet,status="failed",reason=reason,attempts=calls)
            outcomes.append({"packet":packet,"status":"failed","attempts":calls,"classification_id":None,"cached":False,"error_category":error_category,"validation_errors":metadata.get("validation_errors",[])})
    run_status="completed" if all(o["status"] in {"classified","ambiguous","unresolved"} for o in outcomes) else "partial"
    repo.set_run_status(run_id,run_status)
    batch_id="quality-consolidation-"+uuid.uuid4().hex
    concepts=consolidate_candidate_mentions(repo,run_id,batch_id=batch_id,taxonomy_version=QUALITY_TAXONOMY_VERSION)
    review_csv=output_dir/"human_review.csv"
    review_rows=export_pilot_review_csv(repo,review_csv,run_id=run_id,batch_id=batch_id)
    with repo.transaction() as c:
        diagnostic_rows=c.execute("""SELECT x.*,d.source_filename FROM classification_attempt_diagnostics x
            JOIN source_documents d ON d.document_id=x.document_id WHERE x.run_id=? ORDER BY x.created_at,x.document_id,x.attempt""",(run_id,)).fetchall()
        outcome_rows=c.execute("SELECT status,COUNT(*) AS records FROM classification_outcomes WHERE run_id=? GROUP BY status",(run_id,)).fetchall()
    diagnostic_json=[{"source_filename":r["source_filename"],"document_id":r["document_id"],"run_id":r["run_id"],"attempt":r["attempt"],"model_name":r["model_name"],"prompt_version":r["prompt_version"],"taxonomy_version":r["taxonomy_version"],"schema_version":r["schema_version"],"status":r["status"],"response_metadata":json.loads(r["response_metadata_json"]),"error_category":r["error_category"],"validation_errors":json.loads(r["validation_errors_json"]),"repair_of_attempt_id":r["repair_of_attempt_id"]} for r in diagnostic_rows]
    patterns={}
    for row in diagnostic_json:
        for err in row["validation_errors"]:
            key=(row["error_category"] or "api_error",str(err.get("loc",[])),str(err.get("type","unknown")))
            patterns[key]=patterns.get(key,0)+1
    report={"run_id":run_id,"batch_id":batch_id,"model_name":DEFAULT_MODEL_NAME,"prompt_version":QUALITY_PROMPT_VERSION,"taxonomy_version":QUALITY_TAXONOMY_VERSION,"extraction_version":EXTRACTION_VERSION,"schema_version":SCHEMA_VERSION,"selected_records":len(selected),"outcomes_by_status":[dict(r) for r in outcome_rows],"attempts_per_record":MAX_STRUCTURED_ATTEMPTS,"api_attempt_diagnostics":diagnostic_json,"recurring_validation_patterns":[{"category":k[0],"field_path":k[1],"error_type":k[2],"occurrences":v} for k,v in sorted(patterns.items(),key=lambda x:(-x[1],x[0]))],"records":[{"source_filename":o["packet"].source_filename,"document_id":o["packet"].document_id,"original_title":o["packet"].original_title,"status":o["status"],"attempts":o["attempts"],"cached":o["cached"],"error_category":o.get("error_category")} for o in outcomes],"pending_concepts":len(concepts),"human_review_rows":review_rows,"human_review_csv":str(review_csv.resolve()),"database_path":str(database_path.resolve()),"cumulative_pilot_usage":pilot_usage_summary(repo)}
    path=output_dir/"quality_diagnostics.json"
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description="Run a bounded 15–20 JD role-intelligence pilot.")
    parser.add_argument("--input",type=Path,default=Path("outputs/portal_html_analysis/extracted_jds.csv"))
    parser.add_argument("--output",type=Path,default=Path("outputs/role_intelligence_pilot"))
    parser.add_argument("--database",type=Path,default=Path("outputs/role_intelligence_pilot/role_intelligence_pilot.sqlite3"))
    parser.add_argument("--limit",type=int,default=18)
    parser.add_argument("--quality-retest",action="store_true",help="Retest the eight failed records and two multi-role examples from the prior pilot report")
    parser.add_argument("--previous-report",type=Path,default=Path("outputs/role_intelligence_pilot/pilot_report.json"))
    args=parser.parse_args(argv)
    if not args.input.is_file(): parser.error(f"Extracted dataset report not found: {args.input}")
    if args.quality_retest:
        result=run_quality_retest(input_csv=args.input,previous_report=args.previous_report,output_dir=args.output,database_path=args.database)
        print(json.dumps({k:result[k] for k in ("run_id","selected_records","outcomes_by_status","pending_concepts","human_review_rows","human_review_csv","cumulative_pilot_usage")},indent=2))
        return
    result=run_pilot(input_csv=args.input,output_dir=args.output,database_path=args.database,limit=args.limit)
    print(json.dumps({k:result[k] for k in ("run_id","selected_records","classified_records","cache_hits","failed_records","api_usage","human_review_csv","database_path")},indent=2))


if __name__=="__main__": main()
