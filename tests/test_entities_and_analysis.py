from app.analysis import analyse
from app.commentary import parse_transcript
from app.entities import Roster, same_team

ROSTER = Roster(
    teams=["Sydney United 58", "APIA Leichhardt"],
    players={"Michael Krslovic": "Sydney United 58", "Dylan Rose": "Sydney United 58",
             "Oliver Kalac": "APIA Leichhardt", "Presley Ortiz": "APIA Leichhardt"},
)


def test_club_names_from_different_sources_match():
    assert same_team("Sydney United", "Sydney United 58 FC")
    assert same_team("Apia Leichhardt", "APIA Leichhardt FC")
    assert same_team("Western Sydney Wanderers Academy Youth", "Western Sydney Wanderers FC")
    assert same_team("St George Saints FC", "St. George FC")
    assert not same_team("Sydney United 58", "Sydney FC")
    assert not same_team("Sydney United 58", "Manly United")
    assert not same_team("St George City FA", "St George FC")


def test_short_team_names_work_inside_a_known_match():
    assert ROSTER.find("United on the ball again").team == "Sydney United 58"
    both = Roster(teams=["Sydney United 58", "Manly United"])
    assert both.find("United on the ball again").team is None
    assert both.find("Manly United on the ball").team == "Manly United"


def test_players_give_their_team():
    found = ROSTER.find("Krslovic plays it to Dylan Rose")
    assert found.players == ["Michael Krslovic", "Dylan Rose"] and found.team == "Sydney United 58"


def test_save_belongs_to_the_keepers_team():
    assert ROSTER.find("Krslovic's shot is saved by Kalac", "save").team == "APIA Leichhardt"
    assert ROSTER.find("Krslovic's shot is saved by Kalac", "shot").team == "Sydney United 58"


def test_misspelt_caption_name_is_recognised_but_everyday_words_are_not():
    assert ROSTER.find("krslovich with the shot").players == ["Michael Krslovic"]
    assert ROSTER.find("he rose highest to head it").players == []
    assert ROSTER.find("lovely ball from Rose").players == ["Dylan Rose"]


def test_analysis_counts_names_tone_and_peaks():
    cues = parse_transcript(
        "0:10 Krslovic on the ball\n1:05 GOOOAL! Brilliant from Krslovic! What a goal!\n"
        "2:10 poor pass from Ortiz\n2:30 that's not a good ball from Ortiz"
    )
    result = analyse(cues, ROSTER)
    rows = {r["name"]: r for r in result["players"]}
    assert rows["Michael Krslovic"]["mentions"] == 2 and rows["Michael Krslovic"]["praise"] == 1
    assert (rows["Presley Ortiz"]["praise"], rows["Presley Ortiz"]["criticism"]) == (0, 1)
    assert result["peaks"][0]["timestamp"] == "01:00" and result["peaks"][0]["level"] == 100


def test_analysis_without_times_has_no_chart():
    assert analyse(parse_transcript("What a goal!"), ROSTER)["excitement"] == []
