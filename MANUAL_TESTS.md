# Manual Tests — index.html

Automated Playwright/Selenium smoke tests were attempted and confirmed not feasible in this
sandbox (not just assumed): `pip install playwright` succeeds, but `playwright install
chromium` fails with `Error: Download failed: server returned code 403 body 'Host not in
allowlist: cdn.playwright.dev'` — this environment's network egress only allows package
registries (PyPI, npm, etc.), not browser-binary CDNs. Confirmed 2026-08-02.

What WAS verified automatically:
- All required element ids present (url-input, detect-btn, search-input, search-btn,
  sample-btn, clear-btn, moment-list, empty-state, status-banner, summary-line).
- Embedded JS passes `node --check` (syntax valid).
- Basic HTML structure valid (single `<html>`, closing tag present).

What still needs a human (or a CI job with real browser access) to confirm:

1. **Load Sample** — open `index.html` in a browser, click "Load Sample". Expect 4 moments
   rendered with a goal (gold left border), yellow_card, substitution, red_card, and a
   summary line reading "2 goals | 2 cards | 1 substitutions | 4 total moments (sample data)".

2. **Server-not-running state** — with the proxy NOT running, enter any URL and click
   "Detect Key Moments". Expect the amber/red status banner: "Failed to reach the proxy
   server. Start it with: python mcp_proxy_fixed.py" — not a blank page, not a silent failure,
   not a browser console-only error.

3. **Live detect** — start the FastAPI app (`uvicorn app.main:app --reload`), enter
   `https://www.youtube.com/watch?v=fBQJzP8Rr4E`, click "Detect Key Moments". Expect 2
   moments (goal, yellow_card) per the current placeholder transcript in app/main.py.

4. **Search** — after a successful detect, type "goal" in the search box, click
   "Search Moments". Expect only goal-related results and a summary reading
   "N result(s) for "goal"".

5. **Clear** — click "Clear". Expect the moment list and summary line to empty and the
   "No moments yet" empty state to reappear.

6. **Mobile viewport** — resize the browser (or DevTools device toolbar) to 375px width.
   Expect: no horizontal scrollbar, buttons stack full-width, the URL/search rows switch to
   a single column (media query at 420px), moment cards don't overflow or overlap.

Record results of each step here once run, with date and browser used, before considering
the frontend fully verified.
