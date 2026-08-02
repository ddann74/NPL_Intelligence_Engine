# Ralph loop — NPL NSW Intelligence Engine

## What this is

A "Ralph loop" (named after the technique popularized by Geoffrey Huntley) is a simple
pattern for autonomous, iterative build-out with a coding agent: run the agent in a loop
against a fixed prompt, a spec, and a shared task list. Each iteration has no memory of the
last except what's committed to git — so the spec and task list *are* the memory. This
forces small, verifiable, checkpointed progress instead of one long unsupervised run.

## Files in this folder

| File | Role |
|---|---|
| `../PRD.md` | The spec. Defines "done" with acceptance criteria, not adjectives. |
| `TASKS.md` | The backlog, ordered, one checkbox per iteration-sized unit of work. |
| `PROMPT.md` | The fixed prompt sent to the agent every iteration. |
| `ralph.sh` | The bash loop that re-invokes the agent, checks the stop condition, logs each run. |
| `PROGRESS.log` | Append-only log the agent writes to each iteration (created on first run). |
| `run_logs/` | Full transcript of every iteration (created on first run). |

## Why the source report needed this

The uploaded report claims 100% complete / 0 bugs / 98.8% quality with every check listed as
PASSED, but includes no linked test output, no labeled data set, and no CI run — just tables
of assertions. `PRD.md` rewrites those claims as acceptance criteria; `TASKS.md` breaks them
into steps a loop can actually verify. The stop condition for this loop is "every box checked
**and** every checkbox's verification artifact exists" — not "every box checked."

## Running it

```bash
# from the repo root
chmod +x ralph/ralph.sh
MAX_ITERATIONS=50 ./ralph/ralph.sh
```

Recommended for early runs:
- Start with `MAX_ITERATIONS=5` and read every transcript in `ralph/run_logs/` before letting
  it run longer unattended.
- Don't add an auto-approve/"skip permissions" flag until you trust the loop's behavior on
  this repo — the script deliberately omits one.
- Watch for "WARNING: iteration N made no committed changes" — a few of these in a row
  usually means the agent is stuck on an ambiguous task; go read `PROGRESS.log` and either
  clarify `TASKS.md` or `PRD.md` by hand.

## When it's actually done

Not when `TASKS.md` has no more `[ ]` boxes. Done means every checked box has a linked
artifact — a passing test file, a CI run, or a `bench_results/*.json` — that a human can open
and independently confirm. Skim `PROGRESS.log` for the phrase "Flagged for human review" —
that's where the agent surfaces anything from the original report it couldn't verify or
found to be untrue once measured.
