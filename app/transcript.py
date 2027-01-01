"""
Where commentary text comes from. Each source implements TranscriptFetcher.fetch() and
returns lines of text, each optionally starting with its time ("[12:34] ..."), which
app/commentary.py turns into cues.

SampleTranscriptFetcher returns fixed lines and is only used when NPL_SAMPLE_MODE=1.
"""

import os
from abc import ABC, abstractmethod
from pathlib import Path

import httpx
from youtube_transcript_api import (
    CouldNotRetrieveTranscript, NoTranscriptFound, RequestBlocked, TranscriptsDisabled, YouTubeTranscriptApi,
)

from app.commentary import format_time, parse_transcript, youtube_video_id

TRANSCRIPT_FOLDER = Path(__file__).resolve().parent.parent / "transcripts"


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


class NoTranscript(TranscriptFetchError):
    """The video is reachable but has no English transcript."""


class YouTubeTranscriptFetcher(TranscriptFetcher):
    """
    Reads the transcript YouTube already shows for a video, one video per request. It uses the
    youtube-transcript-api package, which is not an official YouTube service and can stop working.

    Each transcript is kept in the transcripts folder, so a video is only ever asked for once.
    If YouTube blocks the request it stops there: no retries, proxies or other ways round.
    """

    LANGUAGES = ("en-AU", "en", "en-GB", "en-US")

    def __init__(self, api=None, folder: Path = TRANSCRIPT_FOLDER) -> None:
        self._api = api or YouTubeTranscriptApi()
        self._folder = folder

    def _path(self, url: str) -> Path:
        video_id = youtube_video_id(url)
        if video_id is None:
            raise TranscriptFetchError(f"{url} is not a YouTube video link.")
        return self._folder / f"{video_id}.txt"

    def saved(self, url: str) -> list[str] | None:
        path = self._path(url)
        return path.read_text(encoding="utf-8").splitlines() if path.is_file() else None

    def save(self, url: str, lines: list[str]) -> None:
        self._folder.mkdir(exist_ok=True)
        self._path(url).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def fetch(self, url: str) -> list[str]:
        lines = self.saved(url)
        if lines is not None:
            return lines
        video_id = self._path(url).stem

        try:
            snippets = self._api.fetch(video_id, languages=self.LANGUAGES)
        except (TranscriptsDisabled, NoTranscriptFound) as e:
            raise NoTranscript("This video has no English transcript on YouTube. Set GEMINI_API_KEY to have Gemini listen to it instead.") from e
        except RequestBlocked as e:
            raise TranscriptFetchError(
                "YouTube refused to give this computer the transcript. Open the video, choose Show transcript, "
                "and use Paste transcript instead, or set GEMINI_API_KEY to have Gemini listen to the video."
            ) from e
        except CouldNotRetrieveTranscript as e:
            raise TranscriptFetchError(f"YouTube could not give the transcript: {e.cause}") from e
        except OSError as e:  # requests' connection errors
            raise TranscriptFetchError("Could not reach YouTube.") from e

        lines = [f"[{format_time(s.start)}] {' '.join(s.text.split())}" for s in snippets if s.text.strip()]
        if not lines:
            raise NoTranscript("This video's transcript is empty.")
        self.save(url, lines)
        return lines


class VideoTranscriptFetcher(TranscriptFetcher):
    """Gemini when a key is set, because it is Google's own supported way to read a YouTube
    video. Otherwise the transcript YouTube shows, which it often refuses to give a program.
    A transcript already in the transcripts folder is used before either."""

    def __init__(self, youtube: YouTubeTranscriptFetcher | None = None, gemini: TranscriptFetcher | None = None) -> None:
        self._youtube = youtube or YouTubeTranscriptFetcher()
        self._gemini = gemini or (GeminiTranscriptFetcher() if os.environ.get("GEMINI_API_KEY") else None)

    def fetch(self, url: str) -> list[str]:
        if self._gemini is None:
            return self._youtube.fetch(url)
        lines = self._youtube.saved(url)
        if lines is None:
            lines = self._gemini.fetch(url)
            self._youtube.save(url, lines)
        return lines


