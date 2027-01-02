"""
Speech to text on this computer. Whisper runs inside this program through faster-whisper:
the sound is never sent anywhere and never written to disk. The only download is the model
itself, once, from huggingface.co.
"""

import logging
import os
import re
import threading
from dataclasses import dataclass

from app.entities import Roster

SAMPLE_RATE = 16_000
DEFAULT_MODEL = "small.en"

log = logging.getLogger(__name__)


class SpeechError(Exception):
    """Speech to text is not available. The message is shown to the user."""


Word = tuple[float, float, str]  # start, end, text with its leading space
# What Whisper writes over noise, learnt from YouTube videos.
FILLER = {"we ll be right back", "thank you for watching", "thanks for watching", "please subscribe"}
OPENING = "Football commentary."
MOST_NAMES = 40  # a longer list slows the model and crowds out what it hears
LONGEST_SILENCE = 2.5  # seconds of talking without a word before it is listened to again


@dataclass
class Spoken:
    start: float  # seconds into the audio
    text: str


def _prompt(roster: Roster) -> str:
    """Tells the model which names to expect, so they are spelt the way the filters need."""
    surnames = list(dict.fromkeys(name.split()[-1] for name in roster.players))[:MOST_NAMES]
    parts = [OPENING]
    if roster.teams:
        parts.append(" against ".join(roster.teams) + ".")
    if surnames:
        parts.append(", ".join(surnames) + ".")
    return " ".join(parts)


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def _reads_back(text: str, prompt: str) -> bool:
    """A name or two on its own is real commentary; a longer run of the prompt is not."""
    words = _words(text)
    return words == _words(OPENING) or (words.count(" ") >= 2 and words in _words(prompt))


def _believable(segment, prompt: str) -> bool:
    """
    Crowd noise alone can make Whisper invent words or read its prompt back. Both scores must be poor:
    they are shared by everything in one piece of sound, so either alone throws away real commentary.
    """
    invented = segment.no_speech_prob > 0.6 and segment.avg_logprob < -0.7
    words = _words(segment.text)
    return bool(words) and words not in FILLER and not invented and not _reads_back(segment.text, prompt)


def _unheard(speech: list[tuple[float, float]], words: list[Word]) -> bool:
    """Is there a stretch of talking that no word covers?"""
    for start, end in speech:
        at = start
        for a, b, _ in sorted(words):
            if b <= at or a >= end:
                continue
            if a - at > LONGEST_SILENCE:
                return True
            at = max(at, b)
        if end - at > LONGEST_SILENCE:
            return True
    return False


