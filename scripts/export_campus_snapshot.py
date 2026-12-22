"""Export a compact, PII-sanitized snapshot of local LPU placement data for public/cloud deployments.

Usage:
    python scripts/export_campus_snapshot.py
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import api, placement_scoring, placement_stats
from app.placement_discovered_roles import discovered_roles

OUT_PATH = ROOT / "app" / "data" / "campus_placement_snapshot.json.gz"

_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_URL_RE = re.compile(r"(?:https?://\S+|www\.\S+|ums\.lpu\.in\S*)", re.I)
_HTML_FILE_RE = re.compile(r"\b\S+\.html?\b", re.I)
_GENERIC_PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-().]{8,}\d)")
_IN_MOBILE_RE = re.compile(r"\b[6-9]\d{9}\b")
_CONTACT_LINE_RE = re.compile(
    r"^\s*(?:[*•\-]\s*)?(?:contact(?:\s+(?:person|no|number|details|info))?|mobile|phone|email|e-mail|"
    r"register(?:\s+here|\s+link|\s+at)?|registration\s+link|apply\s+link|venue|reporting(?:\s+time|\s+venue)?)"
    r"\s*[:\-].*$",
    re.I,
)

_PRESERVE_EXACT_KEYS = {
    "id",
    "role_id",
    "family_id",
    "notice_id",
    "observation_id",
    "publication_id",
    "version",
    "checklist_version",
    "kind",
    "status",
    "human_review_status",
    "location_convention",
    "strength",
    "relationship",
    "alternative_group_id",
    "alternative_branch",
    "skill",
    "label",
    "criterion_ids",
}
_BLANK_STR_KEYS = {"source_filename", "filename", "source_relative_path", "source_sha256"}
_NULL_KEYS = {"drive_code"}


def _strip_phone(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = re.sub(r"\D", "", raw)
    if 10 <= len(digits) <= 13:
        return " "
    return raw


def _sanitize_text(text: str | None, max_len: int | None = None) -> str:
    if not text:
        return ""
    kept_lines: list[str] = []
    for line in str(text).splitlines():
        if _CONTACT_LINE_RE.match(line):
            continue
        cleaned = _EMAIL_RE.sub(" ", line)
        cleaned = _URL_RE.sub(" ", cleaned)
        cleaned = _HTML_FILE_RE.sub(" ", cleaned)
        cleaned = _GENERIC_PHONE_RE.sub(_strip_phone, cleaned)
        cleaned = _IN_MOBILE_RE.sub(" ", cleaned)
        cleaned = re.sub(r"[ \t]+", " ", cleaned).strip()
        if cleaned:
            kept_lines.append(cleaned)
    result = "\n".join(kept_lines).strip()
    if max_len is not None and len(result) > max_len:
        result = result[: max_len - 1].rstrip() + "…"
    return result


def _sanitize_inline(text: str | None, max_len: int | None = None) -> str:
    return re.sub(r"\s+", " ", _sanitize_text(text, max_len=max_len)).strip()


def _sanitize_tree(value: Any, key: str | None = None) -> Any:
    if key in _BLANK_STR_KEYS:
        return ""
    if key in _NULL_KEYS:
        return None
    if isinstance(value, dict):
        return {k: _sanitize_tree(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_tree(item, key) for item in value]
    if isinstance(value, str):
        if key in _PRESERVE_EXACT_KEYS:
            return value
        if key == "url":
            # Keep legitimate external curriculum reference URLs if any, strip internal LPU portal links.
            return "" if "lpu.in" in value.lower() else value
        return _sanitize_text(value, max_len=1400)
    return value


def _sanitize_record(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "company": _sanitize_inline(rec.get("company")),
        "company_key": _sanitize_inline(rec.get("company_key")).casefold(),
        "titles": [t for t in (_sanitize_inline(x, max_len=160) for x in (rec.get("titles") or ())) if t],
        "role_tags": sorted(str(tag) for tag in (rec.get("role_tags") or ())),
        "min_lpa": rec.get("min_lpa"),
        "max_lpa": rec.get("max_lpa"),
        "stipend_monthly_inr": rec.get("stipend_monthly_inr"),
        "package_status": rec.get("package_status") or "unparsed",
        "raw_salary": _sanitize_inline(rec.get("raw_salary"), max_len=240) or None,
        "deadline_date": rec.get("deadline_date"),
        "engagement_type": rec.get("engagement_type") or "unresolved",
        "portal_category": rec.get("portal_category") or "unknown",
    }


def _sanitize_roles(roles: dict[str, Any]) -> dict[str, Any]:
    clean_roles: dict[str, Any] = {}
    for role_id, role in roles.items():
        seen: set[tuple[str, str]] = set()
        sources: list[dict[str, Any]] = []
        for src in role.get("sources") or ():
            company = _sanitize_inline(src.get("company"))
            profile = _sanitize_text(src.get("profile"), max_len=1400)
            skills = [s for s in (_sanitize_inline(x, max_len=120) for x in (src.get("skills") or ())) if s]
            dedup_key = (company.casefold(), profile.casefold())
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            sources.append(
                {
                    "company": company,
                    "drive_code": None,
                    "filename": "",
                    "skills": skills,
                    "profile": profile,
                }
            )
        clean_roles[role_id] = {
            "id": role_id,
            "label": _sanitize_inline(role.get("label"), max_len=160),
            "sources": sources,
        }
    return clean_roles


def _self_check(serialized: str) -> None:
    checks = [
        ("email", _EMAIL_RE.findall(serialized)),
        ("url", re.findall(r"https?://\S+", serialized, re.I)),
        ("html_path", re.findall(r"\.html?\b", serialized, re.I)),
        ("indian_mobile", _IN_MOBILE_RE.findall(serialized)),
    ]
    failures = {name: hits[:5] for name, hits in checks if hits}
    if failures:
        raise RuntimeError(f"Snapshot sanitizer self-check failed: {failures}")


def main() -> None:
    raw_records = placement_stats.load_placement_records()
    raw_roles, files_scanned = discovered_roles(ROOT / "job_descriptions/portal_2027")

    records = [_sanitize_record(r) for r in raw_records]
    clean_roles = _sanitize_roles(raw_roles)

    target_roles_payload = _sanitize_tree(api.target_roles())
    placement_roles_payload = _sanitize_tree(api.placement_roles())
    reviewed_roles_payload = _sanitize_tree(api.reviewed_roles())
    reviewed_role_details = {
        rid: _sanitize_tree(api.placement_role(rid))
        for rid in placement_scoring.REVIEWED_ROLES
    }

    payload = {
        "schema_version": 2,
        "files_scanned": files_scanned,
        "records": records,
        "discovered_roles": clean_roles,
        "target_roles": target_roles_payload,
        "placement_roles": placement_roles_payload,
        "reviewed_roles": reviewed_roles_payload,
        "reviewed_role_details": reviewed_role_details,
    }
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    _self_check(serialized)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("wb") as fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
            gz.write(serialized.encode("utf-8"))

    size_kb = OUT_PATH.stat().st_size / 1024.0
    unique_companies = len({r["company_key"] for r in records if r["company_key"]})
    print(
        f"Wrote {OUT_PATH.relative_to(ROOT)} ({size_kb:.1f} KB): "
        f"{len(records)} records, {unique_companies} unique companies, "
        f"{len(clean_roles)} discovered roles ({files_scanned} source notices), "
        f"{len(target_roles_payload.get('roles', []))} reviewed benchmarks, "
        f"{len(target_roles_payload.get('preparation_roles', []))} preparation guides."
    )


if __name__ == "__main__":
    main()
