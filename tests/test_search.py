import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _seed_a_match():
    """analyze_match with a valid URL populates the in-memory store with known moments
    (one goal, one yellow_card) — see app/main.py's placeholder transcript."""
    resp = client.post(
        "/analyze_match", params={"url": "https://www.youtube.com/watch?v=fBQJzP8Rr4E"}
    )
    assert resp.status_code == 200
    return resp.json()


def test_search_goal_returns_only_goal_related_results():
    _seed_a_match()
    resp = client.get("/search_key_moments", params={"q": "goal"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] > 0
    for r in body["results"]:
        assert "goal" in r["event_type"].lower() or "goal" in r["description"].lower()


def test_search_no_match_returns_empty():
    _seed_a_match()
    resp = client.get("/search_key_moments", params={"q": "zzz_nonexistent_term"})
    assert resp.status_code == 200
    assert resp.json()["count"] == 0
    assert resp.json()["results"] == []


def test_search_respects_top_k():
    _seed_a_match()
    _seed_a_match()  # seed twice so there could be more than 1 matching result
    resp = client.get("/search_key_moments", params={"q": "card", "top_k": 1})
    assert resp.status_code == 200
    assert len(resp.json()["results"]) <= 1
