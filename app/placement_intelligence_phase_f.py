"""Read-only adaptation of accepted placement evidence into provisional intelligence."""
import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from app.placement_canonical_queue import CanonicalQueue
from app.placement_documents import read_document

STATUS = "provisional_pending_human_review"
SAMPLE = "Selected university placement sample; not representative of the job market."
STRENGTHS = ("required", "preferred", "mentioned")
ALIASES = {"js": "JavaScript", "javascript": "JavaScript", "postgres": "PostgreSQL",
           "postgresql": "PostgreSQL", "reactjs": "React", "react.js": "React",
           "nodejs": "Node.js", "node.js": "Node.js"}
CATEGORY_MAP = {"language": "language", "framework": "framework/library", "library": "framework/library",
                "database": "database", "cs": "CS fundamentals", "soft": "soft skill"}
FAMILIES = {
    "backend": (r"backend|back.end", r"(?:build|develop|implement|design|maintain).*(?:api|backend service|microservice)"),
    "frontend": (r"front.end|frontend", r"(?:build|develop|implement|design).*(?:interface|frontend|front.end|ui component)"),
    "fullstack": (r"full.stack", r"(?:build|develop|maintain|implement).*(?:frontend|backend|web applications|interfaces)"),
    "quality_engineering": (r"qa|quality assurance|testing|in test|qc engineer", r"(?:build|write|develop|execute|maintain|perform|create).*(?:test case|test script|test strategy|automation|manual.*test|regression)"),
    "data_analytics": (r"data anal|analytics", r"(?:build|create|write|analyze|analyse|collect|optimize).*(?:dashboard|reports|sql quer|data|dataset)"),
    "data_engineering": (r"data engin|data migration", r"(?:build|design|develop|maintain|implement|manage).*(?:data pipeline|data ingestion|data migration|data warehouse|etl)"),
    "data_science": (r"data scientist", r"(?:develop|train|evaluate|fine.tune|build).*(?:models|model evaluation)"),
    "applied_ml": (r"machine learning|ai/ml|research intern", r"(?:train|evaluate|fine.tune|implement|develop).*(?:models|algorithms|learning)"),
    "devops": (r"devops|infra management", r"(?:deploy|build|maintain|automate|manage).*(?:ci/cd|kubernetes|infrastructure|provisioning|releases)"),
    "product_design": (r"ui\s*/\s*ux|product design", r"(?:create|conduct|build).*(?:wireframes|usability testing|user research|prototypes)"),
    "technical_sales": (r"sales engineer", r"(?:lead|manage|execute|deliver).*(?:technical discovery|technical presentations|technical proof)"),
    "recruiting_operations": (r"hr intern|recruit", r"(?:coordinate|manage|support).*(?:interview scheduling|recruitment reports|hiring)"),
    "technical_support": (r"software support|product support", r"(?:resolv|troubleshoot|handling).*(?:technical issues|product.related queries|incidents)"),
    "agent_development": (r"ai agent developer|generative ai engineer", r"(?:build|develop|implement).*(?:ai agents|agentic workflow|multi.agent)"),
}
SCHEMA_NOTE = {
    "identity": ["notice_id", "source_filename/filename", "source_hash/sha256", "company", "company_key"],
    "role": ["roles[].original_title/title_evidence/body_range/description/responsibilities",
             "roles[][title,title_line,first,last]", "responsibilities[].role/line/quote"],
    "observation": ["requirements[].name/kind", "competencies[].normalized_name/source_wording/category/competency_id/use",
                    "role", "strength", "attribution", "relationship", "alternative_group", "branch",
                    "evidence[].line/start_line/end_line/quote", "review_status", "review_reason"],
    "review_and_completeness": ["canonical run and selection status", "outcome", "review_status",
                                "review_notes", "header_title_review", "title_variants", "sections",
                                "section_dispositions"],
    "gaps": ["Legacy requirements lack source_wording, observation IDs and alternative branches.",
             "Body line ranges provide locations; they do not certify ownership.",
             "Source-first sections show coverage of packet lines. They do not certify exhaustive strength-specific extraction.",
             "Neither historical schema positively certifies completeness per role and strength.",
             "Slash wording and nested alternatives may be underspecified. Unresolved choices are excluded from standalone counts."],
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf8")


def read(path):
    return json.loads(path.read_bytes())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def context(base):
    out = base / "outputs"
    sources = base / "job_descriptions/portal_2027"
    batches = out / "placement_source_first"
    selection = out / "placement_cohort_selection/selection-manifest-v1.json"
    progress = batches / "phase-e-batch-007/phase-e-progress.json"
    catalogue = out / "placement_level1_catalogue/catalogue.jsonl"
    mapping = catalogue.with_name("company-identity-mapping.json")
    s, p = read(selection), read(progress)
    v = CanonicalQueue(sources, batches).snapshot()
    rows = s["selected"]
    source_id = {r["source_sha256"]: r for r in rows}
    cat = {r["notice_id"]: r for r in map(json.loads, catalogue.read_bytes().splitlines())}
    inputs = {selection, progress, catalogue, mapping, batches.parent / "placement_semantic_review/batch-001/manifest.json",
              *batches.glob("*/manifest.json"), *batches.glob("*/run-manifest.json")}
    require(len(rows) == len(source_id) == len({r["notice_id"] for r in rows}) == 100
            and set(source_id) == set(v.accepted) and len(v.eligible) == 231 and not v.conflicts,
            "Canonical cohort count, identity or conflict mismatch")
    require(len({r["company_key"] for r in rows}) == 97, "Company count mismatch")
    require(digest(catalogue.read_bytes()) == s["catalogue_sha256"]
            and digest(selection.read_bytes()) == p["selection_sha256"]
            and digest(mapping.read_bytes()) == s["company_mapping_sha256"], "Input fingerprint mismatch")
    partial = {r["source_sha256"]: r for r in p["notices"]}
    require(len(partial) == 33 and p["outcomes"] == {"partial": 33}
            and set(partial) == {h for h, r in source_id.items() if r["selection_status"] == "selected_new"}
            and all(r["outcome"] == "partial" for r in partial.values()), "Phase E outcome mismatch")
    docs = []
    for r in rows:
        h, n = r["source_sha256"], r["source_filename"]
        c = cat[r["notice_id"]]
        f = sources / n
        require(c["source_identity"]["filename"] == n and c["source_identity"]["sha256"] == h
                and c["company"]["normalized_company_key"] == r["company_key"]
                and v.eligible[n] == h and digest(f.read_bytes()) == h, f"Source identity mismatch: {n}")
        refs = v.accepted[h]
        require(len(refs) == 1 and refs[0]["filename"] == n, f"Canonical reference mismatch: {n}")
        ref = refs[0]
        mp = Path(ref["manifest"])
        ap = mp.parent / ref["output"]
        a = read(ap)
        review = (partial.get(h) or r)["human_review_status"]
        require(review == "awaiting_human_review" and a.get("notice_id", r["notice_id"]) == r["notice_id"]
                and a["company"] == r["company_raw"], f"Review, notice ID or company mismatch: {n}")
        require(h not in partial or (a.get("outcome") == "partial" and
                (base / partial[h]["analysis"]).resolve() == ap.resolve()), f"Phase E artifact mismatch: {n}")
        inputs.update({f, ap, mp})
        historical = r["canonical_records"]
        for old in historical:
            on_disk = base / old["analysis"]
            require(digest(on_disk.read_bytes()) == old["analysis_sha256"], f"Historical hash mismatch: {n}")
        docs.append((r, a, read_document(f, sources).text.splitlines(), review))
    return docs, inputs


def quote(lines, start, end):
    require(1 <= start <= end <= len(lines), "Source locator out of bounds")
    return {"start_line": start, "end_line": end, "quote": "\n".join(lines[start - 1:end])}


def evidence(lines, refs):
    result = []
    for ref in refs:
        a = ref.get("line", ref.get("start_line"))
        b = ref.get("line", ref.get("end_line"))
        actual = quote(lines, a, b)
        require(actual["quote"] == ref["quote"], f"Source quotation mismatch at {a}:{b}")
        result.append(actual)
    require(bool(result), "Missing source quotation")
    return result


def classify(title, duties):
    matches = {}
    for family, (titles, work) in FAMILIES.items():
        if re.search(titles, title, re.I):
            matches.update({family: item for item in duties if re.search(work, item["quote"], re.I)})
    if len(matches) == 1:
        family, item = next(iter(matches.items()))
        return "assigned", family, item
    return ("held_for_review" if matches or any(re.search(p, title, re.I) for p, _ in FAMILIES.values())
            else "unclassified"), None, None


def ratio(n, d):
    require(0 <= n <= d, "Numerator outside eligible companies")
    if d < 3:
        return {"status": "insufficient_evidence", "reason": "Fewer than three verified eligible companies",
                "numerator": n, "denominator": d, "percentage": None, "common": None}
    return {"status": "measured", "numerator": n, "denominator": d,
            "percentage": round(100 * n / d, 1), "common": 2 * n > d}


def company_counts(observations):
    counts = defaultdict(set)
    for item in observations:
        if item["countable_standalone"]:
            counts[item["normalized_skill"], item["strength"]].add(item["company_key"])
    return counts


def normalized(raw):
    if not raw or re.fullmatch(r"(?:good |strong |general )?(?:technical |soft )?skills\.?", raw, re.I):
        return None
    return ALIASES.get(raw.casefold(), raw)


def output(docs):
    members, observations, review = [], [], []
    families, candidates = defaultdict(list), defaultdict(list)
    role_index = {}

    def flag(kind, severity, item, question):
        refs = {key: item.get(key) for key in ("notice_id", "source_sha256", "role_ref", "observation_id", "citations")}
        review.append({"type": kind, "severity": severity, "record_ref": refs, "question": question})

    for r, a, lines, review_status in docs:
        nid = r["notice_id"]
        common = {"notice_id": nid, "source_sha256": r["source_sha256"], "company_key": r["company_key"],
                  "canonical_acceptance": "accepted", "extraction_completeness": a.get("outcome", "historical_extent_unknown"),
                  "human_review_status": review_status}
        end = max((i for i, line in enumerate(lines, 1) if line.strip().rstrip(":").casefold() == "skills required"), default=len(lines))
        for pos, role in enumerate(a["roles"], 1):
            if isinstance(role, dict):
                title = role["original_title"]
                first, last = role["body_range"] if role.get("body_range") else (1, 0)
                header = evidence(lines, [role["title_evidence"]])[0]
            else:
                title, title_line, first, last = role
                header = quote(lines, title_line, title_line)
            require(title in header["quote"], f"Role title mismatch: {nid} {title}")
            stop = min(last, end - 1)
            # Only examine action statements before qualification/skill sections.
            duties = []
            for i in range(max(17, first), stop + 1):
                line = lines[i - 1]
                if re.match(r"\s*(?:must.have|what we(?:'re| are) looking for|required skills|qualifications|nice to have|requirements)\b", line, re.I):
                    break
                if line.startswith(("**", "•", "- ")) and len(line) >= 30:
                    duties.append(quote(lines, i, i))
            status, family, cited = classify(title, duties)
            item = {**common, "role_ref": f"{nid}:role:{pos}", "original_title": title,
                    "notice_portal_titles": r["portal_titles"],
                    "original_portal_header": r["portal_header"],
                    "observation_id": f"{nid}:title:{pos}", "citations": [header] + ([cited] if cited else []),
                    "status": status, "family_id": family, "role_attribution_confidence": status,
                    "skill_interpretation_status": "pending_human_review",
                    "rationale": (f"Role heading and cited work support {family.replace('_', ' ')} duties."
                                  if family else "Role evidence did not uniquely meet a conservative duty-based family rule."),
                    "usable_strengths": []}
            members.append(item)
            require((nid, title) not in role_index, f"Duplicate role title within notice: {nid}")
            role_index[nid, title] = item
            if family:
                families[family].append(item)
            else:
                for candidate, (pattern, _) in FAMILIES.items():
                    if re.search(pattern, title, re.I):
                        candidates[candidate].append(item["role_ref"])
                flag("questionable family assignment", "medium", item, "Which family, if any, is supported by the role duties?")
        representative = {**common, "observation_id": f"{nid}:header", "citations": [quote(lines, 3, 3)]}
        if a.get("header_title_review") or a.get("title_variants"):
            flag("role/title mismatch", "medium", representative, "Which portal titles map to the preserved body roles?")
        external = [quote(lines, i, i) for i, text in enumerate(lines, 1)
                    if re.search(r"refer.{0,40}attach|truncat(?:ed|ion)", text, re.I)]
        if external or "truncated" in str(a.get("review_notes", "")).casefold():
            flag("external or truncated material", "high", {**representative, "citations": external or representative["citations"]},
                 "Can the missing material be recovered and assigned to the correct role?")
        if r["company_raw"] in {"OPTIMOSHELL GLOBAL PRIVATE LIMITED(OMAK SOLUTIONS)",
                                "BEYOBO (ENSOLOGIC COMMERCE PVT. LTD.)", "MYRIDIUS (AETHEREUS)"}:
            flag("uncertain company identity", "medium", representative, "Does the brand/legal name identify one company?")
        for i, row in enumerate(a.get("competencies", a.get("requirements", [])), 1):
            refs = evidence(lines, row["evidence"])
            owner = role_index.get((nid, row.get("role"))) if row.get("attribution") == "explicit" else None
            raw = row.get("source_wording")
            label = row.get("normalized_name", row.get("name"))
            name = normalized(label)
            strength = row.get("strength") or "unresolved"
            group = row.get("alternative_group")
            # An independent record containing an unparsed disjunction is held out.
            choice_uncertain = not group and bool(re.search(r"\bor\b|\w\s*/\s*\w", raw or label or "", re.I))
            uncertain = (row.get("review_status") == "needs_clarification" or strength == "unresolved" or choice_uncertain)
            item = {**common, "observation_id": f"{nid}:observation:{i}", "role_ref": owner["role_ref"] if owner else None,
                    "original_role": row.get("role"), "citations": refs, "raw_text": raw or refs[0]["quote"],
                    "normalized_skill": name,
                    "category": CATEGORY_MAP.get(row.get("category"), "other defensible competency") if name else None,
                    "upstream_category": row.get("category") or row.get("kind"),
                    "strength": strength, "alternative_group_id": f"{nid}:{row.get('role')}:{group}" if group else None,
                    "alternative_branch": row.get("branch"), "relationship": row.get("relationship"),
                    "role_attribution_confidence": row.get("attribution", "unresolved"),
                    "skill_interpretation_status": "unnormalized" if not name else ("unresolved" if uncertain else "provisional"),
                    "use": row.get("use", "competency"),
                    "countable_standalone": bool(owner and name and not uncertain and not group
                                                 and row.get("relationship") != "alternative"
                                                 and row.get("use") != "example" and strength in STRENGTHS)}
            observations.append(item)
            if row.get("attribution") == "ambiguous" or (row.get("attribution") == "explicit" and not owner):
                flag("ambiguous role ownership", "high", item, "Which role or shared section owns this observation?")
            if strength == "unresolved":
                flag("unresolved skill strength", "medium", item, "Does the wording establish a requirement strength?")
            if choice_uncertain:
                flag("ambiguous technology", "medium", item, "Is this wording a choice, one combined stack, or independent competencies?")
            if not name:
                flag("unnormalized skill wording", "medium", item, "Can the source wording identify a defensible competency?")
    return members, observations, review, families, candidates


def alternative_counts(observations):
    slots = defaultdict(list)
    for item in observations:
        if item["alternative_group_id"] and item["normalized_skill"]:
            slots[item["alternative_group_id"], item["strength"]].append(item)
    groups, appearances = defaultdict(list), defaultdict(list)
    for (_, strength), items in slots.items():
        skills = tuple(sorted({i["normalized_skill"] for i in items}))
        if (len(skills) < 2 or strength not in STRENGTHS or any(
                i["use"] == "example" or not i["role_ref"] or i["skill_interpretation_status"] != "provisional"
                for i in items)):
            continue
        groups[skills, strength].extend(items)
        for skill in skills:
            appearances[skill, strength].extend(i for i in items if i["normalized_skill"] == skill)
    return groups, appearances


def references(items):
    return [{k: row.get(k) for k in ("notice_id", "source_sha256", "role_ref", "observation_id",
                                     "company_key", "citations")} for row in items]


def family_comparison(roles, strength, positives):
    eligible = {r["company_key"] for r in roles if r["status"] == "assigned"
                and r["extraction_completeness"] != "partial" and strength in r["usable_strengths"]}
    if not eligible:
        return {"status": "insufficient_evidence", "reason": "No verified role-specific completeness for this strength.",
                "numerator": None, "denominator": None, "verified_eligible_companies": 0,
                "percentage": None, "common": None}
    return {**ratio(len(set(positives) & eligible), len(eligible)), "eligible_company_keys": sorted(eligible)}


def reports(docs, protected_unchanged):
    members, observations, review, families, disputed = output(docs)
    counts = company_counts(observations)
    groups, appearances = alternative_counts(observations)
    frequencies = []
    for (skill, strength), companies in sorted(counts.items()):
        items = [i for i in observations if i["countable_standalone"] and
                 (i["normalized_skill"], i["strength"]) == (skill, strength)]
        frequencies.append({"skill": skill, "strength": strength, "distinct_companies": len(companies),
                            "company_keys": sorted(companies), "evidence": references(items)})

    def alt_rows(index, key):
        return [{key: label, "strength": strength,
                 "distinct_companies": len({i["company_key"] for i in items}),
                 "evidence": references(items)} for (label, strength), items in sorted(index.items())]

    family_rows, trends = [], []
    for family, roles in sorted(families.items()):
        family_rows.append({"family_id": family, "label": family.replace("_", " ").title(),
                            "rationale": "Role headings and cited, role-scoped work support the same job function.",
                            "original_titles": sorted({r["original_title"] for r in roles}),
                            "member_count": len(roles), "members": references(roles),
                            "disputed_members": sorted(disputed[family])})
        for strength in STRENGTHS:
            # A line disposition is insufficient to declare that a partial or
            # historically uncertified extraction covers a strength in full.
            trends.append({"family_id": family, "strength": strength,
                           **family_comparison(roles, strength, ()), "roles": references(roles)})
    companies = []
    by_company = defaultdict(list)
    for item in observations:
        by_company[item["company_key"]].append(item)
    for key in sorted({r["company_key"] for r, *_ in docs}):
        items = by_company[key]
        roles = [r for r in members if r["company_key"] == key]
        companies.append({"company_key": key, "roles": [{"original_title": r["original_title"],
                           "family_id": r["family_id"], **references([r])[0]} for r in roles],
                          "skills_by_strength": {s: sorted({r["normalized_skill"] for r in items
                                                 if r["countable_standalone"] and r["strength"] == s})
                                                 for s in STRENGTHS},
                          "completeness_caveat": "Evidence is incomplete or historical completeness is uncertified.",
                          "evidence": references(items)})
    pairs = ("OPTIMOSHELL / OMAK SOLUTIONS", "BEYOBO / ENSOLOGIC COMMERCE", "MYRIDIUS / AETHEREUS")
    summary = {"role_statuses": dict(Counter(r["status"] for r in members)),
               "families": len(family_rows), "observations": len(observations),
               "normalized_distinct_labels": len({i["normalized_skill"] for i in observations if i["normalized_skill"]}),
               "unnormalized_observations": sum(not i["normalized_skill"] for i in observations),
               "by_strength": {s: {"observations": sum(i["strength"] == s for i in observations),
                                    "companies_with_observations": len({i["company_key"] for i in observations if i["strength"] == s}),
                                    "companies_countable_standalone": len({i["company_key"] for i in observations
                                                                          if i["strength"] == s and i["countable_standalone"]})}
                               for s in (*STRENGTHS, "unresolved")},
               "reliable_family_strength_comparisons": 0, "insufficient_comparisons": len(trends),
               "review_by_type": dict(Counter(i["type"] for i in review)),
               "review_by_severity": dict(Counter(i["severity"] for i in review))}
    require(len({i["role_ref"] for i in members}) == len(members), "Duplicate role membership")
    require(len({i["observation_id"] for i in observations}) == len(observations), "Duplicate observation")
    require(not any(i["countable_standalone"] and i["alternative_group_id"] for i in observations),
            "Alternative leaked into standalone counts")
    return {
        "role-families": {"families": family_rows},
        "role-family-membership": {"members": members},
        "company-skill-evidence": {"observations": observations},
        "skill-frequency-report": {"counting_note": "Counts reflect attributable positive evidence and upstream interpretations; denominators and semantic approval are not implied.",
                                   "standalone": frequencies, "alternative_groups": alt_rows(groups, "skills"),
                                   "appears_as_alternative": alt_rows(appearances, "skill")},
        "role-trends-report": {"comparisons": trends, "sensitivity": [
            {"identity_pair": p, "note": "Kept unmerged. A hypothetical merge changes no reportable common-skill result because no comparison has a verified denominator."}
            for p in pairs]},
        "company-trends-report": {"companies": companies},
        "human-review-queue": {"items": review},
        "validation-report": {"summary": summary, "schema_inspection": SCHEMA_NOTE,
                              "checks": {"canonical_reconciliation": {"status": "pass", "accepted": 100, "pending": 131,
                                                                       "conflicts": 0, "company_keys": 97},
                                         "distinct_role_membership": {"status": "pass", "rows": len(members)},
                                         "source_quotations": {"status": "pass", "observations": len(observations)},
                                         "alternative_slot_isolation": {"status": "pass", "slots": len(groups)},
                                         "protected_files_unchanged": {"status": "pass" if protected_unchanged else "pending"}}},
    }


def fingerprints(paths):
    return {p.resolve().as_posix(): digest(p.read_bytes()) for p in sorted(paths) if p.is_file()}


def build(base):
    base = Path(base).resolve()
    docs, inputs = context(base)
    out = base / "outputs/placement_intelligence/phase-f"
    roots = [base / p for p in ("job_descriptions/portal_2027", "outputs/placement_level1_catalogue",
                                 "outputs/placement_source_first", "outputs/placement_semantic_review",
                                 "outputs/placement_cohort_selection", "outputs/placement_phase1", "frontend")]
    reference = base.parent / "ResumeX/week1/day5"
    roots.append(reference)
    protected = inputs | set((base / "app").glob("*resume*.py"))
    for root in roots:
        protected.update(p for p in root.rglob("*") if p.is_file() and not
                         set(p.relative_to(root).parts) & {".git", ".venv", "node_modules", "__pycache__"}
                         and not p.name.startswith(".env"))
    before = fingerprints(protected)
    docs_again, inputs_again = context(base)
    require(inputs == inputs_again, "Input paths changed across builds")
    first = reports(docs, True)
    second = reports(docs_again, True)
    for result in (first, second):
        result["validation-report"]["checks"]["determinism"] = {"status": "pass", "builds": 2}
    wrap = lambda value: encode({"status": STATUS, "sample_note": SAMPLE, **value})
    payload = {name + ".json": wrap(value) for name, value in first.items()}
    require(payload == {name + ".json": wrap(value) for name, value in second.items()},
            "Derived outputs are nondeterministic")
    require(before == fingerprints(protected), "Protected file content changed during build")
    out.mkdir(parents=True, exist_ok=True)
    for name, data in payload.items():
        (out / name).write_bytes(data)
    require(before == fingerprints(protected), "Protected file content changed during publication")
    manifest = {"code_version": "placement-intelligence-phase-f-1", "code_sha256": digest(Path(__file__).read_bytes()),
                "inputs": {p.relative_to(base).as_posix(): before[p.resolve().as_posix()] for p in sorted(inputs)},
                "outputs": {name: digest(data) for name, data in sorted(payload.items())},
                "determinism": "two independent in-memory builds produced byte-identical derived reports",
                "protected_files_verified": len(before), "protected_exclusions": "Dependency environments, caches and .env files",
                "build_metadata": {"built_at_utc": datetime.now(timezone.utc).isoformat()}}
    (out / "build-manifest.json").write_bytes(wrap(manifest))
    require(all(digest((out / n).read_bytes()) == h for n, h in manifest["outputs"].items()), "Output fingerprint mismatch")
    return first["validation-report"]["summary"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path.cwd())
    print(json.dumps(build(parser.parse_args().base), indent=2, ensure_ascii=False))
