"""Browse titles and employer evidence from the local placement HTML corpus."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re

from app.jd_analysis import _split_roles
from app.placement_documents import detect_role_headings, read_document


TITLE_LINE = re.compile(
    r"^\s*(?:\d+[.)]\s*)?(?P<label>designations?|job titles?|job roles?|roles?|positions?|job profiles?)"
    r"\s*:\s*(?P<title>.+?)\s*$", re.I,
)
ROLE_WORD = re.compile(
    r"\b(?:engineer\w*|developer\w*|intern\w*|analyst\w*|sales|business development|"
    r"manager\w*|trainee\w*|consultant\w*|executive\w*|specialist\w*|professor\w*|"
    r"research fellow|associate\w*|designer\w*|recruiter\w*)\b", re.I,
)


def _title_key(title):
    return re.sub(r"\s+", " ", title.strip()).casefold()


def _body_titles(profile):
    for line in profile.splitlines():
        match = TITLE_LINE.match(line)
        if not match:
            continue
        title = match["title"].strip().rstrip(".:")
        if not 2 <= len(title) <= 150 or len(title.split()) > 18:
            continue
        if re.match(r"^(?:we|you|the candidate|this role|responsibilities|as per|to work)\b", title, re.I):
            continue
        if match["label"].casefold().endswith("s"):
            yield from _split_roles(title)
        elif " / " in title and not any(mark in title for mark in ",()"):
            yield from _split_roles(title)
        else:
            yield title


def _profile_entries(profile):
    entries = {}
    for line in profile.splitlines():
        heading, separator, description = line.lstrip("*•- ").partition(":")
        if separator and description.strip():
            entries.setdefault(_title_key(heading), []).append(line.lstrip("*•- "))
    return entries


def _header_titles(titles, entries):
    for title in titles:
        parts = [part.strip() for part in title.split("/")]
        if len(parts) > 1 and all(_title_key(part) in entries for part in parts):
            yield from parts
        else:
            yield title


def discovered_roles(source_root: Path):
    files = sorted(path for path in source_root.rglob("*")
                   if path.is_file() and path.suffix.lower() in {".htm", ".html"})
    return _index(source_root, tuple((path, path.stat().st_mtime_ns, path.stat().st_size) for path in files))


@lru_cache(maxsize=2)
def _index(root, files):
    roles = {}
    for path, *_ in files:
        doc = read_document(path, root)
        if doc.status != "read":
            continue
        sections = {_title_key(section.title): section.text for section in doc.role_sections}
        entries = _profile_entries(doc.job_profile)
        titles = {}
        for title in [*_header_titles(doc.header_titles, entries), *(section.title for section in doc.role_sections),
                      *_body_titles(doc.job_profile)]:
            title = " ".join(title.split()).rstrip(".:")
            if (not title or title.casefold() == (doc.company or "").casefold()
                    or title.casefold() in {"as per company norms", "as per company requirements", "na", "n/a"}):
                continue
            if not doc.is_job_related and not (
                doc.page_category in {"information_notice", "competitive_event"} and ROLE_WORD.search(title)
            ):
                continue
            titles.setdefault(_title_key(title), title)
        if not titles:
            continue
        sections.update({_title_key(section.title): section.text
                         for section in detect_role_headings(doc.job_profile, list(titles.values()))
                         if _title_key(section.title) not in sections})
        notice_id = doc.fields.get("drive_code") or doc.sha256
        for key, title in titles.items():
            role_id = sha256(key.encode()).hexdigest()[:20]
            role = roles.setdefault(role_id, {"id": role_id, "label": title, "sources": {}})
            source = {
                "company": doc.company,
                "drive_code": doc.fields.get("drive_code"),
                "filename": doc.relative_path,
                "skills": doc.skills_box if len(titles) == 1 else [],
                "profile": sections.get(key) or (
                    doc.job_profile if len(titles) == 1 else "\n".join(entries.get(key, ()))
                ),
            }
            previous = role["sources"].get(notice_id)
            if previous is None or (bool(source["profile"]), bool(source["skills"])) > (
                bool(previous["profile"]), bool(previous["skills"])
            ):
                role["sources"][notice_id] = source
    for role in roles.values():
        role["sources"] = list(role["sources"].values())
    return dict(sorted(roles.items(), key=lambda item: item[1]["label"].casefold())), len(files)
