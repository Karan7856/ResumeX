"""Resumable coordinator protocol for source-first placement extraction.

Workers write only attempt files. The coordinator owns the run manifest and
accepts a notice at most once after the existing mechanical validator passes.
This module does not interpret HTML or call an LLM.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from functools import wraps
from hashlib import sha256
from uuid import uuid4

from app.placement_canonical_queue import CanonicalQueue, VERSIONS, pins, read_json
from app.placement_source_first_validate import validate
import json
from pathlib import Path
import os
import tempfile
from typing import Any

SCHEMA_VERSION = VERSIONS["schema_version"]
GUIDANCE_VERSION = VERSIONS["guidance_version"]

def now():
    return datetime.now(timezone.utc)

def iso(value):
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

def atomic_json(path: Path, value: dict[str, Any]):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

@dataclass(frozen=True)
class Lease:
    notice: str
    attempt: int
    worker: str
    expires_at: str

def serialized(method):
    """Serialize coordinator mutations across sibling runs, including the final acceptance check."""
    @wraps(method)
    def locked(self, *args, **kwargs):
        root = self.run_dir.parent
        root.mkdir(parents=True, exist_ok=True)
        with (root / ".coordinator.lock").open("a+b") as stream:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            # Closing the file releases the lock, including on process exit.
            return method(self, *args, **kwargs)
    return locked


class Coordinator:
    def __init__(self, run_dir: Path, *, source=None, schema=SCHEMA_VERSION, guidance=GUIDANCE_VERSION):
        self.run_dir = Path(run_dir).resolve()
        self.manifest_path = self.run_dir / "run-manifest.json"
        if source is None:
            source = Path(__file__).resolve().parents[1] / "job_descriptions/portal_2027"
        self.queue = CanonicalQueue(source, self.run_dir.parent)
        self.versions = {**VERSIONS, "schema_version": schema, "guidance_version": guidance}
        if "unknown" in self.versions.values() or not all(self.versions.values()):
            raise ValueError("New runs require known versions")

    @serialized
    def create(self, notices=None, *, limit=None):
        if self.manifest_path.exists():
            raise FileExistsError(self.manifest_path)
        if limit is not None and limit < 1:
            raise ValueError("limit must be positive")
        view = self.queue.snapshot()
        if notices is None:
            notices = [{"filename": name, "sha256": view.eligible[name]}
                       for name in view.eligible]
        rows, names, queued_hashes = [], set(), set()
        for notice in notices:
            name, digest = notice["filename"], notice["sha256"]
            if name in names:
                raise ValueError(f"duplicate notice {name}")
            names.add(name)
            row = {"filename": name, "sha256": digest, "status": "pending", "attempts": []}
            decision = view.disposition(row)
            if decision.get("status") == "already_accepted_elsewhere":
                continue
            if not decision:
                if digest in queued_hashes or (limit is not None and len(queued_hashes) >= limit):
                    continue
                queued_hashes.add(digest)
            rows.append({**row, **decision})
        atomic_json(self.manifest_path, {**self.versions, "created_at": iso(now()), "notices": rows})

    def read(self):
        return read_json(self.manifest_path)

    def _write(self, value):
        stamp = now().strftime("%Y%m%d-%H%M%S%f")
        backup = self.run_dir / f"run-manifest.backup-{stamp}-{uuid4().hex}.json"
        atomic_json(backup, self.read())
        atomic_json(self.manifest_path, value)

    @staticmethod
    def _close(attempt, status, **detail):
        attempt.update(status=status, ended_at=iso(now()), expires_at=None, **detail)

    def _dispose(self, row, decision):
        for attempt in row["attempts"]:
            if attempt["status"] == "leased":
                self._close(attempt, decision["status"])
        row.update(decision)

    def _refresh(self, manifest):
        view = self.queue.snapshot()
        changed = False
        for row in manifest["notices"]:
            if row["status"] != "pending":
                continue
            decision = view.disposition(row)
            if not decision and pins(manifest) != self.versions:
                decision = {"status": "needs_review", "reason": "unknown or incompatible run versions",
                            "observed_versions": pins(manifest)}
            if decision:
                self._dispose(row, decision)
                changed = True
        return changed

    @serialized
    def resume(self):
        manifest = self.read()
        if self._refresh(manifest):
            self._write(manifest)
        return manifest

    @serialized
    def claim(self, worker: str, *, lease_seconds=900):
        manifest = self.read()
        changed = self._refresh(manifest)
        t = now()
        for row in manifest["notices"]:
            if row["status"] != "pending":
                continue
            for attempt in row["attempts"]:
                if attempt["status"] == "leased" and self._expired(attempt, t):
                    self._close(attempt, "expired")
                    changed = True
            if any(a["status"] == "leased" for a in row["attempts"]):
                continue
            number = max((a["attempt"] for a in row["attempts"]), default=0) + 1
            expires = iso(t + timedelta(seconds=lease_seconds))
            row["attempts"].append({"attempt": number, "worker": worker, "status": "leased",
                                    "started_at": iso(t), "expires_at": expires,
                                    "source_hash": row["sha256"], **self.versions})
            self._write(manifest)
            return Lease(row["filename"], number, worker, expires)
        if changed:
            self._write(manifest)
        return None

    @staticmethod
    def _expired(attempt, t):
        return datetime.fromisoformat(attempt["expires_at"].replace("Z", "+00:00")) <= t

    def _attempt(self, manifest, notice, number, worker):
        rows = [row for row in manifest["notices"] if row["filename"] == notice]
        if len(rows) != 1:
            raise ValueError(f"notice cardinality {notice}")
        matches = [a for a in rows[0]["attempts"] if a["attempt"] == number and a["worker"] == worker]
        if len(matches) != 1:
            raise ValueError("unknown attempt")
        return rows[0], matches[0]

    def attempt_dir(self, notice, number):
        return self.run_dir / "attempts" / sha256(notice.encode()).hexdigest() / str(number)

    @serialized
    def reconcile(self, notice, attempt, worker, result, *, validation):
        manifest = self.read()
        row, a = self._attempt(manifest, notice, attempt, worker)
        if a["status"] != "leased" or row["status"] != "pending":
            return False
        if self._refresh(manifest):
            self._write(manifest)
            if row["status"] != "pending":
                return False
        if self._expired(a, now()):
            self._close(a, "expired")
        elif result.get("sha256") != row["sha256"]:
            self._dispose(row, {"status": "needs_review", "reason": "result source hash conflict"})
        elif validation != "passed":
            self._close(a, "failed", validation=validation)
        else:
            folder = self.attempt_dir(notice, attempt)
            try:
                packet_file = folder / "source.json"
                output_file = folder / "analysis.json"
                packet_bytes = packet_file.read_bytes()
                output_bytes = output_file.read_bytes()
                packet = json.loads(packet_bytes)
                output = json.loads(output_bytes)
                if any(pins(record) != self.versions for record in (a, packet, output)):
                    raise ValueError("unknown or incompatible attempt, packet or output versions")
                if any(record.get("sha256") != row["sha256"] for record in (packet, output)):
                    raise ValueError("artifact source hash conflict")
                with tempfile.TemporaryDirectory() as scratch:
                    # Validate exactly the bytes whose versions we checked.
                    (Path(scratch) / "source.json").write_bytes(packet_bytes)
                    (Path(scratch) / "analysis.json").write_bytes(output_bytes)
                    entry = {"filename": notice, "sha256": row["sha256"],
                             "packet": "source.json", "output": "analysis.json"}
                    atomic_json(Path(scratch) / "manifest.json", {"notices": [entry]})
                    validate(Path(scratch), self.queue.source)
            except (OSError, ValueError, TypeError, KeyError, IndexError) as error:
                self._dispose(row, {"status": "needs_review", "reason": str(error)})
            else:
                # The shared coordinator lock spans the final recheck and atomic publish.
                decision = self.queue.snapshot().disposition(row)
                if decision:
                    self._dispose(row, decision)
                elif (not output_file.is_file() or not packet_file.is_file()
                      or output_file.read_bytes() != output_bytes or packet_file.read_bytes() != packet_bytes):
                    self._dispose(row, {"status": "needs_review", "reason": "artifacts changed during validation"})
                elif self._expired(a, now()):
                    self._close(a, "expired")
                else:
                    self._close(a, "accepted", validation="passed")
                    row.update(status="accepted", canonical_attempt=attempt,
                               packet=packet_file.relative_to(self.run_dir).as_posix(),
                               output=output_file.relative_to(self.run_dir).as_posix(),
                               packet_sha256=sha256(packet_bytes).hexdigest(),
                               output_sha256=sha256(output_bytes).hexdigest(), validation_status="passed",
                               review_status="awaiting_human_review", **self.versions)
        self._write(manifest)
        return a["status"] == "accepted"

    @serialized
    def fail_attempt(self, notice: str, attempt: int, worker: str, reason: str):
        """Terminalize an attempt without changing canonical notice status."""
        m=self.read(); rows=[r for r in m["notices"] if r["filename"]==notice]
        if len(rows)!=1: raise ValueError(f"notice cardinality {notice}")
        matches=[a for a in rows[0]["attempts"] if a["attempt"]==attempt and a["worker"]==worker]
        if len(matches)!=1: raise ValueError("unknown attempt")
        a=matches[0]
        if a.get("status") != "leased": return False
        a.update(status="failed",failure_reason=reason,ended_at=iso(now()),expires_at=None)
        self._write(m); return True

    @serialized
    def recover_interrupted(self, worker: str | None = None):
        """Release leased attempts after a worker/process interruption.

        Recovery is idempotent and never changes a canonical notice to accepted.
        """
        m=self.read(); changed=0
        for row in m["notices"]:
            for a in row["attempts"]:
                if a.get("status")=="leased" and (worker is None or a.get("worker")==worker):
                    a.update(status="interrupted",ended_at=iso(now()),expires_at=None,
                             failure_reason="worker interruption recovery")
                    changed+=1
        if changed:self._write(m)
        return changed

    @serialized
    def expire_leases(self):
        m=self.read(); t=now(); changed=0
        for row in m["notices"]:
            for a in row["attempts"]:
                if a.get("status")=="leased" and datetime.fromisoformat(a["expires_at"].replace("Z","+00:00"))<=t:
                    a.update(status="expired",ended_at=iso(t),expires_at=None); changed+=1
        if changed:self._write(m)
        return changed
