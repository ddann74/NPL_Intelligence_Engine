from types import SimpleNamespace

import pytest
from youtube_transcript_api import IpBlocked, TranscriptsDisabled

from app.transcript import NoTranscript, TranscriptFetchError, VideoTranscriptFetcher, YouTubeTranscriptFetcher

URL = "https://www.youtube.com/watch?v=abcdefghijk"


class Api:
    def __init__(self, result):
        self.result, self.calls = result, 0

    def fetch(self, video_id, languages):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return [SimpleNamespace(start=s, text=t) for s, t in self.result]


def test_lines_keep_their_times_and_are_fetched_once(tmp_path):
    api = Api([(1.5, "welcome\nback"), (3723.0, "he scores")])
    fetcher = YouTubeTranscriptFetcher(api, tmp_path / "saved")
    expected = ["[00:01] welcome back", "[1:02:03] he scores"]
    assert fetcher.fetch(URL) == expected and fetcher.fetch(URL) == expected
    assert api.calls == 1


def test_a_block_stops_there_even_with_gemini_available(tmp_path):
    api = Api(IpBlocked("abcdefghijk"))
    gemini = SimpleNamespace(fetch=lambda url: pytest.fail("must not go round a block"))
    with pytest.raises(TranscriptFetchError, match="Paste transcript"):
        VideoTranscriptFetcher(YouTubeTranscriptFetcher(api, tmp_path), gemini).fetch(URL)
    assert api.calls == 1 and not list(tmp_path.iterdir())


def test_gemini_is_used_when_there_is_no_transcript(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    youtube = YouTubeTranscriptFetcher(Api(TranscriptsDisabled("abcdefghijk")), tmp_path)
    assert VideoTranscriptFetcher(youtube, SimpleNamespace(fetch=lambda url: ["[00:01] hi"])).fetch(URL) == ["[00:01] hi"]
    with pytest.raises(NoTranscript, match="GEMINI_API_KEY"):
        VideoTranscriptFetcher(youtube).fetch(URL)
