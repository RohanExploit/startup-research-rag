"""Query polarity & domain synonym normalization for deterministic routing and SQL templates.

Fixes:
  - Negated pass/clear queries ("did not pass", "didn't pass", "not passed",
    "have not cleared", "not cleared") so they never match positive PASS counts.
  - Double-negation restoration ("not failed", "did not fail", "didn't fail")
    so they resolve back to positive PASS polarity.
  - Academic domain synonyms ("paper" -> "subject", "scoring >= N" / "N or higher"
    -> canonical SGPA threshold form, "marksheet"/"scorecard" -> "result", etc.).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re


@dataclass
class NormalizedQuery:
    raw: str
    canonical: str
    negated: bool = False
    negation_terms: list[str] = field(default_factory=list)
    synonyms_applied: dict[str, str] = field(default_factory=dict)


# Double-negation phrases that restore positive PASS polarity.
_DOUBLE_NEG_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:did\s+not|didn['’]t|have\s+not|haven['’]t|has\s+not|hasn['’]t|who\s+have\s+not|who\s+did\s+not|not)\s+fail(?:ed)?\b", re.IGNORECASE), "passed"),
    (re.compile(r"\bno\s+backlogs?\b", re.IGNORECASE), "passed"),
    (re.compile(r"\bzero\s+failures?\b", re.IGNORECASE), "passed"),
]

# Negated positive phrases that invert PASS/CLEAR polarity into FAIL.
_NEGATED_PASS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:did\s+not|didn['’]t|do\s+not|don['’]t|have\s+not|haven['’]t|has\s+not|hasn['’]t|could\s+not|couldn['’]t|not)\s+pass(?:ed)?\b", re.IGNORECASE), "failed"),
    (re.compile(r"\b(?:did\s+not|didn['’]t|have\s+not|haven['’]t|has\s+not|hasn['’]t|not)\s+clear(?:ed)?\b", re.IGNORECASE), "failed"),
    (re.compile(r"\bunable\s+to\s+(?:pass|clear)\b", re.IGNORECASE), "failed"),
]

# General negation tokens tracked for polarity inspection.
_NEGATION_MARKERS = re.compile(
    r"\b(?:did\s+not|didn['’]t|not\s+passed|not\s+pass|not\s+cleared|failed|fail|without|excluding)\b",
    re.IGNORECASE,
)

# Synonym rules applied with word boundaries.
_SYNONYM_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bpapers\b", re.IGNORECASE), "subjects", "papers->subjects"),
    (re.compile(r"\bpaper\b", re.IGNORECASE), "subject", "paper->subject"),
    (re.compile(r"\bcourses\b", re.IGNORECASE), "subjects", "courses->subjects"),
    (re.compile(r"\bcourse\b", re.IGNORECASE), "subject", "course->subject"),
    (re.compile(r"\bmarksheets?\b", re.IGNORECASE), "result", "marksheet->result"),
    (re.compile(r"\bscorecards?\b", re.IGNORECASE), "result", "scorecard->result"),
    (re.compile(r"\bkts?\b", re.IGNORECASE), "backlog", "kt->backlog"),
    (re.compile(r"\bbacklogs\b", re.IGNORECASE), "backlog", "backlogs->backlog"),
    (re.compile(r"\bcgpa\b", re.IGNORECASE), "sgpa", "cgpa->sgpa"),
    # Normalize "scoring >= 8.0", "scoring 8.0 or higher", "scoring at least 8" -> "sgpa >= 8.0"
    (
        re.compile(
            r"\b(?:scoring|scored|with|having|getting|got)\s*(?:>=|at\s*least|minimum(?:\s+of)?)\s*(\d+(?:\.\d+)?)\s*(?:sgpa)?\b",
            re.IGNORECASE,
        ),
        r"sgpa >= \1",
        "scoring_ge->sgpa >=",
    ),
    (
        re.compile(
            r"\b(?:scoring|scored|with|having|getting|got)\s+(\d+(?:\.\d+)?)\s*(?:or\s+(?:higher|more|above))\s*(?:sgpa)?\b",
            re.IGNORECASE,
        ),
        r"sgpa >= \1",
        "scoring_or_higher->sgpa >=",
    ),
    (
        re.compile(
            r"\b(\d+(?:\.\d+)?)\s+(?:or\s+(?:higher|more|above))\s+sgpa\b",
            re.IGNORECASE,
        ),
        r"sgpa >= \1",
        "n_or_higher_sgpa->sgpa >=",
    ),
]


def normalize_query(question: str) -> NormalizedQuery:
    """Normalize a raw user query into a polarity-safe canonical form."""
    raw = question or ""
    canonical = re.sub(r"\s+", " ", raw.strip())
    negation_terms: list[str] = []
    synonyms_applied: dict[str, str] = {}
    double_negated = False

    # 1. Double-negation restoration FIRST ("not failed" -> "passed")
    for pat, repl in _DOUBLE_NEG_PATTERNS:
        m = pat.search(canonical)
        if m:
            double_negated = True
            synonyms_applied[m.group(0)] = repl
            canonical = pat.sub(repl, canonical)

    # 2. Negated pass/clear inversion ("did not pass", "not cleared" -> "failed")
    negated_pass_hit = False
    for pat, repl in _NEGATED_PASS_PATTERNS:
        m = pat.search(canonical)
        if m:
            negated_pass_hit = True
            negation_terms.append(m.group(0).lower())
            synonyms_applied[m.group(0)] = repl
            canonical = pat.sub(repl, canonical)

    # 3. Domain synonyms
    for pat, repl, label in _SYNONYM_RULES:
        if pat.search(canonical):
            src_key, dst_val = label.split("->", 1)
            synonyms_applied[src_key] = dst_val
            canonical = pat.sub(repl, canonical)

    # Clean up redundant "sgpa >= X sgpa"
    canonical = re.sub(r"\bsgpa\s*>=\s*(\d+(?:\.\d+)?)\s+sgpa\b", r"sgpa >= \1", canonical, flags=re.IGNORECASE)
    canonical = re.sub(r"\s+", " ", canonical).strip()

    # 4. Track negation state
    if not double_negated:
        for m in _NEGATION_MARKERS.finditer(canonical):
            term = m.group(0).lower()
            if term not in negation_terms:
                negation_terms.append(term)
        negated = negated_pass_hit or bool(negation_terms)
    else:
        negated = False

    return NormalizedQuery(
        raw=raw,
        canonical=canonical,
        negated=negated,
        negation_terms=negation_terms,
        synonyms_applied=synonyms_applied,
    )
