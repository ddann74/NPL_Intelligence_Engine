"""
FastAPI application for the NPL NSW Intelligence Engine.
Endpoints are added incrementally per ralph/TASKS.md section 2 (PRD.md section 6.1).
"""

import re
import uuid
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.patterns import classify
from app.transcript import SampleTranscriptFetcher, TranscriptFetcher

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


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": APP_VERSION,
    }


def _build_summary(moments: list[dict]) -> str:
    """Tally moments by type from the ACTUAL list, not a hardcoded string."""
    counts: dict[str, int] = {}
    for m in moments:
        counts[m["event_type"]] = counts.get(m["event_type"], 0) + 1
    goals = counts.get("goal", 0) + counts.get("own_goal", 0)
    cards = counts.get("yellow_card", 0) + counts.get("red_card", 0)
    subs = counts.get("substitution", 0)
    return f"{goals} goals | {cards} cards | {subs} substitutions | {len(moments)} total moments"


# Dependency injection point: swap this for a real fetcher (TubePilot MCP, yt-dlp MCP,
# etc.) once one exists. Tests override this via app.dependency_overrides — see
# tests/test_analyze_match.py.
def get_transcript_fetcher() -> TranscriptFetcher:
    return SampleTranscriptFetcher()


@app.post("/analyze_match", response_model=AnalyzeMatchResponse)
def analyze_match(url: str, fetcher: TranscriptFetcher = Depends(get_transcript_fetcher)):
    if not YOUTUBE_URL_RE.match(url):
        raise HTTPException(status_code=400, detail="url must be a valid YouTube video URL")

    transcript_lines = fetcher.fetch(url)

    moments = []
    for i, line in enumerate(transcript_lines):
        for event_type in classify(line):
            moments.append({
                "timestamp": f"{i:02d}:00",
                "event_type": event_type,
                "description": line,
                "confidence": 0.9,
            })

    match_id = uuid.uuid4().hex[:8]
    _MATCHES[match_id] = {"url": url, "moments": moments}

    return AnalyzeMatchResponse(
        status="success",
        match_id=match_id,
        key_moments_count=len(moments),
        key_moments=[KeyMoment(**m) for m in moments],
        summary=_build_summary(moments),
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
