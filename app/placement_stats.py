"""Deterministic package (LPA / stipend) and role query analytics over the local placement catalogue.

All parsing and aggregation happen in pure Python with zero LLM calls:
- Fixed/variable breakup clauses ("where ...", "including ...", "(8 LPA fixed + 2 LPA variable)")
  are stripped before extracting headline CTC figures.
- Monthly stipends are stored separately from annual LPA figures and never mixed.
- Both unique company counts and total drive/notice counts are returned for transparency.
"""

from __future__ import annotations

from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import re
from statistics import median
from typing import Any

from app.placement_catalogue_reader import LEVEL_1, ROOT
from app.placement_documents import read_document
from app.placement_role_families import DATA_SPECIALTIES, _matches as match_families


DEFAULT_CATALOGUE = ROOT / LEVEL_1
DEFAULT_SNAPSHOT = Path(__file__).resolve().parent / "data" / "campus_placement_snapshot.json.gz"
DEFAULT_HTML_DIR = ROOT / "job_descriptions/portal_2027"
DEFAULT_EXTRA_HTML_DIRS = (
    ROOT / "job_descriptions/portal_2027",
    ROOT / "job_descriptions/portal_extra",
)

# Bidirectional company acronyms/aliases for Indian campus recruiters.
_COMPANY_ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ("tcs", "tata consultancy services"),
    ("pwc", "pricewaterhousecoopers"),
    ("ey", "ernst & young", "ernst and young"),
    ("l&t", "lnt", "larsen & toubro", "larsen and toubro"),
    ("hcl", "hcltech", "hcl technologies"),
    ("jpmc", "jp morgan", "jpmorgan"),
    ("gs", "goldman sachs"),
    ("mmt", "makemytrip"),
    ("cts", "cognizant"),
    ("ibm", "international business machines"),
)
_COMPANY_ALIASES: dict[str, tuple[str, ...]] = {
    alias: group
    for group in _COMPANY_ALIAS_GROUPS
    for alias in group
}

_BREAKDOWN_CLAUSE = re.compile(
    r"\b(?:where|including|includes?|inclusive(?:\s+of)?|comprising|consisting of|break[- ]?up|breakdown|split(?:\s+as)?|with\s+rs\.?\s*\d+(?:\.\d+)?\s*(?:lpa|lakhs?|lacs?)\s*fixed)\b.*",
    re.I,
)
_PAREN_BREAKDOWN = re.compile(r"\([^)]*\b(?:fixed|variable|bonus|esops?|retention|joining)\b[^)]*\)", re.I)

_LPA_RANGE_RE = re.compile(
    r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|lacs?)?\s*(?:to|[-–—])\s*"
    r"(?:ctc\s*)?(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*"
    r"(?:lpa|(?:lakhs?|lacs?)\s*(?:per\s*annum|p\.?a\.?|/\s*year|annually))\b"
    r"(?!\s*(?:per\s*month|p\.?m\.?|pm\b|/\s*month|monthly))",
    re.I,
)
_LPA_SINGLE_RE = re.compile(
    r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*"
    r"(?:lpa|(?:lakhs?|lacs?)\s*(?:per\s*annum|p\.?a\.?|/\s*year|annually))\b"
    r"(?!\s*(?:per\s*month|p\.?m\.?|pm\b|/\s*month|monthly))",
    re.I,
)
_ANNUAL_INR_RE = re.compile(
    r"(?:rs\.?|inr|₹)?\s*(\d{1,2},\d{2},\d{3}|\d{6,8})\s*(?:per\s*annum|p\.?a\.?|/\s*year|annually)\b",
    re.I,
)
_STIPEND_LACS_RE = re.compile(
    r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?)\s*(?:pm|p\.?m\.?|/\s*month|per\s*month)\b",
    re.I,
)
_STIPEND_RE = re.compile(
    r"(?:stipend[^.\n]{0,45}?)?(?:rs\.?|inr|₹)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(k)?\s*(?:pm|p\.?m\.?|/\s*month|per\s*month)\b",
    re.I,
)
_MONTHLY_ONLY_RE = re.compile(r"\b(?:per\s*month|p\.?m\.?|pm|/\s*month|monthly)\b", re.I)
_ANNUAL_UNIT_RE = re.compile(r"\b(?:lpa|per\s*annum|p\.?a\.?|/\s*year|annually)\b", re.I)
_NON_CTC_LINE_RE = re.compile(r"\b(?:additional\s+rewards?|rewards?\s+of|incentives?|prizes?|scholarships?|grants?|allowances?)\b", re.I)
_BODY_CTC_LINE_RE = re.compile(r"\b(?:ctc|package|salary|lpa|per\s*annum|stipend|per\s*month)\b", re.I)

