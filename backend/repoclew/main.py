"""The web application: API under /api, and the built interface as static files."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import re
import time
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from . import __version__, logs
from .api import (
    accounts,
    analysis,
    comprehension,
    extras,
    learning_routes,
    providers,
    repositories,
    sharing,
    teaching,
    workspace,
)
from .config import get_settings
from .db import own_connection
from .guard import Guard
from .models import Job
from .services import analysis_jobs, isolated
from .services.graph import NotFound
from .storage import StorageError, StorageFull

log = logging.getLogger("repoclew.api")
CSP = ("default-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'; script-src 'self'")


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    if get_settings().env != "test":
        isolated.warm_interactive(analysis_jobs.run_explain)
    yield
    isolated.close_all()


def _queue() -> tuple[int, int]:
    with own_connection() as db:
        counts = dict(db.execute(select(Job.status, func.count()).where(Job.status.in_(("queued", "running"))).group_by(Job.status)).all())
    return counts.get("queued", 0), counts.get("running", 0)


def create_app() -> FastAPI:
    cfg = get_settings()
    logs.setup("api")
    app = FastAPI(title="RepoClew API", version=__version__, lifespan=_lifespan, docs_url="/api/docs" if cfg.env != "production" else None, redoc_url=None, openapi_url="/api/openapi.json" if cfg.env != "production" else None)
    app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=5)
    app.add_middleware(Guard, cfg=cfg, csp=CSP)  # added last, so it is the outermost

    @app.exception_handler(NotFound)
    @app.exception_handler(LookupError)
    async def not_found(_: Request, exc: LookupError) -> JSONResponse:
        return JSONResponse({"detail": str(exc) if isinstance(exc, NotFound) or type(exc) is LookupError else "Not found."}, 404)

    @app.exception_handler(OverflowError)
    @app.exception_handler(DataError)
    async def out_of_range(_: Request, __: Exception) -> JSONResponse:
        """An id larger than the database's integers names nothing."""
        return JSONResponse({"detail": "Not found."}, 404)

    @app.exception_handler(isolated.TooSlow)
    @app.exception_handler(isolated.Died)
    @app.exception_handler(isolated.CannotStart)
    async def stopped(_: Request, exc: Exception) -> JSONResponse:
        why = "This took too long and was stopped. Try a smaller part of the file." if isinstance(exc, isolated.TooSlow) else "This part of the code could not be analysed."
        return JSONResponse({"detail": why}, 503)

    @app.exception_handler(isolated.Busy)
    async def busy(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse({"detail": "The server is busy right now. Try again in a moment."}, 429, headers={"Retry-After": "2"})

    @app.exception_handler(StorageError)
    async def storage_failed(_: Request, exc: StorageError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, 507 if isinstance(exc, StorageFull) else 503)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        errs = [{"field": str(e["loc"][-1]), "message": re.sub(r"^Value error, ", "", e["msg"])} for e in exc.errors()]
        return JSONResponse({"detail": errs[0]["message"] if errs else "Invalid request.", "errors": errs}, 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        if exc.status_code == 404 and not request.url.path.startswith("/api") and (page := cfg.static_dir / "404.html").is_file():
            return FileResponse(page, 404, headers={"Content-Security-Policy": page_csp(page)})
        return JSONResponse({"detail": exc.detail}, exc.status_code, headers=exc.headers)

    api = APIRouter(prefix="/api")
    for r in (accounts.router, repositories.router, comprehension.router, analysis.router, providers.router, extras.router, learning_routes.router, teaching.router, workspace.router, sharing.router):
        api.include_router(r)

    @api.api_route("/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def unknown(rest: str) -> JSONResponse:
        return JSONResponse({"detail": "There is nothing at this address."}, 404)

    health = ThreadPoolExecutor(1, "health")

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict:
        """Alive. Uses neither a request thread nor the database, so it answers even when both are busy."""
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", tags=["health"])
    async def readyz() -> JSONResponse:
        """Ready when the database answers. Also reports the queue, so a stuck worker is visible."""
        try:
            waiting, running = await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(health, _queue), 5)
        except Exception:
            log.exception("Readiness check failed")
            return JSONResponse({"status": "unavailable"}, 503)
        alive = logs.heartbeat_file()
        age = int(time.time() - alive.stat().st_mtime) if alive.exists() else None
        return JSONResponse({"status": "ok", "jobs_waiting": waiting, "jobs_running": running, "worker_seen_seconds_ago": age})

    app.include_router(api)
    if cfg.static_dir.is_dir():
        app.mount("/", CachedStatic(directory=cfg.static_dir, html=True), name="web")
    return app


class CachedStatic(StaticFiles):
    @property
    def root(self) -> Path:
        return Path(str(self.directory))

    async def get_response(self, path: str, scope):  # noqa: ANN001, ANN201
        try:
            res = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or "." in Path(path).name:
                raise
            res = await super().get_response(path.rstrip("/\\") + ".html", scope)
        p = scope["path"]
        page = self.root / "404.html" if res.status_code == 404 else next((f for f in (self.root / path, self.root / path / "index.html", self.root / (path.rstrip("/\\") + ".html")) if f.suffix == ".html" and f.is_file()), None)
        if page:  # also for 304 answers: the browser then replaces the header it has stored
            res.headers["Content-Security-Policy"] = page_csp(page)
        res.headers["Cache-Control"] = "public, max-age=31536000, immutable" if p.startswith("/_next/static/") else "public, max-age=604800" if p.startswith("/monaco/") else "no-cache"
        return res


def page_csp(page: Path) -> str:
    """The policy for one page: it allows exactly the inline scripts that the build put into it.

    Read again when the file changes, so a new interface build needs no restart.
    """
    return _page_csp(page, page.stat().st_mtime_ns)


@lru_cache(maxsize=256)
def _page_csp(page: Path, _changed: int) -> str:
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", page.read_text("utf-8"), re.S)
    return " ".join([CSP, *sorted({"'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in scripts})])
