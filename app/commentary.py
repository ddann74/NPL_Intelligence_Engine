"""
Timed commentary lines ("cues") and the one parser every source goes through.

Gemini output, a transcript copied from YouTube's "Show transcript" panel, and
.srt/.vtt caption files all end up as list[Cue]. A line with no timestamp keeps
start=None: a missing time is reported as missing, never guessed from the line number.
"""

import html
import re
from dataclasses import dataclass


@dataclass
class Cue:
    text: str
    start: float | None = None  # seconds into the video (or the live session)
    minute: float | None = None  # match minute, only set for written match reports


_CLOCK = r"(?:(\d{1,2}):)?(\d{1,3}):([0-5]\d)(?:[.,]\d{1,3})?"
_CAPTION_RANGE_RE = re.compile(rf"^\s*{_CLOCK}\s*-->\s*")
_LEADING_RE = re.compile(rf"^\s*[\[(]?{_CLOCK}[\])]?(?!\d)\s*[-–—:|]?\s*(.*)$")
# YouTube's copied transcript adds a spoken version of the time: "1 minute, 5 seconds".
_SPOKEN_TIME_RE = re.compile(
    r"^(?:\d+ hours?)?,? ?(?:\d+ minutes?)?,? ?(?:\d+ seconds?)?(?=\s|$|[A-Z])"
)
_TAG_RE = re.compile(r"<[^>]{0,80}>")
_SOUND_ONLY_RE = re.compile(r"^[\[(][^\])]*[\])]$")


def _seconds(hours: str | None, minutes: str, seconds: str) -> float:
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)


def format_time(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    total = int(seconds)
    h, m, s = total // 3600, total % 3600 // 60, total % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_transcript(source: str | list[str]) -> list[Cue]:
    """Turn transcript text into cues. A timestamp may lead its line or sit on its own
    line above the text (YouTube's layout, and .srt/.vtt)."""
    lines = source.splitlines() if isinstance(source, str) else source
    is_captions = any("-->" in line for line in lines)
    cues: list[Cue] = []
    pending: float | None = None
    last_text = ""

    for raw in lines:
        line = html.unescape(_TAG_RE.sub("", raw)).strip().lstrip("\ufeff")
        if not line:
            pending = None if is_captions else pending
            continue
        if is_captions:
            if m := _CAPTION_RANGE_RE.match(line):
                pending = _seconds(*m.groups())
                continue
            # Headers, NOTE blocks and sequence numbers all come before a time range.
            if pending is None:
                continue
            text, start = line, pending
        elif m := _LEADING_RE.match(line):
            start = _seconds(*m.groups()[:3])
            text = m.group(4).strip()
            if text:
                text = _SPOKEN_TIME_RE.sub("", text, count=1).strip()
            if not text:
                pending = start
                continue
        else:
            text, start = line, pending
            if pending is not None:
                text = _SPOKEN_TIME_RE.sub("", text, count=1).strip()
                if not text:
                    continue
            pending = None

        if _SOUND_ONLY_RE.match(text):  # "[Music]", "(applause)"
            continue
        if is_captions and text == last_text:  # rolling captions repeat each line
            continue
        last_text = text
        cues.append(Cue(text=text, start=start))
    return cues
