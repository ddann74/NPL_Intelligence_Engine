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


def test_search_negative_top_k_returns_4xx_not_negative_count():
    """Regression test: this used to return {"count": -5, "results": []} — a
    self-contradictory response (negative count, empty list) instead of rejecting the
    input. Found by manual edge-case probing in ralph iteration 25."""
    _seed_a_match()
    resp = client.get("/search_key_moments", params={"q": "goal", "top_k": -5})
    assert 400 <= resp.status_code < 500


def test_search_top_k_zero_returns_empty_with_matching_count():
    _seed_a_match()
    resp = client.get("/search_key_moments", params={"q": "goal", "top_k": 0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["results"] == []
    assert body["count"] == 0  # must match len(results), not a stale/independent number


def test_search_count_always_equals_len_results():
    """General regression guard: count must never lie about what's actually returned,
    regardless of top_k value."""
    _seed_a_match()
    for top_k in [0, 1, 2, 5, 100]:
        resp = client.get("/search_key_moments", params={"q": "card", "top_k": top_k})
        body = resp.json()
        assert body["count"] == len(body["results"]), f"Mismatch at top_k={top_k}: {body}"


def test_search_missing_query_returns_4xx():
    resp = client.get("/search_key_moments")
    assert 400 <= resp.status_code < 500
