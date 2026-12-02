"""Placement documents: verified import and rule-based (no-LLM) extraction.

Supports the university portal's HTML pages plus PDF and DOCX. Everything here
is deterministic: page type, company, header titles, template fields (drive
code, eligibility, salary, apply-before date, skills box), the Job Profile text
and any per-role "JD: <title>" sections. Original wording is never rewritten.

Reused after verification: app.jd_analysis._html_metadata (visible-text HTML
reader, page title, company and header-title parsing) and classify_page.
Its role grouping and skill frequencies are NOT used.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
from pathlib import Path, PurePosixPath
import re
import shutil
import zipfile

from app.jd_analysis import _html_metadata, extract_text

SUPPORTED_FORMATS = {".htm": "html", ".html": "html", ".pdf": "pdf", ".docx": "docx"}
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
GENERIC_TITLES = {"intern", "interns", "trainee", "trainees", "associate", "engineer", "fresher", "freshers",
                  "graduate engineer trainee", "get", "management trainee", "internship"}
# Template labels whose value is the next visible line.
FIELD_LABELS = {
    "drive code": "drive_code", "eligibility": "eligibility", "salary package": "salary_package",
    "bond details": "bond_details", "apply before": "apply_before", "drive date": "drive_date",
    "tentative date of joining": "joining_date", "special requirements": "special_requirements",
    "company shortlisting/filtering": "company_shortlisting", "documents required": "documents_required",
}
PROFILE_START = "job profile details"
PROFILE_END = {"skills required", "selection process", "company information", "contact details & dates",
               "pre-requirements", "about company"}
SKILLS_END = {"selection process", "company information", "contact details & dates", "pre-requirements",
              "about company", "round name"}
ROLE_SECTION = re.compile(r"^\s*JD\s*:\s*(?P<title>.+?)\s*$", re.IGNORECASE)


class SourceImportError(RuntimeError):
    """Import refused; nothing was overwritten."""


@dataclass
class RoleSection:
    title: str
    text: str


@dataclass
class PlacementDocument:
    file_name: str
    relative_path: str
    format: str
    sha256: str
    size: int
    status: str = "read"               # read | unreadable | unsupported
    error: str | None = None
    text: str = ""
    page_title: str | None = None
    page_category: str = "unknown"
    is_job_related: bool = False
    company: str | None = None
    header_titles: list[str] = field(default_factory=list)
    batch_line: str | None = None
    location: str | None = None
    fields: dict = field(default_factory=dict)
    apply_before_date: str | None = None
    skills_box: list[str] = field(default_factory=list)
    job_profile: str = ""
    role_sections: list[RoleSection] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- import ------------------------------------------------------------------------------

def zip_manifest(zip_path: Path) -> dict[str, tuple[int, str]]:
    """{file name: (size, sha256)} for supported documents in the archive, with path checks."""
    manifest = {}
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            parts = PurePosixPath(info.filename.replace("\\", "/")).parts
            if info.filename.startswith(("/", "\\")) or ".." in parts or ":" in info.filename:
                raise SourceImportError(f"Unsafe path in archive: {info.filename!r}")
            name = parts[-1]
            if Path(name).suffix.lower() not in SUPPORTED_FORMATS:
                continue
            if info.file_size > MAX_DOCUMENT_BYTES:
                raise SourceImportError(f"Archive member too large: {name}")
            if name in manifest:
                raise SourceImportError(f"Duplicate file name in archive: {name}")
            manifest[name] = (info.file_size, sha256_bytes(archive.read(info)))
    return manifest


def import_zip(zip_path: Path, destination: Path) -> dict:
    """Copy supported documents from a zip into destination, verified before and after.

    Refuses to overwrite: a file that already exists must be byte-identical, or the
    import stops before writing anything. The zip itself is only read.
    """
    zip_path, destination = Path(zip_path), Path(destination)
    zip_hash_before = sha256_bytes(zip_path.read_bytes())
    manifest = zip_manifest(zip_path)
    conflicts = [name for name, (_, digest) in manifest.items()
                 if (destination / name).exists() and sha256_bytes((destination / name).read_bytes()) != digest]
    if conflicts:
        raise SourceImportError(f"{len(conflicts)} existing file(s) differ from the archive, e.g. {conflicts[0]!r}; "
                                "nothing was copied.")
    destination.mkdir(parents=True, exist_ok=True)
    copied, already_present = 0, 0
    with zipfile.ZipFile(zip_path) as archive:
        by_name = {PurePosixPath(i.filename.replace("\\", "/")).parts[-1]: i for i in archive.infolist() if not i.is_dir()}
        for name in sorted(manifest):
            target = destination / name
            if target.exists():
                already_present += 1
                continue
            temporary = target.with_name(target.name + ".partial")
            temporary.write_bytes(archive.read(by_name[name]))
            temporary.replace(target)
            copied += 1
    mismatched = [name for name, (size, digest) in manifest.items()
                  if (destination / name).stat().st_size != size or sha256_bytes((destination / name).read_bytes()) != digest]
    if mismatched:
        raise SourceImportError(f"Verification failed after copying for {len(mismatched)} file(s), e.g. {mismatched[0]!r}.")
    if sha256_bytes(zip_path.read_bytes()) != zip_hash_before:
        raise SourceImportError("The source archive changed during import.")
    return {"archive_files": len(manifest), "copied": copied, "already_present": already_present,
            "verified": len(manifest), "archive_sha256": zip_hash_before}


# --- reading ------------------------------------------------------------------------------

def _clean(line: str) -> str:
    return line.strip().strip("*").strip()


def _label(line: str) -> str:
    return line.strip().rstrip(":").strip().casefold()


def _template_fields(lines: list[str]) -> dict:
    fields = {}
    for index, line in enumerate(lines):
        key = FIELD_LABELS.get(_label(line))
        if key and key not in fields and index + 1 < len(lines):
            value = lines[index + 1].strip()
            if _label(value) not in FIELD_LABELS:
                fields[key] = value
    return fields


def _indexes(lines: list[str], label: str) -> list[int]:
    return [index for index, line in enumerate(lines) if _label(line) == label]


def _profile_and_skills(lines: list[str]) -> tuple[list[str], list[str]]:
    """Job Profile box text and the separate Skills Required box.

    The profile may contain its own "Skills Required:" lines, so the box is the
    LAST exact "Skills Required" label, and the profile ends there.
    """
    starts = _indexes(lines, PROFILE_START)
    skills_labels = _indexes(lines, "skills required")
    box_start = skills_labels[-1] if skills_labels else None
    profile = []
    if starts:
        start = starts[0]
        end = box_start if box_start is not None and box_start > start else next(
            (i for i in range(start + 1, len(lines)) if _label(lines[i]) in PROFILE_END), len(lines))
        profile = [line.rstrip() for line in lines[start + 1:end]]
    skills = []
    if box_start is not None:
        for line in lines[box_start + 1:]:
            if _label(line) in SKILLS_END:
                break
            skills.append(line.rstrip())
    return profile, skills


def _role_sections(profile_lines: list[str]) -> list[RoleSection]:
    sections, current_title, current = [], None, []
    for line in profile_lines:
        match = ROLE_SECTION.match(line)
        if match:
            if current_title is not None:
                sections.append(RoleSection(current_title, "\n".join(current).strip()))
            current_title, current = match.group("title").strip(), []
        elif current_title is not None:
            current.append(line)
    if current_title is not None:
        sections.append(RoleSection(current_title, "\n".join(current).strip()))
    return sections


TITLE_PREFIX = re.compile(r"^\s*(job profile|role|position|designation|jd)\s*[:\-–]\s*", re.IGNORECASE)
# Headings that end the last role's section: what follows is not tied to that role.
GENERAL_HEADING = re.compile(r"(applies to all|all roles|common (qualities|requirements|skills)|general|^skills?\s*:?$|"
                             r"any other|salary description|^eligibility|^note)", re.IGNORECASE)
ALL_ROLES_HEADING = re.compile(r"(applies to all|all (the )?roles|for all positions)", re.IGNORECASE)


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9+#]+", " ", (value or "").casefold()).strip()


def _is_heading_line(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith(("*", "-", "•")) and len(stripped) <= 120 \
        and not re.search(r"[.!?,;]$", stripped)


def detect_role_headings(profile: str, titles: list[str]) -> list[RoleSection]:
    """Role sections marked by heading lines that repeat a role's title exactly.

    Used only when the notice lists several roles. A heading such as 'Job Profile:
    Backend Intern' counts after removing the label prefix. The last section
    stops at a general heading ('Skills', 'Applies to all roles', ...).
    """
    wanted = {_key(t): t for t in titles if _key(t)}
    lines = profile.splitlines()
    starts = [(index, wanted[_key(TITLE_PREFIX.sub("", line.strip().rstrip(":")))])
              for index, line in enumerate(lines)
              if _is_heading_line(line) and _key(TITLE_PREFIX.sub("", line.strip().rstrip(":"))) in wanted]
    if len({title for _, title in starts}) < 2:
        return []
    sections = []
    for position, (start, title) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else next(
            (i for i in range(start + 1, len(lines)) if _is_heading_line(lines[i]) and GENERAL_HEADING.search(lines[i].strip())),
            len(lines))
        sections.append(RoleSection(title, "\n".join(lines[start + 1:end]).strip()))
    return sections


def detect_common_sections(profile: str, role_titles: list[str] = ()) -> list[RoleSection]:
    """Sections the notice says apply to every role ('Common Qualities (Applies to All Roles)').

    Each runs from its heading to the next role heading or general heading.
    """
    role_keys = {_key(t) for t in role_titles if _key(t)}
    lines = profile.splitlines()
    sections = []
    for index, line in enumerate(lines):
        if _is_heading_line(line) and ALL_ROLES_HEADING.search(line):
            end = len(lines)
            for following in range(index + 1, len(lines)):
                candidate = lines[following]
                if _is_heading_line(candidate) and (
                        _key(TITLE_PREFIX.sub("", candidate.strip().rstrip(":"))) in role_keys
                        or (GENERAL_HEADING.search(candidate.strip()) and not ALL_ROLES_HEADING.search(candidate))):
                    end = following
                    break
            sections.append(RoleSection(line.strip(), "\n".join(lines[index + 1:end]).strip()))
    return sections


def _apply_before(value: str | None) -> str | None:
    """'Sep 8 2026 10:00AM' -> '2026-09-08'; None when absent or unparseable."""
    match = re.match(r"\s*([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", value or "")
    if not match:
        return None
    try:
        return datetime.strptime(" ".join(match.groups()), "%b %d %Y").date().isoformat()
    except ValueError:
        return None


def read_document(path: Path, root: Path) -> PlacementDocument:
    """Read one document. Never raises for bad content: problems are recorded on the result."""
    path, root = Path(path), Path(root)
    raw = path.read_bytes()
    suffix = path.suffix.lower()
    document = PlacementDocument(file_name=path.name, relative_path=path.relative_to(root).as_posix(),
                                 format=SUPPORTED_FORMATS.get(suffix, suffix.lstrip(".")),
                                 sha256=sha256_bytes(raw), size=len(raw))
    if suffix not in SUPPORTED_FORMATS:
        document.status, document.error = "unsupported", f"Unsupported format: {suffix or 'none'}"
        return document
    try:
        if document.format == "html":
            html = raw.decode("utf-8")  # strict: the portal declares UTF-8; bad bytes are reported, not replaced
            metadata = _html_metadata(html)
            document.text = metadata["text"]
            document.page_title = metadata["page_title"] or None
            document.page_category = metadata["category"]
            document.is_job_related = bool(metadata["job_related"])
            document.company = metadata["company"]
            document.header_titles = list(metadata["roles"])
            document.location = metadata["location"]
        else:
            document.text = extract_text(path)
            document.page_category = "document"
            document.is_job_related = True
            document.flags.append("company_and_titles_need_review")  # no portal template to read them from
    except UnicodeDecodeError:
        document.status, document.error = "unreadable", "File is not valid UTF-8 text."
        return document
    except Exception as error:
        document.status, document.error = "unreadable", f"{type(error).__name__}: could not read the document."
        return document
    if len(document.text.strip()) < 30:
        document.status, document.error = "unreadable", "Too little extractable text."
        return document

    lines = [line for line in document.text.splitlines() if line.strip()]
    document.fields = _template_fields(lines)
    document.apply_before_date = _apply_before(document.fields.get("apply_before"))
    batch = next((line.strip() for line in lines[:12] if re.search(r"\b20\d\d batch\b", line, re.I)), None)
    document.batch_line = batch
    profile, skills_box = _profile_and_skills(lines)
    document.skills_box = [_clean(line) for line in skills_box if _clean(line)]
    # Without the portal template (PDF/DOCX), the whole document is the job profile.
    document.job_profile = "\n".join(profile).strip() if document.format == "html" else "\n".join(lines)
    document.role_sections = _role_sections(profile)

    if not document.is_job_related:
        document.flags.append("not_a_job_posting")
    else:
        if not document.company and document.format == "html":
            document.flags.append("company_not_found")
        if not document.header_titles:
            document.flags.append("no_titles_found")
        if any(title.strip().casefold() in GENERIC_TITLES for title in document.header_titles):
            document.flags.append("generic_title")
        if len(document.header_titles) > 1 and not document.role_sections:
            document.flags.append("multiple_titles_without_role_sections")
        if not document.job_profile and document.format == "html":
            document.flags.append("empty_job_profile")
    return document


def scan_documents(root: Path) -> list[PlacementDocument]:
    root = Path(root)
    paths = sorted((p for p in root.rglob("*") if p.is_file() and not p.name.endswith(".partial")),
                   key=lambda p: p.as_posix().casefold())
    return [read_document(path, root) for path in paths]
