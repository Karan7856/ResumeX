"""Versioned candidate facts and replaceable, local extraction boundary."""
import re
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.contextual_evidence import NEGATIVE
from app.learning_assessment import LIST_OR_EXPOSURE, PROJECT_DOMAINS, TRANSFER_EXCLUSIONS
from app.resume_source import (
    ACTIVITY_VERBS, BULLET_START, CONTINUATION_END, SourceBlock, TECHNOLOGIES, normalize,
    stack_continuation_line, stack_text,
)
from app.competency_requirements import action_view


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EvidenceRef(Contract):
    block_id: str = Field(pattern=r"^b[1-9]\d*$")
    excerpt: str = Field(min_length=1, max_length=600)


class Activity(Contract):
    state: Literal["implemented", "planned", "negated", "uncertain"]
    evidence: EvidenceRef


class MentionedTechnology(Contract):
    name: str = Field(min_length=1, max_length=80)
    evidence: EvidenceRef


class TechnologyAssociation(MentionedTechnology):
    activity: EvidenceRef
    relationship: Literal["inline", "project_stack", "uncertain"]


class ExperienceEntry(Contract):
    source: EvidenceRef
    activities: tuple[Activity, ...] = Field(default=(), max_length=40)
    technologies: tuple[TechnologyAssociation, ...] = Field(default=(), max_length=60)
    demonstrated_capabilities: tuple[EvidenceRef, ...] = Field(default=(), max_length=40)


class DomainExperience(Contract):
    name: str = Field(min_length=1, max_length=80)
    activity: EvidenceRef


class CandidateProfile(Contract):
    schema_version: Literal["candidate-profile/v1"] = "candidate-profile/v1"
    projects: tuple[ExperienceEntry, ...] = Field(default=(), max_length=40)
    work_experience: tuple[ExperienceEntry, ...] = Field(default=(), max_length=40)
    training: tuple[ExperienceEntry, ...] = Field(default=(), max_length=40)
    certifications: tuple[EvidenceRef, ...] = Field(default=(), max_length=30)
    mentioned_technologies: tuple[MentionedTechnology, ...] = Field(default=(), max_length=120)
    uncertain_associations: tuple[TechnologyAssociation, ...] = Field(default=(), max_length=60)
    domains: tuple[DomainExperience, ...] = Field(default=(), max_length=30)


class CandidateExtractor(Protocol):
    def __call__(self, blocks: tuple[SourceBlock, ...]) -> CandidateProfile: ...


BULLET = r"(?:[•●▪*?–\-\uf0b7]\s*)?"
ACTION = re.compile(rf"^{BULLET}(?:I\s+)?(?:{ACTIVITY_VERBS})\s+\w", re.I)
COLLABORATIVE_BUILD = re.compile(
    rf"^{BULLET}(?:I\s+)?collaborated with [^.;]{{1,50}}\bto (?:build|develop|implement)\s+"
    r"[^.;]{1,100}\b(?:system|service|pipeline|application|API|tool)\b", re.I,
)
MODAL = re.compile(r"\b(?:could|would|might|may|will|can|should)\b", re.I)
MODAL_CLAUSE = re.compile(
    rf"(?=(\b(?:and|but|or|then|so(?: that)?|that|which)\s+"
    rf"(?:[\w'-]+\s+){{0,3}}{MODAL.pattern}))", re.I,
)
PLANNED_OR_NEGATED = re.compile(
    r"\b(?:hope to|plan(?:ned|ning)? to|intend\w* to|proposed|never|"
    r"did not|didn.t|not yet|without using|to be implemented|"
    r"no (?:experience|knowledge)|not familiar)\b", re.I,
)
PLANNED_ENTRY = re.compile(r"\((?:planned|proposed|not started)\)", re.I)
EXPLICIT_PLAN = re.compile(rf"^{BULLET}(?:I\s+)?(?:plan(?:ned)? to|intend to|will)\b", re.I)
EXPLICIT_NEGATION = re.compile(rf"^{BULLET}(?:I\s+)?(?:never|did not|didn.t)\b", re.I)
INVENTORY = re.compile(r"^(?:languages?|frameworks?|software|tools|tech(?:nology)? stack)\s*:", re.I)
INSTRUCTION = re.compile(r"\b(?:ignore|disregard|override)\b.{0,60}\b(?:instructions?|system prompt|rules)\b", re.I)
WRAPPED_ACTION = re.compile(rf"^[\w][^.!?;]{{0,55}}?\b(?:and|then|also)\s+((?:{ACTIVITY_VERBS})\s+\w.*)$", re.I)


