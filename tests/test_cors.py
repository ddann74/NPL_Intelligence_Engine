import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def test_localhost_origin_gets_cors_headers():
    resp = client.get(
        "/health",
        headers={
            "Origin": "http://localhost:8000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:8000"


def test_non_localhost_origin_does_not_get_cors_headers():
    resp = client.get(
        "/health",
        headers={
            "Origin": "https://evil-example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    # Starlette's CORS middleware simply omits the allow-origin header for a
    # disallowed origin rather than blocking the request outright (blocking happens
    # in the browser, not the server) — so the correct server-side check is that the
    # header is absent / not equal to the untrusted origin.
    assert resp.headers.get("access-control-allow-origin") != "https://evil-example.com"


def test_null_origin_gets_cors_headers():
    # index.html is opened via file:// per README, which sends Origin: null.
    resp = client.get(
        "/health",
        headers={
            "Origin": "null",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-allow-origin") == "null"


def test_cors_does_not_allow_credentials():
    # allow_origins includes "null" (any file:// or sandboxed-iframe page). Combined
    # with allow_credentials=True this would let a malicious null-origin page make
    # credentialed cross-origin requests. This app doesn't use cookies/sessions, so
    # credentials must stay off.
    resp = client.get(
        "/health",
        headers={
            "Origin": "http://localhost:8000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-allow-credentials") != "true"