# Canonical role aliases -> family/specialty keys.
_ROLE_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("software", ("sde", "swe", "software", "software engineer", "software developer", "software engineering")),
    ("full-stack", ("full stack", "full-stack", "fullstack", "mern")),
    ("backend", ("backend", "back end", "back-end")),
    ("frontend", ("frontend", "front end", "front-end", "ui developer")),
    ("data-analytics", ("data analyst", "data analytics", "bi analyst", "business intelligence", "analytics")),
    ("data-science", ("data scientist", "data science")),
    ("data-engineering", ("data engineer", "data engineering")),
    ("ai-ml", ("ai", "ml", "ai/ml", "ai ml", "machine learning", "gen ai", "genai", "generative ai", "rag", "nlp", "llm")),
    ("qa", ("qa", "sdet", "testing", "quality assurance", "test engineer", "software testing")),
    ("cloud-devops", ("devops", "cloud", "sre", "cloud/devops", "platform engineer")),
    ("sales", ("sales", "bd", "bde", "bdm", "business development")),
    ("operations", ("operations", "supply chain", "logistics")),
)
_ALIAS_LOOKUP: dict[str, str] = {
    alias: canonical
    for canonical, aliases in _ROLE_ALIASES
    for alias in aliases
}


def _strip_breakdowns(text: str) -> str:
    cleaned = _PAREN_BREAKDOWN.sub(" ", text or "")
    cleaned = _BREAKDOWN_CLAUSE.sub(" ", cleaned)
    return " ".join(cleaned.split())


def _extract_lpa_values(text: str) -> list[float]:
    if not text:
        return []
    headline = _strip_breakdowns(text)
    values: list[float] = []

    for match in _LPA_RANGE_RE.finditer(headline):
        low, high = float(match.group(1)), float(match.group(2))
        for val in (low, high):
            if 0.5 <= val <= 200.0:
                values.append(round(val, 2))
    if not values:
        for match in _LPA_SINGLE_RE.finditer(headline):
            val = float(match.group(1))
            if 0.5 <= val <= 200.0:
                values.append(round(val, 2))
    if not values:
        for match in _ANNUAL_INR_RE.finditer(headline):
            raw_num = float(match.group(1).replace(",", ""))
            lpa = round(raw_num / 100_000.0, 2)
            if 0.5 <= lpa <= 200.0:
                values.append(lpa)
    return values


def _extract_stipend_monthly(text: str) -> float | None:
    if not text:
        return None
    amounts: list[float] = []
    for match in _STIPEND_LACS_RE.finditer(text):
        num = float(match.group(1)) * 100_000.0
        if 1_000.0 <= num <= 500_000.0:
            amounts.append(round(num, 0))
    for match in _STIPEND_RE.finditer(text):
        num = float(match.group(1).replace(",", ""))
        if match.group(2):
            num *= 1000.0
        # Keep realistic monthly internship/probation stipends (INR 1,000 - 5,00,000).
        if 1_000.0 <= num <= 500_000.0:
            amounts.append(round(num, 0))
    return max(amounts) if amounts else None