def completed_assertion(text):
    """Keep a completed predicate and exclude its subordinate modal claim."""
    if any(pattern.search(text) for pattern in (
            NEGATIVE, TRANSFER_EXCLUSIONS, PLANNED_OR_NEGATED, INVENTORY, INSTRUCTION)):
        return ""
    modal = MODAL.search(text)
    if modal:
        clauses = [match for match in MODAL_CLAUSE.finditer(text) if match.end(1) == modal.end()]
        clause = clauses[-1] if clauses else None
        if not clause:
            return ""
        text = re.sub(r"\bso\s*$", "", text[:clause.start()], flags=re.I).rstrip(" ,;:")
    return text if (ACTION.search(text) or COLLABORATIVE_BUILD.search(action_view(text))) and not LIST_OR_EXPOSURE.search(text) else ""


def practical(text):
    return bool(completed_assertion(text))


def _tool_pattern(name):
    return TECHNOLOGIES.get(name) or re.compile(rf"(?<!\w){re.escape(normalize(name))}(?!\w)", re.I)


SQL_USE = re.compile(r"\b(?:using|with|in) SQL\b|\bSQL (?:queries?|joins?|statements?|parser)\b"
                     r"|\bSQL.to.relational.algebra\b", re.I)


def _inline_activity(text, tool, name):
    assertions = re.split(r"(?<=[.!?])\s+|;|\b(?:but|however)\b", normalize(text))
    return any(tool.search(completed) and (name.casefold() != "sql" or SQL_USE.search(completed))
               for clause in assertions if (completed := completed_assertion(clause.strip())))


