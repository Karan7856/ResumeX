"""Request-local source blocks for candidate evidence validation."""
from io import BytesIO
import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field

from app.competency_requirements import EQUIVALENT_VERBS, PRACTICAL_VERBS
from app.learning_assessment import PROJECT_STACK
from app.roadmap_technologies import PATTERNS


class SourceBlock(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    text: str
    normalized_text: str
    order: int = Field(ge=0)
    section: str | None = None
    page: int | None = Field(default=None, ge=1)
    paragraph: int | None = Field(default=None, ge=1)
    entry_anchor: str | None = None


SECTIONS = {
    "projects": "projects", "personal projects": "projects", "academic projects": "projects",
    "selected projects": "projects", "portfolio": "projects",
    "work experience": "work", "experience": "work", "professional experience": "work",
    "training": "training", "trainings": "training", "certifications": "certifications", "certificates": "certifications",
    "internship": "work", "internships": "work", "certificate": "certifications",
    "skills": "skills", "technical skills": "skills", "education": "education", "achievements": "other",
}
LINK_HEADING = re.compile(r"\|\s*(?:github|link|live|demo)\b", re.I)
STACK_LABEL = re.compile(r"^(?:tech(?:nology)?(?: stack| used)?|technologies(?: used)?|tools(?:\s*(?:&|and)\s*technologies)?|stack)\s*:", re.I)
ACTIVITY_VERBS = (r"built|developed|implemented|integrated|trained|validated|evaluated|designed|"
                          r"wrote|tested|deployed|automated|analy[sz]ed|preprocessed|configured|benchmarked|"
                          r"created|migrated|led|documented|called|invoked|consumed|checked|enforced|parsed|"
                          r"returned|generated|serialized|deserialized|chunked|split|segmented|computed|"
                          r"encoded|queried|retrieved|measured|compared|ran|containerized|containerised|published|served")
ACTIVITY_VERBS += "|" + PRACTICAL_VERBS + "|" + EQUIVALENT_VERBS
ACTION_START = re.compile(rf"^(?:I\s+)?(?:{ACTIVITY_VERBS}|planned|will|did not|never)\s+", re.I)
BULLET_START = re.compile(r"^[•●▪*?–\-\uf0b7]\s*")
DATE_MARKER = re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b.{0,6}(?:20)?\d{2}\b", re.I)
CONTINUATION_END = re.compile(r"(?:[,/\-]|\b(?:and|or|with|using|via|for|to|of|the|in|across))$", re.I)
TECHNOLOGIES = {
    **PATTERNS,
    "HTML": re.compile(r"\bHTML(?:5)?\b", re.I),
    "CSS": re.compile(r"\bCSS(?:3)?\b", re.I),
    "Gemini API": re.compile(r"\bGemini(?:\s+API)?\b", re.I),
    "LangChain": re.compile(r"\bLangChain(?:\.js)?\b", re.I),
    "Docker": re.compile(r"\bDocker\b", re.I),
    **{name: re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.I) for name in (
        "Groq", "OpenAI", "Anthropic", "Claude", "Mistral", "Cohere",
        "Flask", "ASP.NET Core", "Podman", "C#", "C++", "Rust", "FAISS", "Git",
        "Scikit-learn", "Pandas", "NumPy", "OpenCV", "NLTK", "MongoDB", "SQL", "JWT",
        "Docker Compose", "MCP Server", "LLM APIs", "WebSocket", "Zod", "DynamoDB", "NestJS", "MERN", "React Native",
    )},
}
TECHNOLOGIES["Docker"] = re.compile(r"\bDocker\b(?!\s+Compose\b)", re.I)
TECHNOLOGIES["React"] = re.compile(r"(?<![\w-])React\b(?![\s-]+Native\b)", re.I)


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def stack_continuation_line(text):
    first = text.split(",", 1)[0].strip()
    return any(pattern.fullmatch(first) for pattern in TECHNOLOGIES.values())


def stack_text(block):
    value = BULLET_START.sub("", block.normalized_text)
    label = STACK_LABEL.match(value) or PROJECT_STACK.match(value)
    if label:
        return value.partition(":")[2]
    if block.entry_anchor == block.id and "|" in value:
        return value.partition("|")[2]
    parts = re.split(r"\s*[,|]\s*", value)
    if all(any(pattern.fullmatch(part) for pattern in TECHNOLOGIES.values()) for part in parts):
        return value
    return ""


