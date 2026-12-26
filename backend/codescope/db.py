"""Database engine and session handling. SQLite for a zero-setup install, PostgreSQL for production."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import get_settings


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    if url.startswith("sqlite"):
        get_settings().data_dir.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"timeout": 30, "check_same_thread": False}, hide_parameters=True, pool_size=10, max_overflow=70)  # more than there are request threads

        @event.listens_for(engine, "connect")
        def _pragmas(conn, _):  # noqa: ANN001
            cur = conn.cursor()
            for p in ("journal_mode=WAL", "synchronous=NORMAL", "foreign_keys=ON", "busy_timeout=30000", "cache_size=-64000", "wal_autocheckpoint=10000"):
                cur.execute(f"PRAGMA {p}")
            cur.close()

        return engine
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=40, hide_parameters=True)  # errors must not carry source code or addresses into logs


# Rows of a table, then how many rows share one value of the first column of an index, of the first two, and so on.
# These stand for a large repository, where a wrong choice costs seconds; in a small one every plan is fast.
STATISTICS = {
    "files": {"sqlite_autoindex_files_1": "60000 3000 1"},
    "symbols": {"ix_symbols_version_name": "900000 40000 4", "ix_symbols_file": "900000 15 1", "ix_symbols_parent_id": "900000 6"},
    "relationships": {"ix_rel_version_kind": "2000000 100000 20000", "ix_relationships_src_file_id": "2000000 40", "ix_relationships_dst_file_id": "2000000 40",
                      "ix_relationships_src_symbol_id": "2000000 8", "ix_relationships_dst_symbol_id": "2000000 10"},
    "endpoints": {"ix_endpoints_version_id": "3000 1000", "ix_endpoints_file_id": "3000 4", "ix_endpoints_symbol_id": "3000 1"},
}


def set_statistics() -> None:
    """Tell SQLite that a version has many rows and a symbol has few.

    Without statistics it assumes the opposite and reads all relationships of a version to find the callers of
    one function. Fixed numbers, instead of ANALYZE after each import, give the same plan on every machine and need
    no work while an import holds the write lock. PostgreSQL collects its own.
    """
    if get_engine().dialect.name != "sqlite":
        return
    with get_engine().begin() as c:
        c.exec_driver_sql("ANALYZE sqlite_schema")  # creates the table of statistics
        for table, indexes in STATISTICS.items():
            c.exec_driver_sql("delete from sqlite_stat1 where tbl = ?", (table,))
            for index, numbers in indexes.items():
                c.exec_driver_sql("insert into sqlite_stat1 (tbl, idx, stat) values (?, ?, ?)", (table, index, numbers))
    get_engine().dispose()  # connections read the statistics when they open


@lru_cache
def _factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    db = _factory()()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def own_connection() -> Iterator[Session]:
    """A session outside the pool, so that a health check works while requests use every pooled connection."""
    get_engine()  # creates the data folder
    engine = create_engine(get_settings().database_url, poolclass=NullPool, hide_parameters=True)
    with Session(engine) as db:
        yield db


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, committed by the handler."""
    db = _factory()()
    try:
        yield db
    finally:
        db.close()
