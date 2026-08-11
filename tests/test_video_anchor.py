import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.video_anchor import (  # noqa: E402
    AnchorPoint,
    interpolate_timestamp,
    parse_chapter_markers,
    match_chapter_to_event,
    MAX_STOPPAGE_EXTRAPOLATION_MINUTES,
)


# Kickoff at 0:15 into the video, second-half restart at 55:30 into the
# video - a plausible full-match-broadcast pair with a real halftime break
# and pre-match build-up baked into the gap between them.
KICKOFF = AnchorPoint(match_minute=0, video_timestamp_seconds=15)
SECOND_HALF = AnchorPoint(match_minute=45, video_timestamp_seconds=55 * 60 + 30)


def test_interpolate_within_first_half_segment():
    # Halfway through the first half should land halfway through that
    # segment's video span.
    result = interpolate_timestamp(22.5, [KICKOFF, SECOND_HALF])
    assert result is not None
    seconds, method = result
    expected_seconds = round(15 + 0.5 * (SECOND_HALF.video_timestamp_seconds - 15))
    assert seconds == expected_seconds
    assert method == "interpolated"


def test_interpolate_exact_anchor_returns_that_anchor():
    result = interpolate_timestamp(45, [KICKOFF, SECOND_HALF])
    assert result == (SECOND_HALF.video_timestamp_seconds, "interpolated")


def test_extrapolate_second_half_reuses_first_half_rate():
    """With only 2 anchors, minute 67.5 (second-half) has no bracketing
    second anchor - this factors in the ongoing broadcast by continuing the
    established first-half rate forward from the second-half kickoff."""
    result = interpolate_timestamp(67.5, [KICKOFF, SECOND_HALF])
    assert result is not None
    seconds, method = result
    rate = (SECOND_HALF.video_timestamp_seconds - KICKOFF.video_timestamp_seconds) / 45
    expected_seconds = round(SECOND_HALF.video_timestamp_seconds + 22.5 * rate)
    assert seconds == expected_seconds
    assert method == "extrapolated"


def test_extrapolate_stoppage_time_past_90():
    """The specific case this was built for: an event at 90+3 with only a
    kickoff/second-half-kickoff anchor pair still gets a real estimate,
    computed from the same observed rate - not refused just because 93 is
    past every anchor given."""
    result = interpolate_timestamp(93, [KICKOFF, SECOND_HALF])
    assert result is not None
    seconds, method = result
    assert method == "extrapolated"
    assert seconds > SECOND_HALF.video_timestamp_seconds


def test_extrapolation_refused_far_beyond_cap():
    far_minute = 45 + 45 + MAX_STOPPAGE_EXTRAPOLATION_MINUTES + 1
    assert interpolate_timestamp(far_minute, [KICKOFF, SECOND_HALF]) is None


def test_extrapolation_allowed_exactly_at_cap():
    at_cap_minute = 45 + 45 + MAX_STOPPAGE_EXTRAPOLATION_MINUTES
    result = interpolate_timestamp(at_cap_minute, [KICKOFF, SECOND_HALF])
    assert result is not None


def test_two_anchors_at_same_minute_within_bracket_returns_that_timestamp():
    """Degenerate but real input: two anchors both claiming minute 45
    (e.g. duplicate submission) - a target minute that lands exactly on
    them can't compute a rate, so it just returns their shared timestamp
    rather than dividing by zero."""
    dup_a = AnchorPoint(match_minute=45, video_timestamp_seconds=100)
    dup_b = AnchorPoint(match_minute=45, video_timestamp_seconds=100)
    result = interpolate_timestamp(45, [dup_a, dup_b])
    assert result == (100, "interpolated")


def test_two_anchors_at_same_minute_beyond_bracket_refuses():
    """Same degenerate pair, but asked for a minute past both of them -
    no rate can be established to extrapolate with, so this refuses
    rather than guessing."""
    dup_a = AnchorPoint(match_minute=45, video_timestamp_seconds=100)
    dup_b = AnchorPoint(match_minute=45, video_timestamp_seconds=100)
    assert interpolate_timestamp(50, [dup_a, dup_b]) is None


def test_refuses_minute_before_first_anchor():
    result = interpolate_timestamp(-5, [KICKOFF, SECOND_HALF])
    assert result is None


def test_refuses_with_fewer_than_two_anchors():
    assert interpolate_timestamp(20, []) is None
    assert interpolate_timestamp(20, [KICKOFF]) is None


def test_parse_chapter_markers_youtube_style_description():
    description = (
        "Full match highlights from Round 14.\n"
        "0:00 Intro\n"
        "2:15 GOAL - Payne opens the scoring\n"
        "14:40 Yellow card - Martinez\n"
        "1:02:10 - Full time whistle\n"
        "Follow us on social media #NPLNSW\n"
    )
    chapters = parse_chapter_markers(description)
    assert (0, "Intro") in chapters
    assert (2 * 60 + 15, "GOAL - Payne opens the scoring") in chapters
    assert (14 * 60 + 40, "Yellow card - Martinez") in chapters
    assert (62 * 60 + 10, "Full time whistle") in chapters
    # non-chapter lines must not produce spurious entries
    assert len(chapters) == 4


def test_parse_chapter_markers_empty_description():
    assert parse_chapter_markers("") == []
    assert parse_chapter_markers("No timestamps in this description at all.") == []


def test_match_chapter_to_event_finds_same_classified_type():
    chapters = parse_chapter_markers(
        "2:15 GOAL - Payne opens the scoring\n14:40 Yellow card - Martinez\n"
    )
    hit = match_chapter_to_event("goal", chapters)
    assert hit == (2 * 60 + 15, "GOAL - Payne opens the scoring")

    hit = match_chapter_to_event("yellow_card", chapters)
    assert hit == (14 * 60 + 40, "Yellow card - Martinez")


def test_match_chapter_to_event_no_match_returns_none():
    chapters = parse_chapter_markers("2:15 GOAL - Payne opens the scoring\n")
    assert match_chapter_to_event("red_card", chapters) is None


def test_match_chapter_to_event_empty_chapters_returns_none():
    assert match_chapter_to_event("goal", []) is None
