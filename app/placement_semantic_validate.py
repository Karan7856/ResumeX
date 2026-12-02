"""Check a semantic-review manifest and its source citations offline.

Run from the project root: python -B -m app.placement_semantic_validate MANIFEST
Visible line numbers refer to the versioned source hash and placement HTML reader.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from app.placement_catalogue import SKILL_ALIASES
from app.placement_documents import read_document


def canonical(name):
    value = " ".join(name.casefold().split())
    return ALIASES.get(value, value)


ALIASES = {alias.casefold(): skill.casefold() for skill, aliases in SKILL_ALIASES.items()
           for alias in aliases + [skill]}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate_notice(record, doc):
    require(record["source_hash"] == doc.sha256 and record["source_filename"] == doc.relative_path,
            "Source fingerprint or filename differs")
    require(record["company"] == doc.company and record["company"] in record["company_evidence"]["quote"],
            "Company differs from the portal")
    lines = doc.text.splitlines()

    def check(ref):
        a, b = ref["start_line"], ref["end_line"]
        require(1 <= a <= b <= len(lines), f"Invalid line range {a}–{b}")
        require(bool(ref["quote"].strip()) and ref["quote"] == "\n".join(lines[a-1:b]),
                f"Missing or mismatched quotation at {a}–{b}")

    check(record["company_evidence"])
    check(record["header_evidence"])
    roles = {}
    for role in record["roles"]:
        title = role["original_title"]
        check(role["title_evidence"])
        require(title and title in role["title_evidence"]["quote"] and title not in roles,
                f"Unverified or repeated title {title}")
        roles[title] = role["body_range"]
        if roles[title]:
            first, last = roles[title]
            require(1 <= first <= last <= len(lines), f"Invalid body range for {title}")
        if variant := role.get("other_source_title"):
            check(variant["evidence"])
            require(variant["title"] in variant["evidence"]["quote"], "Unverified title variant")
        for ref in role["description"] + role["responsibilities"]:
            check(ref)
            require(roles[title] and roles[title][0] <= ref["start_line"] <= ref["end_line"] <= roles[title][1],
                    f"Duty or description outside {title}")
    def title_key(title):
        return re.sub(r"[^a-z0-9+#]","",title.lower().replace("&","and"))
    require({title_key(t) for t in doc.header_titles} <= {title_key(t) for t in roles}, "Missing portal title")

    seen = set()
    groups = Counter()
    for row in record["requirements"]:
        name = row["name"]
        require(bool(name.strip()), "Empty name")
        require(row["strength"] in {"required","preferred","mentioned"}, "Invalid strength")
        require(row["relationship"] in {"alternative","optional","independent"}, "Invalid relationship")
        scope, owner = row["attribution"], row["role"]
        require(scope in {"explicit","shared","ambiguous"}, "Invalid scope")
        require((owner in roles if scope=="explicit" else owner is None), "Invalid role ownership")
        group = row["alternative_group"]
        require(bool(group) == (row["relationship"]=="alternative"), "Invalid alternative group")
        if group:
            groups[(owner,group,row["strength"])] += 1
        key = (owner,scope,canonical(name),row["kind"],row["strength"],group,row["relationship"])
        require(key not in seen, f"Duplicate or alias record {key}")
        seen.add(key)
        require(bool(row["evidence"]), f"Missing evidence for {name}")
        for ref in row["evidence"]:
            check(ref)
            if owner:
                limits = roles[owner]
                require(limits and limits[0] <= ref["start_line"] <= ref["end_line"] <= limits[1],
                        f"Evidence outside {owner}: {name}")
    require(all(count>=2 for count in groups.values()), "Alternative is missing its companion option")


def validate_manifest(path, source):
    manifest = json.loads(path.read_text(encoding="utf8"))
    seen, outputs, counts = set(), set(), Counter()
    for item in manifest["notices"]:
        name = item["source_filename"]
        require(Path(name).name == name and name not in seen,"Duplicate or invalid source filename")
        seen.add(name)
        raw_hash = hashlib.sha256((source/name).read_bytes()).hexdigest()
        require(raw_hash == item["source_hash"], f"Source changed: {name}")
        require(item["notice_id"] == hashlib.sha256(name.encode()).hexdigest(), "Invalid notice ID")
        if item["processing_status"] == "pending":
            require(item["output_filename"] is None and item["validation_status"] == "pending", "Invalid pending item")
            continue
        require(item["processing_status"] == "extracted" and item["validation_status"] == "passed",
                "Unknown extraction or validation status")
        out = (path.parent/item["output_filename"]).resolve()
        require(out.is_relative_to(path.parent.resolve()) and out not in outputs, "Invalid output path")
        outputs.add(out)
        record = json.loads(out.read_text(encoding="utf8"))
        require(record["notice_id"] == item["notice_id"] and
                record["review_status"] == item["review_status"], "Notice identity or review status mismatch")
        validate_notice(record, read_document(source/name, source))
        counts.update(notices=1,roles=len(record["roles"]),requirements=len(record["requirements"]))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    parser.add_argument("--source",type=Path,default=Path("job_descriptions/portal_2027"))
    args=parser.parse_args()
    print(dict(validate_manifest(args.manifest,args.source)))

