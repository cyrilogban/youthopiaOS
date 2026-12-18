"""Lightweight in-process rate limiting for gateway write endpoints.

The gateway runs as a single process, so an in-memory sliding window per
Telegram user is enough to stop accidental write storms or casual abuse
without adding an external dependency. Limits are intentionally generous.
"""
from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Depends, HTTPException, status

from gateway.app.auth import require_telegram_user
from gateway.app.models import TelegramUser


class SlidingWindowRateLimiter:
    """Allow at most ``max_requests`` per ``window_seconds`` for each key."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_requests < 1 or window_seconds <= 0:
            raise ValueError("max_requests and window_seconds must be positive")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        """Record a hit for ``key`` or raise HTTP 429 when over the limit."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.max_requests:
                retry_after = max(1, math.ceil(hits[0] + self.window_seconds - now))
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "Too many requests. Please slow down.",
                    headers={"Retry-After": str(retry_after)},
                )
            hits.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# Shared limiter for all authenticated write endpoints (60 writes/minute/user).
WRITE_RATE_LIMITER = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)


def require_telegram_user_rate_limited(
    user: TelegramUser = Depends(require_telegram_user),
) -> TelegramUser:
    """Verify the caller, then enforce the shared write rate limit."""
    WRITE_RATE_LIMITER.check(str(user.id))
    return user
