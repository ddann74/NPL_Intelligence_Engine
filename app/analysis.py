"""
What the commentators talk about: who is named most, praise against criticism, and where
the excitement peaks. Praise and criticism are counted from word lists, so sarcasm and
"not bad" style phrases can be misread; the matching lines are returned so they can be checked.
"""

import re
from collections import Counter

from app.commentary import Cue, format_time
from app.entities import Roster

_PRAISE = re.compile(
    r"\b(brilliant|superb|excellent|outstanding|fantastic|wonderful|magnificent|terrific|great|lovely|beautiful(?:ly)?|"
    r"gorgeous|sublime|classy|quality|clinical|composed|composure|sensational|impressive|well (?:done|played|worked|taken|timed|struck)|"
    r"good (?:work|play|ball|run|feet|save|defending|pressing|touch|tackle|header|cross|pass|delivery|vision|hands|effort|strike)|"
    r"perfect|superbly|brilliantly|smart|clever|instrumental|dangerous|lively|solid)\b", re.I)
_CRITICISM = re.compile(
    r"\b(poor|terrible|awful|dreadful|sloppy|careless|wasteful|lazy|shocking|disappointing|clumsy|reckless|rash|"
    r"mistake|error|blunder|howler|gives? it away|gave it away|given it away|should have (?:scored|done better|buried)|"
    r"could have done better|has to (?:score|do better)|needs to do better|bad (?:touch|pass|ball|tackle|mistake|miss|challenge|decision)|"
    r"wasted|caught out|at fault|nervous|shaky|squandered|off the pace|heavy touch)\b", re.I)
_NEGATED = re.compile(r"\b(?:not|isn't|wasn't|never|hardly|no)\b(?:\W+\w+){0,2}\W*$", re.I)
_INTENSE = re.compile(
    r"\b(go+a+l+|scores|what a|oh+|wow|unbelievable|incredible|sensational|brilliant|superb|stunning|magnificent|"
    r"amazing|extraordinary|drama(?:tic)?|chance|penalty|red card|sent off|crossbar|so close|save|yes|goodness|my word)\b", re.I)
_STRETCHED = re.compile(r"([a-z])\1{2,}", re.I)


def _count(pattern: re.Pattern, text: str) -> int:
    return sum(1 for m in pattern.finditer(text) if not _NEGATED.search(text[: m.start()]))


def _excitement(cue: Cue) -> float:
    shouted = [w for w in re.findall(r"\b[A-Z]{4,}\b", cue.text) if w not in {"APIA", "UNSW"}]
    return (
        2 * min(len(_INTENSE.findall(cue.text)), 4)
        + min(cue.text.count("!"), 3)
        + 2 * min(len(_STRETCHED.findall(cue.text)), 2)
        + min(len(shouted), 3)
    )


def analyse(cues: list[Cue], roster: Roster, bucket_seconds: int = 60) -> dict:
    players: Counter = Counter()
    teams: Counter = Counter()
    tone: dict[str, dict] = {}
    for cue in cues:
        found = roster.find(cue.text)
        players.update(found.players)
        teams.update(found.teams)
        praise, criticism = _count(_PRAISE, cue.text), _count(_CRITICISM, cue.text)
        if not (praise or criticism):
            continue
        for name in found.players or found.teams:
            entry = tone.setdefault(name, {"praise": 0, "criticism": 0, "lines": []})
            entry["praise"] += praise
            entry["criticism"] += criticism
            if len(entry["lines"]) < 5:
                entry["lines"].append({"timestamp": format_time(cue.start), "text": cue.text})

    def rows(counts: Counter, is_player: bool) -> list[dict]:
        return [
            {
                "name": name,
                "team": (roster.players.get(name) or None) if is_player else name,
                "mentions": n,
                "praise": tone.get(name, {}).get("praise", 0),
                "criticism": tone.get(name, {}).get("criticism", 0),
                "lines": tone.get(name, {}).get("lines", []),
            }
            for name, n in counts.most_common(30)
        ]

    timed = [c for c in cues if c.start is not None]
    buckets: list[dict] = []
    if timed:
        size = bucket_seconds
        totals = [0.0] * (int(max(c.start for c in timed) // size) + 1)
        loudest: dict[int, tuple[float, str]] = {}
        for cue in timed:
            i = int(cue.start // size)
            value = _excitement(cue)
            totals[i] += value
            if value > loudest.get(i, (0, ""))[0]:
                loudest[i] = (value, cue.text)
        top = max(totals) or 1
        buckets = [
            {"start": i * size, "timestamp": format_time(i * size), "level": round(100 * t / top),
             "line": loudest.get(i, (0, ""))[1]}
            for i, t in enumerate(totals)
        ]
    peaks = sorted((b for b in buckets if b["level"] > 0), key=lambda b: -b["level"])[:5]
    return {
        "lines": len(cues),
        "players": rows(players, True),
        "teams": rows(teams, False),
        "excitement": buckets,
        "peaks": peaks,
    }
