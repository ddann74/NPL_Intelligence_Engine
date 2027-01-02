"""
FastAPI application for the NPL NSW Intelligence Engine.

A match is a list of commentary cues plus what is known about it (teams, players, an official
record). Every source - video, pasted transcript, match report, live feed - ends up as one,
so filtering, analysis and checking work the same way on all of them.
"""

import os
import re
import threading
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.analysis import analyse
from app.commentary import Cue, format_time, parse_transcript, youtube_video_id
from app.entities import CLUBS, Roster, same_team
from app.match_report import (
    LeagueReportFetcher, MatchReportFetchError, MatchReportFetcher, SampleMatchReportFetcher, report_cues,
)
from app.match_time import extract_minute
from app.official import (
    MatchRecord, compare, find_event_id, list_matches, load_sofascore, parse_report_stats, sofascore_folder,
)
from app.patterns import EVENT_TYPES, UNSURE, Moment, detect
from app.speech import SAMPLE_RATE, SpeechError, Transcriber
from app.transcript import TRANSCRIPT_FOLDER, SampleTranscriptFetcher, TranscriptFetchError, TranscriptFetcher, VideoTranscriptFetcher
from app.video_anchor import AnchorPoint, interpolate_timestamp, match_chapter_to_event, parse_chapter_markers

APP_VERSION = "0.2.0-dev"
INDEX = Path(__file__).resolve().parent.parent / "index.html"

app = FastAPI(title="NPL NSW Intelligence Engine")

# CORS: localhost only, plus "null" for index.html opened straight from disk.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost",
        "http://localhost:8000",
        "http://127.0.0.1",
        "http://127.0.0.1:8000",
        "null",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

HTTP_URL_RE = re.compile(r"^https?://[^\s/]+")
MAX_LIVE_LINES = 20_000
MAX_SOUND_SECONDS = 30  # one piece of sound; Whisper itself listens in 30-second windows


@dataclass
class Match:
    url: str
    source: str  # "video" | "transcript" | "report" | "live" | "sample"
    cues: list[Cue] = field(default_factory=list)
    video_id: str | None = None
    roster: Roster = field(default_factory=Roster)
    record: MatchRecord | None = None
    found: list[Moment] = field(default_factory=list)
    moments: list[dict] = field(default_factory=list)


# In memory, so everything is forgotten when the server stops (PRD.md 6.4: no database needed).
_MATCHES: dict[str, Match] = {}
_LOCK = threading.Lock()
_TRANSCRIBER = Transcriber()


class KeyMoment(BaseModel):
    id: int
    timestamp: str | None  # position in the video; None when the source gives no time
    video_seconds: int | None
    minute: float | None  # match minute, for written reports
    event_type: str
    description: str
    confidence: float
    unsure: bool
    team: str | None
    teams: list[str]
    players: list[str]
    mentions: int


class AnalyzeMatchResponse(BaseModel):
    status: str
    match_id: str
    source: str
    video_id: str | None
    teams: list[str]
    players: list[str]
    has_record: bool  # an official record is known, so the check can run straight away
    lines: int
    untimed_lines: int
    key_moments_count: int
    key_moments: list[KeyMoment]
    summary: str


class MatchSetup(BaseModel):
    """What is known about the match. All optional: a SofaScore match or a match report
    supplies both teams and their players; typed team names are enough for team filters."""
    teams: list[str] = Field(default=[], max_length=2)
    event_id: str | None = Field(default=None, pattern=r"^\d{1,12}$")
    report_url: str | None = None


class TranscriptIn(MatchSetup):
    text: str = Field(min_length=1, max_length=3_000_000)
    url: str | None = None


class LiveIn(MatchSetup):
    url: str | None = None


