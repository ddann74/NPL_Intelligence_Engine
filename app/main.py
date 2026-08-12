"""
FastAPI application for the NPL NSW Intelligence Engine.
Endpoints are added incrementally per ralph/TASKS.md section 2 (PRD.md section 6.1).
"""

import os
import re
import uuid
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.match_report import MatchReportFetchError, MatchReportFetcher, SampleMatchReportFetcher
from app.match_time import extract_minute
from app.patterns import classify
from app.transcript import GeminiTranscriptFetcher, SampleTranscriptFetcher, TranscriptFetchError, TranscriptFetcher
from app.video_anchor import AnchorPoint, interpolate_timestamp, match_chapter_to_event, parse_chapter_markers

APP_VERSION = "0.1.0-dev"  # NOT the source report's "3.0.0" — this is a fresh, verified build.

app = FastAPI(title="NPL NSW Intelligence Engine")

# CORS: localhost only, per PRD.md section 7 (the source report claimed this but had no
# actual middleware wired in — there was no CORS configuration in app/main.py until now).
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

YOUTUBE_URL_RE = re.compile(
    r"^https?://(www\.)?(youtube\.com/watch\?v=|youtu\.be/)[\w-]+"
)

# Match reports can come from any league/club site, not one fixed domain like
# YouTube — this only checks for a plausible http(s) URL with a real host,
# not a specific site.
HTTP_URL_RE = re.compile(r"^https?://[^\s/]+")

# In-memory store, per PRD.md 6.4 (must degrade gracefully without Postgres/Chroma).
_MATCHES: dict[str, dict] = {}


class KeyMoment(BaseModel):
    timestamp: str
    event_type: str
    description: str
    confidence: float


class AnalyzeMatchResponse(BaseModel):
    status: str
    match_id: str
    key_moments_count: int
    key_moments: list[KeyMoment]
    summary: str


class AnchorPointIn(BaseModel):
    """A known (match-minute -> video-timestamp) correspondence the caller
    supplies - e.g. kickoff, second-half restart. See app/video_anchor.py's
    module docstring for why this app can't determine these itself."""
    match_minute: float
    video_timestamp_seconds: int


class AnchorRequest(BaseModel):
    # Both are optional and independent: anchors drive interpolation
    # (full-match video), chapter_text drives direct chapter matching
    # (highlights video). Supplying both lets chapter matches take priority
    # per event, falling back to interpolation only where no chapter
    # matched - see anchor_match_report_video below.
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


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": APP_VERSION,
    }


def _moments_from_lines(lines: list[str]) -> list[dict]:
    """Shared by both /analyze_match (video transcript) and
    /analyze_match_report (published match report) - same classify() call,
    same moment shape, regardless of which kind of source the lines came
    from. See app/match_report.py's module docstring for why a match report
    reduces to the same list[str] the transcript path already consumes."""
    moments = []
    for i, line in enumerate(lines):
        for event_type in classify(line):
            moments.append({
                "timestamp": f"{i:02d}:00",
                "event_type": event_type,
                "description": line,
                "confidence": 0.9,
            })
    return moments


def _build_summary(moments: list[dict]) -> str:
    """Tally moments by type from the ACTUAL list, not a hardcoded string."""
    counts: dict[str, int] = {}
    for m in moments:
        counts[m["event_type"]] = counts.get(m["event_type"], 0) + 1
    goals = counts.get("goal", 0) + counts.get("own_goal", 0)
    cards = counts.get("yellow_card", 0) + counts.get("red_card", 0)
    subs = counts.get("substitution", 0)
    return f"{goals} goals | {cards} cards | {subs} substitutions | {len(moments)} total moments"


# Dependency injection point: real fetcher (GeminiTranscriptFetcher) when a Gemini API
# key is configured, sample fetcher otherwise — same "must degrade gracefully" pattern
# as get_match_report_fetcher below, rather than crash every request wherever this runs
# without a key set. Tests override this via app.dependency_overrides — see
# tests/test_analyze_match.py.
def get_transcript_fetcher() -> TranscriptFetcher:
    if os.environ.get("GEMINI_API_KEY"):
        return GeminiTranscriptFetcher()
    return SampleTranscriptFetcher()


