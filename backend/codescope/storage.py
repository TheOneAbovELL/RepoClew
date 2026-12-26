"""Object storage: one interface, local folder or any S3-compatible service.

Repository contents are written as packs (many compressed files in one object) so
that importing thousands of small files does not mean thousands of writes.
Every key starts with the repository id, which makes deletion complete and simple.
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import tempfile
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO, Protocol

from .config import get_settings


class StorageError(Exception):
    """Storage did not do what was asked. The message is safe to show."""


class StorageFull(StorageError):
    pass


class Missing(StorageError):
    pass


FULL = "The server has run out of storage space. Nothing was imported; try again after space has been freed."


def is_full(exc: BaseException) -> bool:
    """Whether an error, or the error behind it, means that a disk is full."""
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, OSError) and seen.errno in (errno.ENOSPC, errno.EDQUOT) or getattr(seen, "winerror", None) in (39, 112):
            return True
        if getattr(seen, "sqlstate", None) == "53100" or "database or disk is full" in str(seen):
            return True
        seen = getattr(seen, "orig", None) or seen.__cause__
    return False


@contextmanager
def _local_errors() -> Iterator[None]:
    try:
        yield
    except FileNotFoundError as exc:
        raise Missing("A stored file is missing.") from exc
    except OSError as exc:
        if is_full(exc):
            raise StorageFull(FULL) from exc
        raise


class Storage(Protocol):
    def put(self, key: str, data: bytes | BinaryIO) -> None: ...
    def get(self, key: str, offset: int = 0, length: int | None = None) -> bytes: ...
    def open(self, key: str) -> BinaryIO: ...
    def delete(self, key: str) -> None: ...
    def delete_prefix(self, prefix: str) -> None: ...
    def list(self) -> Iterator[tuple[str, float]]:
        """Every key with the time it was written, in seconds since 1970."""
        ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root) or p == self.root:
            raise ValueError("Storage key escapes the storage folder")
        return p

    def put(self, key: str, data: bytes | BinaryIO) -> None:
        p = self._path(key)
        with _local_errors():
            p.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".partial-")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data) if isinstance(data, bytes) else shutil.copyfileobj(data, f, 1 << 20)
                os.replace(tmp, p)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise

    def get(self, key: str, offset: int = 0, length: int | None = None) -> bytes:
        with _local_errors(), self._path(key).open("rb") as f:
            f.seek(offset)
            return f.read(-1 if length is None else length)

    def open(self, key: str) -> BinaryIO:
        with _local_errors():
            return self._path(key).open("rb")

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def delete_prefix(self, prefix: str) -> None:
        shutil.rmtree(self._path(prefix.rstrip("/")), ignore_errors=True)  # what is in use now is removed by housekeeping

    def list(self) -> Iterator[tuple[str, float]]:
        for p in self.root.rglob("*"):
            try:
                if p.is_file():
                    yield p.relative_to(self.root).as_posix(), p.stat().st_mtime
            except OSError:  # deleted meanwhile
                continue


class S3Storage:
    def __init__(self, bucket: str, endpoint: str = "", region: str = "", access_key: str = "", secret_key: str = ""):
        import boto3  # optional dependency: installed with the "s3" extra
        from botocore.config import Config

        self.bucket = bucket
        self.client = boto3.client("s3", endpoint_url=endpoint or None, region_name=region or None,
                                   aws_access_key_id=access_key or None, aws_secret_access_key=secret_key or None,
                                   config=Config(connect_timeout=5, read_timeout=60, retries={"mode": "standard", "max_attempts": 4}))

    @contextmanager
    def _errors(self) -> Iterator[None]:
        from boto3.exceptions import Boto3Error
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            yield
        except (ClientError, BotoCoreError, Boto3Error) as exc:
            code = exc.response.get("Error", {}).get("Code", "") if isinstance(exc, ClientError) else ""
            if code in ("NoSuchKey", "404", "NotFound"):
                raise Missing("A stored file is missing.") from exc
            logging.getLogger("codescope.storage").error("Object storage failed: %s %s", type(exc).__name__, code)
            raise StorageError("File storage is not reachable right now. Try again shortly.") from exc

    def put(self, key: str, data: bytes | BinaryIO) -> None:
        with self._errors():
            if isinstance(data, bytes):
                self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
            else:
                self.client.upload_fileobj(data, self.bucket, key)

    def get(self, key: str, offset: int = 0, length: int | None = None) -> bytes:
        if length == 0:
            return b""
        extra = {} if not offset and length is None else {"Range": f"bytes={offset}-{'' if length is None else offset + length - 1}"}
        with self._errors():
            return self.client.get_object(Bucket=self.bucket, Key=key, **extra)["Body"].read()

    def open(self, key: str) -> BinaryIO:
        f = tempfile.TemporaryFile()
        try:
            with self._errors():
                self.client.download_fileobj(self.bucket, key, f)
        except BaseException:
            f.close()
            raise
        f.seek(0)
        return f

    def delete(self, key: str) -> None:
        with self._errors():
            self.client.delete_object(Bucket=self.bucket, Key=key)

    def delete_prefix(self, prefix: str) -> None:
        with self._errors():
            for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix.rstrip("/") + "/"):
                if objs := [{"Key": o["Key"]} for o in page.get("Contents", [])]:
                    failed = self.client.delete_objects(Bucket=self.bucket, Delete={"Objects": objs, "Quiet": True}).get("Errors")
                    if failed:  # reported in the answer, not as an exception
                        raise StorageError("Some stored files could not be deleted.")

    def list(self) -> Iterator[tuple[str, float]]:
        with self._errors():
            for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket):
                for o in page.get("Contents", []):
                    yield o["Key"], o["LastModified"].timestamp()


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    if s.storage == "s3":
        return S3Storage(s.s3_bucket, s.s3_endpoint, s.s3_region, s.s3_access_key, s.s3_secret_key)
    return LocalStorage(s.data_dir / "storage")


class PackWriter:
    """Collects compressed chunks and writes them as numbered packs."""

    LIMIT = 32 << 20

    def __init__(self, storage: Storage, prefix: str):
        self.storage, self.prefix, self.n = storage, prefix, 0
        self.buf = bytearray()

    @property
    def key(self) -> str:
        return f"{self.prefix}-{self.n}.pack"

    def add(self, data: bytes) -> tuple[str, int, int]:
        return self.add_compressed(zlib.compress(data, 3))

    def add_compressed(self, chunk: bytes) -> tuple[str, int, int]:
        if self.buf and len(self.buf) + len(chunk) > self.LIMIT:
            self.flush()
        ref = (self.key, len(self.buf), len(chunk))
        self.buf += chunk
        return ref

    def flush(self) -> None:
        if self.buf:
            self.storage.put(self.key, bytes(self.buf))
            self.buf = bytearray()
            self.n += 1


def read_chunk(storage: Storage, pack: str, offset: int, length: int) -> bytes:
    return zlib.decompress(storage.get(pack, offset, length)) if pack else b""
