"""Offline, source-linked correction pass over the first HTML review. No DB or network."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

from app.placement_catalogue import CATEGORY_BY_ID, SKILL_ALIASES, assign_posting
from app.placement_documents import scan_documents

PREFIX = re.compile(r"^(?:job (?:profile|role|title)|role|position|profile|designation|jd)\s*[:–-]\s*(.+)$", re.I)
JOB = re.compile(r"\b(?:engineers?|developers?|analysts?|interns?|manager|executive|writer|designer|editor|architect|specialist|lead|trainer|instructor|sdet|consultant|associate|marketing|operations|sourcing|sales|hr|management|partnerships)\b", re.I)
COMMON = re.compile(r"^(?:common (?:requirements|skills|qualities)|.*\b(?:for all roles|applies to all roles|for all positions)\b)", re.I)
STOP = re.compile(r"^(?:company(?:-wide)? eligibility|eligibility|selection process|common selection|salary|stipend|about (?:the )?company|benefits|how to apply|application process|general information|important notes?)\b", re.I)
DUTY = re.compile(r"^(?:(?:key|role|job|primary) )?(?:roles and )?responsibilities$|^what you.ll (?:do|work on)$|^duties$", re.I)
REQ = r"mandatory|required|must(?:[- ]have)?|requirements?"
PREF = r"preferred|preferably|preference|nice[- ]to[- ]have|good[- ]to[- ]have|(?:an? |added )?advantage|(?:a )?plus|desirable|bonus"
MARK = re.compile(r"\b(not required|not mandatory|optional|" + PREF + "|" + REQ + r")\b", re.I)
ACTION = re.compile(r"\b(build|design|implement|maintain|develop|write|automate|analyze|analyse|deploy|monitor|support|test|manage|create|debug|teach|train|deliver|optimiz\w*)\b", re.I)
SPECIALIST = re.compile(r"devrel|developer relations|instruct|teach|trainer|content|outcome.based learning", re.I)
EXTRA = """Xcode|SwiftUI|Swift|Kotlin Multiplatform|Jetpack Compose|Bash / Shell scripting|Bash|Shell scripting|SEO|Google Search Console|Google Analytics|keyword research|link-building|Zustand|Ant Design|Vite|ESLint|Prettier|Playwright|Unity|Roblox|Lua|Apache Iceberg|Claude Code|CorelDraw|Selenium|Cypress|Kafka|Jira|Communication|Teamwork|Problem solving|Critical thinking|Leadership|Negotiation|Research|Recruitment|CRM|Debugging|Testing|Collaboration|Presentation|Adaptability|Time management|Attention to detail|Digital marketing|Customer service|AutoCAD|SolidWorks|Sales|Technical skills|GraphQL|App Router|API Design|Adobe Photoshop|Dart|Firebase|HTML|Figma|Snowflake|Airflow|dbt|PySpark|GitHub Actions|Hadoop|Scala|Ruby|PHP|SQLite|Oracle Database|Jenkins|Terraform|Redis|REST APIs"""
aliases = {a.casefold(): k for k, values in SKILL_ALIASES.items() for a in [k, *values]
           if a.casefold() not in {"go", "rest", "node", "express", "os", "cv", "ts", "c", "r"}}
aliases.update({s.casefold(): s for s in EXTRA.split("|")})
TOKEN = re.compile(r"(?<![\w+#])(?:" + "|".join(re.escape(a) for a in sorted(aliases, key=len, reverse=True)) + r")(?![\w+#])", re.I)
UNKNOWN = re.compile(r"\b(?:[A-Z][a-z]+(?:[A-Z][\w]+)+|[A-Z]{2,}[a-z][A-Za-z0-9]+)\b")
TECHLIST = re.compile(r"^(?:technologies|tools|frameworks|tech stack|frontend|backend|libraries)\s*:\s*", re.I)


def title_key(value):
    return re.sub(r"[^a-z0-9+#]", "", value.casefold().replace("&", "and"))


def heading(line, known):
    clean = line.strip("* :")
    candidate = PREFIX.fullmatch(clean)
    name = candidate[1].strip() if candidate else clean
    if title_key(name) in known:
        return known[title_key(name)]
    if candidate and len([k for k in known if len(k)>5 and k in title_key(name)]) >= 2:
        return None
    if candidate and (JOB.search(name) or re.search(r"performing arts|business development", name, re.I)) and len(name.split()) <= 12 and not re.search(r"responsibilities|skills|requirements|description|^about |^we |^you |^\(", name, re.I):
        return name
    return None


def strength(word):
    if re.fullmatch(PREF, word, re.I):
        return "preferred"
    if re.fullmatch(REQ, word, re.I):
        return "required"
    return "mentioned"


def clauses(line):
    """Split at a change in modifier scope, preserving unmodified list alternatives."""
    parts = re.split(r"\s*;\s*|(?=\bMUST HAVE SKILLS\b|\bGOOD TO HAVE\b)|\s+(?:and|but)\s+(?=(?:preferred|required|optional|mandatory)\b)", line, flags=re.I)
    for part in filter(None, parts):
        segments = re.split(r",\s*|\s+(?:and|but)\s+", part)
        if len(segments)>1 and all(MARK.search(s) for s in segments):
            yield from segments
            continue
        for fragment in re.split(r",\s*(?=(?:[^,;]{0,60}\((?:mandatory|required|preferred|advantage|optional)\)|preferably\b|(?:but )?(?:prefer|required|optional)))|(?<=\))\s*(?:,|and\b|but\b)\s*", part, flags=re.I):
            if fragment.strip():
                yield fragment.strip()


def inspect_line(line, default, seeds, reviewed=()):
    for clause in clauses(line):
        marks = list(MARK.finditer(clause))
        levels = {strength(m[0]) for m in marks}
        level = next(iter(levels)) if len(levels) == 1 else default if not levels else "mentioned"
        found = [(m.start(), m.end(), aliases[m[0].casefold()], False) for m in TOKEN.finditer(clause)]
        # Preserve source spellings of names outside the dictionary. Flag novel candidates.
        candidates = [(m.start(), m.end(), m[0], True) for m in UNKNOWN.finditer(clause)]
        if match := TECHLIST.match(clause):
            for m in re.finditer(r"(?:(?!\s+(?:and/or|or|and)\s+)[^,;|])+", clause[match.end():], re.I):
                value = m[0].strip().strip(".")
                value = re.sub(r"^(?:and/or|or|and)\s+", "", value, flags=re.I)
                if value and len(value.split()) <= 4:
                    start = clause.index(value, match.end() + m.start())
                    candidates.append((start, start + len(value), value, True))
        for name in seeds:
            if len(name.split()) <= 6 and len(name) > 1:
                for m in re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", clause, re.I):
                    candidates.append((m.start(), m.end(), name, False))
        for item in candidates:
            if not any(a < item[1] and item[0] < b for a,b,_,_ in found):
                found.append(item)
        if not found:
            for name in reviewed:
                start = clause.casefold().find(name.casefold())
                if start >= 0:
                    found.append((start, start+len(name), name, False))
        found.sort()
        # Connect only adjacent skill spans joined by list punctuation or alternatives.
        runs = []
        for hit in found:
            if not runs or not re.fullmatch(r"\s*(?:,\s*(?:and/or|or|and)?|and/or|or|/|and)\s*", clause[runs[-1][-1][1]:hit[0]], re.I):
                runs.append([])
            runs[-1].append(hit)
        for run in runs:
            expression = clause[run[0][0]:run[-1][1]]
            alternate = any(re.search(r"\bor\b|/", clause[a[1]:b[0]], re.I) for a,b in zip(run,run[1:]))
            for start,end,name,novel in run:
                optional = any(m[0].lower() in ("optional","not required","not mandatory") for m in marks)
                relationship = "alternative" if alternate else "optional" if optional else "related" if re.search(r"\b(?:such as|for example)\b", clause,re.I) else "independent"
                yield dict(skill=name, source_term=clause[start:end], clause=clause, strength=level,
                           strength_wording=[m[0] for m in marks], relationship=relationship,
                           alternative_expression=expression if alternate else None,
                           needs_skill_review=novel or len(levels)>1)


def correct(doc, before):
    lines = doc.job_profile.splitlines()
    known = {title_key(n): n for n in doc.header_titles}
    for r in before["roles"]:
        name = r["original_title"]
        if name and name.casefold() in doc.job_profile.casefold():
            known.setdefault(title_key(name), name)
    heads = {}
    for i,line in enumerate(lines):
        if name := heading(line, known):
            known.setdefault(title_key(name), name)
            heads[i] = name
    single = next(iter(known.values())) if len(known)==1 else None
    owner, shared, active = single, False, True
    level, label = "mentioned", ""
    evidence, review, duties = [], [], defaultdict(list)
    seeds = defaultdict(set)
    reviewed = defaultdict(set)
    for r in before["evidence"]:
        quote_key = r["quote"].strip("* .").casefold()
        seeds[quote_key].add(r["skill"])
        if r.get("method") in ("saved extraction","review pilot"):
            reviewed[quote_key].add(r["skill"])
    def emit(line, i, section, default, owner, shared, label):
        if re.search(r"preference will be given.*part-time internship",line,re.I):
            review.append(dict(section=section,line=i,quote=line,reason="availability preference"))
            return
        quote_key = line.strip("* .").casefold()
        hits = list(inspect_line(line, default, sorted(seeds[quote_key]), sorted(reviewed[quote_key])))
        if not hits:
            review.append(dict(section=section,line=i,quote=line,reason="no named skill recognized"))
        for hit in hits:
            evidence.append(dict(**hit,role=owner,attribution="explicit" if owner else "shared" if shared else "ambiguous",
                                 section=section,line=i,quote=line,heading=label))
    for i,raw in enumerate(lines):
        line = raw.strip().lstrip("*• ").strip()
        if i in heads:
            owner, shared, active, level, label = heads[i], False, True, "mentioned", raw
            continue
        if not line:
            continue
        if PREFIX.fullmatch(line):
            # A labelled but unrecognized boundary ends the preceding ownership.
            owner,shared,active,level,label=None,False,True,"mentioned",line
            continue
        bare = line.rstrip(":").strip()
        if COMMON.match(bare) and len(bare.split())<=12:
            owner,shared,active,level,label=None,True,True,"required" if re.search(r"required|requirements",bare,re.I) else "mentioned",line
            continue
        if STOP.match(bare) and not raw.startswith("**"):
            owner,shared,active,level,label=None,False,False,"mentioned",line
            continue
        if len(bare.split())<=8 and (line.endswith(":") or re.fullmatch(r"(?:skills(?: set)?(?: required)?|requirements|qualifications|responsibilities|preferred skills|mandatory skills|key responsibilities)",bare,re.I)):
            active=True
            if re.match(r"general|company.wide",bare,re.I):
                owner,shared=None,False
            label=line
            level="preferred" if re.search(PREF,bare,re.I) else "required" if re.search(r"\brequired\b|\bmandatory\b|^requirements$|^must.have",bare,re.I) else "mentioned"
            continue
        if active:
            if owner and (DUTY.match(label.rstrip(":")) or ACTION.match(line)):
                duties[owner].append(dict(line=i+1,quote=line))
            emit(line,i+1,"profile",level,owner,shared,label)
    for i,line in enumerate(doc.skills_box,1):
        emit(line,i,"skills_box","required",single,False,"Skills Required")
    roles=[]
    for name in known.values():
        work=duties[name]
        outcome=assign_posting(name,"technical"," ".join(x["quote"] for x in work),has_role_evidence=bool(work))
        category=outcome["category"]
        reason=outcome["reasons"]
        if SPECIALIST.search(name) or re.search(r"content team|developing.*educational content", " ".join(lines),re.I) and single:
            category,reason=None,["specialist or hybrid duties need review"]
        roles.append(dict(original_title=name, in_portal_header=name in doc.header_titles,
                          role_headings=[dict(line=i+1,quote=lines[i]) for i,n in heads.items() if n==name],
                          suggested_category=CATEGORY_BY_ID[category][1] if category else None,
                          status="provisional" if category else "held_for_review",reasons=reason,duties=work))
    return dict(file=doc.relative_path,sha256=doc.sha256,company=doc.company,header_titles=doc.header_titles,
                roles=roles,evidence=evidence,unparsed_lines=review)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("source","baseline","output"):
        parser.add_argument("--"+arg,type=Path,required=True)
    args=parser.parse_args()
    before={r["file"]:r for r in json.loads(args.baseline.read_text(encoding="utf8"))}
    docs=[d for d in scan_documents(args.source) if d.is_job_related]
    if {d.relative_path for d in docs}!=before.keys() or any(d.sha256!=before[d.relative_path]["sha256"] for d in docs):
        parser.error("Scratch notices and first-pass source hashes differ")
    results=[correct(d,before[d.relative_path]) for d in docs]
    for d,result in zip(docs,results):
        for r in result["evidence"]:
            source=d.job_profile.splitlines() if r["section"]=="profile" else d.skills_box
            assert r["quote"] in source[r["line"]-1] and r["source_term"] in r["clause"] and r["clause"] in r["quote"]
    with args.output.open("x",encoding="utf8") as stream:
        json.dump(results,stream,ensure_ascii=False,indent=2)


if __name__=="__main__":
    main()

