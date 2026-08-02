"""
Pluggable transcript-fetching interface for the NPL NSW Intelligence Engine.

Real integrations (TubePilot MCP, yt-dlp MCP, YouTube Data API) plug in here later by
implementing TranscriptFetcher.fetch(). None of those are wired up yet — see
ralph/TASKS.md and ralph/PROGRESS.log iteration 18 for why: this sandbox has no MCP
server infrastructure and no network access to YouTube/googlevideo.com.

SampleTranscriptFetcher below is the ONLY implementation that currently exists, and it
returns fixed sample lines regardless of the URL passed in — it is explicitly a stand-in
for development and testing, not a real integration.
"""

from abc import ABC, abstractmethod


class TranscriptFetcher(ABC):
    @abstractmethod
    def fetch(self, url: str) -> list[str]:
        """Return a list of transcript/commentary lines for the given video URL."""
        raise NotImplementedError


class SampleTranscriptFetcher(TranscriptFetcher):
    """
    Stand-in fetcher for development/testing. Always returns the same two lines
    regardless of the URL — this is NOT a real YouTube integration.
    """

    def fetch(self, url: str) -> list[str]:
        return [
            "Payne scores from close range, what a finish!",
            "Yellow card shown for the late challenge.",
        ]
