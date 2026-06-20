"""Lightweight in-memory rate limiter for the notify endpoint (PRD §4.1).

This is a simple fixed-window per-key counter. It is dev-grade and in-process
only (not shared across workers); production deployments should swap in Redis or
a gateway-level limiter. Documented as such in INTEGRATION.md.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict


class FixedWindowRateLimiter:
    def __init__(self, max_per_minute: int) -> None:
        self._max = max_per_minute
        self._window_seconds = 60
        self._hits: dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str) -> bool:
        """Return True if a request for ``key`` is allowed right now."""
        if self._max <= 0:
            return True
        now = time.monotonic()
        cutoff = now - self._window_seconds
        hits = [t for t in self._hits[key] if t > cutoff]
        if len(hits) >= self._max:
            self._hits[key] = hits
            return False
        hits.append(now)
        self._hits[key] = hits
        return True

    def retry_after(self, key: str) -> int:
        """Seconds until the oldest hit in the window expires."""
        hits = self._hits.get(key)
        if not hits:
            return 0
        oldest = min(hits)
        remaining = self._window_seconds - (time.monotonic() - oldest)
        return max(1, math.ceil(remaining))
