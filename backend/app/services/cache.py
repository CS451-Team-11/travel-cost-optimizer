import threading
import time
from typing import Any


class TTLCache:
    """Tiny thread-safe cache with expiry and a size cap (oldest entry evicted)."""

    def __init__(self, max_items: int = 4096):
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._max = max_items

    def get(self, key):
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            if hit[0] < time.monotonic():
                del self._data[key]
                return None
            return hit[1]

    def set(self, key, value, ttl_s: float):
        with self._lock:
            if len(self._data) >= self._max:
                self._data.pop(next(iter(self._data)))
            self._data[key] = (time.monotonic() + ttl_s, value)

    def clear(self):
        with self._lock:
            self._data.clear()
