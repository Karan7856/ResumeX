"""Read the audited target inventory and canonical decisions. Never write batch history."""
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from app.placement_source_first_validate import validate

VERSIONS = {
    "schema_version": "source-first-orchestration-1",
    "normalization_version": "placement-normalization-1",
    "taxonomy_version": "placement-taxonomy-1",
    "guidance_version": "source-first-semantic-1",
    "source_packet_format_version": "visible-lines-1",
}


def pins(record):
    return {key: record.get(key) or "unknown" for key in VERSIONS}


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def basename(value):
    if not value or Path(value).name != value or value in {".", ".."}:
        raise ValueError(f"Unsafe filename: {value!r}")
    return value


class CanonicalQueue:
    def __init__(self, source, batches):
        self.source = Path(source)
        self.batches = Path(batches)
        self.inventory = self.batches.parent / "placement_semantic_review/batch-001/manifest.json"

    def snapshot(self):
        legacy = read_json(self.inventory)["notices"]
        view = Snapshot(self.source)
        for entry in legacy:
            name = basename(entry["source_filename"])
            digest = entry["source_hash"]
            if view.eligible.setdefault(name, digest) != digest:
                view.conflicts.add(name)
            view.history(self.inventory, entry, legacy=True)

        for path in sorted(self.batches.glob("*/manifest.json")):
            if not path.parent.name.startswith(("batch-", "pilot-")):
                continue
            entries = read_json(path)["notices"]
            # Pilot 001 predates per-entry validation flags. Use its actual validator.
            old_pilot = path.parent.name == "pilot-001" and any(
                "validation_status" not in entry for entry in entries)
            if old_pilot:
                try:
                    validate(path.parent, self.source)
                except (ValueError, OSError, KeyError, TypeError, IndexError):
                    # A batch-level validation failure leaves unflagged rows unverified.
                    old_pilot = False
            for entry in entries:
                view.history(path, entry, validated_pilot=old_pilot)

        for path in sorted(self.batches.glob("*/run-manifest.json")):
            for row in read_json(path)["notices"]:
                if row["status"] == "accepted":
                    view.run_acceptance(path, row)
        return view


class Snapshot:
    def __init__(self, source):
        self.source = source
        self.eligible = {}
        self.accepted = defaultdict(list)
        self.conflicts = set()

    def history(self, path, entry, *, legacy=False, validated_pilot=False):
        name = basename(entry["source_filename" if legacy else "filename"])
        digest = entry["source_hash" if legacy else "sha256"]
        if entry["processing_status"] == "pending":
            return
        if (entry["processing_status"] != "extracted" or
                entry.get("validation_status", "passed" if validated_pilot else None) != "passed"):
            self.conflicts.add(name)
            return
        output = basename(entry["output_filename" if legacy else "output"])
        try:
            record = read_json(path.parent / output)
        except (OSError, ValueError):
            self.conflicts.add(name)
            return
        if (record.get("filename", record.get("source_filename")) != name or
                record.get("sha256", record.get("source_hash")) != digest):
            self.conflicts.add(name)
            return
        self.register(path, name, digest, output, record)

    def run_acceptance(self, path, row):
        name = basename(row["filename"])
        output = row.get("output")
        if not output or row.get("validation_status") != "passed":
            self.conflicts.add(name)
            return
        artifact = (path.parent / output).resolve()
        if not artifact.is_relative_to(path.parent.resolve()):
            self.conflicts.add(name)
            return
        try:
            raw = artifact.read_bytes()
            record = json.loads(raw)
        except (OSError, ValueError):
            self.conflicts.add(name)
            return
        if (record.get("filename") != name or record.get("sha256") != row["sha256"]
                or (row.get("output_sha256") and row["output_sha256"] != sha256(raw).hexdigest())
                or pins(row) != pins(record)):
            self.conflicts.add(name)
            return
        self.register(path, name, row["sha256"], output, record)

    def register(self, path, name, digest, output, record):
        if name in self.eligible and self.eligible[name] != digest:
            self.conflicts.add(name)
        ref = {"manifest": str(path.resolve()), "filename": name, "sha256": digest,
               "output": output, "versions": pins(record)}
        if ref not in self.accepted[digest]:
            self.accepted[digest].append(ref)

    def disposition(self, row):
        name, digest = basename(row["filename"]), row["sha256"]
        if name in self.conflicts or self.eligible.get(name) != digest:
            return {"status": "needs_review", "reason": "inventory or historical source identity conflict"}
        path = self.source / name
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
            return {"status": "needs_review", "reason": "original source missing or hash changed"}
        refs = self.accepted.get(digest)
        if refs:
            return {"status": "already_accepted_elsewhere", "canonical_records": refs}
        return {}
