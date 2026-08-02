# Handoff — What Only a Human Can Unblock From Here

This Ralph loop has run 26 iterations (16 fixing/building things, ~5 verifying/hardening,
a few confirming genuine blockers with real evidence rather than assumptions). The repo now
has: a tested FastAPI backend, a real detection engine with measured (if synthetic-data)
accuracy, a frontend, CI config, security scan, benchmarks, and documentation — all
traceable to commits and test output in `ralph/PROGRESS.log` and `QUALITY_AUDIT.md`.

Four items remain unchecked in `ralph/TASKS.md`, and all four need something this sandbox
genuinely doesn't have. Here's exactly what to do for each:

## 1. Confirm real GitHub Actions execution

**Blocker:** no GitHub remote is configured here, and pushing requires your credentials.

**What to do:**
```bash
git remote add origin <your-repo-url>
git push -u origin master
```
Then check the Actions tab on GitHub. If it goes green, update `ralph/TASKS.md` line 17
to `[x]` and note the run URL in `ralph/PROGRESS.log`. If it fails, the failure itself is
useful information — feed it back into another Ralph iteration to fix.

## 2. Real transcript fetcher (the big one)

**Blocker:** `app/transcript.py`'s `SampleTranscriptFetcher` always returns the same 2 lines.
Real integration needs either an MCP server connection (TubePilot MCP, yt-dlp MCP) or
network access to YouTube/googlevideo.com — this sandbox has neither (network here is
restricted to package registries only).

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
network calls are involved), and rewrite `COST.md` with real numbers.

## 3 & 4. The two frontend browser tests

**Blocker:** confirmed with a real error, not assumed — `playwright install chromium` fails
because `cdn.playwright.dev` isn't in this sandbox's network allowlist.

**What to do:** either run the 6 steps in `MANUAL_TESTS.md` by hand in any browser (15
minutes, no special setup), or run Playwright/Selenium in an environment with normal
internet access. Steps 2 and 6 specifically map to `ralph/TASKS.md`'s two remaining frontend
checkboxes.

## After all four are done

`ralph/TASKS.md`'s last item ("mark v1 as done in PRD.md §9") is intentionally gated on all
of the above — don't check it manually. Once items 1–4 are genuinely resolved, run one more
Ralph iteration (or do it by hand) to update `PRD.md` §9 with links to the real evidence, the
same way every other claim in this repo is linked.

## If you want to keep the loop running yourself

```bash
chmod +x ralph/ralph.sh
MAX_ITERATIONS=10 ./ralph/ralph.sh
```
It'll pick up exactly where this session left off — `ralph/TASKS.md` and
`ralph/PROGRESS.log` are the loop's memory, not this conversation.
