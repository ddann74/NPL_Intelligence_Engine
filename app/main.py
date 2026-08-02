"""
FastAPI application for the NPL NSW Intelligence Engine.
Endpoints are added incrementally per ralph/TASKS.md section 2 (PRD.md section 6.1).
"""

from datetime import datetime, timezone

from fastapi import FastAPI

APP_VERSION = "0.1.0-dev"  # NOT the source report's "3.0.0" — this is a fresh, verified build.

app = FastAPI(title="NPL NSW Intelligence Engine")


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": APP_VERSION,
    }