class LiveLine(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    seconds: float | None = Field(default=None, ge=0, le=86_400)


class LiveLines(BaseModel):
    lines: list[LiveLine] = Field(max_length=500)


class CheckIn(BaseModel):
    event_id: str | None = Field(default=None, pattern=r"^\d{1,12}$")
    report_url: str | None = None
    kickoff_s: float | None = Field(default=None, ge=0, le=86_400)
    second_half_s: float | None = Field(default=None, ge=0, le=86_400)


class AnchorPointIn(BaseModel):
    """A known (match-minute -> video-timestamp) pair the caller supplies, such as kick-off."""
    match_minute: float
    video_timestamp_seconds: int


class AnchorRequest(BaseModel):
    # anchors drive interpolation (full-match video), chapter_text drives chapter matching
    # (highlights video). A chapter match wins where both are available.
    anchors: list[AnchorPointIn] = []
    chapter_text: str = ""


class AnchoredKeyMoment(KeyMoment):
    parsed_minute: float | None
    minute_confidence: str | None  # "exact" | "estimated" | None
    video_timestamp_seconds: int | None
    anchor_method: str  # "chapter_match" | "interpolated" | "extrapolated" | "unavailable"


class AnchorMatchResponse(BaseModel):
    match_id: str
    key_moments: list[AnchoredKeyMoment]


# ---------------------------------------------------------------- sources

def _sample_mode() -> bool:
    return os.environ.get("NPL_SAMPLE_MODE") == "1"


# Tests replace these through app.dependency_overrides. Sample data is only ever returned in
# sample mode: made-up moments must not pass for a real match.
def get_transcript_fetcher() -> TranscriptFetcher:
    if _sample_mode():
        return SampleTranscriptFetcher()
    return VideoTranscriptFetcher()


def get_match_report_fetcher() -> MatchReportFetcher:
    if _sample_mode():
        return SampleMatchReportFetcher()
    return LeagueReportFetcher()


def get_transcriber() -> Transcriber:
    return _TRANSCRIBER


def _optional_video_id(url: str | None) -> str | None:
    if not url:
        return None
    video_id = youtube_video_id(url)
    if video_id is None:
        raise HTTPException(status_code=400, detail="url must be a valid YouTube video URL")
    return video_id


def _fetch_report(fetcher: MatchReportFetcher, url: str) -> list[str]:
    if not HTTP_URL_RE.match(url):
        raise HTTPException(status_code=400, detail="url must be a valid http(s) URL")
    try:
        return fetcher.fetch(url)
    except MatchReportFetchError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


def _find_record(
    event_id: str | None, report_url: str | None, video_id: str | None, fetcher: MatchReportFetcher
) -> MatchRecord | None:
    """The official record: a chosen SofaScore match, a match report, or the SofaScore match
    already linked to this video."""
    if report_url:
        record = parse_report_stats(_fetch_report(fetcher, report_url))
        if record is None:
            raise HTTPException(status_code=422, detail="That page has no Match Stats block to read.")
        return record
    root = sofascore_folder()
    if event_id is None and root and video_id:
        event_id = find_event_id(root, video_id)
    if event_id is None:
        return None
    if root is None:
        raise HTTPException(
            status_code=404,
            detail="No SofaScore folder found. Set SOFASCORE_DIR to your sofascore-scraper folder.",
        )
    record = load_sofascore(root, event_id, video_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"SofaScore match {event_id} is not in {root}.")
    return record


def _roster(teams: list[str], record: MatchRecord | None) -> Roster:
    if record:
        return record.roster()
    return Roster(teams=[t.strip() for t in teams if t.strip()])


# ---------------------------------------------------------------- moments

def _describe(match: Match) -> None:
    """Work out match.moments from match.cues."""
    match.found = detect(match.cues)
    if match.source == "report" and match.record:
        _use_report_stats(match)
    match.moments = []
    for i, m in enumerate(match.found):
        about = match.roster.find(m.text, m.event_type)
        team = about.team
        if team is None and m.start is not None:
            # "Krslovic cuts inside..." / "What a goal!": the name is often in the line before.
            for cue in reversed(match.cues[max(0, m.cue_index - 3): m.cue_index]):
                if cue.start is None or m.start - cue.start > 15:
                    break
                team = match.roster.find(cue.text).team
                if team:
                    break
        match.moments.append({
            "id": i,
            "timestamp": format_time(m.start),
            "video_seconds": None if m.start is None else int(m.start),
            "minute": m.minute,
            "event_type": m.event_type,
            "description": m.text,
            "confidence": m.confidence,
            "unsure": m.confidence <= UNSURE,
            "team": team,
            "teams": about.teams,
            "players": about.players,
            "mentions": m.mentions,
        })


_STAT_TYPES = {"goal", "own_goal", "yellow_card", "red_card", "substitution"}


def _use_report_stats(match: Match) -> None:
    """A report's Match Stats block states its goals, cards and substitutions outright, so use
    those and keep the prose for everything the block leaves out."""
    labels = {"goal": "Goal", "own_goal": "Own goal", "yellow_card": "Yellow card", "red_card": "Red card",
              "substitution": "Comes on"}
    stated = [
        Moment(i.event_type, f"{labels[i.event_type]}: {i.player or 'unnamed'} ({i.team}), {i.label}",
               None, 1.0, 0, float(i.minute + i.added))
        for i in match.record.incidents if i.event_type in labels
    ]
    prose = [m for m in match.found if m.event_type not in _STAT_TYPES]
    match.found = sorted(stated + prose, key=lambda m: m.minute if m.minute is not None else -1)


def _build_summary(moments: list[dict]) -> str:
    counts: dict[str, int] = {}
    for m in moments:
        counts[m["event_type"]] = counts.get(m["event_type"], 0) + 1
    goals = counts.get("goal", 0) + counts.get("own_goal", 0)
    cards = counts.get("yellow_card", 0) + counts.get("red_card", 0)
    subs = counts.get("substitution", 0)
    tally = [(goals, "goal"), (cards, "card"), (subs, "substitution"), (len(moments), "total moment")]
    return " | ".join(f"{n} {word}{'' if n == 1 else 's'}" for n, word in tally)


def _store(match: Match) -> AnalyzeMatchResponse:
    _describe(match)
    match_id = uuid.uuid4().hex[:8]
    _MATCHES[match_id] = match
    return _response(match_id, match)


def _response(match_id: str, match: Match) -> AnalyzeMatchResponse:
    return AnalyzeMatchResponse(
        status="success",
        match_id=match_id,
        source=match.source,
        video_id=match.video_id,
        teams=match.roster.teams,
        players=sorted(match.roster.players),
        has_record=match.record is not None,
        lines=len(match.cues),
        untimed_lines=sum(c.start is None for c in match.cues),
        key_moments_count=len(match.moments),
        key_moments=[KeyMoment(**m) for m in match.moments],
        summary=_build_summary(match.moments),
    )


def _get(match_id: str) -> Match:
    if match_id not in _MATCHES:
        raise HTTPException(status_code=404, detail=f"no match found for match_id={match_id!r}")
    return _MATCHES[match_id]


# ---------------------------------------------------------------- endpoints

@app.get("/", include_in_schema=False)
def index():
    return FileResponse(INDEX)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": APP_VERSION,
    }


