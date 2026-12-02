"""Prepare source-linked job evidence for semantic role classification.

This module reads existing extraction reports only. It does not call an LLM and
does not alter the source reports.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


EXTRACTION_VERSION = "portal-html-extraction-v5"
_END_SECTIONS = re.compile(
    r"^(?:selection process|contact details(?:\s*&\s*dates)?|company information|"
    r"pre-requirements|important notes|how to apply)\s*:?$",
    re.IGNORECASE,
)
_PROFILE_START = re.compile(r"^(?:job profile(?: details)?|job description|role overview)\s*:?$", re.I)


class JDEvidencePacket(BaseModel):
    """Minimal, traceable input passed to the role classifier."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    document_id: str = Field(min_length=1)
    relative_path: str = Field(min_length=1)
    source_filename: str = Field(min_length=1)
    source_content_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    extraction_version: str = Field(min_length=1)
    record_category: str = Field(min_length=1)
    job_related: bool
    original_title: str | None = None
    original_titles: list[str] = Field(default_factory=list)
    company: str | None = None
    location: str | None = None
    source_context: str = Field(min_length=1)
    heuristic_skill_mentions: list[str] = Field(default_factory=list)

    @field_validator("original_titles", "heuristic_skill_mentions", mode="before")
    @classmethod
    def normalize_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return json.loads(value) if value.strip() else []
        return value

    def evidence_text(self, field_name: str) -> str | None:
        if field_name == "source_context":
            return self.source_context
        if field_name == "original_title":
            return self.original_title or ""
        return None


def _json_list(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    parsed = json.loads(value)
    if not isinstance(parsed, list):
        raise ValueError("Expected a JSON array in extracted JD report")
    return [str(item) for item in parsed]


def _is_true(value: Any) -> bool:
    return value is True or str(value).strip().casefold() in {"true", "1", "yes"}


def _classification_context(source_text: str) -> str:
    """Keep profile evidence and remove downstream portal/company sections."""
    lines = source_text.splitlines()
    start = 0
    for index, line in enumerate(lines):
        if _PROFILE_START.fullmatch(line.strip()):
            start = index
            break
    selected: list[str] = []
    for line in lines[start:]:
        if _END_SECTIONS.fullmatch(line.strip()):
            break
        selected.append(line.rstrip())
    context = "\n".join(selected).strip()
    # A report row without portal section headings is still useful; never silently
    # pass an empty/truncated packet to the model.
    return context or source_text.strip()


def prepare_jd_evidence(row: dict[str, Any], *, extraction_version: str = EXTRACTION_VERSION) -> JDEvidencePacket:
    """Convert one extracted CSV row into validated, source-linked evidence."""
    source_text = str(row.get("source_text") or "").strip()
    source_hash = str(row.get("source_sha256") or "").strip()
    if not source_hash:
        source_hash = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    relative_path = str(row.get("relative_path") or row.get("source_filename") or "").strip()
    if not relative_path:
        raise ValueError("JD row has no source filename or relative path")
    document_id = hashlib.sha256(f"{relative_path}\n{source_hash}".encode("utf-8")).hexdigest()
    titles = _json_list(row.get("original_titles"))
    if not titles and row.get("original_title"):
        titles = [str(row["original_title"])]
    skills: set[str] = set()
    for field_name in (
        "required_skills", "preferred_skills", "unclassified_skills",
        "programming_languages", "frameworks_tools", "databases", "cloud_devops",
    ):
        skills.update(_json_list(row.get(field_name)))
    return JDEvidencePacket(
        document_id=document_id,
        relative_path=relative_path,
        source_filename=str(row.get("source_filename") or Path(relative_path).name),
        source_content_hash=source_hash,
        extraction_version=extraction_version,
        record_category=str(row.get("record_category") or "unknown"),
        job_related=_is_true(row.get("job_related")),
        original_title=str(row.get("original_title")) if row.get("original_title") else (titles[0] if titles else None),
        original_titles=titles,
        company=str(row.get("company")) if row.get("company") else None,
        location=str(row.get("location")) if row.get("location") else None,
        source_context=_classification_context(source_text),
        heuristic_skill_mentions=sorted(skills, key=str.casefold),
    )


def load_jd_evidence_csv(
    csv_path: Path,
    *,
    job_related_only: bool = True,
    extraction_version: str = EXTRACTION_VERSION,
) -> list[JDEvidencePacket]:
    """Load source-linked packets; by default, exclude known non-job records."""
    packets: list[JDEvidencePacket] = []
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            packet = prepare_jd_evidence(row, extraction_version=extraction_version)
            if job_related_only and not packet.job_related:
                continue
            packets.append(packet)
    return packets