@app.post("/analyze_match", response_model=AnalyzeMatchResponse)
def analyze_match(url: str, fetcher: TranscriptFetcher = Depends(get_transcript_fetcher)):
    if not YOUTUBE_URL_RE.match(url):
        raise HTTPException(status_code=400, detail="url must be a valid YouTube video URL")

    try:
        transcript_lines = fetcher.fetch(url)
    except TranscriptFetchError as e:
        # A real fetch failure (bad video, API error) is a problem with the requested
        # source, not this server — 502, not a bare 500, per PRD.md 6.1's "clear error,
        # never a silent 500" requirement. Same convention as analyze_match_report below.
        raise HTTPException(status_code=502, detail=str(e)) from e
    moments = _moments_from_lines(transcript_lines)

    match_id = uuid.uuid4().hex[:8]
    _MATCHES[match_id] = {"url": url, "moments": moments}

    return AnalyzeMatchResponse(
        status="success",
        match_id=match_id,
        key_moments_count=len(moments),
        key_moments=[KeyMoment(**m) for m in moments],
        summary=_build_summary(moments),
    )


# Dependency injection point for the match-report source, same pattern as
# get_transcript_fetcher above. Defaults to the sample fetcher rather than
# HttpMatchReportFetcher — this app has no real network access to arbitrary
# external sites in this build's own sandbox (see app/match_report.py's
# HttpMatchReportFetcher doc comment), so wiring the real one in as the
# default here would silently fail every request rather than degrade
# honestly. Swap this for HttpMatchReportFetcher once run somewhere with
# real network access. Tests override this via app.dependency_overrides —
# see tests/test_analyze_match_report.py.
def get_match_report_fetcher() -> MatchReportFetcher:
    return SampleMatchReportFetcher()


@app.post("/analyze_match_report", response_model=AnalyzeMatchResponse)
def analyze_match_report(url: str, fetcher: MatchReportFetcher = Depends(get_match_report_fetcher)):
    if not HTTP_URL_RE.match(url):
        raise HTTPException(status_code=400, detail="url must be a valid http(s) URL")

    try:
        report_lines = fetcher.fetch(url)
    except MatchReportFetchError as e:
        # A real fetch failure (bad URL, site down) is a problem with the
        # requested source, not this server — 502, not a bare 500, per
        # PRD.md 6.1's "clear error, never a silent 500" requirement.
        raise HTTPException(status_code=502, detail=str(e)) from e

    moments = _moments_from_lines(report_lines)

    match_id = uuid.uuid4().hex[:8]
    _MATCHES[match_id] = {"url": url, "moments": moments}

    return AnalyzeMatchResponse(
        status="success",
        match_id=match_id,
        key_moments_count=len(moments),
        key_moments=[KeyMoment(**m) for m in moments],
        summary=_build_summary(moments),
    )


@app.post("/anchor_match_report_video", response_model=AnchorMatchResponse)
def anchor_match_report_video(match_id: str, request: AnchorRequest):
    """
    Estimates a video timestamp for each of an already-analyzed match's key
    moments, given reference points the caller supplies about a YouTube
    video they've already identified as the right one - this endpoint
    never looks up or verifies the video itself, see app/video_anchor.py's
    module docstring for why.

    Per event, in order: a chapter match (exact, from chapter_text) wins
    over an interpolated/extrapolated estimate (from anchors) when both are
    available, since a chapter marker is a real fact about the video and an
    interpolation is only ever an estimate.
    """
    if match_id not in _MATCHES:
        raise HTTPException(status_code=404, detail=f"no match found for match_id={match_id!r}")

    chapters = parse_chapter_markers(request.chapter_text) if request.chapter_text else []
    anchors = [AnchorPoint(a.match_minute, a.video_timestamp_seconds) for a in request.anchors]

    anchored_moments = []
    for m in _MATCHES[match_id]["moments"]:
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

    _MATCHES[match_id]["moments"] = anchored_moments
    return AnchorMatchResponse(
        match_id=match_id,
        key_moments=[AnchoredKeyMoment(**m) for m in anchored_moments],
    )


@app.get("/search_key_moments")
def search_key_moments(q: str, top_k: int = 10):
    """
    Keyword fallback search (PRD §6.4 — no Chroma/vector DB required) over every moment
    stored so far across all analyzed matches. Matches if the query term (case-insensitive)
    appears in the event_type or description.
    """
    if top_k < 0:
        raise HTTPException(status_code=400, detail="top_k must be >= 0")

    q_lower = q.lower()
    results = []
    for match_id, data in _MATCHES.items():
        for m in data["moments"]:
            if q_lower in m["event_type"].lower() or q_lower in m["description"].lower():
                results.append({**m, "match_id": match_id})
    limited = results[:top_k]
    return {"query": q, "count": len(limited), "results": limited}
