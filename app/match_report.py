"""
Match-report source for the NPL NSW Intelligence Engine.

A published match report (prose recap on a league/club website) and a video
commentary transcript both reduce to the same thing this engine actually
consumes: a list[str] of text lines fed through app/patterns.py's classify().
MatchReportFetcher extends TranscriptFetcher rather than defining a parallel
interface, so the exact same detection logic — already scored against
fixtures/labeled_moments.json — works unmodified on match-report text too.

This is genuinely a second, independent source of key-moment evidence for
the same match, not just an alternate input format — see PRD.md and
ralph/TASKS.md for the calibration use case this enables (comparing what the
detector finds in the video transcript against what an official match report
says happened).
"""

from html.parser import HTMLParser

import httpx

from app.transcript import TranscriptFetcher


class MatchReportFetchError(Exception):
    """Raised when a match-report URL can't be reached or returns a non-2xx
    status. Caught in app/main.py and turned into a clear HTTP error response
    — per PRD.md 6.1, a fetch failure must never surface as a bare 500."""


class MatchReportFetcher(TranscriptFetcher):
    """Marker subclass — see module docstring for why this doesn't need its
    own separate abstract contract beyond TranscriptFetcher's."""


class _VisibleTextExtractor(HTMLParser):
    """Strips <script>/<style>/<head> content and collects the remaining
    text nodes — a plain-stdlib HTML-to-text pass, not a full DOM parse.
    Deliberately not BeautifulSoup: this repo has no existing HTML-parsing
    dependency, and this file's actual job (turn a page into lines of prose
    for classify() to scan) doesn't need more than what html.parser already
    gives for free."""

    _SKIP_TAGS = {"script", "style", "noscript", "head"}

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.lines: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            text = data.strip()
            if text:
                self.lines.append(text)


def _html_to_lines(html: str) -> list[str]:
    parser = _VisibleTextExtractor()
    parser.feed(html)
    return parser.lines


class HttpMatchReportFetcher(MatchReportFetcher):
    """
    Fetches a published match-report web page and extracts its visible text.

    UNVERIFIED END TO END — disclosed, not silently assumed: this sandbox's
    network egress blocks arbitrary external sites. Confirmed directly
    before writing this class, not assumed: both a raw curl and a WebFetch
    attempt against mens.nplnsw.com.au (the real NPL NSW official site,
    found via web search) returned a blocked response here — the same
    restriction already documented in app/transcript.py for YouTube. The
    HTTP-fetch logic and the HTML-to-text extraction are each independently
    real and tested (tests/test_match_report.py drives this class through a
    real httpx.MockTransport with realistic canned HTML, not a mock of this
    class itself), but the combination has never fetched a real page. The
    first live fetch, wherever this actually runs with real network access,
    is the real test of whether a genuine match-report page's HTML parses
    into usable lines — a real site's markup could easily need adjustments
    this sandbox has no way to discover.
    """

    def __init__(self, client: httpx.Client | None = None, timeout: float = 10.0) -> None:
        self._client = client or httpx.Client(timeout=timeout, follow_redirects=True)

    def fetch(self, url: str) -> list[str]:
        try:
            response = self._client.get(url)
        except httpx.HTTPError as e:
            raise MatchReportFetchError(f"Could not reach {url}: {e}") from e

        if response.status_code >= 400:
            raise MatchReportFetchError(f"{url} returned HTTP {response.status_code}")

        return _html_to_lines(response.text)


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