def parse_package_lpa(salary_field: dict[str, Any] | None, job_profile: str = "") -> dict[str, Any]:
    """Parse headline CTC LPA range and monthly stipend conservatively."""
    salary_field = salary_field if isinstance(salary_field, dict) else {}
    raw_salary = (salary_field.get("raw") or "").strip() or None
    status = salary_field.get("status") or ""

    lpa_values: list[float] = []
    stipend = _extract_stipend_monthly(raw_salary or "")

    # 1. Primary source: the portal's visible Salary Package field.
    if raw_salary:
        lpa_values = _extract_lpa_values(raw_salary)

    # 2. Fallback: body_references quotes (explicitly cited compensation lines).
    body_refs = salary_field.get("body_references") or []
    if not lpa_values or status == "body_referenced":
        for ref in body_refs:
            quote = (ref.get("quote") or "") if isinstance(ref, dict) else ""
            if (
                not lpa_values
                and _ANNUAL_UNIT_RE.search(quote)
                and not _NON_CTC_LINE_RE.search(quote)
                and not (_MONTHLY_ONLY_RE.search(quote) and not re.search(r"\b(?:ctc|lpa|per\s*annum)\b", quote, re.I))
            ):
                found = _extract_lpa_values(quote)
                if found:
                    lpa_values.extend(found)
            if stipend is None and (_MONTHLY_ONLY_RE.search(quote) or re.search(r"\bstipend\b", quote, re.I)):
                found_stipend = _extract_stipend_monthly(quote)
                if found_stipend is not None:
                    stipend = found_stipend

    # 3. Last-resort fallback: explicit compensation lines inside job_profile.
    if (not lpa_values or stipend is None) and job_profile:
        for line in job_profile.splitlines():
            if not _BODY_CTC_LINE_RE.search(line):
                continue
            if (
                not lpa_values
                and _ANNUAL_UNIT_RE.search(line)
                and not _NON_CTC_LINE_RE.search(line)
                and re.search(r"\b(?:ctc|package|salary|ppo|lpa)\b", line, re.I)
            ):
                found = _extract_lpa_values(line)
                if found:
                    lpa_values.extend(found)
            if stipend is None and re.search(r"\bstipend\b", line, re.I):
                found_stipend = _extract_stipend_monthly(line)
                if found_stipend is not None:
                    stipend = found_stipend

    if lpa_values:
        return {
            "min_lpa": min(lpa_values),
            "max_lpa": max(lpa_values),
            "stipend_monthly_inr": stipend,
            "package_status": "parsed_lpa",
            "raw_salary": raw_salary,
        }
    if stipend is not None:
        return {
            "min_lpa": None,
            "max_lpa": None,
            "stipend_monthly_inr": stipend,
            "package_status": "stipend_only",
            "raw_salary": raw_salary,
        }
    return {
        "min_lpa": None,
        "max_lpa": None,
        "stipend_monthly_inr": None,
        "package_status": "unparsed",
        "raw_salary": raw_salary,
    }


def _collect_titles(record: dict[str, Any]) -> list[str]:
    titles_obj = record.get("titles") or {}
    raw_list: list[str] = []
    for title in titles_obj.get("portal_header_raw") or []:
        if isinstance(title, str) and title.strip():
            raw_list.append(" ".join(title.split()))
    for posting in titles_obj.get("verified_role_postings") or []:
        if isinstance(posting, dict):
            title = posting.get("title")
            if isinstance(title, str) and title.strip():
                raw_list.append(" ".join(title.split()))
    return list(dict.fromkeys(raw_list))


def _role_tags_for_titles(titles: list[str]) -> set[str]:
    tags: set[str] = set()
    for title in titles:
        tags.update(match_families(title))
        for spec_id, _, pattern in DATA_SPECIALTIES:
            if pattern.search(title):
                tags.add(f"data-{spec_id}")
    return tags


def _record_from_catalogue_row(row: dict[str, Any]) -> dict[str, Any]:
    company_obj = row.get("company") or {}
    company = (company_obj.get("raw") or "").strip() or "Unknown company"
    company_key = (company_obj.get("normalized_company_key") or "").strip().casefold() or company.casefold()
    fields = row.get("fields") or {}
    titles = _collect_titles(row)
    job_profile = ((fields.get("job_profile") or {}).get("raw") or "") if isinstance(fields.get("job_profile"), dict) else ""
    pkg = parse_package_lpa(fields.get("salary_package"), job_profile)
    source_id = row.get("source_identity") or {}
    deadline_obj = fields.get("deadline") if isinstance(fields.get("deadline"), dict) else {}
    return {
        "notice_id": row.get("notice_id"),
        "drive_code": row.get("notice_id"),
        "source_filename": source_id.get("filename"),
        "source_relative_path": source_id.get("relative_path"),
        "source_sha256": source_id.get("sha256"),
        "deadline_date": deadline_obj.get("parsed_date"),
        "company": company,
        "company_key": company_key,
        "titles": titles,
        "role_tags": _role_tags_for_titles(titles),
        "engagement_type": row.get("engagement_type") or "unresolved",
        "portal_category": row.get("portal_category") or "unknown",
        **pkg,
    }


