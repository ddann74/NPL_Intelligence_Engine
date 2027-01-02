import struct
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.entities import Roster
from app.speech import SpeechError, Spoken, Transcriber

client = TestClient(main.app)
VIDEO = "https://www.youtube.com/watch?v=abcdefghijk"
SOUND = {"content-type": "application/octet-stream"}
TEN_SECONDS = struct.pack("<h", 100) * 160_000


class Listener:
    def __init__(self):
        self.says = []

    def transcribe(self, pcm, roster):
        if isinstance(self.says, Exception):
            raise self.says
        return self.says


@pytest.fixture
def listener(tmp_path, monkeypatch):
    fake = Listener()
    monkeypatch.setattr(main, "TRANSCRIPT_FOLDER", tmp_path / "heard")
    main.app.dependency_overrides[main.get_transcriber] = lambda: fake
    yield fake
    main.app.dependency_overrides.clear()


def hear(match_id, **params):
    return client.post(f"/live/{match_id}/sound", params=params, content=TEN_SECONDS, headers=SOUND)


def start():
    return client.post("/live", json={"url": VIDEO}).json()["match_id"]


def test_words_land_at_their_place_in_the_video(listener):
    match_id = start()
    listener.says = [Spoken(4.0, "He scores!")]
    assert hear(match_id, seconds=600).json()["key_moments"][0]["video_seconds"] == 604
    listener.says = [Spoken(4.0, "Corner.")]
    fast = hear(match_id, seconds=900, rate=1.5).json()["key_moments"][1]
    assert fast["video_seconds"] == 906  # 4 seconds of sound at 1.5 speed is 6 seconds of video


def test_hearing_a_part_again_replaces_it(listener):
    match_id = start()
    listener.says = [Spoken(1, "He scores!")]
    hear(match_id, seconds=100)
    body = hear(match_id, seconds=95).json()
    assert body["lines"] == 1 and len(body["key_moments"]) == 1


def test_what_was_heard_is_saved_and_can_be_pasted_back(listener, tmp_path):
    listener.says = [Spoken(4.0, "He scores!")]
    hear(start(), seconds=600)
    saved = next((tmp_path / "heard").glob("heard-abcdefghijk-*.txt")).read_text()
    assert saved == "[10:04] He scores!\n"


def test_bad_sound_is_refused(listener):
    match_id = start()
    url = f"/live/{match_id}/sound?seconds=0"
    assert client.post(url, content=TEN_SECONDS, headers={"content-type": "text/plain"}).status_code == 415
    assert client.post(url, content=TEN_SECONDS * 4, headers=SOUND).status_code == 413
    assert client.post(url, content=b"abc", headers=SOUND).status_code == 400
    listener.says = SpeechError("not ready")
    assert hear(match_id, seconds=0).json()["detail"] == "not ready"


def segment(text, silent=0.1, sure=-0.3, start=0.0):
    """Half a second for each word."""
    words = [SimpleNamespace(start=start + i / 2, end=start + (i + 1) / 2, word=" " + w) for i, w in enumerate(text.split())]
    return SimpleNamespace(start=start, text=text, words=words, no_speech_prob=silent, avg_logprob=sure)


def whisper(*answers, speech=()):
    t = Transcriber()
    t.state = "ready"
    left = list(answers)
    t._model = SimpleNamespace(transcribe=lambda audio, **_: (iter(left.pop(0)), None))
    t._speech = lambda audio: list(speech)
    return t


def test_invented_words_are_dropped():
    pytest.importorskip("numpy")
    t = whisper([
        segment("Krslovic shoots."), segment("Thank you.", silent=0.9, sure=-0.9, start=2), segment("//", start=3), segment("We'll be right back.", start=3), segment("Football commentary.", start=3),
        segment("He scores!", silent=0.9, start=4), segment("Penalty!", sure=-1.5, start=6),
        segment("Krslovic.", start=8), segment("Sydney United against APIA.", start=9),
    ])
    roster = Roster(teams=["Sydney United", "APIA"], players={"Michael Krslovic": "Sydney United"})
    assert [s.text for s in t.transcribe(b"\0\0" * 100, roster)] == ["Krslovic shoots.", "He scores!", "Penalty!", "Krslovic."]


def test_each_sentence_gets_its_own_time():
    pytest.importorskip("numpy")
    t = whisper([segment("And he scores. What a goal. Yellow card for"), segment("Jones.", start=4.5)])
    assert t.transcribe(b"\0\0" * 100, Roster()) == [
        Spoken(0, "And he scores."), Spoken(1.5, "What a goal."), Spoken(3, "Yellow card for Jones."),
    ]


def test_a_skipped_passage_is_listened_to_again_in_two_parts():
    pytest.importorskip("numpy")
    loud, quiet = struct.pack("<h", 9000), b"\0\0"
    sound = loud * 16_000 * 7 + quiet * 16_000 + loud * 16_000 * 4  # a pause from 7 to 8 seconds
    wrong = [segment("What a goal.", start=0)]
    first, second = [segment("Over the bar. Corner. He scores!", start=1)], [segment("What a goal.", start=3)]
    t = whisper(wrong, first, second, speech=[(0.5, 11.5)])
    lines = t.transcribe(sound, Roster())
    assert [s.text for s in lines] == ["Over the bar.", "Corner.", "He scores!", "What a goal."]
    assert 10 < lines[-1].start < 11


def test_a_second_listen_that_hears_less_is_not_used():
    pytest.importorskip("numpy")
    t = whisper([segment("What a goal.", start=10)], [], [segment("Goal.")], speech=[(1.0, 11.5)])
    assert t.transcribe(b"\0\0" * 16_000 * 12, Roster()) == [Spoken(10, "What a goal.")]


def test_a_missing_model_is_explained(monkeypatch):
    t = Transcriber()

    def missing():
        raise ImportError

    monkeypatch.setattr(t, "_open_model", missing)
    t._load()
    assert t.status()["state"] == "failed" and "run.bat" in t.error
    with pytest.raises(SpeechError, match="run.bat"):
        t.transcribe(b"", Roster())
