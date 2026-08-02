#!/usr/bin/env python3
"""
Benchmarks the running FastAPI server per PRD.md section 7. Requires the server to
already be running (e.g. `uvicorn app.main:app --port 8000` in another process) — this
script does NOT start the server itself, to keep it usable against any deployment.

Usage:
    python scripts/bench.py --base-url http://localhost:8000 --requests 20 --pid <server_pid>

Pass --pid to also record that process's real resident memory (RSS) via /proc — omit it
to skip memory measurement (e.g. when benchmarking a remote server you don't control).
"""

import argparse
import json
import os
import statistics
import time
import urllib.error
import urllib.request

OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "..", "bench_results", "perf.json")

ENDPOINTS = {
    "health": {"method": "GET", "path": "/health"},
    "analyze_match": {
        "method": "POST",
        "path": "/analyze_match?url=https://www.youtube.com/watch?v=fBQJzP8Rr4E",
    },
    "search_key_moments": {"method": "GET", "path": "/search_key_moments?q=goal"},
}


def timed_request(url, method):
    start = time.perf_counter()
    try:
        req = urllib.request.Request(url, method=method)
        with urllib.request.urlopen(req, timeout=5) as resp:
            resp.read()
            status = resp.status
    except urllib.error.URLError as e:
        return None, str(e)
    except urllib.error.HTTPError as e:
        # analyze_match returns 200 on success; any HTTPError here is a real failure.
        return None, f"HTTP {e.code}"
    elapsed_ms = (time.perf_counter() - start) * 1000
    return elapsed_ms, status


def bench_endpoint(base_url, endpoint_def, n):
    latencies = []
    errors = []
    for _ in range(n):
        elapsed, status = timed_request(base_url + endpoint_def["path"], endpoint_def["method"])
        if elapsed is None:
            errors.append(status)
        else:
            latencies.append(elapsed)

    if not latencies:
        return {"error": f"all {n} requests failed", "first_error": errors[0] if errors else None}

    latencies.sort()
    return {
        "requests_attempted": n,
        "requests_succeeded": len(latencies),
        "requests_failed": len(errors),
        "p50_ms": round(statistics.median(latencies), 2),
        "p95_ms": round(latencies[int(len(latencies) * 0.95) - 1], 2) if len(latencies) > 1 else round(latencies[0], 2),
        "min_ms": round(min(latencies), 2),
        "max_ms": round(max(latencies), 2),
    }


def get_rss_mb(pid: int):
    """Real resident memory for a process, read directly from /proc — no extra deps."""
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024, 2)
    except (FileNotFoundError, PermissionError) as e:
        return None
    return None


def run(base_url: str, n: int, pid: int | None):
    result = {"base_url": base_url, "endpoints": {}}
    for name, endpoint_def in ENDPOINTS.items():
        print(f"Benchmarking {name} ({endpoint_def['method']} {endpoint_def['path']})...")
        result["endpoints"][name] = bench_endpoint(base_url, endpoint_def, n)

    if pid is not None:
        rss = get_rss_mb(pid)
        result["server_memory_mb"] = rss
        if rss is None:
            result["memory_measurement_error"] = (
                f"Could not read /proc/{pid}/status (process not found or no permission)"
            )
    else:
        result["server_memory_mb"] = None
        result["memory_measurement_note"] = "No --pid given; memory not measured this run."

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
    parser.add_argument("--pid", type=int, default=None, help="Server process PID for memory measurement")
    args = parser.parse_args()
    run(args.base_url, args.requests, args.pid)
