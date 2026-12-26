"""Logging and error reporting.

Errors are appended to ``errors-<role>.jsonl`` in the data folder, so they can be
found without any outside service. With REPOWEAVE_SENTRY_DSN and the "monitoring"
extra they also go to Sentry or to a self-hosted server that speaks its protocol.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path

from .config import get_settings

request_id: ContextVar[str] = ContextVar("request_id", default="")
_FIELDS = ("method", "path", "status", "ms", "job", "stage")
_CREDENTIALS = re.compile(r"(\w+://[^\s:/@]*:)[^\s@]+@")
_ROW = re.compile(r"^((?:E\s+)?(?:DETAIL|CONTEXT):).*$", re.M)  # PostgreSQL repeats the rejected row, which may hold source code


def clean(text: str) -> str:
    return _ROW.sub(r"\1 (left out)", _CREDENTIALS.sub(r"\1***@", text))


def _clean_event(event: dict, _hint: dict) -> dict:
    for e in (event.get("exception") or {}).get("values") or []:
        e["value"] = clean(e.get("value") or "")
    return event


def as_dict(record: logging.LogRecord) -> dict:
    out = {"time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"), "level": record.levelname, "logger": record.name, "message": clean(record.getMessage())}
    if rid := request_id.get():
        out["request_id"] = rid
    out |= {k: v for k in _FIELDS if (v := getattr(record, k, None)) is not None}
    if record.exc_info:
        out["error"] = clean(logging.Formatter().formatException(record.exc_info))
    return out


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(as_dict(record), ensure_ascii=False)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        text = clean(super().format(record))
        return f"{text} [{rid}]" if (rid := request_id.get()) else text


class ErrorFile(logging.Handler):
    """One JSON object per line. The file is replaced at 5 MB and one older file is kept."""

    LIMIT = 5 << 20

    def __init__(self, path: Path):
        super().__init__(logging.ERROR)
        self.path = path

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if self.path.exists() and self.path.stat().st_size > self.LIMIT:
                os.replace(self.path, self.path.with_suffix(".old.jsonl"))
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(as_dict(record) | {"pid": os.getpid()}, ensure_ascii=False) + "\n")
        except OSError:  # a full disk must not turn one error into two
            pass


def setup(role: str) -> None:
    """Configure this process. Safe to call more than once."""
    cfg = get_settings()
    root = logging.getLogger()
    for h in [h for h in root.handlers if getattr(h, "codescope", False)]:
        root.removeHandler(h)
    console = logging.StreamHandler()
    console.setFormatter(JsonFormatter() if cfg.log_format == "json" or cfg.log_format == "auto" and cfg.env == "production" else TextFormatter())
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    for h in (console, ErrorFile(cfg.data_dir / f"errors-{role}.jsonl")):
        h.codescope = True
        root.addHandler(h)
    root.setLevel(cfg.log_level.upper())
    for name in ("httpx", "httpx2"):  # they log full addresses
        logging.getLogger(name).setLevel(logging.WARNING)
    if cfg.sentry_dsn:
        try:
            import sentry_sdk  # optional
            from sentry_sdk.integrations.logging import LoggingIntegration

            off = {"mode": "off"}
            # Variables, bodies and queries can hold source code, so none is collected. Errors arrive through the log.
            sentry_sdk.init(dsn=cfg.sentry_dsn, before_send=_clean_event, integrations=[LoggingIntegration(event_level=logging.ERROR)], auto_enabling_integrations=False, max_request_body_size="never", send_client_reports=False, auto_session_tracking=False,
                            data_collection={"user_info": False, "cookies": off, "http_headers": {"request": off}, "http_bodies": [], "url_query_params": off, "gen_ai": {"inputs": False, "outputs": False},
                                             "database_query_data": False, "queues": False, "stack_frame_variables": False})
        except ImportError:
            logging.getLogger("codescope").warning("REPOWEAVE_SENTRY_DSN is set but the 'monitoring' extra is not installed")


def heartbeat_file() -> Path:
    return get_settings().data_dir / "worker.alive"


def touch_heartbeat() -> None:
    try:
        heartbeat_file().parent.mkdir(parents=True, exist_ok=True)
        heartbeat_file().write_text(str(int(time.time())))
    except OSError:
        logging.getLogger("codescope.worker").warning("The worker's sign of life could not be written", exc_info=True)
