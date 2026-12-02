"""Local, versioned approval ledger for pinned placement evidence."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from app.placement_review_context import ReviewContext
from app.skill_normalizer import get_canonical_skill

SCHEMA_VERSION = 2
DECISIONS = ("approved", "rejected", "needs_clarification")
CUES = {
    "required": r"required|mandatory",
    "preferred": r"preferred|a plus|advantageous",
}
# Narrow equivalent source phrases used by the published skill rows.
BULLET_WORDING = {("etl processes", "etl"),
                  ("diagnose query performance issues", "query performance diagnosis")}


class ReviewConflict(ValueError):
    pass


def evidence_id(row):
    fields = ("notice_id", "source_sha256", "role_ref", "raw_text", "normalized_skill",
              "strength", "alternative_group_id", "alternative_branch", "citations")
    payload = {key: row[key] for key in fields}
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check_decision(row, decision, strength, source=None):
    if decision not in DECISIONS:
        raise ValueError("Invalid decision.")
    if decision != "approved":
        if strength is not None:
            raise ValueError("Only an approval can carry a strength.")
        return
    if (row["role_attribution_confidence"] != "explicit" or row["use"] != "competency"
            or not row["normalized_skill"] or row["skill_interpretation_status"] != "provisional"):
        raise ValueError("Resolve ownership or interpretation before approving this evidence.")
    if strength not in ("required", "preferred", "mentioned"):
        raise ValueError("Choose a resolved strength.")
    if row.get("approval_hold"):
        raise ValueError("Alternative structure requires clarification: " + row["approval_hold"])
    subject = row["raw_text"].strip()
    choices = row.get("choice_subjects", ())
    is_choice = bool(row.get("alternative_group_id") or row.get("alternative_branch")
                     or row.get("relationship") == "alternative")
    subjects = choices if is_choice else [subject]
    if (is_choice and (not row.get("alternative_branch") or not row.get("alternative_group_id") or len(choices) < 2)):
        raise ValueError("Incomplete alternative structure.")
    same_skill = get_canonical_skill(subject).casefold() == get_canonical_skill(row["normalized_skill"]).casefold()
    bullet_equivalent = (subject.casefold(), row["normalized_skill"].casefold()) in BULLET_WORDING
    if (not subjects or subject not in subjects or not (same_skill or bullet_equivalent)
            or any(not re.fullmatch(r"[\w .+#/-]+", name)
                   or re.search(r"\b(or|and|example[s]?|not|optional|required|preferred|such as)\b", name, re.I)
                   for name in subjects)):
        raise ValueError("The quotation must identify the specific competency unambiguously.")
    quotes = {ref["quote"] for ref in row["citations"]}
    if same_skill and len(quotes) == 1:
        quote = next(iter(quotes))
        text = quote.strip()
        # Recognize a complete disjunction only if it names exactly the pinned branches.
        if is_choice:
            match = re.fullmatch(r"(.+?) (?:is|are) (" + CUES.get(strength, "mentioned") + r")[.!]?", text, re.I)
            if match and " or " in match[1].casefold():
                names = re.split(r",\s*(?:or\s+)?|\s+or\s+", match[1], flags=re.I)
                if sorted(n.casefold() for n in names) == sorted(n.casefold() for n in subjects):
                    return quote
        else:
            name = re.escape(subject)
            cue = CUES.get(strength, "mentioned")
            heading = {"required": "required skills|skills required", "preferred": "preferred skills",
                       "mentioned": "tech stack|technologies used"}[strength]
            patterns = [rf"{name}\s+(?:is|are)\s+(?:{cue})[.!]?",
                        rf"(?:{heading})(?:[ \t]*:\s*|[ \t]*\n)(?:[-\u2022*]+[ \t]*)?{name}[.]?"]
            if strength == "mentioned":
                patterns.append(rf"(?:we use|our team uses) {name}[.]?")
            if any(re.fullmatch(pattern, text, re.I) for pattern in patterns):
                return quote
    if source is not None and not is_choice and strength in CUES:
        quote = source.bullet_quote(row, re.escape(subject), strength)
        if quote is not None:
            return quote
    raise ValueError("The cited wording does not unambiguously support this skill and strength.")


def approval_hold(row, event, source=None):
    """Recheck historical decisions against today's policy without rewriting history."""
    if row.get("approval_hold"):
        return row["approval_hold"]
    if event and event["decision"] == "approved":
        try:
            quote = check_decision(row, "approved", event.get("approved_strength"), source=source)
        except ValueError:
            return "unsupported_strength"
        if quote != event.get("strength_support_quote"):
            return "missing_verified_support"
        if source is None or not source.supports(row, event["approved_strength"]):
            return "source_context_requires_clarification"
    return None


def verify_source(root, notice, row):
    filename = notice["source_identity"]["filename"]
    if "/" in filename or "\\" in filename or filename in ("", ".", ".."):
        raise ReviewConflict("Unsafe source identity.")
    raw = (root / filename).read_bytes()
    if sha256(raw).hexdigest() != row["source_sha256"]:
        raise ReviewConflict("Source hash or quotation has changed.")
    context = ReviewContext(raw.decode("utf-8"))
    lines = context.lines
    if not row["citations"] or any(
            not 1 <= ref["start_line"] <= ref["end_line"] <= len(lines)
            or ref["quote"] != "\n".join(lines[ref["start_line"] - 1:ref["end_line"]])
            for ref in row["citations"]):
        raise ReviewConflict("Source hash or quotation has changed.")
    return context


