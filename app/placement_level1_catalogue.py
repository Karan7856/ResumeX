"""Deterministic, source-hash-pinned Level 1 placement catalogue.

This module deliberately does not interpret detailed skills or roles.  It records
the portal's visible fields exactly as read by :mod:`placement_documents`, with
field-level provenance and conservative status values.  The output directory is
outside ``outputs/placement_source_first`` so it cannot be mistaken for a
source-first extraction batch by the coordinator.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.placement_canonical_queue import CanonicalQueue
from app.placement_documents import PlacementDocument, read_document
from app.placement_catalogue import company_key

SCHEMA_VERSION = "placement-level1-catalogue-2"
READER_VERSION = "placement-documents-reader-1"
LOCATION_CONVENTION = "one-based-visible-text-lines-inclusive"
SOURCE_PACKET_FORMAT_VERSION = "visible-lines-1"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _locator(doc: PlacementDocument, quote: str | None, start: int | None = None,
             end: int | None = None) -> dict[str, Any] | None:
    if not quote:
        return None
    lines = [line for line in doc.text.splitlines() if line.strip()]
    if start is None:
        needle = quote.strip().casefold()
        start = next((i + 1 for i, line in enumerate(lines) if line.strip().casefold() == needle), None)
        if start is None:
            start = next((i + 1 for i, line in enumerate(lines) if needle in line.strip().casefold()), None)
    if start is None:
        return {"path": doc.relative_path, "line_start": None, "line_end": None,
                "quote": quote, "convention": LOCATION_CONVENTION, "status": "unresolved"}
    return {"path": doc.relative_path, "line_start": start, "line_end": end or start,
            "quote": quote, "convention": LOCATION_CONVENTION, "status": "resolved"}


def _line_for(doc: PlacementDocument, value: str | None, *, label: str | None = None) -> dict[str, Any] | None:
    if not value:
        return None
    lines = [line for line in doc.text.splitlines() if line.strip()]
    if label:
        wanted = label.casefold().rstrip(":")
        for i, line in enumerate(lines):
            if line.strip().casefold().rstrip(":") == wanted and i + 1 < len(lines):
                return _locator(doc, value, i + 2)
    return _locator(doc, value)


def _status(value: str | None, *, body_reference: bool = False) -> str:
    if not value:
        return "missing"
    if body_reference:
        return "body_referenced"
    return "present"


def _salary_status(doc: PlacementDocument, raw: str | None) -> str:
    if not raw:
        return "missing"
    low = raw.casefold()
    if any(x in low for x in ("refer below", "check jd", "as per jd", "mentioned below", "see jd")):
        return "body_referenced"
    # Keep the raw employer wording; this status only says that no safe scalar
    # interpretation was attempted.
    if any(x in low for x in ("variable", "bonus", "stipend", "ctc", "ppo", "esop", "range", "depending", "negotiable")):
        return "ambiguous"
    return "raw_only"


def _field(doc: PlacementDocument, key: str, *, label: str | None = None,
           status: str | None = None) -> dict[str, Any]:
    raw = doc.fields.get(key)
    return {"raw": raw, "status": status or _status(raw), "source_locator": _line_for(doc, raw, label=label)}


def _body_references(doc: PlacementDocument) -> list[dict[str, Any]]:
    lines = [line for line in doc.text.splitlines() if line.strip()]
    out = []
    for i, line in enumerate(lines):
        if re.search(r"\b(salary|stipend|ctc|compensation|package|lpa|per annum)\b", line, re.I):
            out.append(_locator(doc, line.strip(), i + 1))
    return [x for x in out if x]


def _title_records(doc: PlacementDocument) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    role_titles = {s.title.casefold() for s in doc.role_sections}
    lines = doc.text.splitlines()
    header = _header_text(doc)
    header_line = lines.index(header) + 1 if header else None
    occurrences = []
    for ordinal, title in enumerate(doc.header_titles, 1):
        pattern = r"\s*/\s*".join(re.escape(part.strip()) for part in title.split("/"))
        match = re.search(r"(?<!\w)" + pattern + r"(?!\w)", header or "")
        title_loc = _locator(doc, match.group() if match else header, header_line)
        occurrences.append({"ordinal": ordinal, "raw_title": title,
                            "source_locator": title_loc,
                            "posting_status": "verified_role_section" if title.casefold() in role_titles
                            else "unverified_header_title"})
    postings = []
    for ordinal, section in enumerate(doc.role_sections, 1):
        index, heading = next((i, line) for i, line in enumerate(lines, 1)
                              if re.match(r"^\s*JD\s*:\s*" + re.escape(section.title) + r"\s*$", line, re.I))
        postings.append({"ordinal": ordinal, "title": section.title,
                         "body_present": bool(section.text.strip()),
                         "source_locator": _locator(doc, heading, index)})
    return occurrences, postings


def _header_text(doc: PlacementDocument) -> str | None:
    lines = doc.text.splitlines()
    for line in lines[1:8]:
        if doc.company and re.match(re.escape(doc.company) + r"\s*[-–:]", line, re.I):
            return line
    return next((line for line in lines[1:8] if line in doc.header_titles), None)


def _engagement(doc, titles):
    category = doc.page_category
    mode = {"on_campus_drive": "on-campus", "off_campus_drive": "off-campus",
            "on_joint_campus_drive": "joint-campus"}.get(category, "unresolved")
    explicit = {"one_year_internship": "internship", "full_term_internship": "internship",
                "summer_internship": "internship", "live_project": "live_project",
                "part_time_job": "part-time"}.get(category)
    evidence = []
    conversion = []
    if explicit:
        evidence.append({"type": explicit, "scope": "notice",
                         "source_locator": _locator(doc, doc.page_title, 1)})
    for title in titles:
        if re.search(r"\bintern(?:ship|s)?\b", title["raw_title"], re.I):
            evidence.append({"type": "internship", "scope": "portal_title",
                             "title_ordinal": title["ordinal"], "source_locator": title["source_locator"]})
    for index, line in enumerate(doc.text.splitlines(), 1):
        loc = _locator(doc, line, index) if line else None
        ppo = re.search(r"\bppo\b|pre.placement offer", line, re.I)
        transition = re.search(r"transition into a full.time|convert.{0,40}full.time", line, re.I)
        if ppo or transition:
            conversion.append({"type": "ppo" if ppo else "internship_to_full_time",
                               "condition_status": "explicit" if re.search(
                                   r"subject to|performance|\bif\b|upon|condition|consideration", line, re.I)
                               else "unresolved",
                               "scope": "unresolved", "source_locator": loc})
            if transition and not explicit:
                evidence.append({"type": "unresolved", "scope": "transition", "source_locator": loc})
            continue
        if re.search(r"employment type\s*:\s*full.time|this is a full.time role", line, re.I):
            evidence.append({"type": "full-time", "scope": "body",
                             "source_locator": loc})
        elif re.search(r"\b(?:seeking|looking for)\b.*\binterns?\b|employment type\s*:\s*internship", line, re.I):
            evidence.append({"type": "internship", "scope": "body",
                             "source_locator": loc})
        elif re.search(r"full.time employment:|full.time ctc:", line, re.I):
            evidence.append({"type": "unresolved", "scope": "body",
                             "source_locator": loc})
    result = explicit or "unresolved"
    if not explicit and len(titles) == 1:
        types = {item["type"] for item in evidence}
        if len(types) == 1:
            result = types.pop()
    return {"portal_category": category, "recruitment_mode": mode,
            "engagement_type": result, "engagement_evidence": evidence,
            "conversion_terms": conversion}


def _level2_join(source: Path, batches: Path, doc: PlacementDocument, view=None) -> dict[str, Any]:
    try:
        if view is None:
            view = CanonicalQueue(source, batches).snapshot()
        refs = view.accepted.get(doc.sha256, [])
        if doc.file_name in view.conflicts:
            return {"canonical_status": "needs_review", "reason": "queue_conflict", "accepted_records": refs}
        if refs:
            return {"canonical_status": "accepted", "detailed_extraction_status": "completed",
                    "mechanical_validation_status": "passed", "human_review_status": "awaiting_human_review",
                    "accepted_records": refs}
        return {"canonical_status": "pending", "detailed_extraction_status": "not_started",
                "mechanical_validation_status": "not_applicable", "human_review_status": "not_applicable",
                "accepted_records": []}
    except Exception as exc:  # Level 2 is advisory; Level 1 remains buildable.
        return {"canonical_status": "unavailable", "reason": type(exc).__name__, "accepted_records": []}


def _record(entry: dict[str, Any], doc: PlacementDocument, source: Path, batches: Path, view=None) -> dict[str, Any]:
    titles, postings = _title_records(doc)
    salary_raw = doc.fields.get("salary_package")
    body_refs = _body_references(doc) if _salary_status(doc, salary_raw) == "body_referenced" else []
    company_status = "present" if doc.company else "missing"
    raw_category = doc.page_category or "unknown"
    return {
        "notice_id": entry["notice_id"],
        "source_identity": {"filename": doc.file_name, "relative_path": doc.relative_path,
                            "sha256": doc.sha256, "size_bytes": doc.size},
        "company": {"raw": doc.company, "normalized_company_key": company_key(doc.company),
                    "status": company_status, "source_locator": _locator(doc, doc.company)},
        "portal": {"page_title": doc.page_title, "category": raw_category,
                   "category_status": "present" if doc.page_category else "missing",
                   "source_locator": _locator(doc, doc.page_title)},
        "titles": {"portal_header_raw": doc.header_titles,
                   "portal_header_text": _header_text(doc),
                   "occurrences": titles, "verified_role_postings": postings,
                   "status": "present" if doc.header_titles else "missing"},
        "fields": {
            "salary_package": {**_field(doc, "salary_package", label="salary package",
                                        status=_salary_status(doc, salary_raw)),
                               "body_references": body_refs},
            "deadline": {"raw": doc.fields.get("apply_before"),
                         "parsed_date": doc.apply_before_date,
                         "status": _status(doc.fields.get("apply_before")),
                         "source_locator": _line_for(doc, doc.fields.get("apply_before"), label="apply before")},
            "eligibility": _field(doc, "eligibility", label="eligibility"),
            "batch_branch": {"raw": doc.batch_line, "status": _status(doc.batch_line),
                             "source_locator": _locator(doc, doc.batch_line)},
            "location": {"raw": doc.location, "status": _status(doc.location),
                         "source_locator": _locator(doc, doc.location)},
            "job_profile": {"raw": doc.job_profile, "status": _status(doc.job_profile),
                            "source_locator": _locator(doc, doc.job_profile.splitlines()[0] if doc.job_profile else None)},
            "skills_required": {"raw": doc.skills_box, "status": "present" if doc.skills_box else "missing",
                                "source_locator": _locator(doc, doc.skills_box[0] if doc.skills_box else None)},
        },
        "reader": {"version": READER_VERSION, "location_convention": LOCATION_CONVENTION,
                   "flags": sorted(doc.flags), "read_status": doc.status, "error": doc.error},
        "level2_read_only_join": _level2_join(source, batches, doc, view),
        "record_status": "complete" if doc.status == "read" else "needs_review",
        **_engagement(doc, titles),
    }


def _identity_digest(records: list[dict[str, Any]]) -> str:
    payload = "\n".join(f"{r['notice_id']}|{r['source_identity']['sha256']}" for r in records)
    return _digest(payload.encode())


def build_catalogue(*, source_root: Path, inventory_path: Path, output_dir: Path,
                    batches_root: Path | None = None) -> dict[str, Any]:
    source_root, inventory_path, output_dir = map(Path, (source_root, inventory_path, output_dir))
    batches_root = Path(batches_root) if batches_root else output_dir.parent / "placement_source_first"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    entries = inventory["notices"]
    try:
        level2_view = CanonicalQueue(source_root, batches_root).snapshot()
    except Exception:
        level2_view = None
    records = []
    for entry in entries:
        path = source_root / entry["source_filename"]
        doc = read_document(path, source_root)
        records.append(_record(entry, doc, source_root, batches_root, level2_view))
    output_dir.mkdir(parents=True, exist_ok=True)
    catalogue_path = output_dir / "catalogue.jsonl"
    catalogue_bytes = ("\n".join(_json(r) for r in records) + "\n").encode("utf-8")
    catalogue_path.write_bytes(catalogue_bytes)

    groups: dict[str, list[str]] = defaultdict(list)
    for r in records:
        groups[r["company"]["normalized_company_key"]].append(r["company"]["raw"] or "")
    mappings = [{"normalized_company_key": key, "raw_names": sorted(set(names)),
                 "mapping_status": "candidate_unreviewed", "review_required": True}
                for key, names in sorted(groups.items())]
    (output_dir / "company-identity-mapping.json").write_text(_json({
        "mapping_version": "placement-company-mapping-1", "auto_merge": False,
        "mappings": mappings}) + "\n", encoding="utf-8")

    field_counts = Counter()
    for r in records:
        for name, field in r["fields"].items():
            field_counts[f"{name}:{field['status']}"] += 1
    validation = validate_catalogue(records, source_root, entries)
    (output_dir / "validation-report.json").write_text(_json(validation) + "\n", encoding="utf-8")
    manifest = {
        "schema_version": SCHEMA_VERSION, "reader_version": READER_VERSION,
        "source_packet_format_version": SOURCE_PACKET_FORMAT_VERSION,
        "location_convention": LOCATION_CONVENTION,
        "inventory_path": inventory_path.as_posix(),
        "inventory_sha256": _digest(inventory_path.read_bytes()),
        "record_count": len(records), "identity_digest": _identity_digest(records),
        "catalogue_sha256": _digest(catalogue_bytes),
        "field_status_counts": dict(sorted(field_counts.items())),
        "validation_summary": validation["summary"],
        "files": {"catalogue": "catalogue.jsonl", "company_mapping": "company-identity-mapping.json",
                  "validation": "validation-report.json"},
        "build_metadata": {"built_at_utc": datetime.now(timezone.utc).isoformat(),
                           "deterministic_content_excludes": ["build_metadata.built_at_utc"]},
    }
    (output_dir / "build-manifest.json").write_text(_json(manifest) + "\n", encoding="utf-8")
    return manifest


def validate_catalogue(records: list[dict[str, Any]], source_root: Path,
                       inventory: list[dict[str, Any]]) -> dict[str, Any]:
    expected = {(e["notice_id"], e["source_hash"]) for e in inventory}
    actual = {(r["notice_id"], r["source_identity"]["sha256"]) for r in records}
    errors = []
    if expected != actual:
        errors.append({"type": "identity_set_mismatch", "missing": sorted(expected - actual),
                       "extra": sorted(actual - expected)})
    if len(records) != len(inventory) or len(actual) != len(records):
        errors.append({"type": "record_count_or_duplicate_mismatch"})
    for r in records:
        p = source_root / r["source_identity"]["filename"]
        if not p.is_file():
            errors.append({"type": "missing_source", "filename": p.name}); continue
        actual_hash = _digest(p.read_bytes())
        if actual_hash != r["source_identity"]["sha256"]:
            errors.append({"type": "hash_mismatch", "filename": p.name})
        source_doc = read_document(p, source_root)
        lines = source_doc.text.splitlines()
        titles = r.get("titles", {})
        for group in ("occurrences", "verified_role_postings"):
            for item in titles.get(group, []):
                loc = item.get("source_locator") or {}
                index = loc.get("line_start")
                quote = loc.get("quote")
                if (not isinstance(index, int) or not 1 <= index <= len(lines)
                        or index != loc.get("line_end") or not quote or quote not in lines[index - 1]
                        or loc.get("path") != source_doc.relative_path
                        or (group == "occurrences" and lines[index - 1] != _header_text(source_doc))
                        or (group == "verified_role_postings" and not re.match(r"^\s*JD\s*:", lines[index - 1], re.I))):
                    errors.append({"type": "invalid_title_locator", "filename": p.name, "quote": quote})
        def check_locator(value):
            if isinstance(value, dict):
                loc = value.get("source_locator")
                if loc and loc.get("status") == "resolved":
                    lines = [x for x in source_doc.text.splitlines() if x.strip()]
                    a, b = loc.get("line_start"), loc.get("line_end")
                    quote = (loc.get("quote") or "").casefold()
                    if not a or not b or a < 1 or b > len(lines) or quote not in "\n".join(lines[a-1:b]).casefold():
                        errors.append({"type": "locator_mismatch", "filename": p.name, "quote": loc.get("quote")})
                for child in value.values(): check_locator(child)
            elif isinstance(value, list):
                for child in value: check_locator(child)
        check_locator(r)
    return {"schema_version": SCHEMA_VERSION, "summary": {"records": len(records), "errors": len(errors),
            "identity_set_equal": expected == actual, "unique_records": len(actual)}, "errors": errors}

