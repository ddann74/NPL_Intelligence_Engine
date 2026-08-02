"""
Key-moment detection patterns for the NPL NSW Intelligence Engine.

Ported from the source production report, section 3.3 ("Detection Patterns").
These are intentionally simple regex matches on transcript text — the first
detection layer (TubePilot MCP-style pattern matching). AI-powered detection
(YouTube Vision MCP) is a separate, higher-accuracy path layered on top later;
see PRD.md section 6.2 for the plan to measure real precision/recall/F1 for
these patterns against a labeled fixture set (TASKS.md, not yet done as of
this file's creation).
"""

import re

PATTERNS = {
    "goal": [
        r"(?i)\b(goals?|scores?|scored|headers?|heads?|volleys?|finish(?:es|ed)?|strikes?|nets?)\b",
        r"(?i)(past the keeper|equaliser|equalizer|leveller)",
    ],
    "yellow_card": [
        r"(?i)(yellow card|yellow|booking|booked|goes into the book|shown a yellow)",
    ],
    "red_card": [
        r"(?i)(red card|sent off|dismissed|straight red|second yellow)",
    ],
    "substitution": [
        r"(?i)(substitution|replaces|comes on|makes way|is replaced by)",
    ],
    "penalty": [
        r"(?i)(penalty|spot kick|from the spot|penalty awarded|points to the spot|"
        r"awards? (the|a) penalty|signals? for (the|a) penalty)",
    ],
    "own_goal": [
        r"(?i)(own goal|into his own net|deflected past his own keeper|into their own net)",
    ],
}

# Compile once at import time so callers don't pay re.compile cost per call.
_COMPILED = {
    event_type: [re.compile(p) for p in patterns]
    for event_type, patterns in PATTERNS.items()
}


def classify(text: str):
    """
    Return a list of event types whose patterns match anywhere in `text`.
    A single line of commentary can match more than one type (e.g. a line
    describing both a red card and a resulting penalty) — callers decide
    how to handle multi-matches.

    Exception: "own_goal" takes precedence over "goal". Own-goal commentary
    (e.g. "that's an own goal") will always also contain the bare word "goal",
    which would otherwise double-count it as a regular goal too. This was a
    real false-positive found by scripts/score_detection.py against
    fixtures/labeled_moments.json — see ralph/PROGRESS.log iteration 17.
    """
    matches = []
    for event_type, compiled_patterns in _COMPILED.items():
        if any(p.search(text) for p in compiled_patterns):
            matches.append(event_type)
    if "own_goal" in matches and "goal" in matches:
        matches.remove("goal")
    if "red_card" in matches and "yellow_card" in matches:
        # "second yellow" / "shown a second yellow" is a dismissal, not a caution — the
        # bare "yellow" keyword shouldn't also fire. Found via score_detection.py, see
        # ralph/PROGRESS.log iteration 17.
        matches.remove("yellow_card")
    return matches