@app.get("/options")
def options():
    """What the page needs for its switches and lists."""
    root = sofascore_folder()
    return {
        "event_types": EVENT_TYPES,
        "clubs": list(CLUBS),
        "sofascore_matches": list_matches(root) if root else [],
    }


@app.post("/analyze_match", response_model=AnalyzeMatchResponse)
def analyze_match(
    url: str,
    setup: MatchSetup | None = None,
    fetcher: TranscriptFetcher = Depends(get_transcript_fetcher),
    reports: MatchReportFetcher = Depends(get_match_report_fetcher),
):
    video_id = youtube_video_id(url)
    if video_id is None:
        raise HTTPException(status_code=400, detail="url must be a valid YouTube video URL")
    setup = setup or MatchSetup()
    record = _find_record(setup.event_id, setup.report_url, video_id, reports)
    try:
        lines = fetcher.fetch(url)
    except TranscriptFetchError as e:
        # A problem with the requested source, not this server: 502, never a bare 500.
        raise HTTPException(status_code=502, detail=str(e)) from e
    source = "sample" if isinstance(fetcher, SampleTranscriptFetcher) else "video"
    return _store(Match(url, source, parse_transcript(lines), video_id, _roster(setup.teams, record), record))


@app.post("/analyze_transcript", response_model=AnalyzeMatchResponse)
def analyze_transcript(body: TranscriptIn, reports: MatchReportFetcher = Depends(get_match_report_fetcher)):
    """Commentary text the user already has: YouTube's "Show transcript" panel, .srt or .vtt."""
    video_id = _optional_video_id(body.url)
    cues = parse_transcript(body.text)
    if not cues:
        raise HTTPException(status_code=422, detail="No commentary lines found in that text.")
    record = _find_record(body.event_id, body.report_url, video_id, reports)
    return _store(Match(body.url or "", "transcript", cues, video_id, _roster(body.teams, record), record))


@app.post("/analyze_match_report", response_model=AnalyzeMatchResponse)
def analyze_match_report(url: str, fetcher: MatchReportFetcher = Depends(get_match_report_fetcher)):
    lines = _fetch_report(fetcher, url)
    record = parse_report_stats(lines)
    source = "sample" if isinstance(fetcher, SampleMatchReportFetcher) else "report"
    return _store(Match(url, source, report_cues(lines), None, _roster([], record), record))


