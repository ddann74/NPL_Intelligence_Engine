"""
Match-report source: a published recap on a league website, read as sentences and passed to
the same detection as commentary. NPL NSW reports also end with a "Match Stats" block, which
app/official.py reads.
"""

import os
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from app.commentary import Cue
from app.match_time import extract_minute
from app.transcript import TranscriptFetcher


class MatchReportFetchError(Exception):
    """Raised when a match-report URL can't be reached or returns a non-2xx
    status. Caught in app/main.py and turned into a clear HTTP error response
    — per PRD.md 6.1, a fetch failure must never surface as a bare 500."""


class MatchReportFetcher(TranscriptFetcher):
    """Marker subclass — see module docstring for why this doesn't need its
    own separate abstract contract beyond TranscriptFetcher's."""


class _VisibleTextExtractor(HTMLParser):
    """Collects visible text, one line per block element, so "the 17<sup>th</sup> minute"
    stays in one piece."""

    _SKIP_TAGS = {"script", "style", "noscript", "head", "nav", "footer"}
    _INLINE_TAGS = {"a", "abbr", "b", "em", "font", "i", "mark", "s", "small", "span", "strong", "sub", "sup", "u"}

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._parts: list[str] = []
        self.lines: list[str] = []

    def _end_line(self) -> None:
        text = " ".join("".join(self._parts).split())
        self._parts = []
        if text:
            self.lines.append(text)

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
        if tag not in self._INLINE_TAGS:
            self._end_line()

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        if tag not in self._INLINE_TAGS:
            self._end_line()

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def close(self) -> None:
        super().close()
        self._end_line()


def _html_to_lines(html: str) -> list[str]:
    parser = _VisibleTextExtractor()
    parser.feed(html)
    parser.close()
    return parser.lines


_QUOTE_RE = re.compile(r"“[^”]*(?:”|$)")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def report_cues(lines: list[str]) -> list[Cue]:
    """Sentences of a report's prose, each with its match minute. Reports tell the match in
    order, so a sentence with no exact minute belongs to the last one given. Quotes from
    coaches and the "Match Stats" block are left out: they are not match action."""
    cues = []
    minute = None
    for line in lines:
        if line.strip().lower().rstrip(":") == "match stats":
            break
        for sentence in _SENTENCE_END_RE.split(_QUOTE_RE.sub("", line)):
            parsed = extract_minute(sentence)
            if parsed and parsed.confidence == "exact":
                minute = parsed.minute
            if sentence.strip():
                cues.append(Cue(text=sentence.strip(), minute=minute))
    return cues


class HttpMatchReportFetcher(MatchReportFetcher):
    """Fetches a published match report and extracts its visible text."""

    def __init__(self, client: httpx.Client | None = None, timeout: float = 15.0) -> None:
        # Redirects are not followed: app/main.py only allows known league sites, and a
        # redirect could lead somewhere else.
        self._client = client or httpx.Client(
            timeout=timeout, follow_redirects=False, headers={"User-Agent": "npl-intelligence-engine/0.2"}
        )

    def fetch(self, url: str) -> list[str]:
        try:
            response = self._client.get(url)
        except httpx.HTTPError as e:
            raise MatchReportFetchError(f"Could not reach {url}: {e}") from e

        if response.status_code >= 300:
            raise MatchReportFetchError(f"{url} returned HTTP {response.status_code}")

        return _html_to_lines(response.text)


class LeagueReportFetcher(HttpMatchReportFetcher):
    """The fetcher the API uses. It only opens league sites, so a web page cannot use this
    server to reach other addresses. NPL_REPORT_HOSTS adds more, separated by commas."""

    HOSTS = ("nplnsw.com.au", "footballnsw.com.au")

    def fetch(self, url: str) -> list[str]:
        host = (urlsplit(url).hostname or "").lower()
        extra = [h.strip().lower() for h in os.environ.get("NPL_REPORT_HOSTS", "").split(",") if h.strip()]
        if not any(host == h or host.endswith(f".{h}") for h in (*self.HOSTS, *extra)):
            raise MatchReportFetchError(
                f"Reports can only be read from {' and '.join(self.HOSTS)}. To allow {host or 'this site'}, "
                "add it to the NPL_REPORT_HOSTS environment variable."
            )
        return super().fetch(url)


class SampleMatchReportFetcher(MatchReportFetcher):
    """
    Stand-in for development/testing — fixed synthetic match-report text,
    same honesty convention as SampleTranscriptFetcher (app/transcript.py):
    NOT a real published report, ignores the URL passed in. Deliberately
    written to exercise all six event types classify() detects, so it
    doubles as a quick end-to-end demo of the match-report source without
    any network dependency.
    """

    def fetch(self, url: str) -> list[str]:
        return [
            "NPL NSW Round 14: APIA Leichhardt 3-1 Sydney United 58",
            "Payne opened the scoring in the 12th minute with a close-range finish.",
            "Martinez was shown a yellow card for a late challenge on the edge of the box.",
            "APIA's second goal came from a penalty converted after a foul in the area.",
            "A second yellow card saw Sydney United reduced to ten men in the second half.",
            "Substitute Chen comes on to replace a tiring winger with twenty minutes remaining.",
            "Sydney United pulled one back through an own goal in stoppage time.",
        ]
