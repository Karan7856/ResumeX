"""Role-specific semantic equivalents for direct, practical résumé statements."""

import re

from app.learning_assessment import LIST_OR_EXPOSURE, ROLE_ARTIFACTS


# Each rule names the scored criterion and the specific roadmap topic it can
# establish. The verb and its object must both be present in the same clause.
RULES = {
    "full-stack": [
        ("apis", "apis/http", r"(?:implemented|built|created)\s+(?:https?\s+)?(?:get and post|post and get)\s+(?:routes?|endpoints?)"),
    ],
    "sales": [
        ("prospecting", "prospecting/lead-generation", r"(?:sourced|identified|researched)\s+(?:[\d,]+\s+)?(?:potential buyers|sales prospects|prospective customers)"),
    ],
    "backend": [
        ("apis", "apis/rest-api", r"(?:implemented|built|created)\s+(?:https?\s+)?(?:get and post|post and get)\s+(?:routes?|endpoints?)"),
    ],
    "qa": [
        ("regression", "regression/regression-testing", r"(?:reran|re.ran|repeated)\s+(?:the |our )?(?:existing |automated )?tests?\s+after\s+(?:each |the )?(?:code changes?|releases?|bug fixes?)"),
    ],
    "data-scientist": [
        ("prep", "prep/data-cleaning", r"(?:removed|resolved|handled)\s+(?:missing values and duplicates|duplicate rows and null values)"),
    ],
    "data-analyst": [
        ("analysis", "analysis/trend-analysis", r"(?:compared|analy[sz]ed)\s+(?:monthly|quarterly|weekly)\s+(?:sales|revenue|orders)\s+(?:across|by)\s+regions?"),
    ],
    "data-engineer": [
        ("pipelines", "pipelines/etl", r"(?:extracted|read)\s+[^.;]{2,45},?\s+transformed\s+[^.;]{2,45}\s+and loaded\s+[^.;]{2,45}\s+into\s+(?:a |the )?(?:warehouse|database)"),
    ],
    "cloud-devops": [
        ("cicd", "cicd/ci-cd", r"automated\s+(?:the )?build,?\s+test,?\s+and\s+(?:deploy|deployment)\s+(?:steps?\s+)?(?:on|for)\s+(?:every|each)\s+(?:commit|push|merge)"),
    ],
    "frontend": [
        ("responsive", None, r"(?:implemented|built|designed)\s+[^.;]{1,45}\blayouts?\s+that\s+adapt(?:ed|s)?\s+to\s+(?:mobile and desktop|different screen (?:sizes|widths))"),
    ],
    "ai-ml:applied-ai": [
        ("integration", "integration/model-api", r"connected\s+[^.;]{1,52}\s+to\s+(?:an? )?(?:llm|model)\s+(?:service|endpoint)"),
    ],
    "ai-ml:rag": [
        ("retrieval", "retrieval/vector-search", r"(?:retrieved|ranked)\s+(?:the )?(?:closest|nearest|most similar)\s+(?:document )?(?:chunks|passages)\s+(?:by|using)\s+(?:cosine|vector|embedding)\s+similarity"),
    ],
    "ai-ml:agents": [
        ("tools", "tools/function-calling", r"(?:connected|configured|implemented)\s+[^.;]{1,55}\b(?:assistant|agent)\b[^.;]{0,25}\s+to\s+(?:invoke|call)\s+(?:external|registered)\s+functions"),
    ],
    "ai-ml:nlp": [
        ("text", "text/tokenization", r"(?:implemented|built|wrote|applied)\s+(?:(?:a|custom|word.level|subword)\s+){0,3}tokeni[sz]ers?\b|tokeni[sz]ed\s+(?:the |[\d,]+\s+)?(?:movie |customer )?(?:reviews|sentences|documents|text)\b"),
        ("tasks", "tasks/text-classification", r"(?:trained|built|implemented|developed)\s+[^.;]{0,55}\b(?:sentiment|text) classifier\b|(?:classified|categori[sz]ed)\s+(?:movie |customer |product )?(?:reviews|text|messages|documents)\s+(?:as|into)\s+[^.;]{2,55}\b(?:negative|positive|classes|labels)\b"),
        ("adaptation", "adaptation/held-out-evaluation", r"(?:evaluated|tested|measured)\s+[^.;]{0,45}\b(?:model|classifier|predictions|performance)\b[^.;]{0,55}\b(?:held.out|unseen|separate test)\b"),
    ],
    "ai-ml:voice": [
        ("asr", "asr/speech-recognition", r"(?:converted|transcribed)\s+(?:spoken audio|speech|voice recordings|audio recordings)\s+(?:to|into)\s+(?:plain )?text"),
    ],
    "ai-ml:vision": [
        ("detection", "detection/object-detection", r"(?:trained|built|implemented)\s+[^.;]{1,45}\b(?:model|detector)\b\s+to\s+locate\s+objects\s+in\s+images"),
    ],
    "ai-ml:ml": [
        ("evaluation", "evaluation/cross-validation", r"(?:evaluated|validated|tested)\s+[^.;]{1,45}\s+(?:with|using|across)\s+(?:[\d]+|five|ten)\s+(?:stratified\s+)?folds?"),
    ],
    "ai-ml:mlops": [
        ("lifecycle", "lifecycle/model-versioning", r"(?:assigned|recorded|tracked)\s+(?:a |unique )?version(?: IDs?|s)?\s+(?:for|to)\s+(?:each|every)\s+(?:trained |released )?model"),
    ],
}

COMPILED = {
    role: [(criterion, topic, re.compile(r"(?:^|[:—])\s*(?:I\s+)?(?:" + pattern + r")", re.I))
           for criterion, topic, pattern in rules]
    for role, rules in RULES.items()
}
NEGATIVE = re.compile(
    r"^\s*(?:example|sample answer|job description|assignment prompt|requirements)\s*:|"
    r"\b(?:did not|didn.t|never|without|planned|intend\w*|example of|read about|copied)\b|"
    r"\bread\s+(?:(?:a|an|the)\s+)?(?:article|paper|case study|tutorial|example)\b", re.I
)


def contextual_matches(role, clauses):
    matches = {}
    practical = [clause for clause in clauses if not LIST_OR_EXPOSURE.search(clause)
                 and not NEGATIVE.search(clause)]
    for criterion, topic, pattern in COMPILED[role]:
        evidence = next((clause[:240] for clause in practical if pattern.search(clause)), None)
        if evidence:
            matches.setdefault(criterion, evidence)
            if topic:
                matches[topic] = evidence
    return matches


def project_equivalent(role, evidence):
    # A concrete task can establish reuse only when it describes the same
    # deliverable as the role's portfolio, or an implemented classifier.
    return re.search(ROLE_ARTIFACTS[role], evidence, re.I) or (
        role == "ai-ml:nlp" and re.search(r"\b(?:model|classifier|pipeline|RNN)\b", evidence, re.I)
    )