@app.post("/live", response_model=AnalyzeMatchResponse)
def start_live(body: LiveIn, reports: MatchReportFetcher = Depends(get_match_report_fetcher)):
    """Start a live match. Lines are added with /live/{match_id}/lines as they are spoken."""
    video_id = _optional_video_id(body.url)
    record = _find_record(body.event_id, body.report_url, video_id, reports)
    return _store(Match(body.url or "", "live", [], video_id, _roster(body.teams, record), record))


@app.post("/live/{match_id}/lines", response_model=AnalyzeMatchResponse)
def add_live_lines(match_id: str, body: LiveLines):
    match = _get(match_id)
    if match.source != "live":
        raise HTTPException(status_code=409, detail="That match is not a live feed.")
    with _LOCK:
        if len(match.cues) + len(body.lines) > MAX_LIVE_LINES:
            raise HTTPException(status_code=413, detail="This live feed is full. Start a new one.")
        match.cues.extend(Cue(line.text, line.seconds) for line in body.lines)
        # The whole feed is read again, so a later "no goal, offside" can correct an earlier goal.
        _describe(match)
        return _response(match_id, match)


@app.get("/speech")
def speech_status(transcriber: Transcriber = Depends(get_transcriber)):
    return transcriber.status()


@app.post("/speech/start")
def start_speech(transcriber: Transcriber = Depends(get_transcriber)):
    """Load the speech model in the background. The first time, this downloads it."""
    transcriber.start()
    return transcriber.status()


@app.post("/live/{match_id}/sound", response_model=AnalyzeMatchResponse)
async def add_live_sound(
    match_id: str,
    request: Request,
    seconds: float = Query(ge=0, le=86_400),
    rate: float = Query(default=1, ge=0.25, le=2),
    transcriber: Transcriber = Depends(get_transcriber),
):
    """
    A piece of sound as 16-bit, 16 kHz, one-channel samples. `seconds` is the video position where
    it starts and `rate` the playback speed, so words land at the right place in the video.
    """
    # A web page elsewhere cannot send this content type here without the browser asking first.
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(status_code=415, detail="Send the sound as application/octet-stream.")
    match = _get(match_id)
    if match.source != "live":
        raise HTTPException(status_code=409, detail="That match is not a live feed.")
    sound = bytearray()
    async for part in request.stream():
        sound += part
        if len(sound) > MAX_SOUND_SECONDS * SAMPLE_RATE * 2:
            raise HTTPException(status_code=413, detail=f"Send at most {MAX_SOUND_SECONDS} seconds at a time.")
    if not sound or len(sound) % 2:
        raise HTTPException(status_code=400, detail="That is not 16-bit sound.")

    def work() -> AnalyzeMatchResponse:
        try:
            spoken = transcriber.transcribe(bytes(sound), match.roster)
        except SpeechError as e:
            raise HTTPException(status_code=503, detail=str(e)) from e
        end = seconds + len(sound) / 2 / SAMPLE_RATE * rate
        with _LOCK:
            # Listening to a part again replaces what was heard there before.
            kept = [c for c in match.cues if c.start is None or not seconds <= c.start < end]
            if len(kept) + len(spoken) > MAX_LIVE_LINES:
                raise HTTPException(status_code=413, detail="This live feed is full. Start a new one.")
            new = [Cue(s.text, min(seconds + s.start * rate, end - 0.01)) for s in spoken]
            match.cues = sorted(kept + new, key=lambda c: c.start if c.start is not None else 0)
            _describe(match)
            _save_heard(match_id, match)
            return _response(match_id, match)

    return await run_in_threadpool(work)


def _save_heard(match_id: str, match: Match) -> None:
    """Keep what was heard as text that Paste transcript can read, in case the server stops."""
    TRANSCRIPT_FOLDER.mkdir(exist_ok=True)
    lines = [f"[{format_time(c.start)}] {c.text}" if c.start is not None else c.text for c in match.cues]
    path = TRANSCRIPT_FOLDER / f"heard-{match.video_id or 'live'}-{match_id}.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@app.get("/matches/{match_id}/moments")
def filter_moments(
    match_id: str,
    types: list[str] | None = Query(default=None),
    team: str | None = None,
    player: str | None = None,
    unsure: bool = True,
):
    """Key moments, narrowed down. Leave `types` out for all of them."""
    unknown = set(types or []) - set(EVENT_TYPES)
    if unknown:
        raise HTTPException(status_code=400, detail=f"unknown event type: {', '.join(sorted(unknown))}")
    moments = [
        m for m in _get(match_id).moments
        if (types is None or m["event_type"] in types)
        and (not team or (m["team"] and same_team(m["team"], team)))
        and (not player or any(player.lower() == p.lower() for p in m["players"]))
        and (unsure or not m["unsure"])
    ]
    return {"match_id": match_id, "count": len(moments), "key_moments": moments, "summary": _build_summary(moments)}


