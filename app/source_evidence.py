"""Conservative normalization for source-backed quotation checks."""

import re
import unicodedata


_PUNCTUATION_EQUIVALENTS = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "―": "-",
    "\u00ad": "", "\u200b": "", "\ufeff": "",
})


def normalize_source_evidence(value: str) -> str:
    """Normalize Unicode and layout while retaining meaningful wording/punctuation."""
    value = unicodedata.normalize("NFKC", value).translate(_PUNCTUATION_EQUIVALENTS)
    value = re.sub(r"\s*-\s*", "-", value)
    return " ".join(value.casefold().split())


def source_contains_quote(source: str | None, quote: str) -> bool:
    if not source or not quote.strip():
        return False
    normalized_quote = normalize_source_evidence(quote)
    return bool(normalized_quote) and normalized_quote in normalize_source_evidence(source)


def has_explicit_multiple_openings(quote: str) -> bool:
    normalized = normalize_source_evidence(quote)
    return bool(re.search(
        r"\b(two|2|multiple|several|three|3|four|4)\s+(separate\s+)?(job\s+)?"
        r"(roles?|positions?|openings?|vacancies)\b|"
        r"\b(openings?|vacancies)\s+(for|include)\s+(two|2|multiple|several|three|3|four|4)\b",
        normalized,
    ))
