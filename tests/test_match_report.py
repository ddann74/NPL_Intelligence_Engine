import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import httpx  # noqa: E402
import pytest  # noqa: E402
from app.match_report import (  # noqa: E402
    HttpMatchReportFetcher,
    MatchReportFetchError,
    MatchReportFetcher,
    SampleMatchReportFetcher,
)
from app.patterns import classify  # noqa: E402
from app.transcript import TranscriptFetcher  # noqa: E402

SAMPLE_HTML = """
<html>
<head><style>body { color: red; }</style></head>
<body>
<script>trackPageView('match-report');</script>
<h1>APIA Leichhardt 3-1 Sydney United 58</h1>
<p>Payne scores from close range for the opening goal.</p>
<p>Martinez shown a yellow card for a late challenge.</p>
<p>The referee points to the spot after a foul in the box - penalty awarded.</p>
</body>
</html>
"""


def _mock_client(status_code: int = 200, html: str = SAMPLE_HTML) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=html)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_match_report_fetcher_is_a_transcript_fetcher():
    """The whole point: a match-report source reuses the exact same
    interface/detection pipeline as the video-transcript source, not a
    parallel one - see app/match_report.py's module docstring."""
    assert issubclass(MatchReportFetcher, TranscriptFetcher)


def test_match_report_fetcher_is_abstract():
    with pytest.raises(TypeError):
        MatchReportFetcher()


def test_http_fetcher_extracts_visible_text_and_strips_script_and_style():
    fetcher = HttpMatchReportFetcher(client=_mock_client())
    lines = fetcher.fetch("https://example-npl-report.test/round-14")

    assert isinstance(lines, list)
    assert all(isinstance(line, str) for line in lines)
    joined = " ".join(lines)

    # Real content made it through.
    assert "opening goal" in joined
    assert "yellow card" in joined
    assert "penalty" in joined

    # Script/style content did NOT leak into the extracted lines.
    assert "trackPageView" not in joined
    assert "color: red" not in joined


def test_http_fetcher_raises_clear_error_on_non_2xx_status():
    fetcher = HttpMatchReportFetcher(client=_mock_client(status_code=404))
    with pytest.raises(MatchReportFetchError):
        fetcher.fetch("https://example-npl-report.test/does-not-exist")


def test_http_fetcher_raises_clear_error_on_transport_failure():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    fetcher = HttpMatchReportFetcher(client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(MatchReportFetchError):
        fetcher.fetch("https://example-npl-report.test/round-14")


def test_sample_match_report_fetcher_ignores_url_content():
    """Same honesty convention as SampleTranscriptFetcher's own test
    (tests/test_transcript.py) - documents, doesn't hide, that this is a
    fixed stand-in, not a real integration."""
    fetcher = SampleMatchReportFetcher()
    assert fetcher.fetch("https://a.test/x") == fetcher.fetch("https://b.test/y")


def test_sample_match_report_text_is_detected_by_the_existing_classifier():
    """End-to-end proof this source is actually useful: the same
    app/patterns.py classify() already scored against fixtures/labeled_moments.json
    correctly detects moments in match-report prose, not just commentary
    lines - no changes to patterns.py were needed."""
    lines = SampleMatchReportFetcher().fetch("https://a.test/x")

    detected_types: set[str] = set()
    for line in lines:
        detected_types.update(classify(line))

    for expected in {"goal", "yellow_card", "red_card", "penalty", "substitution", "own_goal"}:
        assert expected in detected_types, f"expected {expected} to be detected in sample match report"
