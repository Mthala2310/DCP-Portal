"""Lightweight in-memory TTL cache for FastAPI public and workspace reads."""

import time
from threading import Lock
from typing import Any, Optional


class TTLCache:
    """Thread-safe key-value cache with per-entry expiration and prefix invalidation."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = Lock()
 
    def get(self, key: str) -> Optional[Any]:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if now >= expires_at:
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: str, value: Any, ttl_seconds: int = 180) -> None:
        expires_at = time.monotonic() + max(1, ttl_seconds)
        with self._lock:
            self._store[key] = (expires_at, value)

    def invalidate(self, prefix: Optional[str] = None) -> None:
        """Clear matching keys by prefix, or clear all cached entries when prefix is None."""
        with self._lock:
            if prefix is None:
                self._store.clear()
                return
            keys = [k for k in self._store if k.startswith(prefix)]
            for k in keys:
                self._store.pop(k, None)


cache = TTLCache()
