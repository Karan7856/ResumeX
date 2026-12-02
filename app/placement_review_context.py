"""Recover the source structure behind the catalogue's visible-line citations."""
from collections import defaultdict
import re

from app.jd_analysis import _VisibleHTML


HEADINGS = {f"h{level}" for level in range(1, 7)}
SECTIONS = {"article", "section", "td", "dd"}
BLOCKS = SECTIONS | HEADINGS | {"div", "p", "li", "ol", "ul", "blockquote", "pre", "figure", "code", "strong", "b"}
LISTS = {"ol", "ul"}
SECTION_STRENGTH = {
    "requirements": "required", "required skills": "required", "skills required": "required",
    "required skills & qualifications": "required", "must-haves": "required",
    "minimum qualifications": "required", "mandatory skills": "required",
    "preferred skills": "preferred", "preferred qualifications": "preferred", "nice to have": "preferred",
    "good to have": "preferred",
    "tech stack": "mentioned", "technologies used": "mentioned",
}
EXAMPLE_START = re.compile(
    r"^(?:for example\b|e\.g\.|examples?\b|illustrat(?:ive|ion)\b|"
    r"(?:sample|hypothetical) (?:posting|requirements?|job description|projects?)\b)",
    re.I,
)
EXAMPLE_END = re.compile(r"^end of (?:the )?examples?[.!:]?$", re.I)
EXAMPLE_QUALIFIER = re.compile(r"\((?:examples? only|illustrative only|for illustration)\)$", re.I)
PORTAL_BULLET = re.compile(r"^(?:\*{1,2}|[-•])\s+")
QUALIFICATION = (
    r"(?:(?:(?:basic|good|strong|solid|working) )?(?:understanding|knowledge) of |"
    r"familiarity with |proficiency in |hands-on experience with |ability to |(?:strong|great|excellent) )?"
)
BULLET_AMBIGUITY = re.compile(
    r"\b(?:examples?|illustrativ\w*|such as|for instance|or|not|required only|"
    r"optional|preferred|good[- ](?:to[- ])?have|nice to have|a plus|bonus|advantage\w*|"
    r"unless|rather than|instead of)\b|e\.g\.|/",
    re.I,
)


def _heading(text):
    return text.strip(" *:#\t").casefold()


def _is_example(text):
    return EXAMPLE_START.match(text) or EXAMPLE_QUALIFIER.search(text)


