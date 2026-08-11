import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.match_time import extract_minute  # noqa: E402
from app.match_report import SampleMatchReportFetcher  # noqa: E402


def test_extract_minute_exact_ordinal():
    parsed = extract_minute("Payne opened the scoring in the 12th minute with a close-range finish.")
    assert parsed is not None
    assert parsed.minute == 12
    assert parsed.confidence == "exact"


def test_extract_minute_exact_stoppage_notation():
    parsed = extract_minute("A last-gasp winner in the 90+3 minute stunned the crowd.")
    assert parsed is not None
    assert parsed.minute == 93
    assert parsed.confidence == "exact"


def test_extract_minute_bare_stoppage_time_defaults_to_second_half():
    parsed = extract_minute("Sydney United pulled one back through an own goal in stoppage time.")
    assert parsed is not None
    assert parsed.minute == 93  # 90 + DEFAULT_STOPPAGE_MINUTES(3)
    assert parsed.confidence == "estimated"


def test_extract_minute_first_half_stoppage_time():
    parsed = extract_minute("A goal in first half stoppage time levelled the scores.")
    assert parsed is not None
    assert parsed.minute == 48  # 45 + DEFAULT_STOPPAGE_MINUTES(3)
    assert parsed.confidence == "estimated"


def test_extract_minute_bare_second_half_uses_midpoint():
    parsed = extract_minute("A second yellow card saw Sydney United reduced to ten men in the second half.")
    assert parsed is not None
    assert parsed.minute == 67.5  # midpoint of 45-90
    assert parsed.confidence == "estimated"


def test_extract_minute_bare_first_half_uses_midpoint():
    parsed = extract_minute("A cagey opening saw few chances in the first half.")
    assert parsed is not None
    assert parsed.minute == 22.5  # midpoint of 0-45
    assert parsed.confidence == "estimated"


def test_extract_minute_remaining_no_half_assumes_90_minute_regulation():
    parsed = extract_minute("Substitute Chen comes on to replace a tiring winger with twenty minutes remaining.")
    assert parsed is not None
    assert parsed.minute == 70  # 90 - 20
    assert parsed.confidence == "estimated"


def test_extract_minute_remaining_in_named_half():
    parsed = extract_minute("A tactical switch with ten minutes remaining in the first half.")
    assert parsed is not None
    assert parsed.minute == 35  # 45 - 10
    assert parsed.confidence == "estimated"


def test_extract_minute_remaining_accepts_digits_too_not_only_words():
    parsed = extract_minute("A late change with 5 minutes remaining.")
    assert parsed is not None
    assert parsed.minute == 85  # 90 - 5
    assert parsed.confidence == "estimated"


def test_extract_minute_no_temporal_language_returns_none():
    """Different from a vague-but-present time reference - a line that says
    nothing about when at all must not get a fabricated minute."""
    parsed = extract_minute("Martinez was shown a yellow card for a late challenge on the edge of the box.")
    assert parsed is None


def test_extract_minute_second_goal_does_not_false_positive_as_second_half():
    """"APIA's second goal" contains the word "second" but not "second
    half" - must not trip the bare-second-half midpoint rule."""
    parsed = extract_minute("APIA's second goal came from a penalty converted after a foul in the area.")
    assert parsed is None


def test_extract_minute_against_every_real_sample_report_line():
    """Runs extract_minute over every line SampleMatchReportFetcher actually
    returns - the same fixture app/main.py's default endpoint behavior uses -
    proving this isn't just cherry-picked strings above."""
    lines = SampleMatchReportFetcher().fetch("https://example.test/report")
    expected = {
        "Payne opened the scoring in the 12th minute with a close-range finish.": 12,
        "Martinez was shown a yellow card for a late challenge on the edge of the box.": None,
        "APIA's second goal came from a penalty converted after a foul in the area.": None,
        "A second yellow card saw Sydney United reduced to ten men in the second half.": 67.5,
        "Substitute Chen comes on to replace a tiring winger with twenty minutes remaining.": 70,
        "Sydney United pulled one back through an own goal in stoppage time.": 93,
    }
    for line, expected_minute in expected.items():
        assert line in lines, f"fixture line changed, test needs updating: {line!r}"
        parsed = extract_minute(line)
        actual = parsed.minute if parsed else None
        assert actual == expected_minute, f"{line!r}: expected {expected_minute}, got {actual}"
