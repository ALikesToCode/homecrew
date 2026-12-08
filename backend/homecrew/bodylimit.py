"""Request body size limits that answer in the API's error envelope.

FastAPI's own ``max_body_size`` replies with a plain-text 413 from outside the exception
handlers. Here the receive channel raises an ``HTTPException`` instead, so the usual handler
answers ``{"error": {"code": "content_too_large", ...}}`` with the request id.
"""

from __future__ import annotations

from collections.abc import Mapping

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def _too_large(limit: int) -> HTTPException:
    size = f"{limit // (1024 * 1024)} MB" if limit >= 1024 * 1024 else f"{limit} bytes"
    return HTTPException(413, f"The request body must be at most {size}")


class BodySizeLimitMiddleware:
    """Refuse request bodies over ``default_limit`` bytes, or over the limit set for a path."""

    def __init__(
        self, app: ASGIApp, default_limit: int, path_limits: Mapping[str, int] | None = None
    ) -> None:
        self.app = app
        self.default_limit = default_limit
        self.path_limits = dict(path_limits or {})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self.path_limits.get(scope["path"], self.default_limit)
        declared = Headers(scope=scope).get("content-length")
        too_big_up_front = declared is not None and declared.isdigit() and int(declared) > limit
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            if too_big_up_front:
                raise _too_large(limit)
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _too_large(limit)
            return message

        await self.app(scope, limited_receive, send)
