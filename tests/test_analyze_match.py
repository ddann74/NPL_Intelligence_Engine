import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app, get_transcript_fetcher  # noqa: E402
from app.transcript import TranscriptFetcher  # noqa: E402

client = TestClient(app)


class FakeFetcher(TranscriptFetcher):
    """Test double proving analyze_match genuinely uses the injected fetcher's output,
    not a hardcoded list — this line is deliberately unlike the real SampleTranscriptFetcher
    output so a false-pass (test happens to match hardcoded data) is impossible."""

    def fetch(self, url: str) -> list[str]:
        return ["Completely different injected line: he's sent off for a reckless tackle!"]


def test_analyze_match_uses_injected_fetcher_not_hardcoded_data():
    app.dependency_overrides[get_transcript_fetcher] = lambda: FakeFetcher()
    try:
        resp = client.post(
            "/analyze_match", params={"url": "https://www.youtube.com/watch?v=fBQJzP8Rr4E"}
        )
        assert resp.status_code == 200
        body = resp.json()
        descriptions = [m["description"] for m in body["key_moments"]]
        assert any("sent off" in d for d in descriptions)
        event_types = [m["event_type"] for m in body["key_moments"]]
        assert "red_card" in event_types
    finally:
        app.dependency_overrides.clear()


def test_analyze_match_valid_url_returns_moments():
    resp = client.post(
        "/analyze_match", params={"url": "https://www.youtube.com/watch?v=fBQJzP8Rr4E"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert "match_id" in body
    # key_moments_count must equal len(key_moments) — not a hardcoded/independent number.
    assert body["key_moments_count"] == len(body["key_moments"])
    assert body["key_moments_count"] > 0
    # summary should reflect the actual counts, not be a static string.
    assert str(body["key_moments_count"]) in body["summary"] or "total moments" in body["summary"]


def test_analyze_match_invalid_url_returns_4xx():
    resp = client.post("/analyze_match", params={"url": "not-a-real-url"})
    assert 400 <= resp.status_code < 500
    assert "detail" in resp.json()


def test_analyze_match_missing_url_returns_4xx():
    resp = client.post("/analyze_match")
    assert 400 <= resp.status_code < 500
