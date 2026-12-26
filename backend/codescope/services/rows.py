"""How an import writes its rows.

Every import takes blocks of ids first, so rows can refer to each other before they are written, and
nothing is read back or updated afterwards. When a repository changes a little, most rows of the new
version equal those of the previous one except for their ids. Files whose contents are unchanged get
the id they had plus a constant, and so do their symbols and relationships: one INSERT ... SELECT copies
them inside the database, and only the rest is built in Python.

All writes are short transactions that first make sure that the job is still ours.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import islice

from sqlalchemy import Table, delete, func, insert, select, text, update
from sqlalchemy.orm import Session

from ..models import IdBlock, Relationship, Symbol

# Every commit writes the changed pages of all indexes, so larger batches are much faster: 300,000 relationships took
# 15 s in batches of 5,000 and 8 s in batches of 20,000. Others wait at most about a second for their turn to write.
BATCH = 20_000
COPY = 40_000  # ids in one statement


def reserve(db: Session, table: type, n: int) -> int:
    """The first of ``n`` ids that nobody else will use. The row stays locked until this transaction ends."""
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as add
    else:
        from sqlalchemy.dialects.sqlite import insert as add
    db.execute(add(IdBlock).values(name=table.__tablename__, next=1).on_conflict_do_nothing())
    greatest = func.greatest if dialect == "postgresql" else func.max
    used = select(func.coalesce(func.max(table.id), 0) + 1).scalar_subquery()  # rows from before there were blocks
    end = db.execute(update(IdBlock).where(IdBlock.name == table.__tablename__).values(next=greatest(IdBlock.next, used) + n).returning(IdBlock.next)).scalar_one()
    return end - n


def write(db: Session, hold, table: type, rows: Iterable[dict], size: int = BATCH) -> int:  # noqa: ANN001
    """Insert in short transactions. ``rows`` may be a generator, so they need not all be in memory."""
    rows, n = iter(rows), 0
    while batch := list(islice(rows, size)):
        hold(db)
        db.execute(insert(table.__table__), batch)
        db.commit()
        n += len(batch)
    return n


def span(db: Session, table: type, version_id: str) -> tuple[int, int]:
    """(lowest id, number of ids up to the highest) of a version."""
    low, high = db.execute(select(func.min(table.id), func.max(table.id)).where(table.version_id == version_id)).one()
    return (low, high - low + 1) if low is not None else (0, 0)


def _copy(db: Session, hold, table: Table, version_id: str, old: tuple[int, int], shift: dict[str, int], where: str) -> int:  # noqa: ANN001
    names = [c.name for c in table.columns]
    values = ", ".join("cast(:version as varchar(32))" if n == "version_id" else f"o.{n} + {int(shift[n])}" if n in shift else f"o.{n}" for n in names)
    stmt = text(f"insert into {table.name} ({', '.join(names)}) select {values} from {table.name} o where o.id >= :low and o.id < :high and o.version_id = :before and {where} order by o.id")
    done, (low, count) = 0, old
    for at in range(low, low + count, COPY):
        hold(db)
        done += db.execute(stmt, {"version": version_id, "low": at, "high": min(at + COPY, low + count), "before": shift["before"]}).rowcount
        db.commit()
    return done


def copy_symbols(db: Session, hold, before: str, version_id: str, old: tuple[int, int], files: int, symbols: int) -> int:  # noqa: ANN001
    """Copy the symbols of every file that has its old id plus ``files`` in the new version."""
    return _copy(db, hold, Symbol.__table__, version_id, old, {"before": before, "id": symbols, "parent_id": symbols, "file_id": files},
                 f"exists (select 1 from files n where n.id = o.file_id + {int(files)} and n.version_id = :version)")


def copy_relationships(db: Session, hold, before: str, version_id: str, old: tuple[int, int], files: int, symbols: int, rows: int) -> int:  # noqa: ANN001
    """Copy the relationships between unchanged files."""
    both = " and ".join(f"exists (select 1 from files n where n.id = o.{end} + {int(files)} and n.version_id = :version)" for end in ("src_file_id", "dst_file_id"))
    # A symbol is usually in the file of its end, but a guard, for example, can be defined in a third file.
    both += "".join(f" and (o.{end} is null or exists (select 1 from symbols s where s.id = o.{end} + {int(symbols)} and s.version_id = :version))" for end in ("src_symbol_id", "dst_symbol_id"))
    return _copy(db, hold, Relationship.__table__, version_id, old, {"before": before, "id": rows, "src_file_id": files, "dst_file_id": files, "src_symbol_id": symbols, "dst_symbol_id": symbols}, both)


def forget_relationships(db: Session, hold, files: list[int]) -> int:  # noqa: ANN001
    """Delete copied relationships that start in these files, because linking found different ones."""
    n = 0
    for i in range(0, len(files), 500):
        hold(db)
        n += db.execute(delete(Relationship).where(Relationship.src_file_id.in_(files[i:i + 500]))).rowcount
        db.commit()
    return n


def symbol_blocks(db: Session, version_id: str) -> dict[int, tuple[int, int]] | None:
    """File id -> (id of its first symbol, how many). None when the ids of some file have gaps."""
    out = {}
    for fid, low, high, n in db.execute(select(Symbol.file_id, func.min(Symbol.id), func.max(Symbol.id), func.count()).where(Symbol.version_id == version_id).group_by(Symbol.file_id)):
        if high - low + 1 != n:
            return None
        out[fid] = (low, n)
    return out


__all__ = ["copy_relationships", "copy_symbols", "forget_relationships", "reserve", "span", "symbol_blocks", "write"]
