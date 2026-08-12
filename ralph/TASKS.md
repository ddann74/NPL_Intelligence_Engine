# TASKS — NPL NSW Intelligence Engine

Source of truth: `../PRD.md`. One task = one thing a single Ralph iteration can plausibly
finish (implement + test + verify) in one pass. Do not batch multiple tasks into one
iteration. Check a box `[x]` ONLY after its stated verification step actually passed —
not because the code "looks right."

Priority order top to bottom within each section; sections are roughly sequential.

## 0. Repo bootstrap
- [x] Initialize repo structure: `app/`, `tests/`, `fixtures/`, `scripts/`, `requirements.txt`.
      Verify: `pip install -r requirements.txt` succeeds in a clean venv.
      (Verified 2026-08-02, see ralph/PROGRESS.log iteration 1.)
- [x] Add CI config (`.github/workflows/ci.yml`) that runs `pytest` and `bandit` on push/PR.
      Verify: YAML syntax valid; equivalent commands (`pytest -v`, `bandit -r app/`) run
      locally without error. (Verified iteration 2 — see ralph/PROGRESS.log.)
- [x] Confirm the CI workflow actually executes and reports pass/fail on a real GitHub
      remote (push to GitHub, check the Actions tab).
      (Verified 2026-08-02 — pushed to github.com/ddann74/npl_intelligence_engine, both
      `main` and `claude/what-about-now-n6wcc8` triggered the CI workflow and completed
      with conclusion "success". Runs:
      https://github.com/ddann74/NPL_Intelligence_Engine/actions/runs/30736387621 (main),
      https://github.com/ddann74/NPL_Intelligence_Engine/actions/runs/30736302589 (branch).)

## 1. Detection engine (PRD §6.2)
- [x] Port the 6 regex pattern groups (goal, yellow_card, red_card, substitution, penalty,
      own_goal) from the report into `app/patterns.py`.
      Verify: `python -c "import app.patterns"` succeeds. (Verified iteration 3.)
- [x] Write `tests/test_patterns.py` with ≥5 true-positive and ≥3 true-negative transcript
      lines per event type. Verify: `pytest tests/test_patterns.py` all green.
      (Verified iteration 4 — 3 passed. One initial TP fixture line exposed a real gap in
      the penalty regex; see PROGRESS.log.)
- [x] Build/curate a small labeled transcript fixture set in `fixtures/labeled_moments.json`
      (real or clearly-marked synthetic sample matches — label which).
      Verify: file exists, loads as valid JSON, each entry has {text, true_label}.
      (Verified iteration 5 — 24 entries, EXPLICITLY MARKED SYNTHETIC, not real broadcasts.
      See fixtures/labeled_moments.json._meta and PROGRESS.log.)
- [x] Write `scripts/score_detection.py` that runs patterns against the labeled fixture set
      and prints precision/recall/F1 per event type.
      Verify: script runs and outputs a table; save output to `bench_results/detection.json`.
      (Verified iteration 6 — table printed, bench_results/detection.json written and
      confirmed on disk. Real numbers below the report's claims; see PROGRESS.log.)
- [x] Compare computed F1 against PRD §9 targets (not the report's numbers). Record actual
      vs target in `bench_results/detection.json`. This task is done when the numbers exist,
      even if targets aren't yet met — a follow-up task handles closing gaps.
      (Verified iteration 7 — goal and yellow_card miss target, 4/6 types meet it.)

- [x] Fix the goal and yellow_card regex patterns to reduce false positives (goal precision
      currently 0.571, driven by bare words like "net"/"strike" over-matching) and close the
      penalty phrasing gap found in iteration 4 ("points to the spot" style lines), then
      re-run `scripts/score_detection.py` and confirm both meet their PRD §9 F1 targets.
      (Verified iteration 17. Real bugs found and fixed: (1) "strike" matched inside
      "striker" with no word boundary — added \b boundaries; (2) "own goal" text always
      also contains "goal" — added own_goal precedence over goal; (3) "second yellow" (a
      dismissal) also fired the bare "yellow" keyword — added red_card precedence over
      yellow_card; (4) "booked"/"heads" verb forms were missing from patterns. Before:
      goal F1=0.667 (missed target), yellow_card F1=0.667 (missed target). After: ALL 6
      event types F1=1.0, all meet target. Full test suite 12/12 passed. Numbers written
      to bench_results/detection.json.)

## 2. API (PRD §6.1)
- [x] Implement `GET /health` returning `{status, timestamp, version}`.
      Verify: `pytest tests/test_health.py`. (Verified iteration 8 — 1 passed. Also found and
      fixed an httpx/starlette version incompatibility; re-verified full clean-venv install.)
- [x] Implement `POST /analyze_match?url=` using the detection engine from §1, computing
      `key_moments_count` and `summary` from the actual returned array (no hardcoded strings).
      Verify: `pytest tests/test_analyze_match.py` including a case with a bad URL expecting
      a 4xx. (Verified iteration 9 — 3 passed; full suite 7/7 passed. NOTE: transcript is
      currently a hardcoded placeholder, not a real MCP/YouTube integration — see PROGRESS.log.)
- [x] Implement `GET /search_key_moments?q=&top_k=` with keyword fallback search over
      whatever moments have been stored/analyzed so far.
      Verify: `pytest tests/test_search.py` with fixture data, asserting only relevant
      results are returned for a known query. (Verified iteration 10 — 3 passed; full suite
      10/10 passed.)
- [x] Verify storage-degradation requirement (PRD §6.4): run full test suite with
      `POSTGRES_URL`/`CHROMA_PATH` unset. Verify: all tests still pass.
      (Verified iteration 11 — 10/10 passed. CAVEAT: passes vacuously — no Postgres/Chroma
      integration exists yet at all, so there's no real fallback logic being exercised.
      Re-verify this for real once Postgres/Chroma are actually wired in.)

- [x] Build a pluggable `TranscriptFetcher` interface in `app/transcript.py` (abstract
      fetch(url) -> list[str] method) with a `SampleTranscriptFetcher` implementation for
      tests/dev, and wire `analyze_match` to use it via dependency injection instead of an
      inline hardcoded list.
      Verify: unit tests inject a fake fetcher and confirm analyze_match uses its output.
      (Verified iteration 18 — new test injects a FakeFetcher returning deliberately
      different data from SampleTranscriptFetcher's output, confirms analyze_match reflects
      it exactly. 4/4 analyze_match tests passed, full suite 13/13.)
- [x] Implement a REAL transcript fetcher that actually retrieves commentary from a live
      YouTube URL. Not TubePilot/yt-dlp MCP/YouTube Data API (none reachable from this
      sandbox, as originally planned below) — instead `GeminiTranscriptFetcher`
      (`app/transcript.py`), which routes around the network block entirely: the video URL
      is passed to the Gemini API's `generateContent` endpoint as a `fileData` part, and
      Gemini's own backend fetches/processes the video, so this code only ever talks to
      `generativelanguage.googleapis.com` (reachable) and never youtube.com itself.
      Verify: unit tests (httpx.MockTransport, no real network) plus a real, non-mocked
      call against two real public YouTube videos.
      (Verified 2026-08-12 — real call #1 against a placeholder video ID failed honestly
      ("cannot watch videos directly" — that ID isn't real/reachable); real call #2 against
      a known-real video succeeded, with usageMetadata showing genuine VIDEO/AUDIO token
      counts (56,282 + 6,819) proving actual ingestion, and a correct answer about the
      video's real content; real call #3 with the production prompt produced an accurate
      line-by-line transcript of that video's real audio. tests/test_transcript.py: 9 new
      cases, full suite 80/80 passed. End-to-end smoke test via FastAPI's TestClient with
      the real (non-overridden) dependency against the same real video → 200 OK, 0 key
      moments — correct, since it's song lyrics not football commentary. Raw evidence:
      ralph/PROGRESS.log, 2026-08-12 entry. UNVERIFIED: transcription quality specifically
      against NPL NSW match-commentary audio — both real tests used a music video, not
      football commentary; see HANDOFF.md "Still open" item 1.)

## 3. Frontend
- [x] Build `index.html` per PRD §6.3: URL input, "Detect Key Moments" button, search box,
      "Load Sample", "Clear", results list.
      Verify: manual check + a basic Playwright/Selenium smoke test if feasible, otherwise
      documented manual test steps in `MANUAL_TESTS.md`.
      (Verified iteration 12 — required element ids confirmed present via script, embedded
      JS passes `node --check`. Real browser smoke test NOT feasible in that sandbox; 6
      manual test steps documented in MANUAL_TESTS.md for a human to run and record.
      Update 2026-08-02: real browser smoke test run via scripts/verify_frontend.py in a
      different environment with Chromium access — all 6 steps executed and pass, see
      MANUAL_TESTS.md.)
- [x] Verify "server not running" state renders a clear message, not a blank page.
      (Verified 2026-08-02 via `scripts/verify_frontend.py` in headless Chromium — banner
      shown with the exact expected text, page stayed rendered. See MANUAL_TESTS.md step 2.
      While verifying step 3 in the same run, found and fixed a real CORS bug: `index.html`
      opened via `file://` per README sends `Origin: null`, which wasn't in the allowlist,
      so the documented usage flow was actually broken — see MANUAL_TESTS.md step 3 and
      tests/test_cors.py.)
- [x] Verify mobile viewport (375px) has no horizontal scroll/overlap.
      (Verified 2026-08-02 via `scripts/verify_frontend.py` — scrollWidth == clientWidth
      == 375, `.row` computed flex-direction: column per the media query. See
      MANUAL_TESTS.md step 6.)

## 4. Non-functional verification (PRD §7)
- [x] Write `scripts/bench.py`: 20 real requests against a running server, record p50/p95
      latency and memory, save to `bench_results/perf.json`.
      (Verified iteration 13 — ran a real uvicorn server, 20/20 requests succeeded against
      `/health`: p50 2.01ms, p95 4.07ms, min 1.09ms, max 106.86ms. bench_results/perf.json
      confirmed on disk. CAVEAT: only /health was benchmarked, not /analyze_match or
      /search_key_moments, which are the heavier operations the source report actually
      claimed numbers for (287ms/42ms) — see PROGRESS.log. Memory measurement not yet added.)
- [x] Extend `scripts/bench.py` to also benchmark `/analyze_match` and `/search_key_moments`
      (the actually-expensive endpoints the source report gave numbers for), and add real
      process memory measurement (not just latency).
      (Verified iteration 19 — real run against a live uvicorn server, PID captured:
      health p50=1.75ms, analyze_match p50=2.25ms, search_key_moments p50=2.05ms, all
      20/20 succeeded. Real RSS memory via /proc: 42.85 MB — far below the report's
      claimed 127MB total, but this is a minimal placeholder app with no real DB/MCP
      dependencies yet, so it isn't a fair comparison. bench_results/perf.json confirmed
      on disk with all fields.)
- [x] Run a security scan (`bandit -r app/` or equivalent) and save output to
      `bench_results/security.json`. Fix any high/critical findings before checking this off.
      (Verified iteration 14 — real bandit run: 0 issues across 131 lines, all severities
      0. Also grepped app/ for api_key/secret/password/token — no matches.)
- [x] Verify CORS: automated test asserting non-localhost `Origin` does not get CORS headers.
      (Verified iteration 15 — CORS middleware didn't actually exist in app/main.py before
      this; added it restricted to localhost origins, then verified with 2 passing tests:
      localhost origin gets the header, evil-example.com does not. Full suite 12/12 passed.)
- [x] Document actual monthly cost based on services really used, in `COST.md`.
      (Verified iteration 16 — COST.md created, 39 lines. Honest finding: real cost today
      is $0 because the paid/hosted integrations the source report costed out (Postgres,
      Chroma, YouTube Vision MCP) aren't actually wired into the code yet.)

## 5. Documentation & sign-off
- [x] Write `README.md` with real install/run steps, validated by following them on a clean
      machine/container (not just written from memory).
      (Verified iteration 20 — copied the repo to a fresh directory, ran every command in
      README.md exactly as written in a brand-new venv: install, uvicorn start, all 3 curl
      examples, pytest (13 passed), score_detection.py (all 6 types meet target), bandit
      (0 issues). Note: `source .venv/bin/activate` requires bash/zsh, not /bin/sh — this
      sandbox's tool uses sh, so that one line was validated by calling venv binaries
      directly instead; not a README bug, just this sandbox's shell.)
- [x] Replace the source report's unverified "Quality Audit" and "Security Audit" tables with
      a `QUALITY_AUDIT.md` that links every PASSED row to the command/CI job that produced it.
      (Verified iteration 21 — every row links to a real commit hash; all 13 cited hashes
      confirmed to exist via `git cat-file -t`. Explicitly lists what this audit does NOT
      claim, including real YouTube integration and real-world detection accuracy.)
- [ ] Only after all boxes above are checked: mark v1 as done in `PRD.md` §9 with links to
      evidence (CI run, bench_results files).

## 6. Test coverage measurement (added during hardening, iteration 27)
- [x] Measure real test coverage of `app/` with `pytest-cov` rather than relying on
      pass/fail counts alone; add direct unit tests for any module only covered indirectly.
      (Verified iteration 27 — installed pytest-cov, ran `pytest --cov=app
      --cov-report=term-missing`: 99% overall (82 statements, 1 missed). app/main.py and
      app/patterns.py are 100% covered. app/transcript.py was 88% before this iteration —
      added tests/test_transcript.py with 3 direct unit tests, now 88% still (the one
      missed line is the abstract method's `raise NotImplementedError` body, which is
      inherent to the ABC pattern and never meant to execute — accepted as-is rather than
      chasing artificial 100%). Full suite: 23/23 passed.)

## 7. Match-report source (added 2026-08-09, direct user request — not a Ralph loop iteration)
- [x] Add a second, independent source of key-moment evidence: a published match report
      (prose recap), as opposed to the existing video-commentary transcript source — so the
      same detection engine can be run against, and eventually calibrated with, an official
      league/club match report rather than only sample transcript data.
      (Verified 2026-08-09 — `app/match_report.py`: `MatchReportFetcher` extends
      `TranscriptFetcher` directly (same `list[str]` contract, no changes needed to
      `app/patterns.py`), `HttpMatchReportFetcher` does a real HTTP GET + stdlib
      `html.parser`-based text extraction, `SampleMatchReportFetcher` is the same kind of
      honest fixed stand-in as `SampleTranscriptFetcher`. New `POST /analyze_match_report`
      endpoint in `app/main.py`, sharing `_moments_from_lines`/`_build_summary` with
      `/analyze_match` rather than duplicating the loop. 14 new tests, all passing
      (`tests/test_match_report.py`, `tests/test_analyze_match_report.py`) — including a
      real `httpx.MockTransport`-driven test proving script/style HTML is correctly
      stripped, a non-2xx-status test, a transport-failure test, and an end-to-end test
      proving the existing `classify()` detects all 6 event types in match-report prose
      with zero changes to `patterns.py`. Full suite 39/39 passed. `pytest-cov`: 100% on
      the new file, 99% overall (unchanged from before — the only miss is the pre-existing
      abstract-method body). `bandit -r app/`: 0 issues. Manually ran a live `uvicorn`
      server and hit `/analyze_match_report` for real via curl — response matched what the
      tests predicted, including a genuine pre-existing classifier precedence rule
      (red_card supersedes yellow_card for "second yellow" text) firing correctly on the
      new source's sample data, confirmed by reading `app/patterns.py`, not assumed.
      **Disclosed, not silently skipped:** `HttpMatchReportFetcher` has never fetched a
      real page. This sandbox's network egress blocks arbitrary external sites — confirmed
      directly (not assumed) via both a raw `curl` and a `WebFetch` attempt against
      `mens.nplnsw.com.au`, the real NPL NSW official site, both returned a blocked
      response, the same restriction already documented in `app/transcript.py` for
      YouTube. `get_match_report_fetcher()`'s default is therefore
      `SampleMatchReportFetcher`, not `HttpMatchReportFetcher` — using the real one as the
      default would silently fail every request in this environment rather than degrade
      honestly. Swap the default once run somewhere with real network access; the first
      live fetch there is the real test of whether an actual match-report page's HTML
      parses into usable lines.)

## 8. Match-report-to-video timestamp anchoring (added 2026-08-11, direct user request — not a Ralph loop iteration)
- [x] Given a match report already analyzed via `/analyze_match_report`, estimate a video
      timestamp for each of its key moments in an already-known YouTube video — explicitly
      NOT automatic video discovery (this sandbox has no network access to YouTube, same
      restriction documented in section 7 above and `app/transcript.py`), and explicitly
      NOT real video analysis (no video/audio tooling of any kind exists in this
      environment — confirmed by checking for `ffmpeg`, not assumed). Anchoring works
      entirely from reference points the caller supplies.
      (Verified 2026-08-11 — two new modules:
      - `app/match_time.py`: `extract_minute()` parses a match-clock minute out of one
        report line — exact ("12th minute", "90+3"), or an estimated best guess for vague
        phrasing ("in the second half" → range midpoint, "twenty minutes remaining" → 90
        minus that many, bare "stoppage time" → 90 + a placeholder default) — per explicit
        user decision, every line with ANY temporal language gets a single best-guess
        minute, never a bare refusal; a line with NO temporal language at all still
        correctly returns `None`, which is a different situation. Handles both spelled-out
        number words ("twenty") and digits — the real `SampleMatchReportFetcher` fixture
        text uses the word form, and the first version of this only handled digits, caught
        by `tests/test_match_time.py`'s fixture-line test, not assumed working.
      - `app/video_anchor.py`: `interpolate_timestamp()` does piecewise-linear
        interpolation between caller-supplied (match_minute, video_timestamp) anchor
        points for a full-match broadcast, and — per explicit user decision — factors in
        stoppage time by extending the enclosing half's own observed rate forward past its
        nominal end (45/90) rather than refusing past the last given anchor, capped at
        `MAX_STOPPAGE_EXTRAPOLATION_MINUTES` past `MATCH_REGULATION_MINUTES` (both
        UNCONFIRMED placeholders, isolated at the top of their modules). The first version
        of this capped extrapolation distance from the *last anchor* rather than from the
        match's own regulation length, which wrongly refused ordinary second-half minutes
        that simply had no second bracketing anchor — caught by
        `tests/test_video_anchor.py`, not assumed correct on the first attempt.
        `parse_chapter_markers()`/`match_chapter_to_event()` handle the other real case —
        an edited highlights video, where no minute-to-timestamp math applies at all — by
        parsing the video description's own chapter list (YouTube's own "0:00 Intro"
        convention) and matching a report event to a chapter only if `classify()` (the
        same, already-tested function from `app/patterns.py`) assigns them the same
        event_type — no invented text-similarity scoring.
      - New `POST /anchor_match_report_video` endpoint in `app/main.py`: 404 for an
        unknown `match_id`, chapter matches take priority over interpolated/extrapolated
        estimates per moment when both are supplied, `anchor_method` is always one of
        `"chapter_match"`/`"interpolated"`/`"extrapolated"`/`"unavailable"` — never silent
        about which (if any) applies to a given moment.
      42 new tests across `tests/test_match_time.py`, `tests/test_video_anchor.py`,
      `tests/test_anchor_endpoint.py` — including the two real bugs above, both caught by
      a failing test before being fixed, not found by inspection. Full suite 71/71 passed.
      `pytest-cov`: 100% on all three touched/new files, 100% overall. `bandit -r app/`: 0
      issues. Manually ran a live `uvicorn` server and hit `/anchor_match_report_video` for
      real via curl in both anchor modes — interpolation/extrapolation and chapter
      matching — output matched what the tests predicted.
      **Disclosed, not silently skipped:** this endpoint never verifies that the video it's
      anchoring against actually is the right match, or that it's even a real video at
      all — that identification step happens entirely outside this app, by whoever
      supplies the anchors/chapter text. Discovering candidate videos was tried via
      `WebSearch` during design (found a real match: the sample report's "NPL NSW Round
      14: APIA Leichhardt 3-1 Sydney United 58" pairs with a real YouTube video titled
      "NPL Men's NSW Round 14 Highlights – APIA Leichhardt FC v Sydney United 58"), but
      that's a tool available to the person operating this session, not to the deployed
      app itself, which still has zero YouTube network access.)

---
**Ralph stop condition:** when every checkbox above is `[x]` AND each verification step has a
linked artifact (test file, CI run, or bench_results/*.json) — not just a claim in this file.
