"""
Tests for app/patterns.py. Per PRD.md section 6.2, every event type needs at least
5 true-positive and 3 true-negative example lines, checked in and passing in CI —
not just asserted in prose.
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.patterns import classify  # noqa: E402


TRUE_POSITIVES = {
    "goal": [
        "Payne scores from close range!",
        "What a header from the substitute, it's in!",
        "He volleys it into the top corner!",
        "A brilliant finish from the edge of the box!",
        "That's the equaliser, right on the stroke of half time!",
    ],
    "yellow_card": [
        "That's a yellow card for the tackle from behind.",
        "He goes into the book for dissent.",
        "The referee shows a yellow for the late challenge.",
        "Another booking for the visitors.",
        "Yellow card, and he'll be walking a tightrope now.",
    ],
    "red_card": [
        "He's been sent off for that challenge!",
        "Straight red card, no argument there.",
        "That's a second yellow, he's dismissed.",
        "The referee shows him a red card.",
        "He's been dismissed for violent conduct.",
    ],
    "substitution": [
        "A substitution for the home side, fresh legs on.",
        "He replaces the injured captain.",
        "Comes on for his first appearance of the season.",
        "The winger makes way after a tiring display.",
        "He is replaced by the young forward.",
    ],
    "penalty": [
        "Penalty awarded after the handball in the box!",
        "He'll take it from the spot.",
        "That's a penalty, no doubt about it.",
        "A spot kick given after the defender's foul.",
        "The video assistant referee confirms it's a penalty.",
    ],
    "own_goal": [
        "Unlucky, that's an own goal off the defender.",
        "It deflects past his own keeper, own goal.",
        "He turns it into his own net under pressure.",
        "An own goal to open the scoring here.",
        "That's going to go down as an own goal.",
    ],
}

TRUE_NEGATIVES = {
    "goal": [
        "The teams are walking out for the second half.",
        "Good possession from the home side here.",
        "The weather is clearing up nicely at the ground.",
    ],
    "yellow_card": [
        "The match is goalless after twenty minutes.",
        "Great save from the goalkeeper there.",
        "A corner kick for the away side.",
    ],
    "red_card": [
        "Solid defending to clear the danger.",
        "The crowd is really getting behind the home team.",
        "A throw-in deep in their own half.",
    ],
    "substitution": [
        "He plays a lovely through ball.",
        "The referee checks his notes after the whistle.",
        "A cagey start to this one.",
    ],
    "penalty": [
        "A tame effort straight at the keeper.",
        "They're passing it around confidently at the back.",
        "Half time approaches with the score still level.",
    ],
    "own_goal": [
        "A well-worked team goal from the visitors.",
        "The defender clears it comfortably for a corner.",
        "Kick-off is just moments away.",
    ],
}


def test_true_positives_detected():
    for event_type, lines in TRUE_POSITIVES.items():
        for line in lines:
            result = classify(line)
            assert event_type in result, (
                f"Expected '{event_type}' to be detected in: {line!r}, got {result}"
            )


def test_true_negatives_not_detected():
    for event_type, lines in TRUE_NEGATIVES.items():
        for line in lines:
            result = classify(line)
            assert event_type not in result, (
                f"Did not expect '{event_type}' in: {line!r}, got {result}"
            )


def test_every_event_type_has_minimum_fixture_counts():
    for event_type in TRUE_POSITIVES:
        assert len(TRUE_POSITIVES[event_type]) >= 5, (
            f"{event_type} needs >=5 true-positive examples"
        )
        assert len(TRUE_NEGATIVES[event_type]) >= 3, (
            f"{event_type} needs >=3 true-negative examples"
        )
