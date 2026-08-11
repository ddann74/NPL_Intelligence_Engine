# NPL NSW Intelligence Engine

Extracts key moments (goals, cards, substitutions, penalties, own goals) from NPL NSW match
commentary and serves them through a small REST API and a single-page web UI.

**Status: early, honestly-verified MVP.** This repo was built by a Ralph-loop agent working
from `PRD.md`, which itself exists because the original project report made a lot of
unverified claims ("100% complete," "0 bugs," "98.8% quality score") with no linked
evidence. Every checked-off item in `ralph/TASKS.md` has a real test, script run, or scan
behind it — see `ralph/PROGRESS.log` for the full history, including bugs found and fixed
along the way.

**What's real right now:** the API, the detection patterns (regex-based), the frontend, CI
config, a security scan, CORS, and a second key-moment source — published match reports —
alongside the video-commentary transcript source. **What's still a stand-in:** transcript
fetching (`app/transcript.py`'s `SampleTranscriptFetcher` always returns the same 2 lines —
there's no real YouTube/MCP integration yet), and `HttpMatchReportFetcher`
(`app/match_report.py`) has never fetched a real page — this sandbox's network egress blocks
arbitrary external sites (confirmed directly against the real NPL NSW site,
mens.nplnsw.com.au — see `ralph/TASKS.md` section 7), the same restriction already
documented for YouTube. See `ralph/TASKS.md` for exactly what's left.

## Requirements

- Python 3.10+ (uses `list[str]` type hints and `X | None` unions)
- pip

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run the API

```bash
uvicorn app.main:app --reload --port 8000
```

Check it's up:
```bash
curl http://localhost:8000/health
# {"status":"healthy","timestamp":"...","version":"0.1.0-dev"}
```

## Try the endpoints

```bash
# Analyze a match (currently returns fixed sample moments — see "What's still a stand-in" above)
curl -X POST "http://localhost:8000/analyze_match?url=https://www.youtube.com/watch?v=fBQJzP8Rr4E"

# Analyze a published match report instead of a video (currently returns fixed sample
# moments via SampleMatchReportFetcher — see "What's still a stand-in" above)
curl -X POST "http://localhost:8000/analyze_match_report?url=https://example-club.com/reports/round-14"

# Search stored moments
curl "http://localhost:8000/search_key_moments?q=goal"

# Estimate a video timestamp for each key moment of an already-analyzed match report,
# given an already-known YouTube video - this endpoint never looks up or verifies the
# video itself (no YouTube access exists in this build), only estimates from reference
# points you supply. Full-match mode (interpolates between known minute<->timestamp
# points, factoring in stoppage time by extending the last segment's own rate forward):
curl -X POST "http://localhost:8000/anchor_match_report_video?match_id=<id from analyze_match_report>" \
  -H "Content-Type: application/json" \
  -d '{"anchors":[{"match_minute":0,"video_timestamp_seconds":15},{"match_minute":45,"video_timestamp_seconds":3330}]}'

# Highlights mode instead (matches events to the video's own chapter markers, no
# interpolation - a highlights reel has no real-time relationship to match-minutes):
curl -X POST "http://localhost:8000/anchor_match_report_video?match_id=<id>" \
  -H "Content-Type: application/json" \
  -d '{"chapter_text":"0:00 Intro\n2:15 GOAL - Payne opens the scoring\n"}'
```

## Open the frontend

Open `index.html` directly in a browser (double-click it, or `open index.html` /
`xdg-open index.html`). It expects the API running at `http://localhost:8000` — start that
first, or click "Load Sample" to see the UI with static demo data without the API running.

## Run the tests

```bash
pytest -v
```

## Run the detection-accuracy check

```bash
python scripts/score_detection.py
```
Scores `app/patterns.py` against `fixtures/labeled_moments.json` — which is **synthetic,
hand-written data**, not real broadcast commentary (see the file's own `_meta` block).
Treat the resulting numbers as "does it handle the cases we wrote down," not "real-world
accuracy."

## Run the performance benchmark

```bash
# in one terminal
uvicorn app.main:app --port 8000
# in another, get the PID from the first terminal's process list (or `pgrep -f uvicorn`)
python scripts/bench.py --base-url http://localhost:8000 --requests 20 --pid <server_pid>
```

## Run the security scan

```bash
pip install bandit
bandit -r app/
```

## Project layout

```
app/
  main.py         FastAPI app: /health, /analyze_match, /analyze_match_report,
                  /anchor_match_report_video, /search_key_moments
  patterns.py     Regex-based event detection (goal, card, sub, penalty, own_goal)
  transcript.py   Pluggable transcript-fetcher interface (currently sample-data only)
  match_report.py Pluggable match-report-fetcher interface — same TranscriptFetcher
                  contract as transcript.py, so classify() works unmodified on either
                  source. HttpMatchReportFetcher does a real HTTP GET + HTML-to-text
                  extraction (untested against a real site — see above); SampleMatchReportFetcher
                  is the wired-in default for the same reason SampleTranscriptFetcher is.
  match_time.py   Parses a match-clock minute out of one report line (exact or a
                  disclosed best-guess estimate for vague phrasing) — no video access.
  video_anchor.py Maps a match-minute to a video timestamp from caller-supplied
                  reference points (interpolation for a full match, chapter-marker
                  matching for a highlights reel) — this app has no way to determine
                  those points itself, see the module's own doc comment.
tests/            pytest suite — run before trusting any change
fixtures/         Synthetic labeled data for scoring detection accuracy
scripts/
  score_detection.py   Precision/recall/F1 per event type
  bench.py             Latency + memory benchmark against a running server
bench_results/    JSON output from the scripts above — evidence, not assertions
ralph/            The Ralph-loop spec, task backlog, and iteration log used to build this
PRD.md            Requirements + acceptance criteria (the actual definition of "done")
COST.md           Honest cost accounting (spoiler: $0 today, since paid integrations
                  aren't wired in yet)
MANUAL_TESTS.md   Frontend checks that need a real browser, not yet run in this repo's
                  build environment
```

## Contributing / continuing the build

See `ralph/README.md` for how the autonomous build loop works, and `ralph/TASKS.md` for
exactly what's left — most notably, wiring up a real transcript source and a real
match-report source (`HttpMatchReportFetcher`) instead of the current sample-data
placeholders for both. Neither has been reachable from this build's own sandbox (YouTube and
`mens.nplnsw.com.au` are both blocked by its network egress) — the first real test of either
is running this app somewhere with normal internet access and pointing it at a real URL.
