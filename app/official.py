"""
Official match records to check the commentary against.

Two sources: the CSV files saved by the user's own sofascore-scraper project, read straight
from disk (read-only, nothing is sent anywhere), and the "Match Stats" block at the end of
an NPL NSW match report.
"""

import csv
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.commentary import format_time
from app.entities import Roster, same_team
from app.patterns import Moment

# Middle value of the gap between kick-off and the second-half restart in the 20 matches of
# the user's data that have both times read from the video (range 3,553 to 4,009 seconds).
TYPICAL_RESTART_GAP = 3750


@dataclass
class Incident:
    event_type: str
    minute: int
    added: int = 0
    team: str | None = None
    player: str | None = None

    @property
    def label(self) -> str:
        return f"{self.minute}+{self.added}'" if self.added else f"{self.minute}'"


@dataclass
class MatchRecord:
    source: str
    home: str
    away: str
    score: str
    date: str = ""
    event_id: str | None = None
    incidents: list[Incident] = field(default_factory=list)
    players: dict[str, str] = field(default_factory=dict)
    kickoff_s: float | None = None
    second_half_s: float | None = None
    kickoff_estimated: bool = False

    @property
    def missing_goals(self) -> int:
        """Goals in the score that the record does not list. Some records are incomplete."""
        numbers = re.fullmatch(r"\s*(\d+)\s*[-–]\s*(\d+)\s*", self.score)
        listed = sum(i.event_type in ("goal", "own_goal") for i in self.incidents)
        return max(0, int(numbers[1]) + int(numbers[2]) - listed) if numbers else 0

    def roster(self) -> Roster:
        return Roster(teams=[self.home, self.away], players=dict(self.players))


# ---------------------------------------------------------------- SofaScore folder

def sofascore_folder() -> Path | None:
    """SOFASCORE_DIR if set, else a sofascore-scraper folder next to this project."""
    chosen = os.environ.get("SOFASCORE_DIR")
    base = Path(chosen) if chosen else Path(__file__).resolve().parents[2] / "sofascore-scraper"
    for folder in (base / "output", base):
        if folder.is_dir():
            return folder
    return None


def _rows(path: Path) -> list[dict]:
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def _team_folders(root: Path) -> list[Path]:
    return sorted(p for pattern in ("team_*", "*/team_*") for p in root.glob(pattern) if p.is_dir())


