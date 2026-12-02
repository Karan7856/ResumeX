"""Sequential worker handoff: prepare, claim one packet, then submit its completed analysis."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from app.placement_documents import read_document
from app.placement_orchestrator import Coordinator
from app.placement_canonical_queue import basename

ROOT = Path(__file__).resolve().parents[1]
WORKER = "sequential-worker-1"


def prepare(coordinator, limit):
    if coordinator.manifest_path.exists():
        return coordinator.resume()
    coordinator.create(limit=limit)
    return coordinator.read()


def claim_packet(coordinator):
    lease = coordinator.claim(WORKER)
    if lease is None:
        return None
    folder = coordinator.attempt_dir(lease.notice, lease.attempt)
    try:
        folder.mkdir(parents=True, exist_ok=False)
        source = coordinator.queue.source
        doc = read_document(source / lease.notice, source)
        row = next(r for r in coordinator.read()["notices"] if r["filename"] == lease.notice)
        if doc.sha256 != row["sha256"]:
            raise ValueError("source changed during packet preparation")
        packet = {"filename": lease.notice, "sha256": doc.sha256, "company": doc.company,
                  "header_titles": doc.header_titles, "lines": doc.text.splitlines(), **coordinator.versions}
        with (folder / "source.json").open("x", encoding="utf8") as stream:
            json.dump(packet, stream, ensure_ascii=False, indent=2)
    except Exception as error:
        coordinator.fail_attempt(lease.notice, lease.attempt, WORKER, str(error))
        raise
    return {**asdict(lease), "source": str(source / lease.notice), "directory": str(folder),
            "expected_output": "analysis.json", "required_versions": coordinator.versions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_name", type=basename)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("--limit", type=int, default=5)
    commands.add_parser("claim")
    submit = commands.add_parser("submit")
    submit.add_argument("filename", type=basename)
    submit.add_argument("attempt", type=int)
    args = parser.parse_args()
    coordinator = Coordinator(ROOT / "outputs/placement_source_first" / args.run_name)
    if args.command == "prepare":
        result = prepare(coordinator, args.limit)
    elif args.command == "claim":
        result = claim_packet(coordinator)
    else:
        row = next(r for r in coordinator.read()["notices"] if r["filename"] == args.filename)
        result = coordinator.reconcile(args.filename, args.attempt, WORKER, {"sha256": row["sha256"]},
                                       validation="passed")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
