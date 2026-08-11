import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _analyze_sample_report() -> str:
    resp = client.post(
        "/analyze_match_report", params={"url": "https://example-npl-report.test/round-14"}
    )
    assert resp.status_code == 200
    return resp.json()["match_id"]


def test_anchor_unknown_match_id_returns_404():
    resp = client.post(
        "/anchor_match_report_video", params={"match_id": "doesnotexist"}, json={}
    )
    assert resp.status_code == 404


def test_anchor_with_no_anchors_and_no_chapters_marks_unavailable():
    match_id = _analyze_sample_report()
    resp = client.post("/anchor_match_report_video", params={"match_id": match_id}, json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["match_id"] == match_id
    assert len(body["key_moments"]) > 0
    for m in body["key_moments"]:
        assert m["anchor_method"] == "unavailable"
        assert m["video_timestamp_seconds"] is None


def test_anchor_with_interpolation_anchors_estimates_timestamps():
    match_id = _analyze_sample_report()
    resp = client.post(
        "/anchor_match_report_video",
        params={"match_id": match_id},
        json={
            "anchors": [
                {"match_minute": 0, "video_timestamp_seconds": 15},
                {"match_minute": 45, "video_timestamp_seconds": 55 * 60 + 30},
            ]
        },
    )
    assert resp.status_code == 200
    body = resp.json()

    # "Payne opened the scoring in the 12th minute" has a real parsed minute
    # and falls inside the anchored first-half segment.
    goal_moment = next(m for m in body["key_moments"] if "12th minute" in m["description"])
    assert goal_moment["parsed_minute"] == 12
    assert goal_moment["minute_confidence"] == "exact"
    assert goal_moment["anchor_method"] == "interpolated"
    assert goal_moment["video_timestamp_seconds"] is not None

    # "Martinez was shown a yellow card..." has no temporal language at all,
    # so it must stay unavailable even though anchors were supplied.
    no_time_moment = next(m for m in body["key_moments"] if "Martinez" in m["description"])
    assert no_time_moment["parsed_minute"] is None
    assert no_time_moment["anchor_method"] == "unavailable"


def test_anchor_chapter_match_takes_priority_over_interpolation():
    match_id = _analyze_sample_report()
    resp = client.post(
        "/anchor_match_report_video",
        params={"match_id": match_id},
        json={
            "anchors": [
                {"match_minute": 0, "video_timestamp_seconds": 15},
                {"match_minute": 45, "video_timestamp_seconds": 55 * 60 + 30},
            ],
            "chapter_text": "2:15 GOAL - Payne opens the scoring\n",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    goal_moment = next(m for m in body["key_moments"] if "12th minute" in m["description"])
    assert goal_moment["anchor_method"] == "chapter_match"
    assert goal_moment["video_timestamp_seconds"] == 2 * 60 + 15


def test_anchor_response_moments_still_carry_original_fields():
    match_id = _analyze_sample_report()
    resp = client.post("/anchor_match_report_video", params={"match_id": match_id}, json={})
    body = resp.json()
    for m in body["key_moments"]:
        assert "timestamp" in m
        assert "event_type" in m
        assert "description" in m
        assert "confidence" in m