def _number(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def find_event_id(root: Path, video_id: str) -> str | None:
    for folder in _team_folders(root):
        for name in ("videos_user.csv", "videos.csv"):
            for row in _rows(folder / name):
                if row.get("video_id") == video_id and row.get("event_id"):
                    return row["event_id"]
    return None


def list_matches(root: Path) -> list[dict]:
    """Every match in the folder, newest first."""
    found: dict[str, dict] = {}
    for folder in _team_folders(root):
        for row in _rows(folder / "match_list.csv"):
            if row.get("event_id"):
                found[row["event_id"]] = {k: row.get(k, "") for k in ("event_id", "date", "home", "away", "score")}
    return sorted(found.values(), key=lambda r: r["date"], reverse=True)


def _video_times(folders: list[Path], event_id: str, video_id: str | None) -> tuple[float | None, float | None]:
    """Kick-off and restart positions, hand-marked times first."""
    for name in ("video_times_user.csv", "video_times_read.csv", "video_times_auto.csv", "video_times_api.csv"):
        for folder in folders:
            for row in _rows(folder / name):
                if row.get("event_id") != event_id or (video_id and row.get("video_id") != video_id):
                    continue
                kickoff = _number(row.get("kickoff_s") or row.get("kickoff_video_s"))
                restart = _number(row.get("second_half_s") or row.get("second_half_video_s"))
                if kickoff is not None or restart is not None:
                    return kickoff, restart
    return None, None


def _sofascore_type(row: dict) -> str | None:
    kind, cls = row.get("type"), row.get("class")
    if kind == "goal":
        return "own_goal" if cls == "ownGoal" else "goal"
    if kind == "card":
        return {"yellow": "yellow_card", "red": "red_card", "yellowRed": "red_card"}.get(cls or "")
    return {"substitution": "substitution", "inGamePenalty": "penalty"}.get(kind or "")


def load_sofascore(root: Path, event_id: str, video_id: str | None = None) -> MatchRecord | None:
    folders = _team_folders(root)
    listing = next(
        (r for f in folders for r in _rows(f / "match_list.csv") if r.get("event_id") == event_id), None
    )
    if listing is None:
        return None
    home, away = listing.get("home", ""), listing.get("away", "")

    rows: list[dict] = []
    lineups: list[dict] = []
    for folder in folders:
        for match in (folder / "matches").glob("*"):
            if match.name.endswith(f"_{event_id}"):
                rows = rows or _rows(match / "incidents.csv")
                lineups = lineups or _rows(match / "lineups.csv")
        rows = rows or [r for r in _rows(folder / "season_incidents.csv") if r.get("event_id") == event_id]

    incidents = []
    for row in rows:
        event_type, minute = _sofascore_type(row), _number(row.get("minute"))
        if event_type is None or minute is None:
            continue
        added = _number(row.get("added")) or 0
        is_home = str(row.get("is_home")).lower()
        incidents.append(Incident(
            event_type, int(minute), int(added) if added < 60 else 0,
            {"true": home, "false": away}.get(is_home), row.get("player") or row.get("player_in") or None,
        ))
    incidents.sort(key=lambda i: (i.minute, i.added))

    kickoff, restart = _video_times(folders, event_id, video_id)
    estimated = kickoff is None and restart is not None
    if estimated:
        kickoff = max(0.0, restart - TYPICAL_RESTART_GAP)
    return MatchRecord(
        source="SofaScore", home=home, away=away, score=listing.get("score", ""), date=listing.get("date", ""),
        event_id=event_id, incidents=incidents,
        players={r["player"]: {"home": home, "away": away}.get(r.get("side", ""), "")
                 for r in lineups if r.get("player")},
        kickoff_s=kickoff, second_half_s=restart, kickoff_estimated=estimated,
    )


# ---------------------------------------------------------------- NPL NSW match report

# Reports are typed by hand, so minutes appear as 17’, ’17, ‘17, 90+5’, 36og’ and 45p’.
# A number followed by a full stop is a shirt number, not a minute.
_MINUTE = re.compile(r"[‘’'′]?\s*(?<!\d)(\d{1,3})(?:\+(\d{1,2}))?(?!\d|\.\s*[^\W\d_])\s*(og|pen|p)?\.?\s*[‘’'′]?", re.I)
_OWN_GOAL = re.compile(r"(?<![a-z])o\.?g\b\.?|\bown goal\b", re.I)
# "Sydney United 58 2 (..." , "UNSW: 0", "Ilinden : 3 (...". The scorers may start on the next line.
_SCORE_LINE = re.compile(r"(?m)^[ \t]*([^\W\d_][^\n:(]*?)[ \t]*:?[ \t]+(\d{1,2})[ \t]*(?:\n[ \t]*)?(?=\(|\n|$)")
# "APIA Leichhardt: 1. Oliver Kalac, ..." and, without its colon, "Blacktown City FC 1. ...".
_SECTION = re.compile(r"(?m)^[ \t]*([^\W\d_][^\n:(,]{2,40}?)[ \t]*(?::|(?=[ \t]\d{1,2}\.))[ \t]*")


def _clean_name(text: str) -> str:
    return re.sub(r"^\W*(?:\d{1,2}\s*[.,])?\s*|[\s,;&(.]+$", "", re.sub(r"\((?:c|gk|p)\)", "", text, flags=re.I)).strip()


def _named_minutes(text: str) -> list[tuple[str, int, int, str]]:
    """(name, minute, added, raw text) for "Ortiz 28’, 34’, Fong 42’"; a bare minute repeats the last name."""
    found, name, end = [], "", 0
    for m in _MINUTE.finditer(text):
        before = text[end:m.start()]
        name = _clean_name(_OWN_GOAL.sub("", before)) or name
        found.append((name, int(m[1]), int(m[2] or 0), before + m.group()))
        end = m.end()
    return found


def parse_report_stats(lines: list[str]) -> MatchRecord | None:
    """Reads the "Match Stats" block: scorers, line-ups, substitutions and cards."""
    start = next((i for i, l in enumerate(lines) if l.strip().lower().rstrip(":") == "match stats"), None)
    if start is None:
        return None
    text = "\n".join(lines[start + 1:])
    scores = list(_SCORE_LINE.finditer(text))[:2]
    if len(scores) < 2:
        return None
    home, away = scores[0].group(1).strip(), scores[1].group(1).strip()
    record = MatchRecord("Match report", home, away, f"{scores[0].group(2)}-{scores[1].group(2)}")

    for m, team in zip(scores, (home, away)):
        scorers = re.match(r"\s*\((.*)", text[m.end():])
        for name, minute, added, raw in _named_minutes(scorers.group(1)) if scorers else []:
            kind = "own_goal" if _OWN_GOAL.search(raw) else "goal"
            record.incidents.append(Incident(kind, minute, added, team, name or None))

    text = text[text.find("\n", scores[1].end()):] if "\n" in text[scores[1].end():] else ""
    sections = list(_SECTION.finditer(text))
    current = None
    for m, following in zip(sections, [*sections[1:], None]):
        heading = m.group(1).strip().lower()
        body = text[m.end(): following.start() if following else len(text)]
        if heading.startswith(("yellow card", "red card")):
            kind = "yellow_card" if heading.startswith("yellow") else "red_card"
            for name, minute, added, _ in _named_minutes(body.split("\n")[0]):
                record.incidents.append(Incident(kind, minute, added, current, name))
            continue
        team = next((t for t in (home, away) if same_team(t, heading)), None)
        if team is None or "used" in heading:
            continue
        current = team
        for replaced_by in re.findall(r"\(([^()]*\d[^()]*)", body):
            for name, minute, added, _ in _named_minutes(replaced_by)[-1:]:
                record.incidents.append(Incident("substitution", minute, added, team, name))
        for name in re.findall(r"\b\d{1,2}\s*[.,]\s*([^\W\d_][^\d,(\n‘]*)", body):
            name = re.sub(r"\s+[’']$", "", name.strip(" .)"))
            if name:
                record.players[name] = team
    record.incidents.sort(key=lambda i: (i.minute, i.added))
    return record


# ---------------------------------------------------------------- Comparison

CHECKED_TYPES = {"goal", "own_goal", "yellow_card", "red_card", "substitution", "penalty"}
# Commentary can run a little ahead of SofaScore's whole minutes, and often lags behind.
_BEFORE_S, _AFTER_S = 75, 150
_BEFORE_MIN, _AFTER_MIN = 2, 2


def incident_second(incident: Incident, record: MatchRecord) -> float | None:
    """Where in the video an official minute falls. "17" means 16:00 to 16:59, so aim for the middle."""
    past = incident.minute + incident.added - 0.5
    if incident.minute <= 45:
        return None if record.kickoff_s is None else max(0.0, record.kickoff_s + past * 60)
    return None if record.second_half_s is None else record.second_half_s + (past - 45) * 60


def _family(event_type: str) -> str:
    return "goal" if event_type == "own_goal" else event_type


def compare(moments: list[Moment], teams: list[str | None], record: MatchRecord) -> dict:
    """Match each official incident to a commentary moment of the same kind at the same time.
    `teams` holds the team worked out for each moment."""
    checked = [(i, m) for i, m in enumerate(moments) if m.event_type in CHECKED_TYPES]
    by_time = any(m.start is not None for _, m in checked) and (
        record.kickoff_s is not None or record.second_half_s is not None
    )
    by_minute = not by_time and any(m.minute is not None for _, m in checked)
    counts = {
        kind: {
            "commentary": sum(_family(m.event_type) == kind for _, m in checked),
            "official": sum(_family(i.event_type) == kind for i in record.incidents),
        }
        for kind in ("goal", "yellow_card", "red_card", "substitution")
    }
    base = {"source": record.source, "home": record.home, "away": record.away, "score": record.score,
            "date": record.date, "counts": counts, "kickoff_estimated": record.kickoff_estimated, "missing_goals": record.missing_goals}
    if not by_time and not by_minute:
        return {**base, "lined_up": False, "confirmed": [], "missed": [], "not_in_record": []}

    def offset(incident: Incident, moment: Moment) -> float | None:
        if by_time:
            at = incident_second(incident, record)
            if at is None or moment.start is None or not -_BEFORE_S <= moment.start - at <= _AFTER_S:
                return None
            return abs(moment.start - at)
        if moment.minute is None:
            return None
        gap = moment.minute - (incident.minute + incident.added)
        return abs(gap) if -_BEFORE_MIN <= gap <= _AFTER_MIN else None

    pairs = sorted(
        (gap + (0.5 if teams[i] and inc.team and not same_team(teams[i], inc.team) else 0), n, i)
        for n, inc in enumerate(record.incidents)
        for i, m in checked
        if _family(inc.event_type) == _family(m.event_type) and (gap := offset(inc, m)) is not None
    )
    matched: dict[int, int] = {}
    used: set[int] = set()
    for _, n, i in pairs:
        # Two substitutions made together are usually one moment in the commentary.
        if n in matched or (i in used and record.incidents[n].event_type != "substitution"):
            continue
        matched[n] = i
        used.add(i)

    def describe(incident: Incident) -> dict:
        at = incident_second(incident, record) if by_time else None
        return {"event_type": incident.event_type, "minute": incident.label, "team": incident.team,
                "player": incident.player, "video_seconds": None if at is None else int(at),
                "timestamp": format_time(at)}

    # A scored penalty is listed as a goal, so penalties are only checked when one is on record.
    has_penalties = any(i.event_type == "penalty" for i in record.incidents)
    return {
        **base,
        "lined_up": True,
        "confirmed": [
            {**describe(record.incidents[n]), "moment": i,
             "team_differs": bool(
                 moments[i].event_type != "own_goal" and record.incidents[n].event_type not in ("own_goal", "substitution")
                 and teams[i] and record.incidents[n].team and not same_team(teams[i], record.incidents[n].team))}
            for n, i in sorted(matched.items())
        ],
        "missed": [describe(inc) for n, inc in enumerate(record.incidents) if n not in matched],
        "not_in_record": [
            i for i, m in checked
            if i not in used and (m.event_type != "penalty" or has_penalties)
            and (m.start if by_time else m.minute) is not None  # no time, so it cannot be looked up
        ],
    }
