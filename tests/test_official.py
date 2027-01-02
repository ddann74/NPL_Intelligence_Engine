"""Reading official records and comparing commentary with them. All names are invented."""

import csv

import pytest

from app.commentary import parse_transcript
from app.official import (
    Incident, MatchRecord, compare, find_event_id, incident_second, list_matches, load_sofascore, parse_report_stats,
)
from app.patterns import detect


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


@pytest.fixture
def folder(tmp_path):
    team = tmp_path / "team_sydney-united-58_2026"
    write(team / "match_list.csv", [
        {"event_id": "111", "date": "2026-02-08", "home": "Sydney United 58", "away": "APIA Leichhardt FC", "score": "2-1"}])
    write(team / "videos_user.csv", [{"event_id": "111", "video_id": "abcdefghijk"}])
    write(team / "video_times_user.csv", [
        {"event_id": "111", "video_id": "abcdefghijk", "kickoff_s": "1000", "second_half_s": "4800"}])
    base = {"minute": "", "added": "", "type": "", "class": "", "is_home": "", "player": "", "player_in": ""}
    write(team / "matches" / "20260208_a-b_111" / "incidents.csv", [
        {**base, "type": "period", "minute": "90", "added": "999"},
        {**base, "type": "goal", "class": "regular", "minute": "17", "is_home": "True", "player": "Al Smith"},
        {**base, "type": "card", "class": "yellowRed", "minute": "45", "added": "2", "is_home": "False", "player": "Bo Jones"},
        {**base, "type": "goal", "class": "ownGoal", "minute": "60", "is_home": "False", "player": "Al Smith"},
        {**base, "type": "substitution", "class": "regular", "minute": "70", "is_home": "True", "player_in": "Cy Reed"}])
    write(team / "matches" / "20260208_a-b_111" / "lineups.csv", [
        {"side": "home", "player": "Al Smith"}, {"side": "away", "player": "Bo Jones"}])
    return tmp_path


def test_sofascore_match_is_found_from_its_video(folder):
    assert find_event_id(folder, "abcdefghijk") == "111"
    assert find_event_id(folder, "zzzzzzzzzzz") is None
    assert [m["event_id"] for m in list_matches(folder)] == ["111"]


def test_sofascore_record(folder):
    r = load_sofascore(folder, "111", "abcdefghijk")
    assert [(i.label, i.event_type, i.team) for i in r.incidents] == [
        ("17'", "goal", "Sydney United 58"), ("45+2'", "red_card", "APIA Leichhardt FC"),
        ("60'", "own_goal", "APIA Leichhardt FC"), ("70'", "substitution", "Sydney United 58")]
    assert (r.kickoff_s, r.second_half_s, r.kickoff_estimated) == (1000, 4800, False)
    assert r.players == {"Al Smith": "Sydney United 58", "Bo Jones": "APIA Leichhardt FC"}
    assert r.missing_goals == 1  # 2-1, but only two goals are listed
    assert load_sofascore(folder, "999") is None


def test_minutes_become_video_positions():
    r = MatchRecord("x", "A", "B", "0-0", kickoff_s=1000, second_half_s=4800)
    assert incident_second(Incident("goal", 17), r) == 1000 + 16.5 * 60
    assert incident_second(Incident("goal", 45, 2), r) == 1000 + 46.5 * 60
    assert incident_second(Incident("goal", 46), r) == 4800 + 30


def test_commentary_is_checked_against_the_record(folder):
    r = load_sofascore(folder, "111", "abcdefghijk")
    # 17' is about 33:10 in the video; the red card at 45+2' is about 1:03:10.
    moments = detect(parse_transcript("33:20 He scores!\n50:00 What a goal!\n1:03:30 He's sent off!"))
    result = compare(moments, [None] * 3, r)
    assert result["lined_up"]
    assert [(c["event_type"], c["moment"]) for c in result["confirmed"]] == [("goal", 0), ("red_card", 2)]
    assert [m["event_type"] for m in result["missed"]] == ["own_goal", "substitution"]
    assert result["missed"][0]["video_seconds"] == 4800 + 14 * 60 + 30
    assert result["not_in_record"] == [1]


def test_without_kickoff_times_only_totals_are_compared(folder):
    r = load_sofascore(folder, "111", "another-video")
    result = compare(detect(parse_transcript("33:20 He scores!")), [None], r)
    assert not result["lined_up"] and result["counts"]["goal"] == {"commentary": 1, "official": 2}


def test_report_stats_in_both_layouts_the_league_uses():
    first = parse_report_stats([
        "Match Stats", "Sydney United 58 2 (Al Smith 17’, 90+5’)", "APIA Leichhardt: 1 (Cy Reed 30og’)", "Referee: Z",
        "Sydney United 58: 1. Dee Fox, 7. Al Smith (17. Eli Ray 46’)", "Yellow Cards: 8. Dee Fox 64’", "Red Cards: Nil",
        "APIA Leichhardt 1. Bo Jones, 9. Gus Lee", "Yellow Cards: Nil", "Red Cards: Bo Jones 82’"])
    assert first.score == "2-1" and first.missing_goals == 0
    assert [(i.label, i.event_type, i.player) for i in first.incidents] == [
        ("17'", "goal", "Al Smith"), ("30'", "own_goal", "Cy Reed"), ("46'", "substitution", "Eli Ray"),
        ("64'", "yellow_card", "Dee Fox"), ("82'", "red_card", "Bo Jones"), ("90+5'", "goal", "Al Smith")]
    assert first.players["Gus Lee"] == "APIA Leichhardt" and first.players["Eli Ray"] == "Sydney United 58"

    second = parse_report_stats(["Match Stats", "Sydney FC 0", "SD Raiders FC 3 (Smith ’35 Jones ’86 ‘90+1)"])
    assert [(i.label, i.player) for i in second.incidents] == [("35'", "Smith"), ("86'", "Jones"), ("90+1'", "Jones")]


def test_report_without_stats():
    assert parse_report_stats(["A preview of the grand final"]) is None
