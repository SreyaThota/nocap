"""What every request goes through: a request id and one log line, and for uploads the rate limit and
the size limit, both before the body is read.

Plain ASGI middleware, so an upload that is too much is turned away without being buffered. Logs name
the route, never the path or the file: a path can hold anything a client typed.
"""

from __future__ import annotations

import logging
import math
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from nocap import logs
from nocap.api.problems import MAX_UPLOAD_BYTES, MEDIA_TYPE, Problem, file_too_large
from nocap.checks import SESSION_COOKIE, is_session_token, session_hash

BODY_LIMIT = MAX_UPLOAD_BYTES + 64 * 1024  # the file plus what multipart/form-data adds around it
WINDOW_S = 60.0


class RateLimiter:
    """At most `limit` uploads per minute for each key: a sliding window, in this process's memory
    (docs/DECISIONS.md, 2026-12-10)."""

    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.limit = limit
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._since_pruned = 0

    def wait_for(self, *keys: str) -> int:
        """0, and one hit counted for each key; or the seconds to wait, and nothing counted."""
        now = self.clock()
        with self._lock:
            waits = []
            for key in keys:
                hits = self._hits.get(key)
                while hits and hits[0] <= now - WINDOW_S:
                    hits.popleft()
                if hits is not None and len(hits) >= self.limit:
                    waits.append(hits[0] + WINDOW_S - now)
            if waits:
                return max(1, math.ceil(max(waits)))
            for key in keys:
                self._hits.setdefault(key, deque()).append(now)
            self._since_pruned += 1
            if self._since_pruned >= 1000:  # forget addresses not seen for a minute
                self._since_pruned = 0
                self._hits = {k: h for k, h in self._hits.items() if h and h[-1] > now - WINDOW_S}
            return 0


def rate_limited(seconds: int) -> Problem:
    return Problem(
        429,
        "rate_limited",
        "Too many requests",
        f"Too many uploads. Try again in {seconds} seconds.",
        headers={"Retry-After": str(seconds)},
        retry_after_seconds=seconds,
    )


def _upload_keys(request: Request) -> list[str]:
    keys = [f"ip:{request.client.host if request.client else 'unknown'}"]
    token = request.cookies.get(SESSION_COOKIE)
    if token is not None and is_session_token(token):
        keys.append(f"session:{session_hash(token)}")
    return keys


class UploadGuard:
    def __init__(self, app: ASGIApp, limiter: RateLimiter) -> None:
        self.app = app
        self.limiter = limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != "/v1/checks":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        if wait := self.limiter.wait_for(*_upload_keys(request)):
            await rate_limited(wait).response()(scope, receive, send)
            return
        length = request.headers.get("content-length", "")
        if length.isdecimal() and int(length) > BODY_LIMIT:
            await file_too_large(int(length)).response()(scope, receive, send)
            return
        received = 0

        async def counted() -> Message:
            """For a body without a length: stop as soon as it is too long."""
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > BODY_LIMIT:
                    raise HTTPException(413)  # FastAPI passes it on; problems.py words it
            return message

        await self.app(scope, counted, send)


class RequestLog:
    """A request id on every response, one log line per request, private caching headers, and a 500
    that logs where it happened but never why in words (an error message can quote the file)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id  # request.state in a handler
        started = time.monotonic()
        status: int | None = None

        async def tagged(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-Id"] = request_id
                headers["Cache-Control"] = "no-store"  # invoice data belongs in no cache
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        try:
            await self.app(scope, receive, tagged)
        except Exception as exc:  # noqa: BLE001 - answered below; the log has the type and the place
            logs.event(
                "request_error", logging.ERROR, request_id=request_id, error=type(exc).__name__, at=logs.where(exc)
            )
            if status is not None:  # part of the answer is sent already: nothing more to say
                return
            body = {"type": "about:blank", "title": "Internal server error", "status": 500}
            body["detail"] = "Something went wrong on our side. Please try again."
            await JSONResponse(body, status_code=500, media_type=MEDIA_TYPE)(scope, receive, tagged)
        finally:
            route = getattr(scope.get("route"), "path", None)
            ms = round((time.monotonic() - started) * 1000)
            logs.event("request", request_id=request_id, method=scope["method"], route=route, status=status, ms=ms)
