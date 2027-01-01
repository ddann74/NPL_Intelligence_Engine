import json

import httpx
import pytest

from app.commentary import format_time, parse_transcript
from app.transcript import GeminiTranscriptFetcher, TranscriptFetchError


def pairs(source):
    return [(c.start, c.text) for c in parse_transcript(source)]


def test_time_on_the_same_line():
    assert pairs("[12:34] He shoots\n1:02:03 - Corner\n(0:05) Kick-off") == [
        (754, "He shoots"), (3723, "Corner"), (5, "Kick-off")]


def test_youtube_copied_transcript_has_the_time_above_the_text():
    assert pairs("0:05\n5 seconds\nwelcome to Jubilee Stadium\n1:12\n1 minute, 12 secondsand a corner") == [
        (5, "welcome to Jubilee Stadium"), (72, "and a corner")]
    assert pairs("1:25:00\n5 minutes left here") == [(5100, "5 minutes left here")]


def test_srt_and_vtt():
    srt = "1\n00:00:01,000 --> 00:00:03,500\nHe <i>scores</i>!\n\n2\n01:00:04,000 --> 01:00:06,000\n[Music]\nFull time"
    assert pairs(srt) == [(1, "He scores!"), (3604, "Full time")]
    vtt = "WEBVTT\nKind: captions\n\n00:01.000 --> 00:02.000 align:start\nwhat a save\n\n00:02.000 --> 00:03.000\nwhat a save\nfrom Kalac"
    assert pairs(vtt) == [(1, "what a save"), (2, "from Kalac")]


def test_lines_without_times_stay_untimed():
    assert pairs("He scores!\n\nCorner.") == [(None, "He scores!"), (None, "Corner.")]


def test_a_score_or_a_number_is_not_a_time():
    assert pairs("It's 2-0 now\n4 minutes added") == [(None, "It's 2-0 now"), (None, "4 minutes added")]


def test_format_time():
    assert [format_time(s) for s in (None, 5, 754.9, 3723)] == [None, "00:05", "12:34", "1:02:03"]


def gemini(windows):
    """A fetcher whose Nth request gets the Nth reply, and the requests it made."""
    seen = []

    def handler(request):
        seen.append(request)
        reply = windows[min(len(seen), len(windows)) - 1]
        if isinstance(reply, int):
            return httpx.Response(reply, json={"error": {"message": "past the end"}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": reply}]}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GeminiTranscriptFetcher(api_key="secret-key", client=client), seen


def test_gemini_reads_a_long_video_in_windows():
    fetcher, seen = gemini(["[00:10] Kick-off", "[20:30] He scores!", 400])
    assert fetcher.fetch("https://youtu.be/x") == ["[00:10] Kick-off", "[20:30] He scores!"]
    windows = [json.loads(r.content)["contents"][0]["parts"][0]["videoMetadata"] for r in seen]
    assert [(w["startOffset"], w["endOffset"]) for w in windows] == [
        ("0s", "1200s"), ("1200s", "2400s"), ("2400s", "3600s")]


def test_gemini_times_counted_from_the_window_start_are_shifted():
    fetcher, _ = gemini(["[00:10] Kick-off", "[00:30] He scores!", 400])
    assert fetcher.fetch("https://youtu.be/x")[1] == "[20:30] He scores!"


def test_gemini_carries_on_through_a_silent_half_time():
    fetcher, _ = gemini(["[00:10] Kick-off", "NO SPEECH", "[40:10] Back under way", 400])
    assert fetcher.fetch("https://youtu.be/x")[-1] == "[40:10] Back under way"


def test_gemini_key_is_never_in_the_url():
    fetcher, seen = gemini(["[00:10] Kick-off", 400])
    fetcher.fetch("https://youtu.be/x")
    assert "secret-key" not in str(seen[0].url)
    assert seen[0].headers["x-goog-api-key"] == "secret-key"


def test_gemini_reports_a_cut_off_transcript_instead_of_returning_half():
    body = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "[00:10] Kick"}]}}]}
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)))
    with pytest.raises(TranscriptFetchError, match="cut the transcript short"):
        GeminiTranscriptFetcher(api_key="k", client=client).fetch("https://youtu.be/x")
