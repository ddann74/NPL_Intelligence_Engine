"""
Find the key moments in a video or sound file saved on this computer, without playing it.

    python scripts/listen_to_video.py match.mp4 [--event ID | --url YOUTUBE_LINK] [--start 30:00] [--minutes 10]

Nothing leaves the computer. The commentary is saved in transcripts/heard-<file name>.txt as it goes,
so stopping early loses nothing, and that text can be opened with Paste transcript on the page.
--event or --url finds the match in the SofaScore folder: its names help the listening, and its
goals, cards, substitutions and penalties are compared with what was heard.
Give a saved transcript (.txt) instead of a video to look for the moments again without listening.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import av  # noqa: E402
import numpy as np  # noqa: E402

from app.commentary import Cue, format_time, parse_transcript, youtube_video_id  # noqa: E402
from app.main import Match, _describe  # noqa: E402
from app.entities import Roster  # noqa: E402
from app.official import compare, find_event_id, load_sofascore, sofascore_folder  # noqa: E402
from app.speech import SAMPLE_RATE, Transcriber, _quietest  # noqa: E402
from app.transcript import TRANSCRIPT_FOLDER  # noqa: E402

LONGEST, LOOK_BACK = 14 * SAMPLE_RATE, 4 * SAMPLE_RATE


def seconds(text: str) -> float:
    total = 0.0
    for part in text.split(":"):
        total = total * 60 + float(part)
    return total


def sound(path: str, start: float, end: float):
    """16 kHz one-channel sound as (second, samples), read a little at a time to save memory."""
    with av.open(path) as file:
        if not file.streams.audio:
            sys.exit("That file has no sound.")
        stream = file.streams.audio[0]
        zero = float((stream.start_time or 0) * stream.time_base)
        if start:
            file.seek(int((start + zero) / stream.time_base), stream=stream)
        convert = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        for frame in file.decode(stream):
            at = (frame.time or 0) - zero
            if at < start:
                continue
            if at >= end:
                return
            for part in convert.resample(frame):
                yield at, part.to_ndarray()[0]


def length(path: str) -> float:
    with av.open(path) as file:
        return (file.duration or 0) / av.time_base


def progress(at: float, start: float, end: float, speed: float) -> str:
    """[########------------] 40%  46:10 of 2:00:00, about 52 min left"""
    part = min(1.0, max(0.0, (at - start) / (end - start))) if end > start else 1.0
    left = max(0.0, end - at) / speed / 60 if speed else 0
    bar = "#" * int(part * 30)
    return f"[{bar:-<30}] {part:4.0%}  {format_time(at)} of {format_time(end)}, about {left:.0f} min left, {speed:.1f}x   "


def pieces(path: str, start: float, end: float):
    """Pieces of at most 14 seconds, cut where it is quiet."""
    held, began = np.zeros(0, dtype=np.int16), None
    for at, samples in sound(path, start, end):
        if began is not None and abs(at - (began + len(held) / SAMPLE_RATE)) > 1:  # a hole in the file
            yield began, held
            held, began = np.zeros(0, dtype=np.int16), None
        began = at if began is None else began
        held = np.concatenate([held, samples])
        while len(held) >= LONGEST:
            look = held[LONGEST - LOOK_BACK:LONGEST].astype(np.float32)
            cut = LONGEST - LOOK_BACK + _quietest(look)
            yield began, held[:cut]
            held, began = held[cut:], began + cut / SAMPLE_RATE
    if began is not None and len(held):
        yield began, held


def official(args) -> tuple[str | None, object]:
    video_id = youtube_video_id(args.url) if args.url else None
    root = sofascore_folder()
    event = args.event or (find_event_id(root, video_id) if root and video_id else None)
    if event is None:
        return video_id, None
    record = load_sofascore(root, event, video_id) if root else None
    if record is None:
        sys.exit(f"SofaScore match {event} was not found.")
    return video_id, record


def listen(args, roster: Roster) -> list[Cue]:
    model = Transcriber()
    print("Loading the speech model...", flush=True)
    model._load()
    if model.state != "ready":
        sys.exit(model.error)

    TRANSCRIPT_FOLDER.mkdir(exist_ok=True)
    saved, n = TRANSCRIPT_FOLDER / f"heard-{Path(args.file).stem}.txt", 2
    while saved.exists():  # never write over what an earlier run heard
        saved, n = TRANSCRIPT_FOLDER / f"heard-{Path(args.file).stem}-{n}.txt", n + 1
    end = min(length(args.file), args.start + args.minutes * 60)
    cues, began, done = [], time.perf_counter(), 0.0
    with saved.open("w", encoding="utf-8") as out:
        try:
            for at, samples in pieces(args.file, args.start, args.start + args.minutes * 60):
                for s in model.transcribe(samples.tobytes(), roster):
                    cues.append(Cue(s.text, at + s.start))
                    out.write(f"[{format_time(at + s.start)}] {s.text}\n")
                out.flush()
                done += len(samples) / SAMPLE_RATE
                print("\r" + progress(at + len(samples) / SAMPLE_RATE, args.start, end, done / (time.perf_counter() - began)),
                      end="", flush=True)
        except KeyboardInterrupt:
            print("\nStopped early.")
    print(f"\n{len(cues)} lines saved in {saved}")
    return cues


def main() -> None:
    ask = argparse.ArgumentParser()
    ask.add_argument("file")
    ask.add_argument("--event")
    ask.add_argument("--url")
    ask.add_argument("--start", type=seconds, default=0.0)
    ask.add_argument("--minutes", type=float, default=1000)
    ask.add_argument("--kickoff", type=seconds, help="where kick-off is in this file")
    ask.add_argument("--second-half", type=seconds, help="where the second half starts in this file")
    args = ask.parse_args()

    video_id, record = official(args)
    if record and args.kickoff is not None:
        record.kickoff_s, record.kickoff_estimated = args.kickoff, False
    if record and args.second_half is not None:
        record.second_half_s = args.second_half
    roster = record.roster() if record else Roster()

    if args.file.lower().endswith(".txt"):
        cues = parse_transcript(Path(args.file).read_text(encoding="utf-8"))
    else:
        cues = listen(args, roster)
    match = Match(args.url or "", "transcript", cues, video_id, roster, record)
    _describe(match)
    print("\nKey moments")
    for m in match.moments:
        print(f"  {m['timestamp']:>8}  {m['event_type']:<16} {m['team'] or '':<24} {m['description']}")
    if record:
        result = compare(match.found, [m["team"] for m in match.moments], record)
        print(f"\nAgainst SofaScore: {record.home} v {record.away}, {record.score}\n  counts {result['counts']}")
        if not result["lined_up"]:
            print("  The times could not be lined up. Give --kickoff and --second-half.")
        for name in ("confirmed", "missed", "not_in_record"):
            print(f"  {name}:")
            for item in result[name]:
                print(f"    {item}")


if __name__ == "__main__":
    main()
