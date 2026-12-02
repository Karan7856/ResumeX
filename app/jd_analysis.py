"""Offline, source-traceable analysis of a folder of historical job descriptions."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from html.parser import HTMLParser
from html import unescape
from collections import Counter, defaultdict
from pathlib import Path


SUPPORTED = {".pdf", ".docx", ".txt", ".htm", ".html"}
SKILLS = {
    "Python": ("programming_languages", "python"), "Java": ("programming_languages", "java"),
    "JavaScript": ("programming_languages", "javascript"), "TypeScript": ("programming_languages", "typescript"),
    "C++": ("programming_languages", "c\\+\\+"), "C#": ("programming_languages", "c#"), "Go": ("programming_languages", "golang"),
    "Ruby": ("programming_languages", "ruby"), "PHP": ("programming_languages", "php"), "SQL": ("databases", "sql"),
    "PostgreSQL": ("databases", "postgresql|postgres"), "MySQL": ("databases", "mysql"), "MongoDB": ("databases", "mongodb"),
    "Redis": ("databases", "redis"), "SQLite": ("databases", "sqlite"), "Oracle": ("databases", "oracle database"),
    "React": ("frameworks_tools", "react(?:\\.js)?|react js"), "Angular": ("frameworks_tools", "angular"),
    "Vue": ("frameworks_tools", "vue(?:\\.js)?"), "Node.js": ("frameworks_tools", "node\\.js|nodejs|node js"),
    "FastAPI": ("frameworks_tools", "fastapi"), "Django": ("frameworks_tools", "django"), "Flask": ("frameworks_tools", "flask"),
    "Spring": ("frameworks_tools", "spring(?: boot)?"), ".NET": ("frameworks_tools", "\\.net|dotnet"),
    "AWS": ("cloud_devops", "aws|amazon web services"), "Azure": ("cloud_devops", "azure"),
    "Google Cloud": ("cloud_devops", "google cloud|gcp"), "Docker": ("cloud_devops", "docker"),
    "Kubernetes": ("cloud_devops", "kubernetes|\\bk8s\\b"), "Terraform": ("cloud_devops", "terraform"),
    "Jenkins": ("cloud_devops", "jenkins"), "CI/CD": ("cloud_devops", "ci\\s*/\\s*cd|continuous integration"),
    "Git": ("frameworks_tools", "\\bgit\\b"), "REST APIs": ("frameworks_tools", "rest(?:ful)? apis?"),
    "GraphQL": ("frameworks_tools", "graphql"), "Linux": ("frameworks_tools", "linux"),
}
TITLE_RE = re.compile(r"^(?:job title|position|role)\s*[:\-]\s*(.+)$", re.I)
GENERIC_ROLES = (("backend", "Backend Developer"),
                 ("frontend", "Frontend Developer"), ("front-end", "Frontend Developer"),
                 ("front end", "Frontend Developer"),
                 ("full stack", "Full Stack Developer"), ("full-stack", "Full Stack Developer"), ("fullstack", "Full Stack Developer"),
                 ("data scientist", "Data Scientist"), ("data analyst", "Data Analyst"),
                 ("data engineer", "Data Engineer"),
                 ("machine learning", "Machine Learning Engineer"), ("devops", "DevOps Engineer"),
                 ("qa", "QA Engineer"), ("quality assurance", "QA Engineer"),
                 ("software engineer", "Software Engineer"), ("software developer", "Software Developer"),
                 ("web developer", "Web Developer"), ("web engineer", "Web Developer"))

PAGE_CATEGORIES = (
    ("competitive event", "competitive_event"), ("competetive event", "competitive_event"),
    ("one-year internship", "one_year_internship"), ("one year internship", "one_year_internship"),
    ("on joint campus drive", "on_joint_campus_drive"), ("on campus drive", "on_campus_drive"),
    ("off campus drive", "off_campus_drive"), ("full term internship", "full_term_internship"),
    ("summer internship", "summer_internship"), ("live project", "live_project"),
    ("information notice", "information_notice"), ("guest lecture", "guest_lecture"),
    ("part time job", "part_time_job"),
)
NON_JOB_CATEGORIES = {"competitive_event", "information_notice", "guest_lecture"}
ANALYZER_VERSION = 5


class _VisibleHTML(HTMLParser):
    """Small stdlib HTML reader; avoids adding a parser dependency."""
    BLOCKS = {"address", "article", "br", "dd", "div", "dt", "h1", "h2", "h3", "h4", "h5", "li", "ol", "p", "section", "table", "td", "th", "tr", "ul"}
    SKIP = {"script", "style", "nav", "header", "footer", "button", "noscript", "svg", "iframe", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.lines = []
        self.current = []
        self.title_capture = None
        self.headings = []
        self.capture = None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCKS:
            self._flush()
        if tag == "title":
            self.title_capture = []
        if tag in {"h1", "h2", "h3"}:
            self.capture = [tag, []]

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag == "title" and self.title_capture is not None:
            self.page_title = " ".join("".join(self.title_capture).split())
            self.title_capture = None
        if tag in {"h1", "h2", "h3"} and self.capture and self.capture[0] == tag:
            value = " ".join("".join(self.capture[1]).split())
            if value:
                self.headings.append((tag, value))
            self.capture = None
        if tag in self.BLOCKS:
            self._flush()

    def handle_data(self, data):
        if self.skip_depth:
            return
        if self.title_capture is not None:
            self.title_capture.append(data)
        if self.capture is not None:
            self.capture[1].append(data)
        cleaned = " ".join(data.split())
        if cleaned:
            self.current.append(cleaned)

    def _flush(self):
        line = " ".join(self.current).strip()
        if line and (not self.lines or self.lines[-1] != line):
            self.lines.append(line)
        self.current = []

    def result(self):
        self._flush()
        return {"text": "\n".join(self.lines), "page_title": getattr(self, "page_title", ""), "headings": self.headings}


def classify_page(page_title: str) -> tuple[str, bool]:
    title = (page_title or "").strip().casefold()
    for label, category in PAGE_CATEGORIES:
        if title.startswith(label):
            return category, category not in NON_JOB_CATEGORIES
    return "unknown", False


def _split_roles(text: str | None) -> list[str]:
    if not text:
        return []
    text = re.sub(r"(?i)^\s*(?:designations?|job titles?)\s*:\s*", "", text).strip(" :-–")
    if text.casefold() in {"na", "n/a", "not applicable", "none", ""}:
        return []
    parts = re.split(r"\s*(?:,|;|\n|\s+\|\s+)\s*", text)
    expanded = []
    role_word = re.compile(r"\b(engineer|developer|intern|analyst|consultant|associate|trainee|manager|executive|architect|designer|tester|specialist|support|writer|counsell?or|scientist|lead)\b", re.I)
    for part in parts:
        current = ""
        for segment in [value.strip() for value in part.split("/")]:
            if current and role_word.search(current) and role_word.search(segment):
                expanded.append(current)
                current = segment
            else:
                current = f"{current} / {segment}".strip(" /") if current else segment
        if current:
            expanded.append(current)
    parts = expanded
    return list(dict.fromkeys(p.strip(" .-*\t") for p in parts if p.strip(" .-*\t") and p.strip().casefold() not in {"na", "n/a"}))


def _html_metadata(text: str) -> dict:
    parser = _VisibleHTML()
    parser.feed(text)
    parser.close()
    extracted = parser.result()
    title = extracted["page_title"]
    category, job_related = classify_page(title)
    company = None
    if " - " in title:
        company = title.split(" - ", 1)[1].strip() or None
    hero = next((value for tag, value in extracted["headings"] if tag in {"h1", "h2"} and value.casefold() not in {"job profile", "selection process", "contact details & dates", "company information", "pre-requirements"}), None)
    roles = []
    if hero:
        candidate = hero
        if company and candidate.casefold().startswith(company.casefold()):
            candidate = candidate[len(company):].lstrip(" -:–")
        roles = _split_roles(candidate)
    if not roles:
        lines = extracted["text"].splitlines()
        for index, line in enumerate(lines):
            match = re.match(r"(?i)^\s*designations?\s*:\s*(.*?)\s*$", line)
            if not match:
                continue
            value = match.group(1)
            if not value and index + 1 < len(lines):
                value = lines[index + 1]
            roles = _split_roles(value)
            if roles:
                break
    location_match = re.search(r"(?is)<i\b[^>]*class\s*=\s*['\"][^'\"]*fa-map-marker[^'\"]*['\"][^>]*>\s*</i>\s*([^<]+)", text)
    location = unescape(location_match.group(1)).strip() if location_match else None
    return {**extracted, "company": company, "category": category, "job_related": job_related, "roles": roles, "location": location}


def _skill_mentions(text: str) -> dict[str, list[str]]:
    hits = {"required": set(), "preferred": set(), "unclassified": set()}
    section = "unclassified"
    for line in text.splitlines():
        section = _section(line, section)
        for skill, (_, pattern) in SKILLS.items():
            if re.search(r"(?<![\w])(?:" + pattern + r")(?![\w])", line, re.I):
                hits[section].add(skill)
    hits["preferred"] -= hits["required"]
    hits["unclassified"] -= hits["required"] | hits["preferred"]
    return {key: sorted(value) for key, value in hits.items()}


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return path.read_text(encoding="utf-8-sig")
    if suffix == ".pdf":
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    if suffix == ".docx":
        from docx import Document
        doc = Document(str(path))
        parts = [p.text for p in doc.paragraphs]
        parts.extend(cell.text for table in doc.tables for row in table.rows for cell in row.cells)
        return "\n".join(parts)
    if suffix in {".htm", ".html"}:
        return _html_metadata(path.read_text(encoding="utf-8-sig", errors="replace"))["text"]
    raise ValueError(f"Unsupported file type: {suffix}")


def normalize_title(title: str | None) -> tuple[str | None, bool]:
    if not title:
        return None, True
    low = title.casefold()
    # Specialize before generic families; preserve distinctions such as data analyst/scientist.
    if "python" in low and any(x in low for x in ("backend", "back-end")):
        return "Python Backend Developer", False
    if "sdet" in low or "software development engineer in test" in low:
        return "Software Development Engineer in Test", False
    for needle, role in GENERIC_ROLES:
        if needle in low:
            return role, False
    return title.strip(), True


def _title(text: str) -> str | None:
    for line in text.splitlines()[:15]:
        candidate = line.strip().strip("#*- ")
        if not candidate:
            continue
        match = TITLE_RE.match(candidate)
        if match:
            return match.group(1).strip()
        if len(candidate) <= 90 and not re.search(r"[.!?]$", candidate) and len(candidate.split()) <= 12:
            return candidate
        break
    return None


def _section(line: str, current: str) -> str:
    s = line.strip().strip("#*: ").casefold()
    if re.search(r"\b(preferred|desired|nice to have|bonus)\b", s): return "preferred"
    if re.search(r"\b(required|minimum qualifications|must have)\b", s): return "required"
    if re.search(r"\b(responsibilities|duties|what you will do)\b", s): return "unclassified"
    if re.search(r"\b(job profile|job profile details|job description)\b", s): return "unclassified"
    if re.match(r"^(salary|stipend|bond details|apply before|drive code|eligibility|selection process|company information|pre-requirements|contact details)\b", s): return "unclassified"
    return current


def analyze_file(path: Path, root: Path) -> dict:
    rel = path.relative_to(root).as_posix()
    row = {"source_filename": path.name, "relative_path": rel, "status": "failed", "error": None,
           "source_sha256": None, "original_title": None, "original_titles": [], "normalized_role": None,
           "normalized_roles": [], "company": None, "page_title": None, "record_category": "job_description",
           "record_type": "job_description", "job_related": True,
           "required_skills": [], "preferred_skills": [], "unclassified_skills": [], "programming_languages": [], "frameworks_tools": [],
           "role_skill_details": {},
           "databases": [], "cloud_devops": [], "education": [], "experience": [], "responsibilities": [],
           "location": None, "manual_review": True, "duplicate_of": None, "source_text": ""}
    if path.suffix.lower() in {".htm", ".html"}:
        row["record_category"] = "unknown"
        row["record_type"] = "unknown"
        row["job_related"] = False
    try:
        metadata = _html_metadata(path.read_text(encoding="utf-8-sig", errors="replace")) if path.suffix.lower() in {".htm", ".html"} else None
        text = metadata["text"] if metadata else extract_text(path)
        row["source_text"] = text
        row["source_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if len(text.strip()) < 30:
            row["status"] = "incomplete"
            row["error"] = "Document contains too little extractable text for reliable analysis."
            return row
        if metadata:
            row["page_title"] = metadata["page_title"] or None
            row["record_category"] = metadata["category"]
            row["record_type"] = "job_description" if metadata["job_related"] else metadata["category"]
            row["job_related"] = metadata["job_related"]
            row["company"] = metadata["company"]
            row["location"] = metadata["location"]
            titles = metadata["roles"]
        else:
            titles = [_title(text)] if _title(text) else []
        # A title that is present but generic (e.g. "Intern") is preserved and flagged.
        row["original_titles"] = titles
        row["original_title"] = titles[0] if titles else None
        normalized = [normalize_title(t) for t in titles]
        row["normalized_roles"] = list(dict.fromkeys(role for role, review in normalized if role and not review)) if row["job_related"] else []
        row["normalized_role"] = row["normalized_roles"][0] if row["normalized_roles"] else None
        row["manual_review"] = (row["job_related"] and (not titles or any(review for _, review in normalized))) or (metadata is not None and metadata["category"] == "unknown")
        for label, field in (("company", "company"), ("location", "location")):
            if metadata and field == "company" and row[field]:
                continue
            match = re.search(rf"(?im)^\s*{label}\s*[:\-]\s*(.+?)\s*$", text)
            if match:
                row[field] = match.group(1).strip()
        lines = text.splitlines()
        section = "unclassified"
        skill_hits = {"required": set(), "preferred": set(), "unclassified": set()}
        in_responsibilities = False
        for line in lines:
            section = _section(line, section)
            low = line.casefold()
            for skill, (_, pattern) in SKILLS.items():
                if re.search(r"(?<![\w])(?:" + pattern + r")(?![\w])", low, re.I):
                    skill_hits[section].add(skill)
            if re.search(r"\b(bachelor|master|ph\.?d|degree|diploma|education)\b", low): row["education"].append(line.strip(" -•\t"))
            if re.search(r"\b(years? of experience|\d+\+? years?|\d+\s*[-–]\s*\d+\s*years?)\b", low): row["experience"].append(line.strip(" -•\t"))
            header = re.match(r"(?i)^\s*(?:key\s+)?(?:job\s+)?(?:responsibilities|duties|what you will do)\s*:?\s*(.*)$", line)
            if header:
                in_responsibilities = True
                if header.group(1).strip(): row["responsibilities"].append(header.group(1).strip(" -•*\t"))
                continue
            if in_responsibilities:
                if re.match(r"(?i)^\s*(?:required|preferred|qualifications?|requirements?|skills required|education|experience|selection process|company information|pre-requirements)\b", line):
                    in_responsibilities = False
                else:
                    row["responsibilities"].append(line.strip(" -•*\t"))
            if line.strip().startswith(("-", "•", "*")) and section == "unclassified" and "responsibilit" in " ".join(lines).casefold():
                row["responsibilities"].append(line.strip(" -•*\t"))
        row["required_skills"] = sorted(skill_hits["required"])
        row["preferred_skills"] = sorted(skill_hits["preferred"] - skill_hits["required"])
        row["unclassified_skills"] = sorted(skill_hits["unclassified"] - skill_hits["required"] - skill_hits["preferred"])
        if len(titles) <= 1:
            row["role_skill_details"] = {titles[0]: {"required": row["required_skills"], "preferred": row["preferred_skills"], "unclassified": row["unclassified_skills"]}} if titles else {}
        elif metadata:
            folded = text.casefold()
            role_positions = {title: folded.rfind(title.casefold()) for title in titles}
            for title in titles:
                start = role_positions[title]
                if start < 0:
                    continue
                ends = [pos for other, pos in role_positions.items() if other != title and pos > start]
                segment = text[start:min(ends) if ends else len(text)]
                row["role_skill_details"][title] = _skill_mentions(segment)
        for skill in sorted(skill_hits["required"] | skill_hits["preferred"] | skill_hits["unclassified"]):
            bucket = SKILLS[skill][0]
            row[bucket].append(skill)
        row["education"] = list(dict.fromkeys(row["education"]))
        row["experience"] = list(dict.fromkeys(row["experience"]))
        row["responsibilities"] = list(dict.fromkeys(row["responsibilities"]))
        row["status"] = "processed"
        return row
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {exc}"
        return row


def build_outputs(input_dir: Path, output_dir: Path) -> dict:
    input_dir, output_dir = input_dir.resolve(), output_dir.resolve()
    files = sorted((p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED), key=lambda p: p.as_posix().casefold())
    cache_path = output_dir / "jd_analysis_cache.json"
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if cache.get("__version__") != ANALYZER_VERSION:
        cache = {}
    rows, next_cache = [], {"__version__": ANALYZER_VERSION}
    for path in files:
        rel = path.relative_to(input_dir).as_posix()
        stat = path.stat()
        saved = cache.get(rel, {})
        if saved.get("size") == stat.st_size and saved.get("mtime_ns") == stat.st_mtime_ns:
            row = saved["row"]
        else:
            row = analyze_file(path, input_dir)
        rows.append(row)
        next_cache[rel] = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "row": row}
    by_hash = {}
    for row in rows:
        row["duplicate_of"] = None
        digest = row["source_sha256"]
        if digest and digest in by_hash:
            row["duplicate_of"] = by_hash[digest]
        elif digest:
            by_hash[digest] = row["relative_path"]
    groups = defaultdict(list)
    for row in rows:
        if row["status"] == "processed" and row["normalized_roles"] and not row["duplicate_of"]:
            for role in row["normalized_roles"]:
                groups[role].append(row)
    analyses = {}
    for role, members in sorted(groups.items()):
        skill_rows = []
        for r in members:
            title = next((t for t in r["original_titles"] if normalize_title(t)[0] == role), None)
            details = r["role_skill_details"].get(title, {}) if title else {}
            skill_rows.append(details or {"required": r["required_skills"], "preferred": r["preferred_skills"], "unclassified": r["unclassified_skills"]})
        counts = Counter(skill for item in skill_rows for skill in item.get("required", []))
        preferred = Counter(skill for item in skill_rows for skill in item.get("preferred", []))
        unclassified = Counter(skill for item in skill_rows for skill in item.get("unclassified", []))
        analyses[role] = {"jd_count": len({r["relative_path"] for r in members}), "original_titles": sorted({title for r in members for title in r["original_titles"] if title and normalize_title(title)[0] == role}),
          "required_skill_frequency": [{"skill": s, "count": n, "percentage": round(n * 100 / len(members), 1)} for s,n in counts.most_common()],
          "preferred_skill_frequency": [{"skill": s, "count": n, "percentage": round(n * 100 / len(members), 1)} for s,n in preferred.most_common()],
          "unclassified_skill_frequency": [{"skill": s, "count": n, "percentage": round(n * 100 / len(members), 1)} for s,n in unclassified.most_common()],
          "common_qualifications": Counter(x for r in members for x in r["education"]).most_common(),
          "experience_ranges": Counter(x for r in members for x in r["experience"]).most_common()}
    for row in rows:
        row["duplicate"] = bool(row["duplicate_of"])
    category_counts = Counter(r["record_category"] for r in rows if r["source_filename"].lower().endswith((".htm", ".html")))
    html_rows = [r for r in rows if r["source_filename"].lower().endswith((".htm", ".html"))]
    report = {"files_discovered": len(files), "successfully_processed": sum(r["status"] == "processed" for r in rows),
      "html_files_discovered": len(html_rows), "html_successfully_processed": sum(r["status"] == "processed" for r in html_rows),
      "page_category_distribution": dict(sorted(category_counts.items())),
      "job_related_records": sum(r["job_related"] for r in rows if r["status"] == "processed"),
      "non_job_announcements": sum(not r["job_related"] and r["record_category"] != "competitive_event" for r in rows if r["status"] == "processed"),
      "competitive_events": sum(r["record_category"] == "competitive_event" for r in rows if r["status"] == "processed"),
      "records_with_missing_job_titles": [r["relative_path"] for r in rows if not r["original_titles"]],
      "original_job_titles": sorted({title for r in rows if r["job_related"] for title in r["original_titles"] if title}),
      "normalized_job_roles": sorted(analyses),
      "failed_files": [r["relative_path"] for r in rows if r["status"] == "failed"], "incomplete_files": [r["relative_path"] for r in rows if r["status"] == "incomplete"],
      "duplicate_files": [{"file": r["relative_path"], "duplicate_of": r["duplicate_of"]} for r in rows if r["duplicate_of"]],
      "unique_normalized_roles": len(analyses), "role_jd_counts": {k:v["jd_count"] for k,v in analyses.items()},
      "files_requiring_manual_review": [r["relative_path"] for r in rows if r["manual_review"] or r["status"] != "processed"]}
    output_dir.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(next_cache, ensure_ascii=False), encoding="utf-8")
    fields = list(rows[0]) + (["duplicate"] if rows else [])
    with (output_dir / "extracted_jds.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); writer.writeheader()
        for row in rows: writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k,v in row.items()})
    role_rows = [{"normalized_role": role, "jd_count": data["jd_count"], "original_titles": json.dumps(data["original_titles"], ensure_ascii=False)} for role,data in analyses.items()]
    with (output_dir / "identified_roles.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["normalized_role", "jd_count", "original_titles"]); writer.writeheader(); writer.writerows(role_rows)
    (output_dir / "role_analysis.json").write_text(json.dumps(analyses, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "processing_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report
