"""
Which team and which players a commentary line is about.

Names come from a roster: the two teams in the match, and their players when a SofaScore
folder, a match report or the user supplies them. With no roster, only the full names of
NPL NSW clubs are recognised, and no players.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

# Names commentators use for the clubs on mens.nplnsw.com.au/clubs/ (read 1 January 2027).
CLUBS: dict[str, list[str]] = {
    "APIA Leichhardt": ["apia", "leichhardt"],
    "Blacktown City": ["blacktown"],
    "Manly United": ["manly"],
    "Marconi Stallions": ["marconi", "stallions"],
    "NWS Spirit": ["nws spirit", "north west sydney spirit", "spirit fc"],
    "Rockdale Ilinden": ["rockdale", "ilinden", "rockdale city suns"],
    "SD Raiders": ["sd raiders", "raiders"],
    "St George City": ["st george city", "saint george city"],
    "St George FC": ["st george fc", "st george saints", "saint george saints"],
    "Sutherland Sharks": ["sutherland", "sharks"],
    "Sydney FC": ["sydney fc"],
    "Sydney Olympic": ["sydney olympic", "olympic"],
    "Sydney United 58": ["sydney united", "united 58"],
    "UNSW": ["unsw", "university of nsw"],
    "Western Sydney Wanderers": ["western sydney wanderers", "wanderers"],
    "Wollongong Wolves": ["wollongong", "wolves"],
}
_GENERIC = {
    "fc", "sc", "city", "town", "club", "football", "the", "of", "st", "saint", "north", "west", "south",
    "east", "western", "eastern", "sydney", "academy", "youth", "nsw", "university", "58", "ii", "first", "grade",
}
# Surnames that are also everyday words need a capital letter in the middle of a sentence.
_EVERYDAY = {
    "rose", "rule", "wells", "cop", "long", "young", "white", "brown", "green", "black", "king", "cross", "post",
    "ball", "wing", "little", "short", "strong", "price", "best", "gray", "grey", "hill", "wood", "woods", "stone",
    "field", "fields", "day", "may", "will", "mark", "grant", "chance", "power", "sharp", "swift", "court", "love",
    "low", "waters", "banks", "bush", "park", "parks", "page", "read", "street", "west", "north", "moon", "ward",
}


def _words(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.replace("'s", "").lower()))


def same_team(a: str, b: str) -> bool:
    """SofaScore, match reports and people all name clubs differently."""
    a, b = _words(a), _words(b)
    if not a or not b:
        return False
    if a == b:
        return True
    return _club(a) is not None and _club(a) == _club(b)


def _club(name: str) -> str | None:
    """The known club a longer or shorter name belongs to, longest alias first."""
    best: tuple[int, str] | None = None
    for club, aliases in CLUBS.items():
        for alias in [_words(club), *aliases]:
            if re.search(rf"\b{re.escape(alias)}\b", name) and (best is None or len(alias) > best[0]):
                best = (len(alias), club)
    return best[1] if best else None


@dataclass
class Mentions:
    team: str | None  # the team the line is mainly about
    teams: list[str]
    players: list[str]


@dataclass
class Roster:
    teams: list[str] = field(default_factory=list)
    players: dict[str, str] = field(default_factory=dict)  # full name -> team ("" if unknown)

    def __post_init__(self) -> None:
        self._team_patterns = self._build_team_patterns()
        self._surnames: dict[str, list[str]] = {}
        for name in self.players:
            parts = _words(name).split()
            if parts:
                self._surnames.setdefault(parts[-1], []).append(name)

    def _build_team_patterns(self) -> list[tuple[re.Pattern, str]]:
        names = self.teams or list(CLUBS)
        aliases: dict[str, set[str]] = {}
        for name in names:
            words = _words(name)
            own = {words}
            club = _club(words)
            if club:
                own.update(CLUBS[club])
            if self.teams:  # two known teams: "United" can only be one of them
                own.update(w for w in words.split() if len(w) > 2 and w not in _GENERIC)
            aliases[name] = own
        patterns = []
        for name, own in aliases.items():
            others = set().union(*(a for n, a in aliases.items() if n != name)) if len(aliases) > 1 else set()
            for alias in own - others:
                patterns.append((re.compile(rf"\b{re.escape(alias)}\b"), name))
        # Longest first, so "sydney united" is used up before "united" is tried.
        return sorted(patterns, key=lambda p: -len(p[0].pattern))

    def _player_hits(self, text: str) -> list[tuple[int, str]]:
        tokens = [(m.start(), m.group()) for m in re.finditer(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", text)]
        lowered = [re.sub(r"['’]s$", "", t.lower()) for _, t in tokens]
        hits = []
        for i, (pos, token) in enumerate(tokens):
            word = lowered[i].replace("'", "").replace("’", "")
            for part in {word, word.split("-")[-1]}:
                match = self._surnames.get(part)
                if match is None and len(part) >= 6:
                    # Automatic captions misspell names: accept a close spelling of a long surname.
                    close = [s for s in self._surnames if len(s) >= 6 and s[0] == part[0]
                             and SequenceMatcher(None, s, part).ratio() >= 0.84]
                    match = self._surnames[close[0]] if len(close) == 1 else None
                if not match:
                    continue
                first_names = {n: _words(n).split()[0] for n in match}
                full = [n for n in match if i and lowered[i - 1] == first_names[n]]
                if full:
                    hits.append((pos, full[0]))
                elif len(match) == 1:
                    starts_sentence = not text[:pos].strip() or text[:pos].rstrip()[-1] in ".!?"
                    if part in _EVERYDAY and (not token[0].isupper() or starts_sentence):
                        continue
                    hits.append((pos, match[0]))
                break
        return hits

    def find(self, text: str, event_type: str | None = None) -> Mentions:
        # Keep length equal to `text` so positions from both searches can be compared.
        rest = re.sub(r"[^\w]|_", " ", text.lower())
        if len(rest) != len(text):
            rest = re.sub(r"[^\w]|_", " ", text)
        hits: list[tuple[int, str, str | None]] = []
        for pattern, team in self._team_patterns:
            for m in pattern.finditer(rest):
                hits.append((m.start(), team, None))
            rest = pattern.sub(lambda m: " " * len(m.group()), rest)
        for pos, player in self._player_hits(text):
            hits.append((pos, self.players[player], player))
        hits.sort(key=lambda h: h[0])

        main = hits
        if event_type == "save":
            # "Krslovic's shot is saved by Kalac": the save belongs to Kalac's team.
            by = re.search(r"\b(?:sav\w+|stop|denied|parried|kept out) (?:by|from|for) ", text, re.I)
            main = [h for h in hits if by and by.end() <= h[0] <= by.end() + 20] or hits
        team = next((h[1] for h in main if h[1]), None)
        return Mentions(
            team=team,
            teams=list(dict.fromkeys(h[1] for h in hits if h[1])),
            players=list(dict.fromkeys(h[2] for h in hits if h[2])),
        )
