"""Small process-local login throttle. Use a shared store in multi-worker deployments."""
from collections import deque
from threading import Lock
from time import monotonic


class LoginRateLimiter:
    def __init__(self, attempts: int = 5, window_seconds: int = 60, max_keys: int = 10_000):
        self.attempts = attempts
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._events: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, key: str) -> bool:
        now = monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            events = self._events.get(key)
            if events is None:
                if len(self._events) >= self.max_keys:
                    stale = [candidate for candidate, values in self._events.items() if not values or values[-1] <= cutoff]
                    for candidate in stale:
                        self._events.pop(candidate, None)
                    if len(self._events) >= self.max_keys:
                        return False
                events = deque()
                self._events[key] = events
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.attempts:
                return False
            events.append(now)
            if len(self._events) > self.max_keys:
                stale = [candidate for candidate, values in self._events.items() if not values or values[-1] <= cutoff]
                for candidate in stale:
                    self._events.pop(candidate, None)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)
