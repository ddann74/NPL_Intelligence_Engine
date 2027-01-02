"""
How fast does a speech model run here, and what does it hear?

    python scripts/speech_speed.py commentary.wav [model ...]

The file must be 16 kHz, 16-bit, one channel. The sound is sent through in 14-second pieces, as the
page does. A speed under 1x cannot keep up with a match played at normal speed.
"""

import logging
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.entities import Roster  # noqa: E402
from app.speech import DEFAULT_MODEL, SAMPLE_RATE, Transcriber  # noqa: E402

ROSTER = Roster(teams=["Sydney United", "APIA Leichhardt"], players={"M Krslovic": "", "A Smith": "", "B Jones": ""})
PIECE = 14 * SAMPLE_RATE * 2


def main() -> None:
    logging.basicConfig(format="  %(message)s")
    logging.getLogger("app.speech").setLevel(logging.DEBUG)  # shows each line with its scores
    with wave.open(sys.argv[1]) as f:
        if (f.getframerate(), f.getsampwidth(), f.getnchannels()) != (SAMPLE_RATE, 2, 1):
            sys.exit("The file must be 16 kHz, 16-bit, one channel.")
        sound = f.readframes(f.getnframes())
    length = len(sound) / 2 / SAMPLE_RATE
    for name in sys.argv[2:] or [DEFAULT_MODEL]:
        t = Transcriber()
        t.model_name = name
        began = time.perf_counter()
        t._load()
        if t.state != "ready":
            sys.exit(t.error)
        print(f"{name} on {t.device}: loaded in {time.perf_counter() - began:.1f} s")
        for label, roster in (("with names", ROSTER), ("without names", Roster())):
            began = time.perf_counter()
            for i in range(0, len(sound), PIECE):
                for s in t.transcribe(sound[i:i + PIECE], roster):
                    print(f"{i / 2 / SAMPLE_RATE + s.start:7.1f}  {s.text}", flush=True)
            took = time.perf_counter() - began
            print(f"{label}: {length:.0f} s of sound in {took:.1f} s ({length / took:.1f}x)")


if __name__ == "__main__":
    main()
