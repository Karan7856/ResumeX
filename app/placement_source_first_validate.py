"""Mechanically validate a source-first pilot. This module makes no semantic decisions."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from app.placement_documents import read_document
from app.placement_semantic_validate import canonical

CATEGORIES = set("library framework language database cs cognitive soft engineering other experience eligibility education platform runtime tool portfolio markup unknown".split())


def check(ok, message):
    if not ok:
        raise ValueError(message)


def validate(folder, root):
    totals = defaultdict(int)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    used = set()
    for entry in manifest["notices"]:
        packet = json.loads((folder / entry["packet"]).read_text(encoding="utf8"))
        result = json.loads((folder / entry["output"]).read_text(encoding="utf8"))
        name = entry["filename"]
        check(name not in used and name == Path(name).name, "Duplicate or unsafe source name")
        used.add(name)
        doc = read_document(root / name, root)
        lines = doc.text.splitlines()
        check(packet["lines"] == lines, "Source packet differs from original HTML")
        check(packet["filename"] == result["filename"] == name, "Source filename mismatch")
        check(packet["sha256"] == result["sha256"] == entry["sha256"] == sha256((root/name).read_bytes()).hexdigest(), "Hash mismatch")
        check(result["company"] == packet["company"] == doc.company and doc.company in lines[0], "Company mismatch")
        check(result["portal_header"] == lines[2] and packet["header_titles"] == doc.header_titles, "Portal title mismatch")
        roles = {}
        for role in result["roles"]:
            title, line, first, last = role
            check(title not in roles and title in lines[line-1] and 1 <= first <= last <= len(lines), "Invalid original role")
            roles[title] = first,last
        mappings = result.get("header_title_review", [])
        for mapping in mappings:
            check(mapping["original_header"] == lines[2] and mapping["reason"].strip()
                  and mapping["review_status"] == "needs_clarification"
                  and all(title in roles for title in mapping["body_titles"]),
                  "Invalid reviewed header mapping")
        check(bool(mappings) or all(any(t.replace(" ","").casefold() in n.replace(" ","").casefold()
                                       for n in roles) for t in doc.header_titles),
              "Portal title unaccounted for")
        coverage = []
        boxes = set()
        for a,b,label in result["sections"]:
            check(a<=b and label.strip(), "Missing section disposition")
            coverage.extend(range(a,b+1))
            if label == "Skills Required":
                boxes.update(range(a+1,b+1))
        check(coverage == list(range(1,len(lines)+1)), "Gap or overlap in packet coverage")
        for i,line in enumerate(lines,1):
            if line.strip().rstrip(":").casefold() == "skills required":
                check(any(a == i and label=="Skills Required" for a,b,label in result["sections"]), "Unmapped skills box")
        evidence_lines = set()
        canonical_ids = {}
        alias_ids = {}
        keys = set()
        branches = defaultdict(set)
        for r in result["competencies"]:
            owner = r["role"]
            check(r["attribution"] in {"shared","ambiguous","explicit"} and
                  (owner in roles if r["attribution"]=="explicit" else owner is None), "Role attribution mismatch")
            check((r["strength"] in {"required","preferred","mentioned"} or
                   (r["strength"] is None and r["review_status"] == "needs_clarification"
                    and bool(r.get("review_reason"))))
                  and r["category"] in CATEGORIES, "Invalid strength/category")
            check(r["use"] in {"competency","example"} and (r["use"]!="example" or r["strength"]=="mentioned"), "Invalid example")
            check(r["review_status"] in {"needs_clarification","awaiting_review"}, "Invalid review status")
            check(r["normalized_name"] or r["review_status"]=="needs_clarification","Unidentified skill without review")
            check(r["relationship"] in {"independent","alternative","optional"}, "Invalid relationship")
            group = r["alternative_group"]
            check(bool(group)==bool(r["branch"])==(r["relationship"]=="alternative"), "Incomplete choice")
            if group:
                branches[owner,group,r["strength"]].add(r["branch"])
            refs = r["evidence"]
            check(refs and r["source_wording"] and any(r["source_wording"] in e["quote"] for e in refs),"Missing exact source wording")
            for e in refs:
                n=e["line"]
                check(1 <= n <= len(lines) and e["quote"] == lines[n-1], "Quote mismatch")
                if owner:
                    first,last=roles[owner]
                    in_role=first <= n <= last
                    corroborating_box=(n in boxes and len(roles)==1 and
                                       any(first <= ref["line"] <= last for ref in refs))
                    check(in_role or corroborating_box,"Evidence outside role section")
                evidence_lines.add(n)
            identity=(owner,r["normalized_name"] or r["source_wording"])
            check(canonical_ids.setdefault(r["competency_id"],identity)==identity,"ID collision")
            alias_key = (owner,canonical(identity[1]))
            check(alias_ids.setdefault(alias_key,r["competency_id"]) == r["competency_id"],
                  "Alias was counted under multiple competency IDs")
            key=(r["competency_id"],r["strength"],r["use"],group,r["branch"])
            check(key not in keys,"Duplicate interpretation of one competency")
            keys.add(key)
        check(all(len(b)>=2 for b in branches.values()),"Single-branch choice")
        check(boxes and boxes <= evidence_lines, "Skills box has uninterpreted source lines")
        totals["notices"]+=1
        totals["roles"]+=len(roles)
        totals["observations"]+=len(keys)
        totals["distinct_scoped_competencies"]+=len(canonical_ids)
    return dict(totals)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--source",type=Path,default=Path("job_descriptions/portal_2027"))
    args=parser.parse_args()
    print(validate(args.folder,args.source))

