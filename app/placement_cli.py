"""Phase 1 command line: import, rule-based ingest, live pilot extraction and report.

    python -m app.placement_cli import-zip PATH_TO_ZIP
    python -m app.placement_cli ingest
    python -m app.placement_cli pilot --limit 10        # live Groq calls; asks for confirmation
    python -m app.placement_cli report --run RUN_ID
    python -m app.placement_cli extract-all --yes      # every job notice without a usable extraction; resumable
    python -m app.placement_cli build-catalogue        # Phase 2: consolidation + consensus (no API calls)
    python -m app.placement_cli review-role --file F --title T --decision assign|hold|exclude ...

No consolidation or frequency statistics are produced here (Phase 2).
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from app import placement_store as store
from app.placement_documents import import_zip, scan_documents
from app.placement_extraction import PROMPT_VERSION, SCHEMA_VERSION, extract_document

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = PROJECT_ROOT / "job_descriptions" / "portal_2027"
DEFAULT_DB = PROJECT_ROOT / "outputs" / "placement_phase1" / "placement_catalogue.sqlite3"
DEFAULT_REPORT_DIR = PROJECT_ROOT / "outputs" / "placement_phase1"
DEFAULT_CATALOGUE_DIR = PROJECT_ROOT / "outputs" / "placement_phase2"


def select_pilot_documents(documents, limit: int = 10) -> list:
    """Deterministic, representative sample of job notices.

    Strata: per-role sections, multi-role without sections, single technical title
    on campus, internships, non-technical, generic title. Filled by file name order.
    """
    job = sorted((d for d in documents if d.is_job_related and d.status == "read"), key=lambda d: d.relative_path)
    non_technical = ("sales", "marketing", "business development", "hr", "operations", "content", "counsel")
    strata = [
        (lambda d: bool(d.role_sections), 1),
        (lambda d: "multiple_titles_without_role_sections" in d.flags, 3),
        (lambda d: d.page_category == "on_campus_drive" and len(d.header_titles) == 1, 2),
        (lambda d: d.page_category in ("one_year_internship", "full_term_internship", "summer_internship")
         and len(d.header_titles) == 1, 2),
        (lambda d: len(d.header_titles) == 1 and any(w in d.header_titles[0].casefold() for w in non_technical), 1),
        (lambda d: "generic_title" in d.flags, 1),
    ]
    chosen, seen_companies = [], set()
    for predicate, quota in strata:
        for document in job:
            if quota == 0 or len(chosen) >= limit:
                break
            if document in chosen or document.company in seen_companies or not predicate(document):
                continue
            chosen.append(document)
            seen_companies.add(document.company)
            quota -= 1
    for document in job:
        if len(chosen) >= limit:
            break
        if document not in chosen:
            chosen.append(document)
    return chosen[:limit]


def make_client():
    from dotenv import load_dotenv
    from groq import Groq

    load_dotenv(PROJECT_ROOT / ".env")
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise SystemExit("GROQ_API_KEY is not set in the project .env.")
    return Groq(api_key=key, max_retries=0, timeout=60.0)


RATE_LIMIT_CODES = ("rate_limit", "rate_limit_exceeded")
API_FAILURES = ("http_api_error", "connection_error", "api_error", "retries_exhausted")
MAX_CONSECUTIVE_API_FAILURES = 3


def _rate_limited(result) -> bool:
    """True when the result failed only because Groq kept rate-limiting (quota, not the notice)."""
    if result.failure_category in RATE_LIMIT_CODES:
        return True
    return any(flag.split(":", 1)[-1] in RATE_LIMIT_CODES for flag in result.flags
               if flag.startswith(("role_extraction_failed:", "common_extraction_failed:")))


def run_extraction(documents, *, db, client, model, mode, interval_seconds=0.0, sleep=time.sleep,
                   progress=None) -> str:
    """Extract documents one by one, saving each result immediately.

    A notice that is still rate-limited after the allowed waits is NOT saved as
    failed: the run stops ('paused_rate_limited') so the notice stays pending and
    a later run resumes there. The run also stops after several consecutive
    network/API failures. Other failures are recorded and processing continues.
    """
    run_id = store.create_run(db, mode=mode, model=model, prompt_version=PROMPT_VERSION, schema_version=SCHEMA_VERSION)
    failures = consecutive_api = 0
    for position, document in enumerate(documents):
        if position and interval_seconds:
            sleep(interval_seconds)
        doc_id = store.document_id(document)

        def on_attempt(**fields):
            store.record_attempt(db, run_id=run_id, document_id=doc_id, **fields)

        result = extract_document(document, client, model=model, on_attempt=on_attempt, sleep=sleep,
                                  call_interval=interval_seconds)
        if _rate_limited(result):
            store.finish_run(db, run_id, "paused_rate_limited")
            if progress:
                progress(f"paused: rate limit persists at {document.file_name}; {position} saved in this run")
            return run_id
        store.save_extraction(db, run_id=run_id, document_id=doc_id, result=result)
        failures += result.status in ("failed", "incomplete")
        api_failure = result.status == "failed" and result.failure_category in API_FAILURES
        consecutive_api = consecutive_api + 1 if api_failure else 0
        if progress:
            progress(f"{position + 1}/{len(documents)} {document.file_name} {document.company}: {result.status}"
                     f"{' (' + result.failure_category + ')' if result.failure_category else ''}")
        if consecutive_api >= MAX_CONSECUTIVE_API_FAILURES:
            store.finish_run(db, run_id, "paused_api_failures")
            return run_id
    store.finish_run(db, run_id, "completed" if not failures else "completed_with_failures")
    return run_id


def pending_documents(db, documents, *, retry_incomplete=False) -> list:
    """Job notices whose current extraction is missing or failed (optionally also incomplete)."""
    statuses = store.current_extraction_statuses(db)
    retry = {"failed", "incomplete"} if retry_incomplete else {"failed"}
    job = sorted((d for d in documents if d.is_job_related and d.status == "read"), key=lambda d: d.relative_path)
    return [d for d in job if statuses.get(store.document_id(d)) in (None, *retry)]


class ReplayClient:
    """Serves a run's stored successful responses in their original order. Makes no API calls."""

    def __init__(self, responses):
        from types import SimpleNamespace
        self._namespace = SimpleNamespace
        self.responses = list(responses)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        if not self.responses:
            raise RuntimeError("No stored response left to replay for this request.")
        text, finish_reason = self.responses.pop(0)
        ns = self._namespace
        return ns(choices=[ns(message=ns(content=text), finish_reason=finish_reason or "stop")],
                  usage=ns(prompt_tokens=None, completion_tokens=None))


