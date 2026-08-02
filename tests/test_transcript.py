import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from app.transcript import SampleTranscriptFetcher, TranscriptFetcher  # noqa: E402


def test_sample_fetcher_returns_two_known_lines():
    fetcher = SampleTranscriptFetcher()
    lines = fetcher.fetch("https://www.youtube.com/watch?v=anything")
    assert isinstance(lines, list)
    assert len(lines) == 2
    assert all(isinstance(line, str) for line in lines)


def test_sample_fetcher_ignores_url_content():
    """Documents real, known behavior: this stand-in returns identical output regardless
    of URL — it is NOT a real integration. This test exists so that behavior is explicit
    and locked in, not accidentally "fixed" into looking more real than it is."""
    fetcher = SampleTranscriptFetcher()
    assert fetcher.fetch("https://www.youtube.com/watch?v=aaa") == fetcher.fetch(
        "https://www.youtube.com/watch?v=bbb"
    )


def test_transcript_fetcher_is_abstract():
    with pytest.raises(TypeError):
        TranscriptFetcher()
