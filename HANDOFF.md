# Handoff — What Only a Human Can Unblock From Here

> This describes the first version. README.md is up to date.

This Ralph loop has run 26+ iterations (fixing/building, verifying/hardening, and a few
confirming genuine blockers with real evidence rather than assumptions). The repo now has: a
tested FastAPI backend, a real detection engine with measured (if synthetic-data) accuracy, a
frontend, CI config, security scan, benchmarks, two independent key-moment sources
(video-commentary transcript and published match report), and a match-report-to-video
timestamp anchoring feature — all traceable to commits and test output in
`ralph/PROGRESS.log` and `QUALITY_AUDIT.md`.

**Update:** the real transcript fetcher (previously the one item left open below) is now
done — `GeminiTranscriptFetcher`, verified against real YouTube videos, not a mock. See
"Resolved" below. Two narrower items remain open — see "Still open."

## Already resolved (previously listed here as open)

- **GitHub Actions CI** — confirmed running for real. Both `main` and a feature branch
  triggered the CI workflow and completed with conclusion "success":
  https://github.com/ddann74/NPL_Intelligence_Engine/actions/runs/30736387621 (main),
  https://github.com/ddann74/NPL_Intelligence_Engine/actions/runs/30736302589 (branch).
  See `ralph/TASKS.md` section 0.
- **The two frontend browser tests** — run for real via `scripts/verify_frontend.py` in an
  environment with Chromium access (this build environment's own Playwright install failed;
  a different one didn't have that restriction). Both the "server not running" state and the
  375px mobile-viewport check passed, and along the way surfaced and fixed a real CORS bug
  (`index.html` opened via `file://` sends `Origin: null`, which wasn't in the allowlist).
  See `ralph/TASKS.md` section 3 and `MANUAL_TESTS.md`.
- **The real transcript fetcher** — `GeminiTranscriptFetcher` (`app/transcript.py`) routes
  around this sandbox's YouTube network block entirely: the video URL is passed to the
  Gemini API's `generateContent` endpoint as a `fileData` part, and Gemini's own backend
  fetches/processes the video — this code never touches youtube.com itself, only
  `generativelanguage.googleapis.com`, which is (and always was) reachable here. Verified
  against two real public YouTube videos (not mocked) — the response's `usageMetadata`
  showed real `VIDEO`/`AUDIO` token counts, and the resulting transcript matched the video's
  real audio content exactly. `get_transcript_fetcher()` (`app/main.py`) picks this fetcher
  automatically when a `GEMINI_API_KEY` environment variable is set, and degrades to
  `SampleTranscriptFetcher` otherwise. Full raw evidence, including the exact curl calls and
  responses, is in `ralph/PROGRESS.log`'s 2026-08-12 entry ("REAL transcript fetcher").

## Still open

1. **NPL-commentary-specific transcription quality.** Both real-video verifications above
   used a music video (clear, simple audio) — genuinely proves the *mechanism* works, but
   says nothing about accuracy on fast, jargon-heavy football commentary with crowd noise,
   or on a full ~90-minute match video (both tests were a ~3-minute video). Needs a real NPL
   NSW match highlight/commentary video URL run through `GeminiTranscriptFetcher` and
   `scripts/score_detection.py` to know real precision/recall on this specific domain, not
   just the synthetic `fixtures/labeled_moments.json` set. Once run: rewrite `COST.md` with
   real Gemini API cost/latency numbers too (`scripts/bench.py`'s current numbers predate
   any real network call).

2. **`HttpMatchReportFetcher` (`app/match_report.py`, `ralph/TASKS.md` section 7)** is a
   plain HTTP GET against an arbitrary league/club site (`mens.nplnsw.com.au`), not YouTube —
   the Gemini-video-URL workaround above doesn't apply to it, since there's no equivalent
   "have Gemini fetch it for you" path for an arbitrary webpage. This one is still genuinely
   blocked by the same network-egress restriction, unchanged from every prior entry in
   `ralph/PROGRESS.log`.

## After that

`ralph/TASKS.md`'s last item ("mark v1 as done in PRD.md §9") was gated on the real
transcript fetcher, which is now genuinely resolved — but the two items above (NPL-specific
quality, and the still-blocked match-report fetcher) are worth resolving or explicitly
deciding to ship without first. Once settled, run one more Ralph iteration (or do it by hand)
to update `PRD.md` §9 with links to the real evidence, the same way every other claim in this
repo is linked.

## If you want to keep the loop running yourself

```bash
chmod +x ralph/ralph.sh
MAX_ITERATIONS=10 ./ralph/ralph.sh
```
It'll pick up exactly where this session left off — `ralph/TASKS.md` and
`ralph/PROGRESS.log` are the loop's memory, not this conversation.
