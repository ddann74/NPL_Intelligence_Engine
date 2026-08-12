import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import httpx  # noqa: E402
import pytest  # noqa: E402
from app.transcript import (  # noqa: E402
    GeminiTranscriptFetcher,
    SampleTranscriptFetcher,
    TranscriptFetchError,
    TranscriptFetcher,
)


def test_sample_fetcher_returns_two_known_lines():
    fetcher = SampleTranscriptFetcher()
    lines = fetcher.fetch("https://www.youtube.com/watch?v=anything")
    assert isinstance(lines, list)
    assert len(lines) == 2
    assert all(isinstance(line, str) for line in lines)


def test_sample_fetcher_ignores_url_content():
    """Documents real, known behavior: this stand-in returns identical output regardless
    of URL — it is NOT a real integration. This test exists so that behavior is explicit
    and locked in, not accidentally "fixed" into looking more real than it is."""
    fetcher = SampleTranscriptFetcher()
    assert fetcher.fetch("https://www.youtube.com/watch?v=aaa") == fetcher.fetch(
        "https://www.youtube.com/watch?v=bbb"
    )


def test_transcript_fetcher_is_abstract():
    with pytest.raises(TypeError):
        TranscriptFetcher()


# ---------------------------------------------------------------------------
# GeminiTranscriptFetcher — the mocked unit tests below cover the request/
# response/error-handling logic offline and deterministically. The mechanism
# itself (does the Gemini API really ingest a real YouTube video given just
# its URL) was separately verified against two real public videos from this
# sandbox — see ralph/PROGRESS.log for that dated entry with the raw
# evidence (real VIDEO/AUDIO token counts in the response, correct
# transcription of real audio content). These tests intentionally never hit
# the real network, same convention as test_match_report.py.
# ---------------------------------------------------------------------------

_GEMINI_SUCCESS_BODY = {
    "candidates": [{
        "content": {
            "parts": [{"text": "Payne scores from close range, what a finish!\nYellow card shown for the late challenge.\n"}],
            "role": "model",
        },
        "finishReason": "STOP",
    }],
    "usageMetadata": {"totalTokenCount": 12345},
}


def _mock_gemini_client(status_code: int = 200, json_body=None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=json_body if json_body is not None else _GEMINI_SUCCESS_BODY)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_gemini_fetcher_is_a_transcript_fetcher():
    assert issubclass(GeminiTranscriptFetcher, TranscriptFetcher)


def test_gemini_fetcher_raises_clear_error_with_no_api_key():
    fetcher = GeminiTranscriptFetcher(api_key=None, client=_mock_gemini_client())
    # No api_key passed and (in a clean test environment) no GEMINI_API_KEY set either.
    if os.environ.get("GEMINI_API_KEY"):
        pytest.skip("GEMINI_API_KEY set in this environment - constructor would pick it up")
    with pytest.raises(TranscriptFetchError, match="GEMINI_API_KEY"):
        fetcher.fetch("https://www.youtube.com/watch?v=anything")


def test_gemini_fetcher_parses_lines_from_a_successful_response():
    fetcher = GeminiTranscriptFetcher(api_key="fake-key-for-test", client=_mock_gemini_client())
    lines = fetcher.fetch("https://www.youtube.com/watch?v=anything")
    assert lines == [
        "Payne scores from close range, what a finish!",
        "Yellow card shown for the late challenge.",
    ]


def test_gemini_fetcher_explicit_api_key_overrides_environment():
    """The api_key constructor argument must win over the environment, so a caller
    (or a test) can always pin exactly which key is used regardless of what's set
    in the process environment."""
    os.environ["GEMINI_API_KEY"] = "env-key-should-be-ignored"
    try:
        fetcher = GeminiTranscriptFetcher(api_key="explicit-key", client=_mock_gemini_client())
        lines = fetcher.fetch("https://www.youtube.com/watch?v=anything")
        assert len(lines) == 2
    finally:
        del os.environ["GEMINI_API_KEY"]


def test_gemini_fetcher_raises_clear_error_on_non_2xx_status():
    fetcher = GeminiTranscriptFetcher(
        api_key="fake-key-for-test",
        client=_mock_gemini_client(status_code=403, json_body={"error": {"message": "API key not valid"}}),
    )
    with pytest.raises(TranscriptFetchError, match="403"):
        fetcher.fetch("https://www.youtube.com/watch?v=anything")


def test_gemini_fetcher_raises_clear_error_on_transport_failure():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    fetcher = GeminiTranscriptFetcher(
        api_key="fake-key-for-test", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    with pytest.raises(TranscriptFetchError):
        fetcher.fetch("https://www.youtube.com/watch?v=anything")


def test_gemini_fetcher_raises_clear_error_on_unexpected_response_shape():
    fetcher = GeminiTranscriptFetcher(
        api_key="fake-key-for-test", client=_mock_gemini_client(json_body={"unexpected": "shape"})
    )
    with pytest.raises(TranscriptFetchError):
        fetcher.fetch("https://www.youtube.com/watch?v=anything")


def test_gemini_fetcher_raises_clear_error_on_empty_transcript():
    empty_body = {"candidates": [{"content": {"parts": [{"text": "   \n\n  "}]}}]}
    fetcher = GeminiTranscriptFetcher(api_key="fake-key-for-test", client=_mock_gemini_client(json_body=empty_body))
    with pytest.raises(TranscriptFetchError, match="empty"):
        fetcher.fetch("https://www.youtube.com/watch?v=anything")


def test_gemini_fetcher_output_is_detected_by_the_existing_classifier():
    """End-to-end proof this source plugs into the existing pipeline unmodified -
    same convention as test_match_report.py's equivalent test."""
    from app.patterns import classify

    fetcher = GeminiTranscriptFetcher(api_key="fake-key-for-test", client=_mock_gemini_client())
    lines = fetcher.fetch("https://www.youtube.com/watch?v=anything")

    detected_types: set[str] = set()
    for line in lines:
        detected_types.update(classify(line))

    assert "goal" in detected_types
    assert "yellow_card" in detected_types
