"""
Extracts a match-clock minute from a single line of match-report text.

This is deliberately separate from app/patterns.py's classify() — classify()
answers "what kind of event is this," this answers "when in the match did it
happen." Both operate on the same report lines app/match_report.py produces.

Per explicit user decision (not inferred): every line that contains ANY
temporal language gets a best-guess single minute, never a bare "unparseable"
result for a vague phrase - "in the second half" becomes an estimated minute,
not a refusal. Lines with NO temporal language at all (e.g. "Martinez was
shown a yellow card for a late challenge on the edge of the box.") still
correctly return None - there is nothing to guess from there at all, which is
a different situation from a vague-but-present time reference.

Every returned minute carries a confidence:
  - "exact": the text gave a real number ("12th minute", "90+3").
  - "estimated": derived from an assumption this module documents openly -
    90-minute regulation length, a default stoppage-time length, or the
    midpoint of a half when only "first half"/"second half" was said.

These assumptions are UNCONFIRMED conventions, not facts about any specific
real match - a match report is very unlikely to state its own stoppage-time
length in a single line, so DEFAULT_STOPPAGE_MINUTES is a guess, isolated
here (not scattered through the regexes below) so it's easy to find and
change.
"""

import re
from dataclasses import dataclass

MATCH_REGULATION_MINUTES = 90
HALF_LENGTH_MINUTES = 45

# UNCONFIRMED placeholder - real added time varies match to match and this
# module has no way to know the real figure for a given match from report
# text alone. 3 is a plausible average for open play, nothing more.
DEFAULT_STOPPAGE_MINUTES = 3


@dataclass
class ParsedMinute:
    minute: float
    confidence: str  # "exact" or "estimated"


_EXPLICIT_STOPPAGE_RE = re.compile(r"(\d+)\s*\+\s*(\d+)")
_EXPLICIT_MINUTE_RE = re.compile(r"\b(\d{1,3})(?:st|nd|rd|th)?\s*minute\b", re.I)
# "scored in the 20th when..." and "(Krslovic 17')", both common in NPL NSW reports.
_BARE_ORDINAL_RE = re.compile(r"\bin the (\d{1,3})(?:st|nd|rd|th)(?=\s*(?:[.,;]|when\b|after\b|through\b|as\b|with\b|from\b|$))", re.I)
_APOSTROPHE_RE = re.compile(r"\b(\d{1,3})['’′](?!\w)")
_STOPPAGE_WORD_RE = re.compile(r"\b(stoppage time|injury time|added time)\b", re.I)
_FIRST_HALF_RE = re.compile(r"\b(first half|1st half)\b", re.I)
_SECOND_HALF_RE = re.compile(r"\b(second half|2nd half)\b", re.I)

# Match commentary favours spelled-out numbers for small round figures
# ("with twenty minutes remaining") over digits far more often than not -
# the real SampleMatchReportFetcher fixture text does exactly this, which a
# digits-only \d{1,3} pattern silently missed entirely (caught by
# tests/test_match_time.py, not assumed up front). Deliberately not
# exhaustive - covers common round numbers used in this kind of phrase, not
# every possible spelled-out integer.
_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "twenty-five": 25, "thirty": 30,
    "thirty-five": 35, "forty": 40, "forty-five": 45,
}

_REMAINING_RE = re.compile(
    r"\b(\d{1,3}|" + "|".join(_NUMBER_WORDS) + r")\s*minutes?\s*remaining\b", re.I
)


def _to_number(token: str) -> float:
    if token.isdigit():
        return float(token)
    return float(_NUMBER_WORDS[token.lower()])


def extract_minute(text: str) -> ParsedMinute | None:
    """Returns the best-guess match-minute for one report line, or None if
    the line contains no temporal language at all. Checked most-specific-
    first so e.g. "second half stoppage time" doesn't get caught by the
    bare "second half" rule before the stoppage-specific one runs."""

    # "90+3" / "45 + 2" - already exact, nothing to guess.
    m = _EXPLICIT_STOPPAGE_RE.search(text)
    if m:
        return ParsedMinute(minute=float(m.group(1)) + float(m.group(2)), confidence="exact")

    # "12th minute" / "65 minute" - a real number stated outright.
    m = _EXPLICIT_MINUTE_RE.search(text) or _BARE_ORDINAL_RE.search(text) or _APOSTROPHE_RE.search(text)
    if m:
        return ParsedMinute(minute=float(m.group(1)), confidence="exact")

    # Stoppage time tied to a specific half.
    if _STOPPAGE_WORD_RE.search(text):
        if _FIRST_HALF_RE.search(text):
            return ParsedMinute(minute=HALF_LENGTH_MINUTES + DEFAULT_STOPPAGE_MINUTES, confidence="estimated")
        # Bare "stoppage time" with no half named defaults to second-half
        # stoppage - by far the more common usage in match commentary, and
        # the only way this function can return a single number rather than
        # refusing, per the "always compute a best guess" decision.
        return ParsedMinute(minute=MATCH_REGULATION_MINUTES + DEFAULT_STOPPAGE_MINUTES, confidence="estimated")

    # "with twenty minutes remaining [in the first/second half]" - resolved
    # against whichever half is named, or full-time if none is.
    m = _REMAINING_RE.search(text)
    if m:
        remaining = _to_number(m.group(1))
        if _FIRST_HALF_RE.search(text):
            return ParsedMinute(minute=HALF_LENGTH_MINUTES - remaining, confidence="estimated")
        return ParsedMinute(minute=MATCH_REGULATION_MINUTES - remaining, confidence="estimated")

    # Bare "in the first/second half" with no further precision - the
    # midpoint is the single number that minimizes worst-case error.
    if _FIRST_HALF_RE.search(text):
        return ParsedMinute(minute=HALF_LENGTH_MINUTES / 2, confidence="estimated")
    if _SECOND_HALF_RE.search(text):
        return ParsedMinute(minute=(HALF_LENGTH_MINUTES + MATCH_REGULATION_MINUTES) / 2, confidence="estimated")

    return None
