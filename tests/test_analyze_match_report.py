import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app, get_match_report_fetcher  # noqa: E402
from app.match_report import MatchReportFetchError, MatchReportFetcher  # noqa: E402

client = TestClient(app)


class FakeReportFetcher(MatchReportFetcher):
    """Same proof-of-injection convention as test_analyze_match.py's
    FakeFetcher — deliberately unlike SampleMatchReportFetcher's real output
    so a false-pass (test happens to match the hardcoded sample) is
    impossible."""

    def fetch(self, url: str) -> list[str]:
        return ["Completely different injected report line: sent off for two bookable offences!"]


class FailingReportFetcher(MatchReportFetcher):
    def fetch(self, url: str) -> list[str]:
        raise MatchReportFetchError("simulated fetch failure")


def test_analyze_match_report_uses_injected_fetcher_not_hardcoded_data():
    app.dependency_overrides[get_match_report_fetcher] = lambda: FakeReportFetcher()
    try:
        resp = client.post(
            "/analyze_match_report", params={"url": "https://example-npl-report.test/round-14"}
        )
        assert resp.status_code == 200
        body = resp.json()
        descriptions = [m["description"] for m in body["key_moments"]]
        assert any("sent off" in d for d in descriptions)
        event_types = [m["event_type"] for m in body["key_moments"]]
        assert "red_card" in event_types
    finally:
        app.dependency_overrides.clear()


def test_analyze_match_report_default_sample_fetcher_returns_moments():
    resp = client.post(
        "/analyze_match_report", params={"url": "https://example-npl-report.test/round-14"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert "match_id" in body
    assert body["key_moments_count"] == len(body["key_moments"])
    assert body["key_moments_count"] > 0


def test_analyze_match_report_invalid_url_returns_4xx():
    resp = client.post("/analyze_match_report", params={"url": "not-a-real-url"})
    assert 400 <= resp.status_code < 500
    assert "detail" in resp.json()


def test_analyze_match_report_missing_url_returns_4xx():
    resp = client.post("/analyze_match_report")
    assert 400 <= resp.status_code < 500


def test_analyze_match_report_accepts_non_youtube_http_urls():
    """The whole point of a separate URL check from /analyze_match's
    YOUTUBE_URL_RE - a match report is not a YouTube video."""
    valid_urls = [
        "https://mens.nplnsw.com.au/match-report/round-14",
        "http://example-club.test/reports/2026-round-14.html",
    ]
    for url in valid_urls:
        resp = client.post("/analyze_match_report", params={"url": url})
        assert resp.status_code == 200, f"Expected 200 for {url}, got {resp.status_code}"


def test_analyze_match_report_fetch_failure_returns_502_not_500():
    app.dependency_overrides[get_match_report_fetcher] = lambda: FailingReportFetcher()
    try:
        resp = client.post(
            "/analyze_match_report", params={"url": "https://example-npl-report.test/round-14"}
        )
        assert resp.status_code == 502
        assert "detail" in resp.json()
    finally:
        app.dependency_overrides.clear()


def test_analyze_match_report_moments_are_searchable_afterward():
    """Proves search_key_moments works over match-report-sourced moments too
    - they land in the same store as transcript-sourced ones, no separate
    search path needed."""
    app.dependency_overrides[get_match_report_fetcher] = lambda: FakeReportFetcher()
    try:
        client.post("/analyze_match_report", params={"url": "https://example-npl-report.test/round-14"})
    finally:
        app.dependency_overrides.clear()

    resp = client.get("/search_key_moments", params={"q": "bookable"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] >= 1
    assert any("bookable" in r["description"] for r in body["results"])
