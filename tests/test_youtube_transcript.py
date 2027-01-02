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


def test_a_block_stops_after_one_request(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    api = Api(IpBlocked("abcdefghijk"))
    with pytest.raises(TranscriptFetchError, match="Paste transcript"):
        VideoTranscriptFetcher(YouTubeTranscriptFetcher(api, tmp_path)).fetch(URL)
    assert api.calls == 1 and not list(tmp_path.iterdir())


def test_no_transcript_says_how_to_go_on(tmp_path):
    with pytest.raises(NoTranscript, match="no English transcript"):
        YouTubeTranscriptFetcher(Api(TranscriptsDisabled("abcdefghijk")), tmp_path).fetch(URL)


def test_the_videos_own_transcript_comes_first(tmp_path):
    def never(url):
        raise AssertionError("not needed")

    fetcher = VideoTranscriptFetcher(YouTubeTranscriptFetcher(Api([(1, "hi")]), tmp_path), SimpleNamespace(fetch=never))
    assert fetcher.fetch(URL) == ["[00:01] hi"]


def test_without_a_transcript_gemini_is_asked_once(tmp_path):
    api, asked = Api(TranscriptsDisabled("abcdefghijk")), []
    gemini = SimpleNamespace(fetch=lambda url: asked.append(url) or ["[00:01] hi"])
    fetcher = VideoTranscriptFetcher(YouTubeTranscriptFetcher(api, tmp_path), gemini)
    assert fetcher.fetch(URL) == fetcher.fetch(URL) == ["[00:01] hi"]
    assert len(asked) == 1 and api.calls == 1