def _locations(content, suffix):
    if suffix == ".pdf":
        from pypdf import PdfReader

        for number, page in enumerate(PdfReader(BytesIO(content)).pages, 1):
            for line in (page.extract_text() or "").splitlines():
                yield line, number, None, number
    elif suffix == ".docx":
        from docx import Document
        from docx.text.paragraph import Paragraph

        number = 0
        seen_cells = set()
        for item in Document(BytesIO(content)).iter_inner_content():
            if isinstance(item, Paragraph):
                number += 1
                for line in item.text.split("\n"):
                    yield line, None, number, "body"
            else:
                for row in item.rows:
                    for cell in row.cells:
                        if cell._tc in seen_cells:
                            continue
                        seen_cells.add(cell._tc)
                        for paragraph in cell.paragraphs:
                            number += 1
                            for line in paragraph.text.split("\n"):
                                yield line, None, number, cell._tc
    else:
        raise ValueError("Unsupported resume source format")


def _blocks(locations):
    locations = list(locations)
    blocks = []
    section = anchor = previous_container = None
    stack_wrap = False
    for index, (text, page, paragraph, container) in enumerate(locations):
        if container != previous_container:
            anchor, stack_wrap = None, False
            previous_container = container
        value = normalize(text)
        if not value:
            anchor, stack_wrap = None, False
            continue
        block_id = f"b{len(blocks) + 1}"
        heading = SECTIONS.get(value.rstrip(":").casefold())
        prefix, colon, detail = value.partition(":")
        if not heading and colon and detail.strip():
            heading = SECTIONS.get(prefix.casefold()) if prefix.casefold() in {
                "certifications", "certificates", "technical skills", "skills",
            } else None
        body = BULLET_START.sub("", value)
        explicit_stack = bool(STACK_LABEL.match(body) or PROJECT_STACK.match(body))
        stack = bool(explicit_stack or
                     (stack_wrap and not heading and not BULLET_START.match(value) and not ACTION_START.match(value)
                      and not LINK_HEADING.search(value) and not DATE_MARKER.search(value)
                      and stack_continuation_line(value)))
        previous = blocks[-1] if blocks else None
        wrapped = bool(anchor and previous and previous.entry_anchor == anchor and page is not None
                       and previous.page == page and CONTINUATION_END.search(previous.normalized_text)
                       and not BULLET_START.match(value) and not ACTION_START.match(value)
                       and (value[0].islower() or any(pattern.match(value) for pattern in TECHNOLOGIES.values())))
        if heading:
            section, anchor, stack_wrap = heading, None, False
        elif not stack and not re.match(r"^[^\w\s]", value):
            title, pipe, rest = value.partition("|")
            technology_title = any(pattern.fullmatch(title.strip()) for pattern in TECHNOLOGIES.values())
            if pipe and title.strip() and not technology_title and (LINK_HEADING.search(value) or
                    (section in {"projects", "work", "training"} and
                     (any(pattern.search(rest) for pattern in TECHNOLOGIES.values())
                      or len(rest.split(",")) > 1 or len(title.split()) > 1))):
                anchor = block_id
            elif section in {"projects", "work", "training"} and value.endswith(":"):
                anchor = block_id
            elif (section in {"projects", "work", "training"} and not wrapped and value[0].isupper()
                  and not ACTION_START.match(value) and len(value.split()) <= 12
                  and not value.endswith((".", "!", "?"))):
                provisional = SourceBlock(id=block_id, text=text, normalized_text=value, order=len(blocks))
                if not stack_text(provisional):
                    following = locations[index + 1] if index + 1 < len(locations) else None
                    if section == "work" and DATE_MARKER.search(value) and anchor:
                        pass  # Employer/date subheading under an established entry.
                    elif (section == "work" and following and following[3] == container
                          and DATE_MARKER.search(following[0]) and not BULLET_START.match(following[0].strip())):
                        anchor = block_id
                    elif DATE_MARKER.search(value) and section in {"projects", "training"}:
                        anchor = block_id
                    else:
                        anchor = None
        blocks.append(SourceBlock(id=block_id, text=text, normalized_text=value, order=len(blocks),
                                  page=page, paragraph=paragraph, section=section, entry_anchor=anchor))
        if stack:
            stack_wrap = value.endswith(",") and bool(anchor)
            following = locations[index + 1] if index + 1 < len(locations) else None
            # A stack can introduce implementation bullets under the same project heading.
            leads_into_activity = (
                explicit_stack and section == "projects" and anchor and following
                and following[3] == container
                and ACTION_START.match(BULLET_START.sub("", normalize(following[0])))
            )
            if not stack_wrap and not leads_into_activity:
                anchor = None
    return tuple(blocks)


def extract_source_blocks(content: bytes, suffix: str) -> tuple[SourceBlock, ...]:
    """Read in document order, with anchors only where source cues survive extraction."""
    return _blocks(_locations(content, suffix))


def source_blocks_from_text(text: str) -> tuple[SourceBlock, ...]:
    """Reuse source section and entry rules for already extracted resume text."""
    return _blocks((line, None, index, None) for index, line in enumerate(text.splitlines(), 1))