LEGACY_OUTPUT_LIMIT = 3072  # max_completion_tokens before finish_reason was recorded


def replay_run(db, source_run, documents, *, files=None) -> str:
    """Re-validate a run's stored responses with the current rules into a new run (no Groq calls).

    Attempts stored before finish_reason was recorded are treated as truncated when
    they used the whole legacy output limit, so cut-off output is never accepted.
    """
    by_id = {store.document_id(document): document for document in documents
             if files is None or document.file_name in files}
    with store.transaction(db) as connection:
        model = connection.execute("SELECT model FROM extraction_runs WHERE id=?", (source_run,)).fetchone()["model"]
        rows = connection.execute("SELECT document_id, response_text, finish_reason, completion_tokens "
                                  "FROM extraction_attempts "
                                  "WHERE run_id=? AND status='success' ORDER BY id", (source_run,)).fetchall()
    grouped = {}
    for row in rows:
        if row["document_id"] not in by_id:
            continue
        finish = row["finish_reason"]
        if finish is None and (row["completion_tokens"] or 0) >= LEGACY_OUTPUT_LIMIT:
            finish = "length"
        grouped.setdefault(row["document_id"], []).append((row["response_text"], finish))
    run_id = store.create_run(db, mode=f"replay-of-{source_run}", model=model, prompt_version=PROMPT_VERSION,
                              schema_version=SCHEMA_VERSION)
    for doc_id, responses in grouped.items():
        result = extract_document(by_id[doc_id], ReplayClient(responses), model=model, sleep=lambda seconds: None)
        store.save_extraction(db, run_id=run_id, document_id=doc_id, result=result,
                              reason=f"replay_of_{source_run}")
    store.finish_run(db, run_id, "completed")
    return run_id


