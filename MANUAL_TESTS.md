> **Out of date.** These steps describe the first version of the page. `node scripts/verify_frontend.js`
> now checks the current one in a real browser.

# Manual Tests — index.html

Earlier sandbox note (2026-08-02, first attempt): Playwright/Selenium smoke tests were
confirmed not feasible in that environment — `playwright install chromium` failed with
`Host not in allowlist: cdn.playwright.dev`, since that sandbox's network egress only
allowed package registries. Steps 1-6 below were deferred to a human or a less-restricted
environment as a result.

**Update 2026-08-02 (later the same day):** run from a different environment with a
prefetched Chromium binary and no CDN restriction (`/opt/pw-browsers`), via
`scripts/verify_frontend.py`. All 6 steps below were executed for real against a live
headless Chromium and a live `uvicorn` server — not manually eyeballed, not assumed.

Run it yourself with:
```bash
pip install playwright
uvicorn app.main:app --port 8000 &
CHROMIUM_EXECUTABLE_PATH=/path/to/chrome python scripts/verify_frontend.py
```

## Results (2026-08-02, headless Chromium 1194 via Playwright, scripts/verify_frontend.py)

1. **Load Sample** — PASS. 4 moments rendered, types `[goal, yellow_card, substitution,
   red_card]` in order, summary line exactly
   `"2 goals | 2 cards | 1 substitutions | 4 total moments (sample data)"`.

2. **Server-not-running state** — PASS. With `/analyze_match` requests aborted
   (`connectionrefused`), the banner became visible with the exact expected text
   `"Failed to reach the proxy server. Start it with: python mcp_proxy_fixed.py"`, and the
   page body remained fully rendered (not blank).

3. **Live detect** — FAILED initially, then PASS after a real fix. Opening `index.html`
   via `file://` (exactly as `README.md` instructs) sends `Origin: null`. The CORS
   allowlist in `app/main.py` didn't include `"null"`, so the browser blocked the response
   to `/analyze_match` with a genuine CORS error — the documented usage flow was actually
   broken. Fixed by adding `"null"` to `allow_origins`. While fixing it, also found
   `allow_credentials=True` had no reason to be on (this app uses no cookies/sessions) and
   is a known anti-pattern when combined with a `"null"` origin (lets a sandboxed-iframe
   page spoof `null` and ride along with credentials) — set to `False`. Regression tests
   added in `tests/test_cors.py`. After the fix: 2 moments returned, types
   `{goal, yellow_card}`, matching the placeholder transcript.

4. **Search** — PASS. Searching "goal" after a detect returned only `goal`-typed results
   and a summary matching `N result(s) for "goal"`.

5. **Clear** — PASS. Empty state became visible, moment list emptied to 0 items.

6. **Mobile viewport (375px)** — PASS. `document.documentElement.scrollWidth` (375) did not
   exceed `clientWidth` (375) — no horizontal scroll. `.row` computed
   `flex-direction: column` per the 420px media query, and cards did not overflow.

All 6 steps pass against the current code. See `scripts/verify_frontend.py` for the exact
assertions and `app/main.py`'s CORS config / `tests/test_cors.py` for the bug fix this
uncovered.
