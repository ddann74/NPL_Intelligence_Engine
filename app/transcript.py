"""
Pluggable transcript-fetching interface for the NPL NSW Intelligence Engine.

Real integrations plug in here by implementing TranscriptFetcher.fetch(). For a long
time none were wired up — see HANDOFF.md's history and ralph/PROGRESS.log iteration 18
— because this sandbox has no MCP server infrastructure and no network access to
YouTube/googlevideo.com directly.

GeminiTranscriptFetcher below is a real one: it routes around that block entirely by
having the Gemini API's own backend fetch and process the video (this process never
touches youtube.com), rather than needing this sandbox to reach YouTube itself. See its
own docstring for verification details.

SampleTranscriptFetcher remains the deterministic, network-free stand-in used as the
default when no Gemini API key is configured, and in tests — it returns fixed sample
lines regardless of the URL passed in.
"""

import os
from abc import ABC, abstractmethod

import httpx


class TranscriptFetcher(ABC):
    @abstractmethod
    def fetch(self, url: str) -> list[str]:
        """Return a list of transcript/commentary lines for the given video URL."""
        raise NotImplementedError


class TranscriptFetchError(Exception):
    """Raised when a video transcript can't be fetched — a missing API key, a real
    network/API failure, or a response that doesn't contain the expected content.
    Caught in app/main.py and turned into a clear HTTP error response, never a bare
    500 — same convention as app/match_report.py's MatchReportFetchError."""


class SampleTranscriptFetcher(TranscriptFetcher):
    """
    Stand-in fetcher for development/testing. Always returns the same two lines
    regardless of the URL — this is NOT a real YouTube integration.
    """

    def fetch(self, url: str) -> list[str]:
        return [
            "Payne scores from close range, what a finish!",
            "Yellow card shown for the late challenge.",
        ]


class GeminiTranscriptFetcher(TranscriptFetcher):
    """
    Real transcript fetcher using the Gemini API's native YouTube video understanding:
    the video URL is passed directly to generateContent as a `fileData` part, and
    Gemini's own backend fetches and processes the video — this class itself never
    makes a request to youtube.com or googlevideo.com, only to
    generativelanguage.googleapis.com, which (unlike YouTube) IS reachable from this
    sandbox. This is the first genuinely real, verified-against-a-real-video
    implementation of this interface in this repo.

    Verified directly, not assumed: two real public YouTube videos were fetched and
    transcribed via this exact API shape from this sandbox (see ralph/PROGRESS.log for
    the dated entry with the raw evidence). The response's usageMetadata confirmed real
    VIDEO and AUDIO token counts (tens of thousands of tokens) — proof the video was
    actually ingested, not that the model just answered from the URL text alone — and
    the transcribed lyrics/dialogue matched the real video's real audio content exactly.

    UNVERIFIED so far: transcription quality against an actual NPL NSW match-commentary
    video specifically (fast, jargon-heavy sports commentary, often with crowd noise) —
    both real-video tests used generic, clearly-enunciated audio (a music video), not
    football commentary. This needs a real NPL NSW highlight/commentary video URL to
    confirm before trusting it for match analysis, not just for proving the mechanism
    works. Also unverified: behavior on very long (full 90-minute) match videos, private/
    unavailable videos, and Gemini API rate limits/cost at any real usage volume — see
    ralph/TASKS.md.
    """

    DEFAULT_MODEL = "gemini-2.5-flash"
    _ENDPOINT_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    _PROMPT = (
        "Transcribe the spoken commentary/narration in this video. Output ONLY the "
        "transcript, one line per sentence or phrase, in chronological order. No "
        "preamble, no summary, no numbering, no timestamps - just the plain lines of "
        "what is said, one per line."
    )

    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        client: httpx.Client | None = None,
        timeout: float = 60.0,
    ) -> None:
        # Reads the environment at construction time, not at call time — an explicit
        # api_key argument (e.g. from a test) always wins over the environment.
        self._api_key = api_key or os.environ.get("GEMINI_API_KEY")
        self._model = model
        self._client = client or httpx.Client(timeout=timeout)

    def fetch(self, url: str) -> list[str]:
        if not self._api_key:
            raise TranscriptFetchError(
                "GEMINI_API_KEY is not set. GeminiTranscriptFetcher needs a Gemini API "
                "key (get one free at https://aistudio.google.com/apikey), either passed "
                "to the constructor or set as the GEMINI_API_KEY environment variable."
            )

        endpoint = self._ENDPOINT_TEMPLATE.format(model=self._model)
        payload = {
            "contents": [{
                "parts": [
                    {"fileData": {"fileUri": url}},
                    {"text": self._PROMPT},
                ]
            }]
        }

        try:
            response = self._client.post(endpoint, params={"key": self._api_key}, json=payload)
        except httpx.HTTPError as e:
            raise TranscriptFetchError(f"Could not reach the Gemini API: {e}") from e

        if response.status_code >= 400:
            raise TranscriptFetchError(
                f"Gemini API returned HTTP {response.status_code} for {url}: {response.text[:500]}"
            )

        data = response.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            raise TranscriptFetchError(f"Unexpected Gemini API response shape: {data}") from e

        lines = [line.strip() for line in text.split("\n") if line.strip()]
        if not lines:
            raise TranscriptFetchError(f"Gemini returned an empty transcript for {url}")
        return lines
