"""Shared error types.

The distinction matters: a Cloudflare challenge is not a dead file. FileEver must
never re-upload a file just because a browser session failed to clear a challenge.
"""


class FileEverError(Exception):
    """Base class for expected FileEver errors."""


class NotFound(FileEverError):
    """The host explicitly says the file no longer exists (404/410)."""


class Challenge(FileEverError):
    """A Cloudflare/Turnstile challenge or an anti-bot block prevented access."""


class RateLimited(Challenge):
    """The host returned 429 or an explicit rate-limit response."""


class Transient(FileEverError):
    """A temporary network/5xx failure. Retry later, do not repair."""


class RangeNotSupported(FileEverError):
    """The direct link does not honour HTTP Range requests."""


class UploadError(FileEverError):
    """An upload failed after retries."""
