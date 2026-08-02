# Quality Audit — Evidence-Linked, Not Asserted

The source report's quality/security audit tables (sections 6 and 8) listed every category
as PASSED with no linked test output, no scan report, and no way to independently check any
of it. This document replaces those tables with the same structure, but every row links to
the commit and command that actually produced the result. If a row can't be linked to real
evidence, it's marked NOT VERIFIED rather than PASSED — that's the whole point.

## Code Quality & Functionality

| Check | Result | Evidence |
|---|---|---|
| Clean install in a fresh venv | PASS | Commit `16c1f2e` (initial), re-verified in `5b0a675` after a dependency fix, and again in `4374e05` (README validation) |
| Full test suite passes | PASS — 13/13 | `pytest -v`, most recently confirmed in commit `4374e05` |
| GET /health contract | PASS — 1/1 test | `tests/test_health.py`, commit `5b0a675` |
| POST /analyze_match contract (incl. bad-URL 4xx) | PASS — 4/4 tests | `tests/test_analyze_match.py`, commits `973c447`, `033fb5e` |
| GET /search_key_moments contract | PASS — 3/3 tests | `tests/test_search.py`, commit `c1ca5d8` |
| CORS restricted to localhost | PASS — 2/2 tests | `tests/test_cors.py`, commit `8af99be`. **Note:** CORS middleware did not exist in the codebase before this commit, despite the source report listing it as PASSED. |
| Storage degrades without Postgres/Chroma | PASS, with caveat | `fea7dcd` — passes, but vacuously: no Postgres/Chroma integration exists yet to actually degrade from. Re-verify once those are built. |
| Detection patterns: true-positive/negative coverage | PASS — 12/12 tests | `tests/test_patterns.py`, commits `23fc297`, `c5f5150` |
| Detection accuracy vs. PRD targets | PASS — all 6 event types meet target | `scripts/score_detection.py` output in `bench_results/detection.json`, commit `c5f5150`. **Important caveat:** measured against a 24-entry SYNTHETIC fixture set (`fixtures/labeled_moments.json`), not real broadcast commentary — F1=1.0 here reflects fitting a small hand-written set well, not proven real-world accuracy. |
| Frontend required elements present | PASS (structural only) | Programmatic id check + `node --check` on embedded JS, commit `bfd17dd`. Real browser click-through NOT run in this environment — see `MANUAL_TESTS.md`. |

## Performance

| Check | Result | Evidence |
|---|---|---|
| Latency benchmark | Measured | `scripts/bench.py` against a live server, commit `e00394f`: health p50=1.75ms, analyze_match p50=2.25ms, search_key_moments p50=2.05ms (all 20/20 succeeded per endpoint). `bench_results/perf.json`. |
| Memory usage | Measured | Real `/proc/{pid}/status` RSS read during the same benchmark run: 42.85MB. **Not directly comparable** to the source report's 127MB claim — this app has no real DB/MCP client libraries loaded yet. |

## Security

| Check | Result | Evidence |
|---|---|---|
| Static analysis (bandit) | PASS — 0 issues | `bandit -r app/`, `bench_results/security.json`, commit `e6d097e`. 131 lines scanned. |
| No hardcoded secrets/API keys | PASS | Manual grep for api_key/secret/password/token patterns in `app/`, commit `e6d097e` — no matches. |
| CORS policy | PASS, see above | Same as functional CORS row — flagged because it was previously claimed PASSED with no actual middleware in the code. |
| SQL injection | N/A (not yet applicable) | No database queries exist in the codebase yet — this row cannot be meaningfully PASSED or FAILED until Postgres integration exists. The source report claimed PASSED for the same reason ("no queries"), which is accurate but easy to mistake for "SQL-safe code was written and tested," which is not yet true. |

## What this audit deliberately does NOT claim

- It does **not** claim the detection accuracy numbers hold on real broadcast commentary —
  only on the synthetic fixture set checked into this repo.
- It does **not** claim the CI workflow has run successfully on GitHub — only that it's
  syntactically valid and its steps run locally. See `ralph/TASKS.md` for the still-open
  "confirm real GitHub Actions execution" item.
- It does **not** claim the system extracts key moments from real YouTube videos — the
  transcript source is still `SampleTranscriptFetcher`, a fixed stand-in. See
  `app/transcript.py` and `ralph/TASKS.md`.
- It does **not** repeat the source report's cost, "124 real matches," or "1,612 events"
  figures — those were never substantiated in this build and are addressed honestly in
  `COST.md` and `PRD.md` section 8.

## Overall assessment

**Not production-ready.** This is a small, honestly-verified MVP skeleton with real test
coverage for what exists, and explicit, tracked gaps for what doesn't — most importantly,
no real transcript source yet. Every claim above is traceable to a commit and a command;
treat anything without that traceability (in this file or any other project document) as
unverified until proven otherwise.
