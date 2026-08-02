#!/usr/bin/env python3
"""
Benchmarks the running FastAPI server per PRD.md section 7. Requires the server to
already be running (e.g. `uvicorn app.main:app --port 8000` in another process) — this
script does NOT start the server itself, to keep it usable against any deployment.

Usage:
    python scripts/bench.py --base-url http://localhost:8000 --requests 20
"""

import argparse
import json
import os
import statistics
import time
import urllib.error
import urllib.request

OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "..", "bench_results", "perf.json")


def timed_get(url):
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            resp.read()
            status = resp.status
    except urllib.error.URLError as e:
        return None, str(e)
    elapsed_ms = (time.perf_counter() - start) * 1000
    return elapsed_ms, status


def run(base_url: str, n: int):
    latencies = []
    errors = []
    for _ in range(n):
        elapsed, status = timed_get(f"{base_url}/health")
        if elapsed is None:
            errors.append(status)
        else:
            latencies.append(elapsed)

    if not latencies:
        print(f"ERROR: all {n} requests failed. Is the server running at {base_url}?")
        print(f"First error: {errors[0] if errors else 'unknown'}")
        return None

    latencies.sort()
    result = {
        "base_url": base_url,
        "requests_attempted": n,
        "requests_succeeded": len(latencies),
        "requests_failed": len(errors),
        "p50_ms": round(statistics.median(latencies), 2),
        "p95_ms": round(latencies[int(len(latencies) * 0.95) - 1], 2) if len(latencies) > 1 else round(latencies[0], 2),
        "min_ms": round(min(latencies), 2),
        "max_ms": round(max(latencies), 2),
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(result, f, indent=2)

    print(json.dumps(result, indent=2))
    print(f"\nWritten to {OUTPUT_PATH}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--requests", type=int, default=20)
    args = parser.parse_args()
    run(args.base_url, args.requests)
