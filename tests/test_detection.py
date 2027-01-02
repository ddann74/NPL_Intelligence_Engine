"""Detection over single lines and over whole commentaries."""

import pytest

from app.commentary import parse_transcript
from app.patterns import classify, detect


@pytest.mark.parametrize("line", [
    "The team in yellow are pressing high",
    "Sydney United in their yellow shirts today",
    "The yellow and blue of Sydney Olympic",
    "That's a goal kick for APIA",
    "They need a goal here",
    "No goals yet at Lambert Park",
    "He has scored five goals this season",
    "He was sent off last week",
    "Payne could have been booked for that",
    "Lucky not to get a second yellow there",
    "No penalty, says the referee",
    "Big appeals for a penalty",
    "The referee dismissed the appeals",
    "They booked their place in the final",
    "It's in the corner of the box",
    "We're into injury time",
    "APIA are a goal down and pushing for an equaliser",
    "The scores are level",
    # From the first real match listened to, with the names changed
    "The loss from Payne, which resulted in that goal for Smith",
    "Sends it wide.",
    "Looks to the corner and found it.",
    "Just turned away by Wollongong, but they've got those crosses",
])
def test_nothing_happened(line):
    assert classify(line) == []


@pytest.mark.parametrize("line, expected", [
    ("No goal, the flag is up for offside", ["disallowed_goal", "offside"]),
    ("He thought he had scored but the goal is ruled out", ["disallowed_goal"]),
    ("He shoots just wide of the post", ["shot", "near_miss"]),
    ("He heads it over the bar", ["shot", "near_miss"]),
    ("He hits the crossbar! So close!", ["near_miss"]),
    ("What a save from Kalac", ["save"]),
    ("The keeper tips it over for a corner", ["save", "corner"]),
    ("Free kick in a dangerous area", ["free_kick"]),
    ("He's down holding his ankle and the physio is on", ["injury"]),
    ("In off the post! What a goal!", ["goal"]),
    ("His shot is saved and the rebound is tucked home", ["goal", "save"]),
    ("Into the top corner, but it's saved!", ["save"]),
    ("On comes Julian Cop for Leroy Jennings", ["substitution"]),
    ("sydney united score and take the lead", ["goal"]),
    ("That's a second yellow, he's off", ["red_card"]),
    ("A second yellow and he's off!", ["red_card"]),
    ("He gets the yellow for that", ["yellow_card"]),
])
def test_what_happened(line, expected):
    assert classify(line) == expected


def events(text):
    return [(m.event_type, m.start) for m in detect(parse_transcript(text))]


def test_moments_carry_the_time_of_their_line():
    assert events("19:52 Kick-off\n36:40 He scores!") == [("goal", 2200)]


def test_goal_ruled_out_a_few_seconds_later_is_corrected():
    assert events("10:00 He scores!\n10:12 No, it won't count") == [("disallowed_goal", 600)]
    assert events("10:00 He scores!\n10:05 The flag is up") == [("disallowed_goal", 600), ("offside", 605)]


def test_goal_given_after_a_flag_stays_a_goal():
    assert events("10:00 He scores!\n10:05 The flag is up\n10:15 The goal stands")[0] == ("goal", 600)


def test_offside_long_after_a_goal_changes_nothing():
    assert events("10:00 He scores!\n14:00 Offside this time")[0] == ("goal", 600)


def test_goal_found_to_be_an_own_goal():
    assert events("10:00 It's a goal!\n10:20 That's an own goal off Henderson") == [("own_goal", 600)]


def test_repeated_talk_is_one_goal_and_a_later_goal_is_another():
    text = "10:00 He scores!\n10:15 What a goal!\n10:40 What a goal that is!\n20:00 She scores!"
    assert events(text) == [("goal", 600), ("goal", 1200)]


def test_caption_lines_cut_mid_sentence_are_read_together():
    assert events("10:00 and that is going to be a goal\n10:03 kick for APIA") == []
    assert events("10:00 he's been shown a yellow\n10:02 card by the referee") == [("yellow_card", 600)]
    assert events("10:00 he puts that one into the top corner\n10:03 but it is saved") == [("save", 603)]


def goals(text):
    return [(m.event_type, int(m.start)) for m in detect(parse_transcript(text)) if m.event_type == "goal"]


def test_a_new_score_shows_a_goal_that_was_not_understood():
    assert goals("[38:44] Smith was right on the spot\n[38:55] 1-0.\n[39:14] Great finish in the end") == [("goal", 2335)]
    assert goals("[10:00] Still 1-0 here\n[30:00] So that is two nil to the visitors") == [("goal", 1800)]


def test_a_look_back_does_not_hide_the_next_goal():
    text = "[47:11] The loss which resulted in that goal for Smith\n[47:38] In the back of the net\n[47:54] 2-0 after 27 minutes"
    assert goals(text) == [("goal", 2858)]


@pytest.mark.parametrize("line", [
    "1-0 after 50 minutes of play", "They play a lovely one-two", "They line up 4-3-3", "It was 1-0 last week", "He is one on one",
])
def test_a_score_alone_is_not_a_goal(line):
    assert goals(f"[10:00] {line}") == []


def test_the_same_score_said_again_is_not_a_goal():
    assert goals("[10:00] He scores!\n[11:30] 1-0\n[30:00] 1-0 the score\n[45:00] Nil one for the home side") == [("goal", 600)]
