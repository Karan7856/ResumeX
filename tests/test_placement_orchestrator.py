"""Synthetic histories and HTML only. Run with python -B -m unittest tests.test_placement_orchestrator."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.placement_canonical_queue import VERSIONS, pins, read_json
from app.placement_orchestrator import Coordinator, atomic_json
from app.run_sequential_pilot import WORKER, claim_packet, prepare

NAMES = [
    "BffxfOPThDNus0iJVfTRAg==.htm", "C8cChcH_GjWVNo6auOxT Q==.htm", "Cb8Un1x2DiBpmMS1EhmOtg==.htm",
    "cOi3snAZM1E__C8KSRlv3Q==.htm", "cOqcJieQ138TkyuQFycDCQ==.htm", "d.htm", "e.htm", "f.htm",
]


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "html"
        self.source.mkdir()
        self.batches = self.root / "placement_source_first"
        self.inventory = self.root / "placement_semantic_review/batch-001/manifest.json"
        self.rows = []
        for i, name in enumerate(NAMES):
            html = (f"<html><head><title>ON CAMPUS Drive - EXAMPLE{i}</title></head><body>"
                    f"<p>ON CAMPUS Drive</p><h1>EXAMPLE{i}-Engineer</h1>"
                    "<p>Skills Required:</p><p>Communication</p></body></html>")
            raw = html.encode()
            (self.source / name).write_bytes(raw)
            self.rows.append({"filename": name, "sha256": hashlib.sha256(raw).hexdigest()})
        self.legacy = [{"source_filename": r["filename"], "source_hash": r["sha256"],
                        "processing_status": "pending"} for r in self.rows]
        atomic_json(self.inventory, {"notices": self.legacy})
        atomic_json(self.batches / "batch-006/manifest.json",
                    {"notices": [], "resume": {"pending_sources": self.rows[:5]}})
        self.c = self.coordinator("run")

    def coordinator(self, name):
        return Coordinator(self.batches / name, source=self.source)

    def batch7(self, rows=None):
        folder = self.batches / "batch-007"
        entries = []
        for i, row in enumerate(self.rows[:3] if rows is None else rows):
            output = f"{i}-analysis.json"
            atomic_json(folder / output, dict(row))
            entries.append({**row, "processing_status": "extracted", "validation_status": "passed",
                            "output": output})
        atomic_json(folder / "manifest.json", {"notices": entries})

    def result(self, c, lease):
        folder = Path(lease["directory"])
        packet = read_json(folder / "source.json")
        lines = packet["lines"]
        title = next(i for i, s in enumerate(lines, 1) if "-Engineer" in s)
        box = lines.index("Skills Required:") + 1
        end = len(lines)
        result = {**VERSIONS, "filename": packet["filename"], "sha256": packet["sha256"],
                  "company": packet["company"], "portal_header": lines[2],
                  "roles": [["Engineer", title, title, end]],
                  "sections": [[1, box-1, "Header"], [box, end, "Skills Required"]],
                  "competencies": [{"role": "Engineer", "attribution": "explicit", "normalized_name": "Communication",
                                    "source_wording": "Communication", "category": "soft", "strength": "required",
                                    "use": "competency", "relationship": "independent", "alternative_group": None,
                                    "branch": None, "review_status": "awaiting_review", "competency_id": "communication",
                                    "evidence": [{"line": end, "quote": lines[-1]}]}]}
        atomic_json(folder / "analysis.json", result)
        return result

    def submit(self, c, lease, result):
        return c.reconcile(lease["notice"], lease["attempt"], WORKER, result, validation="passed")

    def test_filter_before_limit(self):
        self.batch7()
        rows = prepare(self.c, 5)["notices"]
        self.assertEqual([r["filename"] for r in rows], NAMES[3:8])
        self.assertEqual(pins(self.c.read()), VERSIONS)

    def test_stale_resume_and_idempotence(self):
        prepare(self.c, 5)
        lease = self.c.claim("w")
        self.batch7()
        m = self.c.resume()
        for row in m["notices"][:3]:
            self.assertEqual(row["status"], "already_accepted_elsewhere")
            ref, = row["canonical_records"]
            self.assertEqual(set(ref["versions"].values()), {"unknown"})
            self.assertTrue(Path(ref["manifest"]).exists())
        attempt, = m["notices"][0]["attempts"]
        self.assertEqual((attempt["attempt"], attempt["worker"], attempt["status"]),
                         (lease.attempt, "w", "already_accepted_elsewhere"))
        self.assertEqual(attempt["source_hash"], self.rows[0]["sha256"])
        files = set(self.c.run_dir.iterdir())
        self.assertEqual(self.c.resume(), m)
        self.assertEqual(set(self.c.run_dir.iterdir()), files)
        self.assertEqual(self.c.claim("w").notice, NAMES[3])

    def test_fresh_claim_without_resume(self):
        prepare(self.c, 5)
        self.batch7()
        self.assertEqual(self.c.claim("w").notice, NAMES[3])

    def test_competing_runs_and_duplicate_reconciliation(self):
        other = self.coordinator("other")
        for c in (self.c, other):
            prepare(c, 1)
        leases = [claim_packet(c) for c in (self.c, other)]
        outputs = [self.result(c, l) for c, l in zip((self.c, other), leases)]
        self.assertTrue(self.submit(other, leases[1], outputs[1]))
        accepted = other.read()
        self.assertFalse(self.submit(other, leases[1], outputs[1]))
        self.assertEqual(other.read(), accepted)
        self.assertFalse(self.submit(self.c, leases[0], outputs[0]))
        row = self.c.read()["notices"][0]
        self.assertEqual(row["status"], "already_accepted_elsewhere")
        self.assertEqual(row["canonical_records"][0]["manifest"], str(other.manifest_path))
        self.assertEqual(row["canonical_records"][0]["versions"], VERSIONS)
        self.assertTrue((Path(leases[0]["directory"]) / "analysis.json").exists())

    def test_legacy_run_unknown_versions(self):
        self.c.create(self.rows[:5])
        old = self.c.read()
        del old["taxonomy_version"]
        atomic_json(self.c.manifest_path, old)
        self.batch7()
        self.assertIsNone(self.c.claim("w"))
        self.assertEqual(self.c.read()["notices"][3]["observed_versions"]["taxonomy_version"], "unknown")

    def test_source_changed_after_claim(self):
        prepare(self.c, 1)
        lease = claim_packet(self.c)
        result = self.result(self.c, lease)
        (self.source / NAMES[0]).write_bytes(b"changed")
        self.assertFalse(self.submit(self.c, lease, result))
        self.assertEqual(self.c.read()["notices"][0]["status"], "needs_review")

    def test_historical_hash_conflict(self):
        self.batch7([{**self.rows[0], "sha256": "0"*64}])
        rows = prepare(self.c, 1)["notices"]
        self.assertEqual([r["status"] for r in rows], ["needs_review", "pending"])
        self.assertEqual(self.c.claim("w").notice, NAMES[1])

    def test_version_mismatch_and_missing_fields(self):
        for index, key in enumerate(VERSIONS):
            with self.subTest(key=key):
                c = self.coordinator(f"run-{index}")
                prepare(c, 1)
                lease = claim_packet(c)
                result = self.result(c, lease)
                if index % 2:
                    result[key] = "incompatible"
                else:
                    del result[key]
                atomic_json(Path(lease["directory"]) / "analysis.json", result)
                self.assertFalse(self.submit(c, lease, result))
                self.assertEqual(c.read()["notices"][0]["status"], "needs_review")

    def test_expired_lease_can_be_reassigned(self):
        prepare(self.c, 1)
        self.c.claim("w1", lease_seconds=-1)
        self.assertEqual(self.c.expire_leases(), 1)
        self.assertEqual(self.c.claim("w2").attempt, 2)
        self.assertFalse(self.c.reconcile(NAMES[0], 1, "w1", {}, validation="passed"))

    def test_interruption_recovery_is_idempotent_and_retriable(self):
        prepare(self.c, 1)
        self.c.claim("w")
        self.assertIsNone(self.c.claim("other"))
        self.assertEqual(self.c.recover_interrupted("w"), 1)
        self.assertEqual(self.c.recover_interrupted("w"), 0)
        self.assertEqual(self.c.claim("w").attempt, 2)
        self.assertEqual(self.c.read()["notices"][0]["status"], "pending")

    def test_terminal_failure_clears_lease(self):
        prepare(self.c, 1)
        lease = claim_packet(self.c)
        self.result(self.c, lease)
        self.assertTrue(self.c.fail_attempt(NAMES[0], lease["attempt"], WORKER, "interrupted after packet"))
        row = self.c.read()["notices"][0]
        self.assertEqual(row["attempts"][0]["status"], "failed")
        self.assertIsNone(row["attempts"][0]["expires_at"])
        self.assertTrue((Path(lease["directory"]) / "source.json").exists())
        self.assertTrue((Path(lease["directory"]) / "analysis.json").exists())

    def test_duplicate_input_rejected(self):
        with self.assertRaises(ValueError):
            self.c.create([self.rows[0], self.rows[0]])

    def test_backup_and_atomic_write_failure(self):
        before = prepare(self.c, 1)
        self.c.claim("w")
        backup, = self.c.run_dir.glob("run-manifest.backup-*.json")
        self.assertEqual(read_json(backup), before)
        leased = self.c.manifest_path.read_bytes()
        import os
        replace = os.replace
        def fail_manifest(src, dest):
            if dest == self.c.manifest_path:
                raise OSError("synthetic failure")
            replace(src, dest)
        with patch("app.placement_orchestrator.os.replace", side_effect=fail_manifest):
            with self.assertRaises(OSError):
                self.c.recover_interrupted("w")
        self.assertEqual(self.c.manifest_path.read_bytes(), leased)
