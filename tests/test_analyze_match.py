import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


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
