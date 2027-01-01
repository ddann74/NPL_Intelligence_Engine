import pytest
from fastapi.testclient import TestClient

from app.main import app, get_match_report_fetcher
from app.match_report import LeagueReportFetcher, MatchReportFetchError, MatchReportFetcher
from app.transcript import NoTranscript, YouTubeTranscriptFetcher

client = TestClient(app)
VIDEO = "https://www.youtube.com/watch?v=abcdefghijk"
TEXT = (
    "20:00 Sydney United win a corner\n20:10 He shoots, saved!\n36:40 He scores! Sydney United lead\n"
    "50:00 APIA with a chance, just wide\n55:00 yellow card for APIA\n58:00 one word: goal"
)


class Report(MatchReportFetcher):
    def fetch(self, url):
        return ["Al Smith scored in the 17th minute.", "Bo Jones had a shot saved in the 20th minute.",
                "Match Stats", "Sydney United 58 1 (Al Smith 17’)", "APIA Leichhardt 0",
                "Sydney United 58: 7. Al Smith", "Yellow Cards: Nil", "APIA Leichhardt: 1. Bo Jones", "Yellow Cards: Bo Jones 50’"]


@pytest.fixture
def report():
    app.dependency_overrides[get_match_report_fetcher] = Report
    yield "https://mens.nplnsw.com.au/report"
    app.dependency_overrides.clear()


def analyse_text(**extra):
    resp = client.post("/analyze_transcript", json={"text": TEXT, "url": VIDEO, "teams": ["Sydney United 58", "APIA Leichhardt"], **extra})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_page_is_served():
    assert "Intelligence Engine" in client.get("/").text


def test_pasted_transcript_keeps_real_times():
    body = analyse_text()
    goal = next(m for m in body["key_moments"] if m["event_type"] == "goal")
    assert (goal["timestamp"], goal["video_seconds"], goal["team"]) == ("36:40", 2200, "Sydney United 58")
    assert body["video_id"] == "abcdefghijk" and body["untimed_lines"] == 0


def test_filters():
    url = f"/matches/{analyse_text()['match_id']}/moments"
    types = lambda **p: [m["event_type"] for m in client.get(url, params=p).json()["key_moments"]]  # noqa: E731
    assert types(types=["corner", "yellow_card"]) == ["corner", "yellow_card"]
    assert types(team="APIA") == ["near_miss", "yellow_card"]
    assert types(types=["goal"]) == ["goal", "goal"] and types(types=["goal"], unsure=False) == ["goal"]
    assert client.get(url, params={"types": "nonsense"}).status_code == 400


def test_every_mention_of_a_player(report):
    body = analyse_text(text="1:00 Smith on the ball\n2:00 quiet spell\n3:00 Smith again", teams=[], report_url=report)
    lines = client.get(f"/matches/{body['match_id']}/mentions", params={"player": "Al Smith"}).json()["lines"]
    assert [l["timestamp"] for l in lines] == ["01:00", "03:00"]


def test_report_uses_its_own_stats_for_goals_and_cards(report):
    body = client.post("/analyze_match_report", params={"url": report}).json()
    assert [(m["event_type"], m["minute"]) for m in body["key_moments"]] == [
        ("goal", 17), ("shot", 20), ("save", 20), ("yellow_card", 50)]


def test_check_against_a_report(report):
    body = analyse_text()
    assert client.post(f"/matches/{body['match_id']}/check", json={}).status_code == 404
    result = client.post(f"/matches/{body['match_id']}/check",
                         json={"report_url": report, "kickoff_s": 1200, "second_half_s": 5000}).json()
    assert [c["minute"] for c in result["confirmed"]] == ["17'"]
    assert [m["event_type"] for m in result["missed"]] == ["yellow_card"]


def test_live_feed_corrects_itself():
    match_id = client.post("/live", json={"url": VIDEO}).json()["match_id"]
    add = lambda text, s: client.post(f"/live/{match_id}/lines", json={"lines": [{"text": text, "seconds": s}]}).json()  # noqa: E731
    assert [m["event_type"] for m in add("He scores!", 100)["key_moments"]] == ["goal"]
    assert [m["event_type"] for m in add("No, it won't count", 110)["key_moments"]] == ["disallowed_goal"]


def test_lines_cannot_be_added_to_a_finished_match():
    resp = client.post(f"/live/{analyse_text()['match_id']}/lines", json={"lines": [{"text": "x"}]})
    assert resp.status_code == 409


def test_no_made_up_moments_without_a_key(monkeypatch):
    monkeypatch.delenv("NPL_SAMPLE_MODE")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def no_transcript(self, url):
        raise NoTranscript("No transcript.")

    monkeypatch.setattr(YouTubeTranscriptFetcher, "fetch", no_transcript)
    resp = client.post("/analyze_match", params={"url": VIDEO})
    assert resp.status_code == 502 and resp.json()["detail"] == "No transcript."


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8770/", "https://example.com/x", "https://nplnsw.com.au.evil.test/", "https://nplnsw.com.au@evil.test/"])
def test_reports_are_only_read_from_league_sites(url):
    with pytest.raises(MatchReportFetchError, match="only be read"):
        LeagueReportFetcher().fetch(url)


@pytest.mark.parametrize("url, ok", [
    ("https://www.youtube.com/live/abcdefghijk?si=x", True), ("https://www.youtube.com/watch?list=a&v=abcdefghijk", True),
    ("https://youtu.be/abcdefghijk?t=5", True), ("https://youtube.com.evil.test/watch?v=abcdefghijk", False)])
def test_video_links(url, ok):
    assert client.post("/live", json={"url": url}).status_code == (200 if ok else 400)