def _quietest(audio) -> int:
    """Where to cut the sound in two without cutting a word: the quietest fifth of a second near the middle."""
    step = SAMPLE_RATE // 5
    starts = range(len(audio) // 3, max(len(audio) // 3 + 1, len(audio) * 2 // 3), step)
    return min(starts, key=lambda i: float((audio[i:i + step] ** 2).sum())) + step // 2


def _sentences(words: list[Word]) -> list[Spoken]:
    """One line for each sentence, timed from its first word, so each moment gets its own time."""
    lines: list[Spoken] = []
    ended = True
    for start, _, text in words:
        if ended:
            lines.append(Spoken(start, text.strip()))
        else:
            lines[-1].text += text
        ended = text.rstrip().endswith((".", "!", "?"))
    return lines


class Transcriber:
    """Loads the model once, in the background, and then takes one piece of sound at a time."""

    def __init__(self) -> None:
        self.model_name = os.environ.get("WHISPER_MODEL") or DEFAULT_MODEL
        self.device = ""
        self.state = "idle"  # idle | loading | ready | failed
        self.error = ""
        self._model = None
        self._starting = threading.Lock()
        self._running = threading.Lock()

    def status(self) -> dict:
        return {"state": self.state, "model": self.model_name, "device": self.device, "error": self.error}

    def start(self) -> None:
        with self._starting:
            if self.state in ("loading", "ready"):
                return
            self.state, self.error = "loading", ""
            threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        try:
            self._model = self._open_model()
            self.state = "ready"
        except ImportError:
            self._fail("The speech model is not installed. Close this window and start run.bat again, "
                       "or run: pip install -r requirements-speech.txt")
        except Exception as e:  # any download or hardware failure ends here, to be shown on the page
            log.exception("could not load the speech model")
            self._fail(f"The speech model could not be loaded: {e}")

    def _fail(self, message: str) -> None:
        self.error, self.state = message, "failed"

    def _open_model(self):
        import numpy as np
        from faster_whisper import WhisperModel, download_model

        try:  # once downloaded, nothing is asked of the internet again
            files = download_model(self.model_name, local_files_only=True)
        except (OSError, ValueError):
            files = download_model(self.model_name)

        wanted = os.environ.get("WHISPER_DEVICE")
        for device, precision in (("cuda", "int8_float16"), ("cpu", "int8")):
            if wanted and device != wanted:
                continue
            try:
                threads = max(1, (os.cpu_count() or 4) // 2)
                model = WhisperModel(files, device=device, compute_type=precision, cpu_threads=threads)
                # A graphics card can be found and still lack its libraries, which only shows on first use.
                list(model.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), language="en")[0])
            except (RuntimeError, ValueError) as e:
                if device == "cpu" or wanted:
                    raise
                log.info("not using the graphics card: %s", e)
                continue
            self.device = device
            return model
        raise SpeechError(f"WHISPER_DEVICE must be cuda or cpu, not {wanted}.")

    def transcribe(self, pcm: bytes, roster: Roster) -> list[Spoken]:
        """`pcm` is 16-bit, 16 kHz, one-channel sound."""
        if self.state != "ready":
            raise SpeechError(self.error or "The speech model is not ready yet.")
        import numpy as np

        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        with self._running:
            words = self._listen(audio, _prompt(roster))
            # Whisper sometimes skips a passage and puts later words at the start, as if the rest was
            # never said. Nothing from such a try can be trusted, so the sound is heard again in two
            # halves, which makes it start from a different place.
            if _unheard(self._speech(audio), words):
                middle = _quietest(audio)
                log.debug("words missing, listening again in two parts, cut at %.1f", middle / SAMPLE_RATE)
                again = self._listen(audio[:middle], "")
                again += [(a + middle / SAMPLE_RATE, b + middle / SAMPLE_RATE, text)
                          for a, b, text in self._listen(audio[middle:], "")]
                if len(again) > len(words):
                    words = again
        return _sentences(sorted(words))

    def _speech(self, audio) -> list[tuple[float, float]]:
        """The parts of the sound where someone is talking."""
        from faster_whisper.vad import get_speech_timestamps

        return [(s["start"] / SAMPLE_RATE, s["end"] / SAMPLE_RATE) for s in get_speech_timestamps(audio)]

    def _listen(self, audio, prompt: str) -> list[Word]:
        # Noise can set Whisper repeating itself until it runs out of room, which takes longer than the
        # match does. The last two limits stop that; people do not talk faster than they allow.
        most_tokens = min(200, 30 + 8 * len(audio) // SAMPLE_RATE)
        segments, _ = self._model.transcribe(
            audio, language="en", beam_size=2, initial_prompt=prompt or None, vad_filter=True,
            condition_on_previous_text=False, temperature=[0.0, 0.2, 0.4], word_timestamps=True,
            no_repeat_ngram_size=6, max_new_tokens=most_tokens,
        )
        words = []
        for s in segments:
            use = _believable(s, prompt)
            log.debug("%s %.1f no speech %.2f, sureness %.2f: %s",
                      "kept" if use else "DROPPED", s.start, s.no_speech_prob, s.avg_logprob, s.text.strip())
            if use:
                words += [(float(w.start), float(w.end), w.word) for w in s.words]
        return words
