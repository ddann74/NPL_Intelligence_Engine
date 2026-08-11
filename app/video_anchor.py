"""
Maps a match-clock minute (from app/match_time.py) to a position in an
already-known YouTube video, using reference points supplied by the caller -
this module has no access to the video itself and cannot verify anything
about it. Two independent mechanisms, matching the two kinds of video a
match report might be linked to:

1. Interpolation (AnchorPoint / interpolate_timestamp) - for a full,
   real-time match broadcast. The caller supplies 1+ known
   (match_minute, video_timestamp_seconds) pairs (e.g. kickoff, second-half
   restart) and every other minute is estimated by treating the video as
   continuous real time between and after those points.

2. Chapter matching (parse_chapter_markers / match_chapter_to_event) - for
   an edited highlights video, where no such real-time relationship exists
   at all. The caller pastes the video description's own chapter list (the
   "0:00 Intro / 2:15 Goal" convention YouTube itself recognizes) and each
   report event is matched to a chapter only if they describe the same kind
   of event, via the same classify() used for the report/transcript text
   itself - no invented text-similarity scoring.
"""

import re
from dataclasses import dataclass

from app.match_time import MATCH_REGULATION_MINUTES
from app.patterns import classify

# UNCONFIRMED placeholder, same status as app/match_time.py's
# DEFAULT_STOPPAGE_MINUTES - how far past MATCH_REGULATION_MINUTES (90)
# extrapolation is still trusted as "probably real stoppage time" rather
# than a bad minute extraction. This bounds total match minute, not
# distance from whichever anchor happens to be last - ordinary second-half
# minutes (46-90) are not stoppage time and must extrapolate freely even
# when they're 40+ minutes past a kickoff-only anchor pair's last point.
MAX_STOPPAGE_EXTRAPOLATION_MINUTES = 15


@dataclass
class AnchorPoint:
    match_minute: float
    video_timestamp_seconds: int


def interpolate_timestamp(minute: float, anchors: list[AnchorPoint]) -> tuple[int, str] | None:
    """Estimates the video timestamp for `minute`, or returns None if it
    can't be responsibly estimated from the given anchors.

    Needs at least 2 anchors - a single point fixes an offset but not a
    rate, and without a rate there's no way to place any other minute.

    Within the span the anchors actually bracket, this is real linear
    interpolation between the two nearest points (method="interpolated").
    Past the last anchor, it keeps extending that last segment's own
    observed rate forward - per explicit decision, this is how stoppage
    time is "factored in": added time is not a different kind of time, it's
    the same broadcast continuing at the same pace, so the already-known
    rate from the anchors naturally covers it too (method="extrapolated").
    That extension is refused (returns None) once `minute` exceeds
    MATCH_REGULATION_MINUTES + MAX_STOPPAGE_EXTRAPOLATION_MINUTES (90 + 15)
    - bounded against the match's own total length, not against distance
    from whichever anchor happens to be last, since an anchor pair that
    only covers the first half (e.g. kickoff + second-half restart) still
    needs to extrapolate the entire, perfectly ordinary second half (up to
    45 minutes past that last anchor) without being refused. Also refuses
    entirely for a minute before the first anchor (nothing in a match
    happens before kickoff).
    """
    if len(anchors) < 2:
        return None

    ordered = sorted(anchors, key=lambda a: a.match_minute)

    if minute < ordered[0].match_minute:
        return None

    for a, b in zip(ordered, ordered[1:]):
        if a.match_minute <= minute <= b.match_minute:
            span_minutes = b.match_minute - a.match_minute
            if span_minutes == 0:
                return a.video_timestamp_seconds, "interpolated"
            fraction = (minute - a.match_minute) / span_minutes
            seconds = a.video_timestamp_seconds + fraction * (b.video_timestamp_seconds - a.video_timestamp_seconds)
            return round(seconds), "interpolated"

    if minute > MATCH_REGULATION_MINUTES + MAX_STOPPAGE_EXTRAPOLATION_MINUTES:
        return None

    last_a, last_b = ordered[-2], ordered[-1]
    span_minutes = last_b.match_minute - last_a.match_minute
    if span_minutes == 0:
        return None
    rate_seconds_per_minute = (last_b.video_timestamp_seconds - last_a.video_timestamp_seconds) / span_minutes

    minutes_past_last_anchor = minute - last_b.match_minute
    seconds = last_b.video_timestamp_seconds + minutes_past_last_anchor * rate_seconds_per_minute
    return round(seconds), "extrapolated"


_CHAPTER_LINE_RE = re.compile(
    r"^\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*[-–:]?\s*(.+?)\s*$", re.MULTILINE
)


def parse_chapter_markers(description: str) -> list[tuple[int, str]]:
    """Parses a YouTube video description's chapter list into
    (video_timestamp_seconds, label_text) pairs. Only lines that actually
    start with a timestamp are chapters - everything else in a typical
    description (sponsor links, team lineups, hashtags) is ignored."""
    chapters = []
    for line in description.splitlines():
        m = _CHAPTER_LINE_RE.match(line)
        if not m:
            continue
        chapters.append((_timestamp_to_seconds(m.group(1)), m.group(2)))
    return chapters


def _timestamp_to_seconds(ts: str) -> int:
    parts = [int(p) for p in ts.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    hours, minutes, seconds = parts
    return hours * 3600 + minutes * 60 + seconds


def match_chapter_to_event(event_type: str, chapters: list[tuple[int, str]]) -> tuple[int, str] | None:
    """Returns the first chapter whose label text classify()s to the same
    event_type as the report event, or None if none does. Deliberately
    reuses classify() rather than a separate similarity score - a chapter
    labeled "Goal - Payne 12'" and a report line "Payne opened the scoring"
    should agree because they're both independently detected as goals, not
    because of any text overlap between them."""
    for timestamp_seconds, label in chapters:
        if event_type in classify(label):
            return timestamp_seconds, label
    return None
