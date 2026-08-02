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
        r"(?i)(goal|scores|scored|header|volley|finish|strike|net|past the keeper)",
        r"(?i)(equaliser|equalizer|leveller)",
    ],
    "yellow_card": [
        r"(?i)(yellow card|yellow|booking|goes into the book|shown a yellow)",
    ],
    "red_card": [
        r"(?i)(red card|sent off|dismissed|straight red|second yellow)",
    ],
    "substitution": [
        r"(?i)(substitution|replaces|comes on|makes way|is replaced by)",
    ],
    "penalty": [
        r"(?i)(penalty|spot kick|from the spot|penalty awarded)",
    ],
    "own_goal": [
        r"(?i)(own goal|into his own net|deflected past his own keeper)",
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
    """
    matches = []
    for event_type, compiled_patterns in _COMPILED.items():
        if any(p.search(text) for p in compiled_patterns):
            matches.append(event_type)
    return matches