@app.get("/matches/{match_id}/mentions")
def mentions(match_id: str, player: str | None = None, team: str | None = None):
    """Every commentary line that names a player or team, whether or not it is a key moment."""
    if not (player or team):
        raise HTTPException(status_code=400, detail="give a player or a team")
    match = _get(match_id)
    lines = []
    for cue in match.cues:
        found = match.roster.find(cue.text)
        if player and not any(player.lower() == p.lower() for p in found.players):
            continue
        if team and not any(same_team(t, team) for t in found.teams):
            continue
        lines.append({
            "timestamp": format_time(cue.start), "video_seconds": None if cue.start is None else int(cue.start),
            "minute": cue.minute, "text": cue.text,
        })
    return {"match_id": match_id, "count": len(lines), "lines": lines}


@app.get("/matches/{match_id}/analysis")
def commentator_analysis(match_id: str):
    match = _get(match_id)
    return {"match_id": match_id, **analyse(match.cues, match.roster)}


@app.post("/matches/{match_id}/check")
def check_match(
    match_id: str, body: CheckIn, reports: MatchReportFetcher = Depends(get_match_report_fetcher)
):
    """Compare the commentary's goals, cards, substitutions and penalties with the official record."""
    match = _get(match_id)
    record = match.record
    if record is None or body.event_id or body.report_url:
        record = _find_record(body.event_id, body.report_url, match.video_id, reports)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail="No official record for this match yet. Choose the SofaScore match or paste its match report link.",
        )
    if body.kickoff_s is not None or body.second_half_s is not None:
        record = replace(
            record,
            kickoff_s=body.kickoff_s if body.kickoff_s is not None else record.kickoff_s,
            second_half_s=body.second_half_s if body.second_half_s is not None else record.second_half_s,
            kickoff_estimated=record.kickoff_estimated and body.kickoff_s is None,
        )
    result = compare(match.found, [m["team"] for m in match.moments], record)
    return {"match_id": match_id, **result}


@app.post("/anchor_match_report_video", response_model=AnchorMatchResponse)
def anchor_match_report_video(match_id: str, request: AnchorRequest):
    """
    Estimates a video timestamp for each of an already-analyzed report's key moments, given
    reference points about a video the caller has already identified. Nothing here looks up or
    checks the video itself: see app/video_anchor.py.
    """
    match = _get(match_id)
    chapters = parse_chapter_markers(request.chapter_text) if request.chapter_text else []
    anchors = [AnchorPoint(a.match_minute, a.video_timestamp_seconds) for a in request.anchors]

    anchored_moments = []
    for m in match.moments:
        parsed = extract_minute(m["description"])
        video_timestamp_seconds = None
        anchor_method = "unavailable"

        chapter_hit = match_chapter_to_event(m["event_type"], chapters) if chapters else None
        if chapter_hit is not None:
            video_timestamp_seconds, _label = chapter_hit
            anchor_method = "chapter_match"
        elif parsed is not None and anchors:
            interpolated = interpolate_timestamp(parsed.minute, anchors)
            if interpolated is not None:
                video_timestamp_seconds, anchor_method = interpolated

        anchored_moments.append({
            **m,
            "parsed_minute": parsed.minute if parsed else None,
            "minute_confidence": parsed.confidence if parsed else None,
            "video_timestamp_seconds": video_timestamp_seconds,
            "anchor_method": anchor_method,
        })
    return AnchorMatchResponse(
        match_id=match_id,
        key_moments=[AnchoredKeyMoment(**m) for m in anchored_moments],
    )


@app.get("/search_key_moments")
def search_key_moments(q: str, top_k: int = 10):
    """Keyword search over the moments of every match analyzed so far."""
    if top_k < 0:
        raise HTTPException(status_code=400, detail="top_k must be >= 0")

    q_lower = q.lower()
    results = []
    for match_id, match in _MATCHES.items():
        for m in match.moments:
            if q_lower in m["event_type"].replace("_", " ") or q_lower in m["event_type"] or q_lower in m["description"].lower():
                results.append({**m, "match_id": match_id, "video_id": match.video_id})
    limited = results[:top_k]
    return {"query": q, "count": len(limited), "results": limited}
