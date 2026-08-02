# Cost Analysis — Actual, Not Assumed

The source report claimed "~$15/month, 99.9% less than custom code" but the only line item
in its breakdown was an *optional* PostgreSQL host — everything else was listed as $0. This
document tracks the same idea, but only counts what's actually wired into the codebase as of
this iteration, so it can be trusted and re-measured as the system grows.

## What's actually running today (this repo, this commit)

| Component | Status in code | Cost |
|---|---|---|
| FastAPI + Uvicorn server | Implemented (`app/main.py`) | $0 — runs on any machine/VM you already have |
| Pattern-matching detection (`app/patterns.py`) | Implemented, local regex, no external calls | $0 |
| PostgreSQL | **Not integrated** — no code references it | $0 (nothing to pay for yet) |
| Chroma vector search | **Not integrated** — no code references it | $0 (nothing to pay for yet) |
| YouTube transcript fetch (TubePilot/yt-dlp MCP) | **Not integrated** — `analyze_match` uses a hardcoded placeholder transcript | $0 (not yet a real dependency) |
| YouTube Vision MCP (Gemini-backed AI detection) | **Not integrated** | $0 (not yet a real dependency) |

**Actual cost of what exists right now: $0/month**, because the system doesn't yet call any
paid or hosted external service. This isn't a cost *savings* claim — it's a reflection that
the real integrations (which is where actual cost would show up) haven't been built yet.

## Where cost will actually appear once the remaining integrations are built

| Component | Realistic cost driver | Notes |
|---|---|---|
| Hosting the FastAPI app | $0–$7/mo on a small VM, or $0 if self-hosted | Depends on where you deploy it |
| PostgreSQL | $0 if self-hosted/local; ~$10–$25/mo for a small managed instance (e.g. a basic managed Postgres tier) | Only relevant once actually wired in |
| Chroma | $0 if run locally/embedded; separate if hosted | Only relevant once actually wired in |
| YouTube Vision MCP | Depends entirely on Gemini API pricing and call volume — **not free**, contrary to the source report listing it as "$0, free tier available"; free tiers have quotas that real match-volume usage will likely exceed | Needs real measurement once integrated, not a flat guess |
| yt-dlp / TubePilot MCP | Likely $0 if these are genuinely free, unauthenticated tools — **not independently verified in this project**, taken on faith from the source report | Confirm actual licensing/rate limits before relying on "free" |

## Bottom line

Don't repeat "~$15/month" as a project fact. As of this commit, real infrastructure cost is
effectively $0 because the expensive parts (real transcript fetching, AI-powered detection,
persistent storage) don't exist yet. Update this file with real numbers once those pieces
are built and actually running against real traffic — that's the only way "cost" becomes a
trustworthy claim rather than a copied assumption.