@lru_cache(maxsize=4096)
def _load_extra_html_record(path_str: str, root_str: str, mtime_ns: int, size: int) -> dict[str, Any] | None:
    del mtime_ns, size  # Cache key invalidators only.
    doc = read_document(Path(path_str), Path(root_str))
    if doc.status != "read" or not doc.company:
        return None
    titles = list(dict.fromkeys(" ".join(t.split()) for t in doc.header_titles if t and t.strip()))
    for section in doc.role_sections:
        clean = " ".join((section.title or "").split())
        if clean and clean not in titles:
            titles.append(clean)
    raw_salary = doc.fields.get("salary_package")
    body_refs = [
        {"quote": line.strip()}
        for line in (doc.text or "").splitlines()
        if line.strip() and _BODY_CTC_LINE_RE.search(line)
    ]
    salary_status = (
        "body_referenced"
        if raw_salary and any(k in raw_salary.casefold() for k in ("refer below", "check jd", "as per jd", "mentioned below", "see jd"))
        else "raw_only"
    )
    salary_field = {"raw": raw_salary, "status": salary_status, "body_references": body_refs}
    pkg = parse_package_lpa(salary_field, doc.job_profile or "")
    company = " ".join(doc.company.split())
    drive_code = doc.fields.get("drive_code")
    return {
        "notice_id": drive_code or doc.sha256[:16],
        "drive_code": drive_code,
        "source_filename": doc.file_name,
        "source_relative_path": doc.relative_path,
        "source_sha256": doc.sha256,
        "deadline_date": doc.apply_before_date,
        "company": company,
        "company_key": company.casefold(),
        "titles": titles,
        "role_tags": _role_tags_for_titles(titles),
        "engagement_type": "unresolved",
        "portal_category": doc.page_category or "unknown",
        **pkg,
    }


def _semantic_key(rec: dict[str, Any]) -> tuple[str, str, str] | None:
    comp = (rec.get("company_key") or "").strip().casefold()
    dl = str(rec.get("deadline_date") or "").strip()
    if not comp or not dl:
        return None
    raw = re.sub(r"\s+", " ", str(rec.get("raw_salary") or "").strip().casefold())
    return (comp, dl, raw)


def _html_dir_signature(html_dirs: tuple[Path, ...]) -> tuple[tuple[str, str, int, int], ...]:
    entries: list[tuple[str, str, int, int]] = []
    for html_dir in html_dirs:
        if not html_dir.exists() or not html_dir.is_dir():
            continue
        root_str = str(html_dir.resolve())
        for path in sorted(html_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".htm", ".html"}:
                continue
            stat = path.stat()
            entries.append((str(path.resolve()), root_str, stat.st_mtime_ns, stat.st_size))
    return tuple(entries)


@lru_cache(maxsize=4)
def _load_merged_cached(
    cat_path_str: str,
    cat_mtime_ns: int,
    cat_size: int,
    html_sig: tuple[tuple[str, str, int, int], ...],
) -> tuple[dict[str, Any], ...]:
    records = list(_load_cached(cat_path_str, cat_mtime_ns, cat_size))
    if not html_sig:
        return tuple(records)

    known_names = set()
    known_rel = set()
    known_hashes = set()
    known_drives = set()
    known_semantic = set()
    for rec in records:
        if rec.get("source_filename"):
            known_names.add(str(rec["source_filename"]).casefold())
        if rec.get("source_relative_path"):
            known_rel.add(str(rec["source_relative_path"]).replace("\\", "/").casefold())
        if rec.get("source_sha256"):
            known_hashes.add(str(rec["source_sha256"]).casefold())
        if rec.get("drive_code"):
            known_drives.add(str(rec["drive_code"]).casefold())
        sk = _semantic_key(rec)
        if sk is not None:
            known_semantic.add(sk)

    extras: list[dict[str, Any]] = []
    for path_str, root_str, mtime_ns, size in html_sig:
        path = Path(path_str)
        rel = path.relative_to(Path(root_str)).as_posix().casefold()
        if path.name.casefold() in known_names or rel in known_rel:
            continue
        extra = _load_extra_html_record(path_str, root_str, mtime_ns, size)
        if extra is None:
            continue
        sha = (extra.get("source_sha256") or "").casefold()
        drive = (extra.get("drive_code") or "").casefold()
        sk = _semantic_key(extra)
        if (sha and sha in known_hashes) or (drive and drive in known_drives) or (sk is not None and sk in known_semantic):
            continue
        known_names.add(path.name.casefold())
        known_rel.add(rel)
        if sha:
            known_hashes.add(sha)
        if drive:
            known_drives.add(drive)
        if sk is not None:
            known_semantic.add(sk)
        extras.append(extra)
    return tuple([*records, *extras]) if extras else tuple(records)


