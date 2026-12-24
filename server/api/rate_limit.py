"""Bounds what one address can ask of the operations that need no session."""

import threading
import time
from typing import Annotated

from fastapi import Depends, Request

from server.api.client_address import client_address
from server.api.deps import SettingsDep
from server.api.errors import CodedError

WINDOW_SECONDS = 60
# Per operation. A person signs in once; the rest is for many people behind one address.
REQUESTS_PER_WINDOW = 20
# The oldest is forgotten beyond this. Some 2 MB, whatever a stranger sends.
MAX_TRACKED = 10_000


class RateLimiter:
    """Counts in this process only: a second process would allow as much again, and a restart
    forgets. The window is fixed, not sliding: a client can use the end of one and the start of the
    next, so twice the limit in a moment and never more. Addresses are kept in memory until the
    window ends and are never stored."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._window = 0
        self._counts: dict[tuple[str, str], int] = {}

    def allow(self, operation: str, address: str) -> bool:
        window = int(time.monotonic() // WINDOW_SECONDS)
        key = (operation, address)
        with self._lock:
            if window != self._window:
                self._window = window
                self._counts.clear()
            count = self._counts[key] = self._counts.get(key, 0) + 1
            if len(self._counts) > MAX_TRACKED:
                del self._counts[next(iter(self._counts))]
            return count <= REQUESTS_PER_WINDOW


def limit_rate(request: Request, settings: SettingsDep) -> None:
    limiter: RateLimiter = request.app.state.rate_limiter
    operation = request.scope["route"].name
    if not limiter.allow(operation, client_address(request, settings.behind_proxy)):
        raise CodedError(
            429,
            "Too many requests. Try again in a minute.",
            "rate_limited",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )


RateLimit = Annotated[None, Depends(limit_rate)]
