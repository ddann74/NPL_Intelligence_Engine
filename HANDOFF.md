# Handoff — What Only a Human Can Unblock From Here

This Ralph loop has run 26+ iterations (fixing/building, verifying/hardening, and a few
confirming genuine blockers with real evidence rather than assumptions). The repo now has: a
tested FastAPI backend, a real detection engine with measured (if synthetic-data) accuracy, a
frontend, CI config, security scan, benchmarks, two independent key-moment sources
(video-commentary transcript and published match report), and a match-report-to-video
timestamp anchoring feature — all traceable to commits and test output in
`ralph/PROGRESS.log` and `QUALITY_AUDIT.md`.

**Update:** this file previously listed 4 remaining blockers. Three of them are done — see
below. Only one real item is left.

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

## Still open: the real transcript fetcher

**Blocker:** `app/transcript.py`'s `SampleTranscriptFetcher` always returns the same 2 lines.
Real integration needs either an MCP server connection (TubePilot MCP, yt-dlp MCP) or network
access to YouTube/googlevideo.com. Confirmed blocked in every build environment this repo has
been worked in so far, independently, more than once - most recently via both a raw `curl`
and a `WebFetch` call against `https://www.youtube.com/watch?v=fBQJzP8Rr4E`, both returning an
explicit egress-blocked response, not a timeout or an assumption. No YouTube-capable MCP
server is connected in any of these sessions either.

**What to do:** in an environment with real MCP server access or broader network egress,
implement a new class in `app/transcript.py`:
```python
class RealTranscriptFetcher(TranscriptFetcher):
    def fetch(self, url: str) -> list[str]:
        # call the real MCP tool / yt-dlp / YouTube Data API here
        ...
```
Then swap `get_transcript_fetcher()` in `app/main.py` to return it. The dependency-injection
seam is already there specifically so this drop-in is small — see `tests/test_analyze_match.py`'s
`test_analyze_match_uses_injected_fetcher_not_hardcoded_data` for the pattern to follow when
testing it (inject a fake, assert the real endpoint reflects its output).

Once this exists: re-run `scripts/score_detection.py` against real transcripts (not the
synthetic fixture set), re-run `scripts/bench.py` (latency/memory will change once real
network calls are involved), and rewrite `COST.md` with real numbers. The same applies to
`app/match_report.py`'s `HttpMatchReportFetcher` (section 7 of `ralph/TASKS.md`) — it has
never fetched a real page either, for the identical network-egress reason, confirmed
directly against the real NPL NSW site (`mens.nplnsw.com.au`).

## After that

`ralph/TASKS.md`'s last item ("mark v1 as done in PRD.md §9") is intentionally gated on the
real transcript fetcher above — don't check it manually. Once that's genuinely resolved, run
one more Ralph iteration (or do it by hand) to update `PRD.md` §9 with links to the real
evidence, the same way every other claim in this repo is linked.

## If you want to keep the loop running yourself

```bash
chmod +x ralph/ralph.sh
MAX_ITERATIONS=10 ./ralph/ralph.sh
```
It'll pick up exactly where this session left off — `ralph/TASKS.md` and
`ralph/PROGRESS.log` are the loop's memory, not this conversation.
