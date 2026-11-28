"""Obmedzenie neúspešných prihlásení (ochrana pred hádaním hesiel). V pamäti, na jednu inštanciu aplikácie."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class LoginThrottle:
    def __init__(self, max_failures: int = 5, window_s: float = 300, clock=time.monotonic):
        self.max_failures = max_failures
        self.window_s = window_s
        self._clock = clock
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _recent(self, key: str) -> deque[float]:
        failures = self._failures[key]
        while failures and self._clock() - failures[0] > self.window_s:
            failures.popleft()
        return failures

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key)) >= self.max_failures

    def record_failure(self, key: str) -> None:
        with self._lock:
            self._recent(key).append(self._clock())

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def allow(self, key: str) -> bool:
        """Atomický rate-limit: vráti True a započíta požiadavku, ak limit ešte nie je naplnený."""
        with self._lock:
            recent = self._recent(key)
            if len(recent) >= self.max_failures:
                return False
            recent.append(self._clock())
            return True