def build_report(db, run_id) -> dict:
    with store.transaction(db) as connection:
        extractions = connection.execute(
            "SELECT e.*, d.file_name, d.page_category, d.header_titles_json, d.company AS page_company "
            "FROM document_extractions e JOIN documents d ON d.id = e.document_id WHERE e.run_id=? "
            "ORDER BY d.relative_path", (run_id,)).fetchall()
        attempts = connection.execute(
            "SELECT status, error_category, COUNT(*) AS n, SUM(prompt_tokens) AS p, SUM(completion_tokens) AS c "
            "FROM extraction_attempts WHERE run_id=? GROUP BY status, error_category", (run_id,)).fetchall()
        documents = []
        for extraction in extractions:
            postings = connection.execute("SELECT * FROM postings WHERE extraction_id=? ORDER BY position",
                                          (extraction["id"],)).fetchall()
            requirement_rows = connection.execute("SELECT * FROM requirements WHERE extraction_id=?",
                                                  (extraction["id"],)).fetchall()
            documents.append({
                "file": extraction["file_name"], "page_type": extraction["page_category"],
                "company": extraction["page_company"], "status": extraction["status"],
                "failure_category": extraction["failure_category"], "attribution_mode": extraction["attribution_mode"],
                "header_titles": json.loads(extraction["header_titles_json"]),
                "flags": json.loads(extraction["flags_json"]), "uncertainties": json.loads(extraction["uncertainties_json"]),
                "completeness": json.loads(extraction["completeness_json"] or "{}"),
                "review": json.loads(extraction["review_json"] or "{}"),
                "postings": [{
                    "original_title": p["original_title"], "role_type": p["role_type"],
                    "title_verified": bool(p["title_verified"]), "catalogue_eligible": bool(p["catalogue_eligible"]),
                    "review_reasons": json.loads(p["review_reasons_json"]),
                    "model_role_type": p["model_role_type"],
                    "requirements": [_requirement(r) for r in requirement_rows if r["posting_id"] == p["id"]],
                } for p in postings],
                "shared_requirements": [_requirement(r) for r in requirement_rows if r["scope"] == "shared"],
            })
    return {"run_id": run_id, "documents": documents,
            "attempts": [dict(a) for a in attempts]}


def _requirement(row) -> dict:
    return {"skill": row["skill_text"], "category": row["category"], "strength": row["strength"],
            "strength_as_extracted": row["strength_as_extracted"], "quote": row["quote"],
            "source_section": row["source_section"], "status": row["status"], "flags": json.loads(row["flags_json"]),
            "specificity": row["specificity"], "applicability": row["applicability"]}


def report_markdown(report: dict) -> str:
    lines = [f"# Placement extraction pilot — run `{report['run_id']}`", ""]
    for attempt in report["attempts"]:
        category = f" ({attempt['error_category']})" if attempt["error_category"] else ""
        tokens = f" · tokens in/out {attempt['p']}/{attempt['c']}" if attempt["p"] else ""
        lines.append(f"- Attempts: {attempt['n']} × {attempt['status']}{category}{tokens}")
    for document in report["documents"]:
        lines += ["", f"## {document['company']} — `{document['file']}`",
                  f"Page type: {document['page_type']} · status: **{document['status']}** · attribution: "
                  f"{document['attribution_mode']} · header titles: {', '.join(document['header_titles'])}"]
        if document["failure_category"]:
            lines.append(f"**Extraction failure:** {document['failure_category']}")
        completeness = document.get("completeness") or {}
        if completeness:
            lines.append(f"Roles: {completeness.get('found_roles')} of {completeness.get('expected_roles')} found · "
                         f"missing: {', '.join(completeness.get('missing_roles') or []) or 'none'} · "
                         f"title differences: {len(completeness.get('title_differences') or [])} · "
                         f"roles not in header: {', '.join(completeness.get('roles_not_in_header') or []) or 'none'}")
        for posting in document["postings"]:
            override = (f", model said {posting['model_role_type']}"
                        if posting.get("model_role_type") and posting["model_role_type"] != posting["role_type"] else "")
            lines += ["", f"### {posting['original_title']} ({posting['role_type']}{override}"
                          f"{', title verified' if posting['title_verified'] else ', TITLE NOT VERIFIED'})"]
            if posting["review_reasons"]:
                lines.append(f"Review: {', '.join(posting['review_reasons'])}")
            lines += _requirement_table(posting["requirements"])
        if document["shared_requirements"]:
            lines += ["", "### Common (applies to all roles) and unattributed requirements"]
            lines += _requirement_table(document["shared_requirements"])
        review = document.get("review") or {}
        for heading, key in (("Incomplete because", "incomplete"), ("Needs review because", "review"),
                             ("Notes (do not affect status)", "info")):
            if review.get(key):
                lines += ["", f"**{heading}:**"] + [f"- `{r['code']}` — {r['explanation']}" for r in review[key]]
    return "\n".join(lines) + "\n"


