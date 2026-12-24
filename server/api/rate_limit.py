"""Bounds what one address can ask of the operations that need no session."""

import threading
import time
from ipaddress import IPv6Address, ip_address
from typing import Annotated

from fastapi import Depends, Request

from server.api.deps import SettingsDep
from server.api.errors import CodedError

WINDOW_SECONDS = 60
# Per operation. A person signs in once; the rest is for many people behind one address.
REQUESTS_PER_WINDOW = 20


class RateLimiter:
    """Counts in this process only: a second process would allow as much again, and a restart
    forgets. Addresses are kept in memory until the window ends and are never stored."""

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
            self._counts[key] = self._counts.get(key, 0) + 1
            return self._counts[key] <= REQUESTS_PER_WINDOW


def client_address(request: Request, behind_proxy: bool) -> str:
    address = request.client.host if request.client else ""
    if behind_proxy:
        # Anybody can send this header, so it counts only where the host's proxy overwrites it.
        address = request.headers.get("x-real-ip", address)
    try:
        parsed = ip_address(address)
    except ValueError:
        return address
    if not isinstance(parsed, IPv6Address):
        return address
    # One subscriber has a whole /64, and so a fresh address for every request.
    return parsed.exploded[:19]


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
