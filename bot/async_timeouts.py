"""Cancellation-safe asyncio deadlines on every supported Python version."""

try:
    from asyncio import timeout, timeout_at
except ImportError:  # Python 3.10
    from async_timeout import timeout, timeout_at

__all__ = ["timeout", "timeout_at"]
