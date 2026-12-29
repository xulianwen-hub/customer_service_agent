from collections import defaultdict, deque
from datetime import datetime, timedelta
from threading import Lock

from app.core.clock import Clock


class RateLimitExceeded(Exception):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many requests")
        self.retry_after_seconds = retry_after_seconds


class InMemoryRateLimiter:
    """Single-process fixed-window limiter; a Redis adapter can replace it later."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._requests: dict[str, deque[datetime]] = defaultdict(deque)
        self._lock = Lock()

    def allow(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> None:
        now = self._clock.now()
        cutoff = now - timedelta(seconds=window_seconds)
        with self._lock:
            bucket = self._requests[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(
                    1,
                    int((bucket[0] + timedelta(seconds=window_seconds) - now).total_seconds()),
                )
                raise RateLimitExceeded(retry_after)
            bucket.append(now)