class GeminiTranscriptFetcher(TranscriptFetcher):
    """
    Real transcript fetcher: the video URL is passed to the Gemini API, whose own backend
    reads the video. This process never contacts youtube.com.

    The video is read in 20-minute windows so a full match fits the model's limits, and
    every line comes back as "[MM:SS] text".

    NOT YET RUN ON REAL NPL COMMENTARY. The request fields come from Google's published API
    description, and the single-request form was tried on two real videos in August 2026
    (ralph/PROGRESS.log), but the windowed, timestamped form has only been tested against
    canned responses, because no API key was available where it was written.
    """

    DEFAULT_MODEL = "gemini-3.8-flash"
    CHUNK_SECONDS = 1200
    MAX_CHUNKS = 12  # four hours
    _ENDPOINT_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    _PROMPT = (
        "Transcribe the spoken football commentary in this video. Output ONLY the transcript, one line "
        "per sentence or phrase, in chronological order. Start every line with the time it is spoken, as "
        "[MM:SS] or [H:MM:SS] from the start of the video, then the words exactly as said. No preamble, no "
        "summary, no numbering. If nobody speaks, output exactly NO SPEECH."
    )

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client: httpx.Client | None = None,
        timeout: float = 300.0,
    ) -> None:
        # An explicit api_key argument (e.g. from a test) always wins over the environment.
        self._api_key = api_key or os.environ.get("GEMINI_API_KEY")
        self._model = model or os.environ.get("GEMINI_MODEL") or self.DEFAULT_MODEL
        self._client = client or httpx.Client(timeout=timeout)

    def fetch(self, url: str) -> list[str]:
        if not self._api_key:
            raise TranscriptFetchError(
                "GEMINI_API_KEY is not set. Reading a video needs a Gemini API key (get one at "
                "https://aistudio.google.com/apikey), passed to the constructor or set as the "
                "GEMINI_API_KEY environment variable."
            )

        lines: list[str] = []
        silent = 0
        for n in range(self.MAX_CHUNKS):
            start = n * self.CHUNK_SECONDS
            try:
                text, reached_end = self._read_window(url, start)
            except _PastTheEnd:
                break
            window = [] if text.strip().upper().startswith("NO SPEECH") else _window_lines(text, start, self.CHUNK_SECONDS)
            # A transcript that repeats itself means the window lies past the end of the video.
            if window and window == lines[-len(window):]:
                break
            lines.extend(window)
            silent = 0 if window else silent + 1
            if reached_end or silent >= 2:  # one silent window can be half-time
                break
        if not lines:
            raise TranscriptFetchError(f"Gemini returned an empty transcript for {url}")
        return lines

    def _read_window(self, url: str, start: int) -> tuple[str, bool]:
        payload = {
            "contents": [{
                "parts": [
                    {
                        "fileData": {"fileUri": url},
                        "videoMetadata": {
                            "startOffset": f"{start}s",
                            "endOffset": f"{start + self.CHUNK_SECONDS}s",
                            "contentLayers": ["AUDIO"],  # the pictures are not needed for commentary
                        },
                    },
                    {"text": self._PROMPT},
                ]
            }],
            "generationConfig": {"temperature": 0},
        }
        endpoint = self._ENDPOINT_TEMPLATE.format(model=self._model)
        try:
            # The key goes in a header, not the URL, so it cannot end up in logs or error messages.
            response = self._client.post(endpoint, headers={"x-goog-api-key": self._api_key}, json=payload)
        except httpx.HTTPError as e:
            raise TranscriptFetchError(f"Could not reach the Gemini API: {e}") from e

        if response.status_code == 400 and start > 0:
            raise _PastTheEnd
        if response.status_code >= 400:
            raise TranscriptFetchError(
                f"Gemini API returned HTTP {response.status_code} for {url}: {response.text[:500]}"
            )

        data = response.json()
        try:
            candidate = data["candidates"][0]
            text = "".join(p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought"))
        except (KeyError, IndexError) as e:
            if start > 0:
                raise _PastTheEnd from e
            raise TranscriptFetchError(f"Unexpected Gemini API response shape: {str(data)[:500]}") from e
        if candidate.get("finishReason") == "MAX_TOKENS":
            raise TranscriptFetchError(
                f"Gemini cut the transcript short in the part starting at {format_time(start)}."
            )
        return text, _audio_seconds(data) is not None and _audio_seconds(data) < self.CHUNK_SECONDS * 0.9


class _PastTheEnd(Exception):
    """The requested window starts after the end of the video."""


def _audio_seconds(data: dict) -> float | None:
    """How much audio Gemini says it read, at its documented 32 tokens a second."""
    details = data.get("usageMetadata", {}).get("promptTokensDetails") or []
    tokens = sum(d.get("tokenCount", 0) for d in details if d.get("modality") == "AUDIO")
    return tokens / 32 if tokens else None


def _window_lines(text: str, start: int, length: int) -> list[str]:
    """Lines of one window, with times measured from the start of the video. The model may
    count from the start of the window instead; then every time is below the window's start."""
    cues = parse_transcript(text)
    times = [c.start for c in cues if c.start is not None]
    shift = start if times and start and max(times) <= length + 5 and min(times) < start else 0
    return [f"[{format_time(c.start + shift)}] {c.text}" if c.start is not None else c.text for c in cues]
