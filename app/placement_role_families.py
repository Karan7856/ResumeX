"""The November 2026 ResumeX shortlist ranked using campus volume and hiring signals."""

import re


DATA_SPECIALTIES = (
    ("science", "Data Science",
     re.compile(r"\bdata scien(?:ce|tist)\w*\b", re.I)),
    ("analytics", "Data Analytics & BI",
     re.compile(r"\b(?:data analy(?:st|sts|tics)|business intelligence|bi (?:analyst|developer|intern)|reporting analyst)\b", re.I)),
    ("engineering", "Data Engineering",
     re.compile(r"\bdata (?:engineer\w*|integration engineer|migration engineer)\b", re.I)),
)


# Keep the shortlist order from the market review. Counts come from the current corpus.
FAMILIES = (
    ("ai-ml", "AI / ML Engineering",
     re.compile(r"\b(?:ai|gen\s*ai|generative ai|agentic ai|machine learning|nlp)\b", re.I)),
    ("software", "Software Engineering",
     re.compile(r"\b(?:software (?:engineer\w*|develop\w*|programm\w*)|sde|swe|application (?:develop\w*|engineering)|programmer|tech(?:nology)? intern)\b", re.I)),
    ("full-stack", "Full-Stack Development",
     re.compile(r"\bfull[\s-]*stack\b|\bmern\b|front[\s-]*end (?:and|&) back[\s-]*end|back[\s-]*end (?:and|&) front[\s-]*end", re.I)),
    ("sales", "Sales & Business Development",
     re.compile(r"\b(?:sales|business develop\w*|bde|bdm|lead generation|pre[\s-]*sales|gtm consultant|career growth advisor|admissions couns\w*|key account executive)\b", re.I)),
    ("backend", "Backend Development",
     re.compile(r"\bback[\s-]*end\b|\b(?:java|golang|python|node[.]?js|c\+\+|ruby|php) develop\w*", re.I)),
    ("qa", "QA & Software Testing",
     re.compile(r"\b(?:qa|sdet|software test\w*|quality assurance|quality engineer\w*|test automation|automation test\w*)\b", re.I)),
    ("data-science", "Data Science, Analytics & Engineering",
     re.compile("|".join(pattern.pattern for _, _, pattern in DATA_SPECIALTIES), re.I)),
    ("cloud-devops", "Cloud, DevOps & Platform Engineering",
     re.compile(r"\b(?:devops|sre|platform engineer\w*|cloud (?:engineer\w*|computing|infra\w*|support)|site reliability)\b", re.I)),
    ("frontend", "Frontend Development",
     re.compile(r"\bfront[\s-]*end\b|\breact(?:[.]js)? develop\w*|\bweb ui\b", re.I)),
    ("operations", "Operations & Supply Chain",
     re.compile(r"\b(?:operations|supply chain|logistics|warehouse|procurement|demand planning)\b", re.I)),
)


def _matches(title):
    matched = {key for key, _, pattern in FAMILIES if pattern.search(title)}
    if re.search(r"\b(?:sales|market\w*|product manager|program manager|data analyst|education)\b|^AI Security$", title, re.I):
        matched.discard("ai-ml")
    if re.fullmatch(r"(?:tech|technology) intern", title, re.I) or re.search(
        r"\b(?:software development (?:trainer|instructor)|data engineering|drone manufacturing|developer operations)\b",
        title, re.I,
    ):
        matched.discard("software")
    if re.search(r"\b(?:developer operations|sales operations|robotics operations center|theatre)\b", title, re.I):
        matched.discard("operations")
    if "full-stack" in matched and not re.search(
        r"frontend\s*&\s*full.stack|/\s*sdet|^back.end developer.*&", title, re.I
    ):
        matched.difference_update({"frontend", "backend"})
    if matched - {"software"} and not re.search(
        r"(?:\bsoftware (?:engineer|developer)|\bsde\b)\s*(?:[/,;]|and)\s*[a-z]", title, re.I
    ):
        matched.discard("software")
    return matched


def top_role_families(roles):
    """Return each family's title IDs and count each drive once within it."""
    families = {key: {"id": key, "label": label, "role_ids": []} for key, label, _ in FAMILIES}
    specialties = [{"id": key, "label": label, "role_ids": []} for key, label, _ in DATA_SPECIALTIES]
    families["data-science"]["specialties"] = specialties
    notices = {key: set() for key in families}
    for role in roles:
        title = role["label"]
        for key in _matches(title):
            families[key]["role_ids"].append(role["id"])
            notices[key].update(source["drive_code"] or source["filename"] for source in role["sources"])
        for specialty, (_, _, pattern) in zip(specialties, DATA_SPECIALTIES):
            if pattern.search(title):
                specialty["role_ids"].append(role["id"])
    return [{**family, "notice_count": len(notices[key])} for key, family in families.items()]
