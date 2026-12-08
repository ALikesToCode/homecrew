"""Fixed-window rate limiting for sensitive routes, backed by Redis in production."""

from __future__ import annotations

import math
import time
from collections.abc import Callable

import structlog
from fastapi import Request
from limits import RateLimitItem, parse
from limits.storage import Storage, storage_from_string
from limits.strategies import FixedWindowRateLimiter

from homecrew.errors import AppError

log = structlog.get_logger(__name__)


class RateLimiter:
    def __init__(self, storage_uri: str, limit: str) -> None:
        storage = storage_from_string(storage_uri)
        assert isinstance(storage, Storage)
        self.storage = storage
        self.limiter = FixedWindowRateLimiter(storage)
        self.item: RateLimitItem = parse(limit)

    def check(self, scope: str, key: str) -> None:
        try:
            allowed = self.limiter.hit(self.item, scope, key)
        except Exception:
            # Fail open: an outage of the limiter's store must not lock every user out.
            log.warning("ratelimit.storage_unavailable", scope=scope)
            return
        if not allowed:
            stats = self.limiter.get_window_stats(self.item, scope, key)
            retry_after = max(1, math.ceil(stats.reset_time - time.time()))
            raise AppError(
                429,
                "rate_limited",
                "Too many attempts, try again later",
                headers={"Retry-After": str(retry_after)},
            )

    def reset(self) -> None:
        self.storage.reset()


def client_ip(request: Request) -> str:
    # Uvicorn rewrites request.client from X-Forwarded-For only for trusted proxies
    # (--forwarded-allow-ips), so this cannot be spoofed by a direct client.
    return request.client.host if request.client else "unknown"


def rate_limited(scope: str) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        limiter: RateLimiter = request.app.state.rate_limiter
        limiter.check(scope, client_ip(request))

    return dependency