class ReviewContext(_VisibleHTML):
    """Use the same line stream while retaining every occurrence and its HTML ancestors."""

    def __init__(self, html):
        super().__init__()
        self.stack = []
        self.occurrences = []
        self.pending_paths = []
        self.breaks = set()
        self.next_block = 0
        self.feed(html)
        self.close()
        self.result()
        self._index()
        self.bullet_strengths = self._bullet_strengths()

    def handle_starttag(self, tag, attrs):
        visible = not self.skip_depth and tag not in self.SKIP
        if visible and tag == "br" and not self.current:
            self.breaks.add(len(self.lines))
        super().handle_starttag(tag, attrs)
        if visible and tag in BLOCKS:
            self.next_block += 1
            self.stack.append((tag, self.next_block))

    def handle_endtag(self, tag):
        visible = not self.skip_depth
        super().handle_endtag(tag)
        if visible and tag in BLOCKS:
            for index in range(len(self.stack) - 1, -1, -1):
                if self.stack[index][0] == tag:
                    del self.stack[index:]
                    break

    def handle_data(self, data):
        if not self.skip_depth and data.strip():
            path = tuple(self.stack)
            if not self.pending_paths or self.pending_paths[-1] != path:
                self.pending_paths.append(path)
        super().handle_data(data)

    def _flush(self):
        # Keep the inherited line numbering, including its consecutive duplicate collapse.
        line = " ".join(self.current).strip()
        super()._flush()
        if line:
            self.occurrences.extend((len(self.lines), line, path) for path in self.pending_paths)
        self.pending_paths.clear()

    def _index(self):
        self.by_line = defaultdict(list)
        self.by_scope = defaultdict(list)
        self.by_block = defaultdict(list)
        headings = []
        strength_labels = {}
        example_labels = {}
        for number, text, path in self.occurrences:
            section = tuple(frame for frame in path if frame[0] in SECTIONS | {"li"})
            # A heading applies through its container and subordinate headings.
            headings = [h for h in headings if section[:len(h[2])] == h[2]]
            label = _heading(text)
            heading_tag = next((tag for tag, _ in reversed(path) if tag in HEADINGS), None)
            if heading_tag:
                level = int(heading_tag[1])
                headings = [h for h in headings if h[0] < level or h[2] != section]
                headings.append((level, number, section, label))
                strength_labels.pop(section, None)
            elif label in SECTION_STRENGTH and not any(tag == "li" for tag, _ in path):
                strength_labels[section] = (number, label)
            elif _is_example(label):
                example_labels[section] = (number, label)
            elif EXAMPLE_END.fullmatch(label):
                example_labels.pop(section, None)
            active = [h[3] for h in headings]
            markers = [marker for labels in (strength_labels, example_labels)
                       for depth in range(len(section) + 1)
                       if (marker := labels.get(section[:depth])) is not None]
            active.extend(label for _, label in markers)
            scope_key = (section, tuple(h[1] for h in headings), tuple(number for number, _ in markers))
            # Enclosing paragraphs, list items and lists can span several visible lines.
            blocks = tuple(frame for frame in path if frame[0] in {"p", "li", "ul", "ol"})
            quoted = any(tag in {"blockquote", "pre", "figure", "code"} for tag, _ in path)
            self.by_line[number].append((active, scope_key, blocks, quoted))
            self.by_scope[scope_key].append(text)
            for block in blocks:
                self.by_block[block].append(text)

    def _bullet_strengths(self):
        paths_by_line = defaultdict(list)
        item_lines = defaultdict(set)
        for number, _, path in self.occurrences:
            paths_by_line[number].append(path)
            for frame in path:
                if frame[0] == "li":
                    item_lines[frame].add(number)

        governing_lists = {}
        strengths = {}
        previous_heading = None
        flat_run = None
        for number, text in enumerate(self.lines, 1):
            if number - 1 in self.breaks:
                previous_heading = flat_run = None
            paths = paths_by_line[number]
            parents = {tuple(frame for frame in path if frame[0] not in HEADINGS | {"strong", "b"})
                       for path in paths}
            if len(parents) != 1:
                previous_heading = flat_run = None
                continue
            parent = parents.pop()
            strength = SECTION_STRENGTH.get(_heading(text))
            if strength and all(any(tag in HEADINGS | {"strong", "b"} for tag, _ in path) for path in paths):
                flat_run = (parent, strength)
                list_parent = parent[:-1] if parent and parent[-1][0] == "p" else parent
                previous_heading = (list_parent, strength)
                continue
            if parent and parent[-1][0] in {"li", "p"}:
                item_path = parent[:-1] if parent[-1][0] == "p" else parent
                if len(item_path) >= 2 and item_path[-1][0] == "li" and item_path[-2][0] in LISTS:
                    list_path = item_path[:-1]
                    if list_path not in governing_lists:
                        governing_lists[list_path] = (previous_heading[1]
                            if previous_heading and previous_heading[0] == list_path[:-1] else None)
                    if len(item_lines[item_path[-1]]) == 1:
                        strengths[number] = governing_lists[list_path]
            if flat_run and PORTAL_BULLET.match(text) and flat_run[0] == parent:
                strengths[number] = flat_run[1]
            else:
                flat_run = None
            previous_heading = None
        return strengths

    def bullet_quote(self, row, skill, strength):
        """Return one independently supported, cited qualification bullet."""
        supported = set()
        for ref in row["citations"]:
            number = ref["start_line"]
            if number != ref["end_line"] or self.bullet_strengths.get(number) != strength:
                continue
            text = PORTAL_BULLET.sub("", ref["quote"].strip())
            # This qualifier describes how familiarity may have been gained.
            item = re.sub(r" \(projects or coursework\)\.?$", "", text, flags=re.I)
            if BULLET_AMBIGUITY.search(item):
                continue
            tail = r"(?:\.?|(?:\s+(?:skills?\b|and\b|for\b|including\b)|\s*[,—–])[^;]*)"
            if re.fullmatch(rf"{QUALIFICATION}{skill}{tail}", item, re.I) or (
                re.fullmatch(rf"(?:basic )?knowledge of version control \({skill}\)\.?", item, re.I)
            ):
                supported.add(ref["quote"])
        if len(supported) == 1:
            return supported.pop()
        return None

    def supports(self, row, strength):
        subjects = row.get("choice_subjects") or (row["raw_text"].strip(),)
        names = "|".join(re.escape(name) for name in subjects)
        skill = rf"(?<!\w)(?:{names})(?!\w)"
        conflicting = re.compile(
            rf"{skill}\s+(?:is|are)\s+(not\b[^.!?]*|only\b[^.!?]*|optional|"
            r"required|mandatory|preferred|a plus|advantageous|mentioned|illustrative|an example)\b", re.I,
        )
        illustrative = re.compile(
            rf"{skill}\s+(?:(?:appears|is (?:used|listed|shown|included))\s+"
            r"(?:in (?:an?|the) example\b|(?:solely |only )?as an? (?:example|illustration)\b)"
            r"|is (?:required|mandatory|preferred) (?:only )?(?:in|for) (?:this|an?|the) "
            r"(?:sample|example|illustration)\b)",
            re.I,
        )
        matches = {"required": {"required", "mandatory"},
                   "preferred": {"preferred", "a plus", "advantageous"}, "mentioned": {"mentioned"}}
        for ref in row["citations"]:
            for number in range(ref["start_line"], ref["end_line"] + 1):
                if number not in self.by_line:
                    return False
                for headings, scope, blocks, quoted in self.by_line[number]:
                    if quoted or any(_is_example(label) for label in headings):
                        return False
                    if any(SECTION_STRENGTH.get(label, strength) != strength for label in headings):
                        return False
                    enclosing = [line for block in blocks for line in self.by_block[block]]
                    if any(_is_example(_heading(line)) for line in enclosing):
                        return False
                    context = " ".join(self.by_scope[scope] + enclosing)
                    if illustrative.search(context) or any(
                        cue.casefold() not in matches[strength] for cue in conflicting.findall(context)
                    ):
                        return False
                    for block in blocks:
                        if block[0] in {"p", "li"} and any(
                            re.search(r"\b(?:this|it) is (?:only an example|illustrative|optional|not required)\b",
                                      line, re.I)
                            for line in self.by_block[block]
                        ):
                            return False
        return True
