"""Application exception types."""

from __future__ import annotations


class AppError(Exception):
    """Domain error representing an HTTP error response."""

    def __init__(self, status: int, message: str, code: str = ""):
        self.status = status
        self.message = message
        self.code = code  # machine-readable reason the browser can act on, e.g. "off_topic"
        super().__init__(message)


class RateLimitError(AppError):
    """Every configured AI model is rate limited or unreachable right now."""