def _requirement_table(requirements) -> list[str]:
    if not requirements:
        return ["_No requirements._"]
    rows = ["| Skill | Category | Specificity | Applies to | Strength | Quote | Section | Status / flags |",
            "|---|---|---|---|---|---|---|---|"]
    for r in requirements:
        strength = r["strength"] if r["strength"] == r["strength_as_extracted"] else f"{r['strength']} (model: {r['strength_as_extracted']})"
        quote = r["quote"].replace("|", "\\|").replace("\n", " ")
        rows.append(f"| {r['skill']} | {r['category']} | {r.get('specificity') or ''} | {r.get('applicability') or ''} | "
                    f"{strength} | “{quote}” | {r['source_section']} | "
                    f"{r['status']}{' · ' + ', '.join(r['flags']) if r['flags'] else ''} |")
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="Placement documents — Phase 1")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    sub = parser.add_subparsers(dest="command", required=True)
    zip_cmd = sub.add_parser("import-zip"); zip_cmd.add_argument("zip", type=Path)
    zip_cmd.add_argument("--dest", type=Path, default=DEFAULT_SOURCE)
    ingest_cmd = sub.add_parser("ingest"); ingest_cmd.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    pilot_cmd = sub.add_parser("pilot"); pilot_cmd.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    pilot_cmd.add_argument("--limit", type=int, default=10); pilot_cmd.add_argument("--yes", action="store_true")
    pilot_cmd.add_argument("--interval", type=float, default=4.0)
    pilot_cmd.add_argument("--files", nargs="+", help="Extract only these source file names (at most 10)")
    replay_cmd = sub.add_parser("replay", help="Re-process a run's stored responses with current rules (no API calls)")
    replay_cmd.add_argument("--run", required=True); replay_cmd.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    replay_cmd.add_argument("--files", nargs="+", help="Replay only these source file names")
    all_cmd = sub.add_parser("extract-all", help="Extract every job notice without a usable extraction (resumable)")
    all_cmd.add_argument("--source", type=Path, default=DEFAULT_SOURCE); all_cmd.add_argument("--yes", action="store_true")
    all_cmd.add_argument("--interval", type=float, default=20.0); all_cmd.add_argument("--batch-size", type=int, default=0)
    all_cmd.add_argument("--retry-incomplete", action="store_true")
    all_cmd.add_argument("--dry-run", action="store_true", help="List pending notices and planned calls only")
    override_cmd = sub.add_parser("override-role-type", help="Record a reviewer's role-type decision")
    override_cmd.add_argument("--file", required=True); override_cmd.add_argument("--title", required=True)
    override_cmd.add_argument("--role-type", required=True, choices=["technical", "non_technical", "unclear"])
    override_cmd.add_argument("--reason", required=True)
    override_cmd.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    build_cmd = sub.add_parser("build-catalogue", help="Rebuild role consolidation and skill consensus")
    build_cmd.add_argument("--out", type=Path, default=DEFAULT_CATALOGUE_DIR)
    review_cmd = sub.add_parser("review-role", help="Record a human consolidation decision for one posting")
    review_cmd.add_argument("--file", required=True); review_cmd.add_argument("--title", required=True)
    review_cmd.add_argument("--decision", required=True, choices=["assign", "hold", "exclude"])
    review_cmd.add_argument("--category"); review_cmd.add_argument("--reviewer", required=True)
    review_cmd.add_argument("--reason", required=True)
    review_cmd.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    report_cmd = sub.add_parser("report"); report_cmd.add_argument("--run", required=True)
    report_cmd.add_argument("--out", type=Path, default=DEFAULT_REPORT_DIR)
    args = parser.parse_args(argv)

    if args.command == "import-zip":
        print(json.dumps(import_zip(args.zip, args.dest), indent=2))
    elif args.command == "ingest":
        documents = scan_documents(args.source)
        store.initialize(args.db)
        print(json.dumps({"documents": len(documents),
                          "job_postings": sum(d.is_job_related for d in documents),
                          **store.save_documents(args.db, documents)}, indent=2))
    elif args.command == "pilot":
        if args.limit > 10 and not args.yes:
            raise SystemExit("Phase 1 is limited to a 10-document pilot; pass --yes only with approval.")
        scanned = scan_documents(args.source)
        if args.files:
            if len(args.files) > 10:
                raise SystemExit("At most 10 files may be named for a pilot.")
            by_name = {document.file_name: document for document in scanned}
            unknown = [name for name in args.files if name not in by_name]
            if unknown:
                raise SystemExit(f"Not found in {args.source}: {unknown}")
            documents = [by_name[name] for name in args.files]
        else:
            documents = select_pilot_documents(scanned, args.limit)
        store.initialize(args.db)
        store.save_documents(args.db, documents)
        print("Pilot documents:")
        for document in documents:
            print(f"  {document.file_name}  {document.company}  {document.header_titles}")
        if not args.yes and input(f"Run {len(documents)} live Groq extractions? [y/N] ").strip().lower() != "y":
            raise SystemExit("Cancelled.")
        from app.resume_parser import MODEL_NAME
        run_id = run_extraction(documents, db=args.db, client=make_client(), model=MODEL_NAME, mode="pilot",
                                interval_seconds=args.interval)
        print(f"Run {run_id} finished. Report: python -m app.placement_cli report --run {run_id}")
    elif args.command == "replay":
        store.initialize(args.db)
        print(f"Replayed into run {replay_run(args.db, args.run, scan_documents(args.source), files=args.files)}")
    elif args.command == "extract-all":
        from app.placement_extraction import PER_ROLE_THRESHOLD, plan_sections
        scanned = scan_documents(args.source)
        store.initialize(args.db)
        store.save_documents(args.db, scanned)
        pending = pending_documents(args.db, scanned, retry_incomplete=args.retry_incomplete)
        if args.batch_size:
            pending = pending[:args.batch_size]
        calls = 0
        for document in pending:
            roles, common = plan_sections(document)
            calls += len(roles) + bool(common or document.skills_box) if len(roles) >= PER_ROLE_THRESHOLD else 1
        print(f"Pending notices: {len(pending)} - planned calls (before retries/fallbacks): {calls}")
        if args.dry_run or not pending:
            return
        if not args.yes:
            raise SystemExit("Pass --yes to run live Groq extractions.")
        from app.resume_parser import MODEL_NAME
        run_id = run_extraction(pending, db=args.db, client=make_client(), model=MODEL_NAME, mode="extract-all",
                                interval_seconds=args.interval, progress=lambda line: print(line, flush=True))
        print(f"Run {run_id} finished.")
    elif args.command == "override-role-type":
        store.initialize(args.db)
        document = next((d for d in scan_documents(args.source) if d.file_name == args.file), None)
        if document is None:
            raise SystemExit(f"Not found: {args.file}")
        store.set_role_type_override(args.db, document_id=store.document_id(document), original_title=args.title,
                                     role_type=args.role_type, reason=args.reason)
        print(f"Override recorded for {document.company} / {args.title}: {args.role_type}")
    elif args.command == "build-catalogue":
        from app import placement_catalogue as catalogue
        summary = catalogue.build_catalogue(args.db)
        exported = catalogue.export_catalogue(args.db)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "placement_role_catalogue.json").write_text(json.dumps(exported, indent=2, ensure_ascii=False),
                                                                encoding="utf-8")
        (args.out / "placement_role_catalogue.md").write_text(catalogue.report_markdown(exported), encoding="utf-8")
        print(json.dumps(summary, indent=2))
        print(f"Wrote {args.out / 'placement_role_catalogue.json'} and .md")
    elif args.command == "review-role":
        from app import placement_catalogue as catalogue
        store.initialize(args.db)
        document = next((d for d in scan_documents(args.source) if d.file_name == args.file), None)
        if document is None:
            raise SystemExit(f"Not found: {args.file}")
        catalogue.record_review(args.db, document_id=store.document_id(document), original_title=args.title,
                                decision=args.decision, category_id=args.category, reviewer=args.reviewer,
                                reason=args.reason)
        print("Decision recorded; run build-catalogue to apply it.")
    elif args.command == "report":
        report = build_report(args.db, args.run)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / f"{args.run}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        (args.out / f"{args.run}.md").write_text(report_markdown(report), encoding="utf-8")
        print(f"Wrote {args.out / (args.run + '.md')}")


if __name__ == "__main__":
    main()