@lru_cache(maxsize=2)
def _load_snapshot_payload(path_str: str, mtime_ns: int, size: int) -> dict[str, Any]:
    del mtime_ns, size  # Cache key invalidators only.
    with gzip.open(path_str, "rt", encoding="utf-8") as fh:
        payload = json.load(fh)
    return payload if isinstance(payload, dict) else {}


def load_snapshot_records(snapshot_path: Path | None = None) -> list[dict[str, Any]]:
    path = Path(snapshot_path) if snapshot_path is not None else DEFAULT_SNAPSHOT
    stat = path.stat()
    payload = _load_snapshot_payload(str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    raw_records = payload.get("records")
    if not isinstance(raw_records, list):
        raise ValueError("Invalid campus placement snapshot records")
    return [
        {**rec, "role_tags": set(rec.get("role_tags") or ())}
        for rec in raw_records
        if isinstance(rec, dict)
    ]


def load_snapshot_discovered_roles(snapshot_path: Path | None = None) -> tuple[dict[str, Any], int] | None:
    path = Path(snapshot_path) if snapshot_path is not None else DEFAULT_SNAPSHOT
    if not path.is_file():
        return None
    try:
        stat = path.stat()
        payload = _load_snapshot_payload(str(path.resolve()), stat.st_mtime_ns, stat.st_size)
        roles = payload.get("discovered_roles")
        files_scanned = int(payload.get("files_scanned") or 0)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None
    if not isinstance(roles, dict) or not roles:
        return None
    return roles, files_scanned


def load_snapshot_section(section: str, snapshot_path: Path | None = None) -> Any:
    path = Path(snapshot_path) if snapshot_path is not None else DEFAULT_SNAPSHOT
    if not path.is_file():
        return None
    try:
        stat = path.stat()
        payload = _load_snapshot_payload(str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None
    return payload.get(section)


def load_placement_records(
    catalogue_path: Path | None = None,
    *,
    extra_html_dir: Path | None = None,
) -> list[dict[str, Any]]:
    if catalogue_path is None and extra_html_dir is None and not DEFAULT_CATALOGUE.exists():
        if DEFAULT_SNAPSHOT.exists():
            return load_snapshot_records(DEFAULT_SNAPSHOT)
    path = Path(catalogue_path) if catalogue_path is not None else DEFAULT_CATALOGUE
    resolved_cat = str(path.resolve())
    stat = path.stat()
    if extra_html_dir is not None:
        html_dirs: tuple[Path, ...] = (Path(extra_html_dir),)
    elif catalogue_path is None:
        html_dirs = DEFAULT_EXTRA_HTML_DIRS
    else:
        html_dirs = ()
    html_sig = _html_dir_signature(html_dirs)
    return list(_load_merged_cached(resolved_cat, stat.st_mtime_ns, stat.st_size, html_sig))


@lru_cache(maxsize=4)
def _load_cached(path_str: str, mtime_ns: int, size: int) -> tuple[dict[str, Any], ...]:
    del mtime_ns, size  # Used only as cache key invalidators.
    path = Path(path_str)
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if isinstance(row, dict):
            records.append(_record_from_catalogue_row(row))
    return tuple(records)


def _matches_company(company_name: str, company_query: str) -> bool:
    q = re.sub(r"\s+", " ", (company_query or "").strip().lower()).rstrip("?.!,")
    if not q:
        return True
    name_low = re.sub(r"\s+", " ", (company_name or "").strip().lower())
    if q in name_low:
        return True
    aliases = _COMPANY_ALIASES.get(q)
    if aliases:
        return any(alias in name_low for alias in aliases)
    # Match pure alphabetic 2–5 letter acronyms against multi-word company initials
    # (only for queries without an explicit alias mapping to avoid collisions like TCS vs TVS Credit Services).
    if re.fullmatch(r"[a-z]{2,5}", q):
        words = [w for w in re.findall(r"[a-z0-9]+", name_low) if w not in {"pvt", "ltd", "limited", "inc", "corp", "the", "of"}]
        if len(words) == len(q) and "".join(w[0] for w in words) == q:
            return True
    return False


def _normalize_role_query(role_query: str) -> str:
    return re.sub(r"\s+", " ", (role_query or "").strip().lower()).rstrip("?.!,")


def _matches_role(record: dict[str, Any], role_query: str) -> bool:
    cleaned = _normalize_role_query(role_query)
    if not cleaned:
        return True

    canonical = _ALIAS_LOOKUP.get(cleaned)
    if canonical and canonical in record["role_tags"]:
        return True

    # Strip trailing generic word "role(s)" / "developer(s)" for alias lookup.
    trimmed = re.sub(r"\s+(?:roles?|positions?|jobs?|profiles?)$", "", cleaned).strip()
    if trimmed != cleaned:
        canonical = _ALIAS_LOOKUP.get(trimmed)
        if canonical and canonical in record["role_tags"]:
            return True

    # Substring match across notice titles (supports niche roles like "android", "sap", "cybersecurity").
    title_blob = " | ".join(record["titles"]).lower()
    if trimmed and trimmed in title_blob:
        return True

    # Token-all fallback so "software intern" matches "Software Development Intern".
    tokens = [tok for tok in re.findall(r"[a-z0-9+#]+", trimmed) if len(tok) >= 2]
    if tokens and all(tok in title_blob for tok in tokens):
        return True
    return False


def _bucket_label(lpa: float) -> str:
    if lpa < 5.0:
        return "< 5 LPA"
    if lpa < 8.0:
        return "5–8 LPA"
    if lpa < 12.0:
        return "8–12 LPA"
    if lpa < 20.0:
        return "12–20 LPA"
    return "20+ LPA"


def _offer_summary(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "company": record["company"],
        "min_lpa": record["min_lpa"],
        "max_lpa": record["max_lpa"],
        "titles": record["titles"][:3],
        "raw_salary": record["raw_salary"],
    }


def query_placement_stats(
    *,
    min_lpa: float | None = None,
    max_lpa: float | None = None,
    strict_above: bool = False,
    role_query: str | None = None,
    company_query: str | None = None,
    min_stipend: float | None = None,
    sort_by: str = "highest",
    limit: int = 20,
    catalogue_path: Path | None = None,
    extra_html_dir: Path | None = None,
) -> dict[str, Any]:
    """Filter campus placement notices deterministically and return aggregate stats."""
    try:
        records = load_placement_records(catalogue_path, extra_html_dir=extra_html_dir)
    except (OSError, ValueError, json.JSONDecodeError):
        return {
            "available": False,
            "error": "placement_catalogue_unavailable",
            "message": "Local university placement notices are not available in this workspace.",
        }

    deadlines = sorted(str(r["deadline_date"]) for r in records if r.get("deadline_date"))
    corpus_totals = {
        "total_notices": len(records),
        "unique_companies": len({r["company_key"] for r in records if r["company_key"]}),
        "parsed_lpa_notices": sum(1 for r in records if r["package_status"] == "parsed_lpa"),
        "stipend_only_notices": sum(1 for r in records if r["package_status"] == "stipend_only"),
        "unparsed_salary_notices": sum(1 for r in records if r["package_status"] == "unparsed"),
        "date_range": {
            "earliest_deadline": deadlines[0] if deadlines else None,
            "latest_deadline": deadlines[-1] if deadlines else None,
        },
    }

    for fname, fval in (("min_lpa", min_lpa), ("max_lpa", max_lpa), ("min_stipend", min_stipend)):
        if fval is not None and not math.isfinite(float(fval)):
            raise ValueError(f"{fname} must be finite")

    role_filter = (role_query or "").strip() or None
    company_filter = (company_query or "").strip() or None
    sort_mode = "lowest" if str(sort_by or "").strip().lower() == "lowest" else "highest"
    clamped_limit = max(1, min(50, int(limit) if isinstance(limit, (int, float)) else 20))

    matched: list[dict[str, Any]] = []
    for rec in records:
        if role_filter and not _matches_role(rec, role_filter):
            continue
        if company_filter and not _matches_company(rec["company"], company_filter):
            continue
        if min_lpa is not None:
            if rec["max_lpa"] is None:
                continue
            if strict_above and not (rec["max_lpa"] > min_lpa):
                continue
            if not strict_above and not (rec["max_lpa"] >= min_lpa):
                continue
        if max_lpa is not None:
            if rec["min_lpa"] is None or rec["min_lpa"] > max_lpa:
                continue
        if min_stipend is not None:
            if rec["stipend_monthly_inr"] is None or rec["stipend_monthly_inr"] < min_stipend:
                continue
        matched.append(rec)

    parsed_records = [r for r in matched if r["package_status"] == "parsed_lpa" and r["min_lpa"] is not None]
    parsed_max = [r["max_lpa"] for r in parsed_records if r["max_lpa"] is not None]
    bucket_order = ("< 5 LPA", "5–8 LPA", "8–12 LPA", "12–20 LPA", "20+ LPA")
    buckets = {label: 0 for label in bucket_order}
    for val in parsed_max:
        buckets[_bucket_label(val)] += 1

    lowest_sorted = sorted(
        parsed_records,
        key=lambda r: (r["min_lpa"], r["max_lpa"], r["company"].casefold()),
    )
    highest_sorted = sorted(
        parsed_records,
        key=lambda r: (-r["max_lpa"], -r["min_lpa"], r["company"].casefold()),
    )

    if sort_mode == "lowest":
        matched_sorted = sorted(
            matched,
            key=lambda r: (
                r["min_lpa"] is None,
                r["min_lpa"] if r["min_lpa"] is not None else float("inf"),
                r["max_lpa"] if r["max_lpa"] is not None else float("inf"),
                r["company"].casefold(),
            ),
        )
    else:
        matched_sorted = sorted(
            matched,
            key=lambda r: (
                -(r["max_lpa"] if r["max_lpa"] is not None else -1.0),
                -(r["stipend_monthly_inr"] if r["stipend_monthly_inr"] is not None else -1.0),
                r["company"].casefold(),
            ),
        )

    package_summary = {
        "parsed_count": len(parsed_max),
        "without_lpa_count": len(matched) - len(parsed_max),
        "highest_lpa": max(parsed_max) if parsed_max else None,
        "lowest_lpa": lowest_sorted[0]["min_lpa"] if lowest_sorted else None,
        "median_lpa": round(float(median(parsed_max)), 2) if parsed_max else None,
        "average_lpa": round(sum(parsed_max) / len(parsed_max), 2) if parsed_max else None,
        "lowest_offers": [_offer_summary(r) for r in lowest_sorted[:3]],
        "highest_offers": [_offer_summary(r) for r in highest_sorted[:3]],
    }

    coverage_note = None
    if len(matched) == 0 and company_filter:
        earliest = corpus_totals["date_range"]["earliest_deadline"]
        latest = corpus_totals["date_range"]["latest_deadline"]
        range_txt = f" (deadlines {earliest} to {latest})" if earliest and latest else ""
        coverage_note = (
            f"No notice matching '{company_filter}' was found in the {corpus_totals['total_notices']} "
            f"locally saved placement notices{range_txt}. This does not mean {company_filter} never visited "
            "your campus — its notice may not be saved in job_descriptions/portal_extra/ yet."
        )

    return {
        "available": True,
        "coverage_note": coverage_note,
        "filters_applied": {
            "min_lpa": min_lpa,
            "max_lpa": max_lpa,
            "strict_above": bool(strict_above),
            "role": role_filter,
            "company": (company_query or "").strip() or None,
            "min_stipend": min_stipend,
            "sort_by": sort_mode,
        },
        "corpus_totals": corpus_totals,
        "matching_notices_count": len(matched),
        "unique_companies_count": len({r["company_key"] for r in matched if r["company_key"]}),
        "package_summary": package_summary,
        "package_buckets": [{"label": label, "count": buckets[label]} for label in bucket_order],
        "companies": [
            {
                "company": r["company"],
                "titles": r["titles"][:3],
                "min_lpa": r["min_lpa"],
                "max_lpa": r["max_lpa"],
                "stipend_monthly_inr": r["stipend_monthly_inr"],
                "package_status": r["package_status"],
                "raw_salary": r["raw_salary"],
                "engagement_type": r["engagement_type"],
            }
            for r in matched_sorted[:clamped_limit]
        ],
    }
