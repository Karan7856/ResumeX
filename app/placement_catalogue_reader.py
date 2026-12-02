"""Read-only student projection of the pinned Phase F evidence."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
import re
from pathlib import Path
from app.placement_review_store import approval_hold, evidence_id, verify_source
from app.skill_normalizer import get_canonical_skill

ROOT = Path(__file__).resolve().parents[1]
PHASE_F = "outputs/placement_intelligence/phase-f"
LEVEL_1 = "outputs/placement_level1_catalogue/catalogue.jsonl"
STRENGTHS = ("required", "preferred", "mentioned")
ELIGIBILITY = {"education", "experience", "eligibility"}


class CatalogueUnavailable(ValueError):
    pass


def pinned_bytes(path, expected):
    data = path.read_bytes()
    if not expected or sha256(data).hexdigest() != expected:
        raise CatalogueUnavailable("Catalogue checksum mismatch")
    return data


def scoring_status(role_review, required):
    components = []
    for slot in required:
        if slot["human_review_status"] != "human_approved":
            continue
        keys = {("label", get_canonical_skill(option["label"]).casefold())
                for branch in slot["branches"] for option in branch}
        keys.update(("criterion", key) for key in slot.get("criterion_ids", ()))
        overlaps = [group for group in components if keys & group]
        components = [group for group in components if group not in overlaps]
        components.append(keys.union(*overlaps))
    meets_policy = role_review in (None, "human_approved") and len(components) >= 3
    if role_review not in (None, "human_approved"):
        reason = "This role is awaiting human approval."
    elif len(components) < 3:
        reason = "Fewer than three resolved required criteria have human approval."
    else:
        reason = "This role meets the evidence policy. Placement scoring is disabled in this preview."
    return {"enabled": False, "meets_evidence_policy": meets_policy,
            "approved_required_criteria": len(components), "minimum_required_criteria": 3,
            "reason": reason}


def citations(row, notice):
    result = []
    for ref in row["citations"]:
        start, end, quote = ref["start_line"], ref["end_line"], ref["quote"]
        if isinstance(start, int) and isinstance(end, int) and 1 <= start <= end and quote.strip():
            result.append({"notice_id": row["notice_id"], "source_sha256": row["source_sha256"],
                           "source_filename": notice["source_identity"]["filename"],
                           "location_convention": notice["reader"]["location_convention"],
                           "start_line": start, "end_line": end, "quote": quote})
    return result


def choice_hold(group, rows):
    """Check original identifiers in role context before any review overlay."""
    if group is None or (isinstance(group, str) and not group.strip()):
        return "missing_group_id"
    if not isinstance(group, str) or group != group.strip() or not group.isprintable() or not any(c.isalnum() for c in group):
        return "malformed_group_id"
    branches = [r["alternative_branch"] for r in rows]
    if any(b is None or b == "" for b in branches):
        return "missing_branch_id"
    if any(not isinstance(b, str) or not re.fullmatch(r"[\w][\w.+#/ -]*", b)
           or b != b.strip() for b in branches):
        return "malformed_branch_id"
    if len(set(b.casefold() for b in branches)) != len(branches):
        return "duplicate_branch_id"
    if (len(rows) < 2 or any(r["relationship"] != "alternative" for r in rows)
            or len({get_canonical_skill(r["normalized_skill"] or "").casefold() for r in rows}) != len(rows)
            or len({r["strength"] for r in rows}) != 1):
        return "conflicting_choice_definition"
    return None


def bind_choices(rows):
    groups = defaultdict(list)
    for row in rows:
        group = row["alternative_group_id"]
        if group is not None and not isinstance(group, str):
            row["approval_hold"] = "malformed_group_id"
        elif group is not None or row["relationship"] == "alternative" or row["alternative_branch"] is not None:
            groups[group].append(row)
    for group, items in groups.items():
        reason = choice_hold(group, items)
        for row in items:
            row["approval_hold"] = reason
            if not reason:
                row["choice_subjects"] = tuple(item["raw_text"].strip() for item in items)


def evidence_preview(rows, notice):
    groups = defaultdict(list)
    withheld = 0
    for row in rows:
        group = row["alternative_group_id"]
        if group is not None and not isinstance(group, str):
            withheld += 1
            continue
        groups[("group", group) if group else ("single", row["observation_id"])].append(row)
    sections = {strength: [] for strength in STRENGTHS}
    sections["eligibility"] = []
    for (kind, key), items in groups.items():
        if any(row.get("approval_hold") for row in items) or (kind == "group" and choice_hold(key, items)):
            withheld += len(items)
            continue
        first = items[0]
        strength = first["strength"]
        eligibility = first["upstream_category"] in ELIGIBILITY
        branches = defaultdict(list)
        for row in items:
            refs = citations(row, notice)
            if (not refs or row.get("review_decision") in {"rejected", "needs_clarification"}
                    or row["strength"] != strength or strength not in STRENGTHS
                    or row["use"] != "competency" or not row["normalized_skill"]
                    or row["skill_interpretation_status"] != "provisional"
                    or row["role_attribution_confidence"] != "explicit"
                    or (row["upstream_category"] in ELIGIBILITY) != eligibility
                    or (kind != "group" and row["relationship"] == "alternative")):
                break
            branch = row["alternative_branch"] if kind == "group" else None
            branches[branch].append({"label": row["normalized_skill"], "citations": refs,
                                     "observation_id": row["observation_id"]})
            if row.get("approval_revision"):
                branches[branch][-1]["approval_revision"] = row["approval_revision"]
        else:
            distinct_branches = {tuple(sorted(i["label"].casefold() for i in options))
                                 for options in branches.values()}
            if kind != "group" or len(distinct_branches) >= 2:
                # Phase F review status belongs to the notice. Evidence approval
                # requires a separate, explicit per-observation decision.
                approved = all(r.get("evidence_review_status") == "human_approved" for r in items)
                sections["eligibility" if eligibility else strength].append({
                    "id": key, "strength": strength, "relationship": "or" if kind == "group" else "single",
                    "criterion_ids": sorted({r["criterion_id"] for r in items if r.get("criterion_id")}),
                    "branches": list(branches.values()),
                    "human_review_status": "human_approved" if approved else "awaiting_human_review"})
                continue
        withheld += len(items)
    return sections, withheld


def criterion_index(rows):
    """Conservatively connect overlapping labels, OR groups and source lines."""
    groups = []
    for row in rows:
        eid = evidence_id(row)
        keys = {("evidence", eid)}
        if row["use"] == "competency" and row["role_attribution_confidence"] == "explicit":
            if row["normalized_skill"]:
                keys.add(("label", get_canonical_skill(row["normalized_skill"]).casefold()))
            if isinstance(row["alternative_group_id"], str) and row["alternative_group_id"]:
                keys.add(("choice", row["alternative_group_id"]))
            for ref in row["citations"]:
                keys.update(("line", i) for i in range(ref["start_line"], ref["end_line"] + 1))
        overlaps = [group for group in groups if keys & group]
        groups = [group for group in groups if group not in overlaps]
        groups.append(keys.union(*overlaps))
    result = {}
    for group in groups:
        ids = sorted(value for kind, value in group if kind == "evidence")
        criterion = sha256(("placement-criterion-v1:" + ":".join(ids)).encode()).hexdigest()
        result.update({eid: criterion for eid in ids})
    return result


class PlacementCatalogue:
    def __init__(self, root):
        self.source_root = root / "job_descriptions/portal_2027"
        folder = root / PHASE_F
        manifest_bytes = (folder / "build-manifest.json").read_bytes()
        manifest = json.loads(manifest_bytes)
        # The exact manifest pins the inputs and content digests verified below.
        self.publication_id = sha256(manifest_bytes).hexdigest()

        def load(name, key):
            return json.loads(pinned_bytes(folder / name, manifest["outputs"][name]))[key]

        self.families = load("role-families.json", "families")
        members = load("role-family-membership.json", "members")
        observations = load("company-skill-evidence.json", "observations")
        raw = pinned_bytes(root / LEVEL_1, manifest["inputs"][LEVEL_1])
        self.notices = {r["notice_id"]: r for r in map(json.loads, raw.splitlines())}
        family_ids = {f["family_id"] for f in self.families}
        self.roles = {}
        self.observations = defaultdict(list)
        for role in members:
            if role["status"] == "assigned" and role["family_id"] in family_ids:
                if role["role_ref"] in self.roles or not self.same_identity(role, self.notices[role["notice_id"]]):
                    raise CatalogueUnavailable("Inconsistent placement role")
                self.roles[role["role_ref"]] = role
        for row in observations:
            role = self.roles.get(row["role_ref"])
            if role:
                if row["notice_id"] != role["notice_id"] or not self.same_identity(row, self.notices[role["notice_id"]]):
                    raise CatalogueUnavailable("Inconsistent placement evidence")
                self.observations[row["role_ref"]].append(row)
        for rows in self.observations.values():
            bind_choices(rows)
        self.status = manifest["status"]
        self.version = manifest["code_version"]
        self.criteria = {role: criterion_index(rows) for role, rows in self.observations.items()}

    @staticmethod
    def same_identity(row, notice):
        return (row["source_sha256"] == notice["source_identity"]["sha256"]
                and row["company_key"] == notice["company"]["normalized_company_key"])

    def role_summary(self, role):
        notice = self.notices[role["notice_id"]]
        return {"role_id": role["role_ref"], "family_id": role["family_id"],
                "company": notice["company"]["raw"], "original_title": role["original_title"],
                "portal_titles": role["notice_portal_titles"], "human_review_status": role["human_review_status"]}

    def listing(self):
        families = [{"id": family["family_id"], "label": family["label"], "status": self.status,
                     "roles": sorted((self.role_summary(role) for role in self.roles.values()
                                      if role["family_id"] == family["family_id"]),
                                     key=lambda role: (role["company"], role["original_title"], role["role_id"]))}
                    for family in self.families]
        return {"status": self.status, "version": self.version, "families": families}

    def review_hold(self, row, event):
        source = None
        if event and event["decision"] == "approved" and not row.get("approval_hold"):
            try:
                source = verify_source(self.source_root, self.notices[row["notice_id"]], row)
            except (OSError, ValueError):
                return "source_context_unverified"
        return approval_hold(row, event, source)

    def detail(self, role_id, history=()):
        role = self.roles.get(role_id)
        if role is None:
            return None
        notice = self.notices[role["notice_id"]]
        latest = {event["evidence_id"]: event for event in history}
        rows = []
        for original in self.observations[role_id]:
            decision = latest.get(evidence_id(original))
            row = dict(original)
            row["criterion_id"] = self.criteria[role_id][evidence_id(original)]
            row.pop("evidence_review_status", None)
            if decision and decision.get("publication_id") == self.publication_id and decision.get("schema_version") == 2:
                row["review_decision"] = decision["decision"]
                if decision["decision"] == "approved" and not self.review_hold(original, decision):
                    row.update(strength=decision["approved_strength"], evidence_review_status="human_approved",
                               approval_revision=decision.get("revision"))
            rows.append(row)
        sections, withheld = evidence_preview(rows, notice)
        policy = scoring_status(None, sections["required"])
        return {**self.role_summary(role), "status": self.status, "version": self.version,
                "family_label": next(f["label"] for f in self.families if f["family_id"] == role["family_id"]),
                "title_evidence": citations(role, notice), "evidence": sections,
                "publication_id": self.publication_id,
                "stale_review_decisions": sum(event.get("publication_id") != self.publication_id for event in history),
                "coverage": {"extraction": role["extraction_completeness"], "observations": len(rows),
                             "withheld_observations": withheld, "scope": "Quoted role-attributed evidence only.",
                             "complete_requirement_list": False},
                "scoring": policy}


@lru_cache(maxsize=1)
def placement_catalogue():
    return PlacementCatalogue(ROOT)