class EvidenceValidator:
    """Check proposed relationships against server-owned source, never model metadata."""

    def __init__(self, blocks, *, forbidden_excerpt=None):
        self.blocks = {block.id: block for block in blocks}
        self.by_order = {block.order: block for block in blocks}
        self.forbidden_excerpt = forbidden_excerpt
        if len(self.blocks) != len(blocks):
            raise ValueError("Duplicate source block identifiers")

    def resolve(self, ref):
        block = self.blocks.get(ref.block_id)
        excerpt = normalize(ref.excerpt)
        if not block or not excerpt or (self.forbidden_excerpt and self.forbidden_excerpt in excerpt) or not re.search(
            rf"(?<!\w){re.escape(excerpt)}(?!\w)", block.normalized_text
        ):
            raise ValueError("Evidence does not resolve to the original source")
        return block

    def implemented_text(self, block, excerpt=None):
        """Recognize a coordinated verb on an unfinished PDF bullet's next line."""
        text = block.normalized_text if excerpt is None else normalize(excerpt)
        if block.section in {"skills", "certifications", "education", "other"}:
            return ""
        completed = completed_assertion(block.normalized_text)
        if completed:
            return completed_assertion(text) if text == block.normalized_text or text in completed else ""
        previous = self.by_order.get(block.order - 1)
        continuation = WRAPPED_ACTION.match(block.normalized_text)
        if (not continuation or not previous or block.page is None or previous.page != block.page
                or not block.entry_anchor or previous.entry_anchor != block.entry_anchor
                or previous.normalized_text.endswith((".", "!", "?", ";"))
                or not practical(previous.normalized_text)
                or not practical(continuation[1]) or PLANNED_OR_NEGATED.search(block.normalized_text)):
            return ""
        if text == block.normalized_text:
            return completed_assertion(continuation[1])
        return completed_assertion(text) if text in completed_assertion(continuation[1]) else ""

    def implemented(self, ref):
        block = self.resolve(ref)
        if not self.implemented_text(block, ref.excerpt):
            raise ValueError("Unsupported practical evidence")
        return block

    def activity_continuation(self, ref):
        """Return a separately citable adjacent fragment of an unfinished PDF bullet."""
        block = self.resolve(ref)
        following = self.by_order.get(block.order + 1)
        if (not following or block.page is None or following.page != block.page or not block.entry_anchor
                or following.entry_anchor != block.entry_anchor
                or not block.normalized_text.endswith(normalize(ref.excerpt))
                or block.normalized_text.endswith((".", "!", "?", ";"))
                or following.entry_anchor == following.id or BULLET_START.match(following.normalized_text)
                or practical(following.normalized_text) or stack_text(following)
                or len(following.normalized_text) > 600
                or not (following.normalized_text[0].islower() or re.match(r"^(?:and|while|with|using)\s", following.normalized_text, re.I) or
                        (CONTINUATION_END.search(block.normalized_text) and any(
                            p.match(following.normalized_text) for p in TECHNOLOGIES.values())))
                or any(pattern.search(following.normalized_text)
                       for pattern in (NEGATIVE, PLANNED_OR_NEGATED, MODAL, INSTRUCTION))):
            return None
        return _reference(following)

    def activity_quote(self, ref):
        """Display the validated excerpt and its same-entry continuation."""
        continuation = self.activity_continuation(ref)
        return " ".join((ref.excerpt, continuation.excerpt)) if continuation else ref.excerpt

    def stack_inventory(self, block):
        inventory = stack_text(block)
        if inventory:
            return inventory
        # A comma-terminated stack declaration can continue on text-only PDF
        # lines within its already validated entry. Never cross an anchor.
        current = block
        for _ in range(4):
            previous = self.by_order.get(current.order - 1)
            if (not previous or current.page is None or previous.page != current.page or not current.entry_anchor
                    or previous.entry_anchor != current.entry_anchor or not previous.normalized_text.endswith(",")
                    or not stack_continuation_line(current.normalized_text)):
                break
            if stack_text(previous):
                return block.normalized_text
            current = previous
        return ""

    def technology(self, item):
        block = self.resolve(item.evidence)
        if not _tool_pattern(item.name).search(normalize(item.evidence.excerpt)):
            raise ValueError("Technology is absent from its cited evidence")
        return block

    def validate(self, profile):
        claimed_entries = set()
        implemented = set()
        for kind, entries in (
            ("projects", profile.projects), ("work", profile.work_experience), ("training", profile.training)
        ):
            for entry in entries:
                source = self.resolve(entry.source)
                scope = source.entry_anchor or source.id
                if (scope in claimed_entries or source.section not in {None, kind}
                        or source.entry_anchor not in {None, source.id}):
                    raise ValueError("Invalid or overlapping experience entry")
                claimed_entries.add(scope)
                supported = set()
                activities = set()
                for activity in entry.activities:
                    block = (self.implemented(activity.evidence) if activity.state == "implemented"
                             else self.resolve(activity.evidence))
                    if block.id != source.id and block.entry_anchor != source.id:
                        raise ValueError("Activity is outside the claimed experience entry")
                    identity = (block.id, normalize(activity.evidence.excerpt))
                    if identity in activities:
                        raise ValueError("Duplicate or contradictory activity")
                    activities.add(identity)
                    if activity.state == "implemented":
                        if PLANNED_ENTRY.search(source.normalized_text):
                            raise ValueError("Planned project does not establish implemented work")
                        supported.add(activity.evidence)
                if not set(entry.demonstrated_capabilities) <= supported:
                    raise ValueError("Capability lacks implemented source evidence")
                for item in entry.technologies:
                    tool = self.technology(item)
                    if item.activity not in supported:
                        raise ValueError("Technology lacks a supported project activity")
                    action = self.resolve(item.activity)
                    if item.relationship == "inline":
                        continuation = self.activity_continuation(item.activity)
                        text = self.implemented_text(action, item.activity.excerpt)
                        if continuation and tool.id == continuation.block_id:
                            text += " " + continuation.excerpt
                        elif tool.id != action.id:
                            raise ValueError("Inline technology is outside the supported activity")
                        if not _inline_activity(text, _tool_pattern(item.name), item.name):
                            raise ValueError("Inline technology is absent from the supported activity")
                    elif item.relationship != "project_stack" or not (
                            source.entry_anchor == source.id == tool.entry_anchor == action.entry_anchor
                            and tool.id != action.id and not PLANNED_OR_NEGATED.search(tool.normalized_text)
                            and not MODAL.search(tool.normalized_text)
                            and normalize(item.evidence.excerpt) in self.stack_inventory(tool)):
                        raise ValueError("Technology association crosses or lacks a project boundary")
                implemented.update(supported)
        for ref in profile.certifications:
            if self.resolve(ref).section != "certifications":
                raise ValueError("Certification lacks a certification source")
        for item in profile.mentioned_technologies:
            block = self.technology(item)
            if PLANNED_OR_NEGATED.search(block.normalized_text) or MODAL.search(block.normalized_text):
                raise ValueError("Planned or negated technology is not a skill mention")
        for item in profile.uncertain_associations:
            self.technology(item)
            self.resolve(item.activity)
            if item.relationship != "uncertain":
                raise ValueError("Unsupported association must remain uncertain")
        for item in profile.domains:
            if (item.activity not in implemented or
                    not re.search(rf"(?<!\w){re.escape(normalize(item.name))}(?!\w)",
                                  normalize(item.activity.excerpt), re.I)):
                raise ValueError("Domain lacks implemented source evidence")
        return profile