class ReviewStore:
    def __init__(self, path):
        self.path = path

    @staticmethod
    def _check(db):
        if db.execute("PRAGMA user_version").fetchone()[0] not in (1, SCHEMA_VERSION):
            raise ReviewConflict("Unsupported review database version.")

    @staticmethod
    def _create(db):
        db.execute("CREATE TABLE decisions (id INTEGER PRIMARY KEY, role_id TEXT NOT NULL, "
                   "evidence_id TEXT NOT NULL, payload TEXT NOT NULL)")
        db.execute("CREATE INDEX decision_lookup ON decisions (role_id, evidence_id, id)")
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def history(self, role_id):
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            self._check(db)
            return [dict(json.loads(payload), revision=revision) for revision, payload in db.execute(
                "SELECT id, payload FROM decisions WHERE role_id = ? ORDER BY id", (role_id,))]

    def record(self, row, reviewer, decision, strength, reason, expected_revision, publication_id, source=None):
        support = check_decision(row, decision, strength, source=source)
        if decision == "approved" and (source is None or not source.supports(row, strength)):
            raise ValueError("Source context does not establish this strength. Request clarification.")
        if not reason.strip():
            raise ValueError("A review note is required.")
        eid = evidence_id(row)
        payload = {"schema_version": SCHEMA_VERSION, "publication_id": publication_id,
                   "strength_support_quote": support,
                   "evidence_id": eid, "notice_id": row["notice_id"], "source_sha256": row["source_sha256"],
                   "role_id": row["role_ref"], "original_wording": row["raw_text"],
                   "normalized_skill": row["normalized_skill"], "original_strength": row["strength"],
                   "approved_strength": strength, "reviewer": reviewer, "decision": decision,
                   "reason": reason.strip(), "reviewed_at": datetime.now(timezone.utc).isoformat()}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if not version:
                self._create(db)
            self._check(db)
            if version == 1:
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            previous = db.execute("SELECT id, payload FROM decisions WHERE evidence_id = ? "
                                  "ORDER BY id DESC LIMIT 1", (eid,)).fetchone()
            if (previous[0] if previous else None) != expected_revision:
                raise ReviewConflict("This evidence changed since it was loaded. Refresh and try again.")
            if previous:
                prior = json.loads(previous[1])
                if (prior.get("publication_id"), prior["decision"], prior["approved_strength"]) == (
                        publication_id, decision, strength) and prior.get("strength_support_quote") == support:
                    raise ReviewConflict("This decision is already current.")
            cursor = db.execute("INSERT INTO decisions (role_id, evidence_id, payload) VALUES (?, ?, ?)",
                                (row["role_ref"], eid, json.dumps(payload, ensure_ascii=False)))
            return dict(payload, revision=cursor.lastrowid)

    def export(self):
        rows = []
        if self.path.exists():
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                self._check(db)
                rows = [dict(json.loads(payload), revision=revision) for revision, payload in db.execute(
                    "SELECT id, payload FROM decisions ORDER BY id")]
        return backup_envelope(rows)


def backup_envelope(rows):
    body = {"format": "resumex-review-backup-1", "schema_version": SCHEMA_VERSION,
            "count": len(rows), "last_revision": rows[-1]["revision"] if rows else 0, "decisions": rows}
    checksum = sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {**body, "sha256": checksum}


def restore_backup(backup, target):
    target = Path(target)
    if target.exists():
        raise FileExistsError(target)
    try:
        rows = backup["decisions"]
        if backup != backup_envelope(rows):
            raise ValueError("Backup integrity or format mismatch.")
        previous = 0
        for row in rows:
            revision = row["revision"]
            if (type(revision) is not int or revision <= previous or row["schema_version"] not in (1, 2)
                    or row["decision"] not in DECISIONS or not all(isinstance(row[key], str) and row[key]
                    for key in ("evidence_id", "role_id", "notice_id", "source_sha256", "reviewer", "reason", "reviewed_at"))
                    or (row["schema_version"] == 2 and not re.fullmatch(r"[0-9a-f]{64}", row["publication_id"]))
                    or (row["approved_strength"] not in ("required", "preferred", "mentioned")
                        if row["decision"] == "approved" else row["approved_strength"] is not None)):
                raise ValueError("Incompatible decision record.")
            previous = revision
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError("Invalid backup structure.") from error
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        staged = Path(scratch) / "restore.sqlite3"
        with closing(sqlite3.connect(staged)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            ReviewStore._create(db)
            for row in rows:
                payload = {key: value for key, value in row.items() if key != "revision"}
                db.execute("INSERT INTO decisions VALUES (?, ?, ?, ?)", (row["revision"], row["role_id"],
                           row["evidence_id"], json.dumps(payload, ensure_ascii=False)))
        if ReviewStore(staged).export() != backup:
            raise ValueError("Restored decision history did not match the backup.")
        os.link(staged, target)  # Exclusive publication. Never overwrite an existing ledger.


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Restore an exported review backup into a new ledger.")
    parser.add_argument("backup", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    restore_backup(json.loads(args.backup.read_bytes()), args.target)
