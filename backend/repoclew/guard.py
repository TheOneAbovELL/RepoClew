"""The outermost layer of the web application: request ids, cross-site and size checks, security headers, and errors.

A plain ASGI middleware on purpose. The decorator form reports "No response returned"
as a failure of the server whenever a browser gives up before a stream has started.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Callable

from starlette.datastructures import MutableHeaders
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import logs
from .config import Settings
from .storage import FULL, is_full

log = logging.getLogger("repoclew.api")
MARKS = ("x-repoclew", "x-repoweave", "x-codescope")  # the older ones come from pages and scripts of earlier versions
GAVE_UP = 499  # only in the log: nobody is left to receive an answer


class Guard:
    def __init__(self, app: ASGIApp, cfg: Settings, csp: str):
        self.app, self.cfg, self.csp = app, cfg, csp
        self.allowed = {o.strip() for o in cfg.allowed_origins.split(",") if o.strip()} | {cfg.public_url.rstrip("/")}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request, started = Request(scope), time.perf_counter()
        rid = uuid.uuid4().hex[:12]
        if self.cfg.trust_proxy and re.fullmatch(r"[\w-]{8,64}", given := request.headers.get("x-request-id", "")):
            rid = given
        logs.request_id.set(rid)
        method, path = request.method, scope["path"]
        api, status = path.startswith("/api/"), 0

        async def reply(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                self._headers(MutableHeaders(scope=message), rid, path, api)
            await send(message)

        try:
            await (self._refusal(request, path, api) or self.app)(scope, receive, reply)
        except (ClientDisconnect, ConnectionError):
            status = GAVE_UP
        except Exception as exc:
            log.exception("Unhandled error %s %s", method, path, extra={"method": method, "path": path})
            if status:
                raise  # the answer has begun: the server can only cut it off
            full = is_full(exc)
            body = {"detail": FULL if full else "Something went wrong on the server.", "request_id": rid}
            await JSONResponse(body, 507 if full else 500)(scope, receive, reply)
        if api:
            status, ms = status or GAVE_UP, round((time.perf_counter() - started) * 1000)
            log.info("%s %s %s %sms", method, path, status, ms, extra={"method": method, "path": path, "status": status, "ms": ms})

    def _refusal(self, request: Request, path: str, api: bool) -> Callable | None:
        if not api or request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        # Cookies are SameSite=Lax; this is the second lock against cross-site requests.
        origin = request.headers.get("origin")
        same_host = origin and origin.split("://", 1)[-1] == request.headers.get("host")
        if not any(request.headers.get(h) == "1" for h in MARKS) or origin and origin not in self.allowed and not same_host:
            return JSONResponse({"detail": "This request did not come from RepoClew."}, 403)
        length = request.headers.get("content-length", "")
        limit = (self.cfg.max_upload_mb + 2) << 20 if path.endswith(("/upload", "/update")) else 1 << 20
        if not length.isdigit() and request.headers.get("transfer-encoding"):
            return JSONResponse({"detail": "Send the size of the request."}, 411)
        if length.isdigit() and int(length) > limit:
            return JSONResponse({"detail": f"That is larger than the {limit >> 20} MB limit."}, 413)
        return None

    def _headers(self, h: MutableHeaders, rid: str, path: str, api: bool) -> None:
        h["X-Request-Id"] = rid
        h["X-Content-Type-Options"] = "nosniff"
        h["Referrer-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if not path.startswith("/api/docs"):
            h.setdefault("Content-Security-Policy", self.csp)  # pages bring their own, with their scripts
        if self.cfg.secure_cookies:
            h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if api:
            h.setdefault("Cache-Control", "no-store")