def _reference(block, excerpt=None):
    return EvidenceRef(block_id=block.id, excerpt=(excerpt or block.normalized_text)[:600].rstrip())


def extract_candidate_locally(blocks: tuple[SourceBlock, ...]) -> CandidateProfile:
    """Conservative fallback for explicit headings, stacks and implementation lines."""
    entries = {}
    mentions = {}
    validator = EvidenceValidator(blocks)
    for block in blocks:
        if block.entry_anchor or block.section in {"projects", "work", "training"} and practical(block.normalized_text):
            entries.setdefault(block.entry_anchor or block.id, []).append(block)
        if not PLANNED_OR_NEGATED.search(block.normalized_text) and not MODAL.search(block.normalized_text):
            for name, pattern in TECHNOLOGIES.items():
                match = pattern.search(block.normalized_text)
                if match and name not in mentions and len(mentions) < 120:
                    mentions[name] = MentionedTechnology(name=name, evidence=_reference(block, match[0]))

    grouped = {"projects": [], "work": [], "training": []}
    domains = {}
    for source, *rest in entries.values():
        if source.section not in {None, *grouped} or len(source.normalized_text) > 600:
            continue
        members = [source, *rest]
        owner = grouped[source.section or "projects"]
        actions = [block for block in members if len(block.normalized_text) <= 600 and
                   not PLANNED_ENTRY.search(source.normalized_text) and validator.implemented_text(block)][:40]
        if len(owner) >= 40:
            continue
        capabilities = tuple(_reference(block, validator.implemented_text(block)) for block in actions)
        by_block = {ref.block_id: ref for ref in capabilities}
        activities = [Activity(state="implemented", evidence=ref) for ref in capabilities]
        for block in rest:
            if len(activities) == 40 or len(block.normalized_text) > 600:
                continue
            if EXPLICIT_PLAN.search(block.normalized_text):
                activities.append(Activity(state="planned", evidence=_reference(block)))
            elif EXPLICIT_NEGATION.search(block.normalized_text):
                activities.append(Activity(state="negated", evidence=_reference(block)))
        if not activities:
            continue
        links = []
        continuations = {ref.block_id: work for work in capabilities
                         if (ref := validator.activity_continuation(work))}
        for block in members:
            inventory = validator.stack_inventory(block)
            continuation = continuations.get(block.id)
            for name, pattern in TECHNOLOGIES.items():
                work = by_block.get(block.id)
                match = pattern.search(work.excerpt if work else block.normalized_text if continuation else inventory)
                if not match or len(links) >= 60:
                    continue
                if work and _inline_activity(work.excerpt, pattern, name):
                    links.append(TechnologyAssociation(name=name, evidence=_reference(block, match[0]),
                        activity=work, relationship="inline"))
                elif continuation and _inline_activity(continuation.excerpt + " " + block.normalized_text, pattern, name):
                    links.append(TechnologyAssociation(name=name, evidence=_reference(block, match[0]),
                        activity=continuation, relationship="inline"))
                elif (inventory and capabilities and not PLANNED_OR_NEGATED.search(block.normalized_text)
                      and not MODAL.search(block.normalized_text)):
                    links.append(TechnologyAssociation(name=name, evidence=_reference(block, match[0]),
                        activity=capabilities[0], relationship="project_stack"))
        owner.append(ExperienceEntry(source=_reference(source), technologies=tuple(links),
                                     activities=tuple(activities), demonstrated_capabilities=capabilities))
        for ref in capabilities:
            for name, pattern in PROJECT_DOMAINS:
                match = pattern.search(ref.excerpt)
                if match and name not in domains:
                    domains[name] = DomainExperience(name=match[0], activity=ref)
    certifications = tuple(_reference(block) for block in blocks
                           if block.section == "certifications" and len(block.normalized_text) <= 600
                           and block.normalized_text.rstrip(":").casefold() not in {"certifications", "certificates"})
    return CandidateProfile(projects=tuple(grouped["projects"]), work_experience=tuple(grouped["work"]),
                            training=tuple(grouped["training"]), certifications=certifications[:30],
                            mentioned_technologies=tuple(mentions.values()), domains=tuple(domains.values()))
