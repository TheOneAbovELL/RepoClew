"""Reading untrusted archives.

Files are never extracted to disk. Entries are streamed into memory under hard
limits that count real bytes, not the sizes the archive claims.
"""

from __future__ import annotations

import lzma
import re
import stat
import struct
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import BinaryIO

from ..config import Settings
from ..intel.languages import detect
from ..intel.notebooks import is_notebook, readable
from .classify import DATA, SETTINGS, TESTS, classify

SKIP_DIRS = {"node_modules", ".git", ".hg", ".svn", "__pycache__", ".venv", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".next",
             ".nuxt", ".svelte-kit", ".turbo", ".cache", ".gradle", ".idea", ".vs", "bower_components", ".terraform", "Pods", "DerivedData",
             ".eggs", "site-packages", ".dart_tool", "__MACOSX", ".parcel-cache"}
# Folders with these names hold output in one project and source in the next, so what is inside decides.
_OUTPUT = re.compile(r"\.(map|class|pyc|whl|o|obj|dll|pdb|exe|jar)$|\.min\.(js|css)$|\.bundle\.js$|[.-](?=[0-9a-zA-Z_-]*\d)[0-9a-zA-Z_-]{8,}\.(js|css)$|(^|/)BUILD_ID$", re.I)
_DOTNET = re.compile(r"\.(cs|fs|vb|vcx)proj$", re.I)
_PROOF = {
    "bin": re.compile(r"^(Debug|Release|x64|x86|net\d|netcoreapp|netstandard)", re.I), "obj": re.compile(r"^(Debug|Release|x64|x86|project\.assets\.json|.*\.nuget\.)", re.I),
    "target": re.compile(r"^(debug|release|classes|test-classes|maven-|surefire-|CACHEDIR\.TAG|\.rustc_info)", re.I), "coverage": re.compile(r"^(lcov|clover\.xml|coverage-final\.json|.*\.gcov$)", re.I),
    "env": re.compile(r"^(pyvenv\.cfg|bin/activate|Scripts/activate|lib/python|Lib/site-packages)", re.I), "venv": re.compile(r"", re.I),
    "vendor": re.compile(r"^(modules\.txt|autoload\.php|composer/|bundle/|cache/)", re.I), "third_party": None, "dist": None, "build": re.compile(r"^(classes|libs|intermediates|generated|tmp|reports)/", re.I), "out": re.compile(r"^(production|test)/", re.I),
}
SKIP_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock", "Cargo.lock", "composer.lock", "Gemfile.lock", "Pipfile.lock",
              ".DS_Store", "Thumbs.db", "npm-shrinkwrap.json", "bun.lockb"}
SECRET_FILES = re.compile(r"(^|/)(\.env(\.(local|production|development|staging|prod|dev))?|id_(rsa|dsa|ecdsa|ed25519)|.*\.(pem|key|p12|pfx|jks|keystore)|\.netrc|\.npmrc|credentials\.json)$", re.I)
BINARY_EXT = {"png", "jpg", "jpeg", "gif", "webp", "avif", "ico", "bmp", "tiff", "pdf", "zip", "gz", "tar", "7z", "rar", "bz2", "xz", "jar", "war", "class", "exe",
              "dll", "so", "dylib", "a", "o", "lib", "pdb", "wasm", "woff", "woff2", "ttf", "otf", "eot", "mp3", "mp4", "wav", "ogg", "webm", "mov", "avi", "psd",
              "ai", "sketch", "fig", "db", "sqlite", "sqlite3", "pyc", "pyo", "pkl", "npy", "npz", "h5", "onnx", "pt", "pth", "parquet", "bin", "dat", "docx", "xlsx", "pptx"}


class ArchiveError(ValueError):
    """The archive is unusable or unsafe. The message is shown to the user."""


@dataclass
class Skipped:
    dependencies: int = 0
    binary: int = 0
    too_large: list[str] = field(default_factory=list)
    secrets: list[str] = field(default_factory=list)
    unsafe: int = 0
    over_limit: int = 0


_CONTROL = re.compile(r"[\x00-\x1f]")


NOTEBOOK_MB = 25


def safe_name(raw: str) -> str | None:
    """Normalise an entry name, or return None when it must be refused."""
    name = raw.replace("\\", "/")
    if "\x00" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name) or len(name) > 900:
        return None
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or ".." in parts or _CONTROL.search(name):
        return None
    return "/".join(parts)


def looks_binary(data: bytes) -> bool:
    head = data[:8000]
    if b"\x00" in head:
        return not head.startswith((b"\xff\xfe", b"\xfe\xff"))
    return False


def to_utf8(data: bytes) -> bytes:
    """Decode UTF-16 text; leave everything else byte for byte."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace").encode()
    return data


def check_directory(fh: BinaryIO, most: int) -> None:
    """Refuse too many entries before they are loaded, because each one costs memory.

    The stated count can lie, so the entry list itself is walked, with constant memory.
    """
    fh.seek(0)
    end = zipfile._EndRecData(fh)  # noqa: SLF001 - also understands ZIP64; the public API loads everything first
    if not end:
        return  # not an archive: reported when it is opened
    many = ArchiveError(f"The archive has more than {most:,} entries.")
    size = end[zipfile._ECD_SIZE]
    if end[zipfile._ECD_ENTRIES_TOTAL] > most or size > max(1 << 20, most * 400):
        raise many
    start = end[zipfile._ECD_LOCATION] - size
    fh.seek(max(start, 0))
    if fh.read(4) != b"PK\x01\x02":  # some Python versions count from behind the two ZIP64 records
        start -= zipfile.sizeEndCentDir64 + zipfile.sizeEndCentDir64Locator
    n, at = 0, start
    while at < start + size:
        fh.seek(max(at, 0))
        head = fh.read(46)
        if len(head) < 46 or head[:4] != b"PK\x01\x02":
            if (size - (at - start)) // 46 + n > most:  # cannot be counted, but could be too many
                raise many
            return
        at += 46 + sum(struct.unpack("<3H", head[28:34]))
        n += 1
        if n > most:
            raise many


def _choose(names: dict[str, zipfile.ZipInfo], strip: bool, most: int) -> set[str] | None:
    """Which entries to keep when there are more than ``most``: first the program, then tests, then vendored code and contents. None keeps all."""
    if len(names) <= most:
        return None

    def rank(name: str) -> tuple[int, int]:
        path = name.split("/", 1)[1] if strip else name
        lang = detect(path, b"")
        if any(p in SKIP_DIRS for p in path.split("/")) or path.rsplit(".", 1)[-1].lower() in BINARY_EXT:
            return 9, 0
        kind = classify(path, lang.id if lang else "", b"").kind
        code = lang is not None and lang.id not in SETTINGS | DATA
        if kind or lang is None:
            return 5 if kind == "vendored" else 6, path.count("/")
        return (3 if TESTS.search(path) else 1) if code else 2 if path.count("/") == 0 else 4, path.count("/")

    return set(sorted(names, key=rank)[:most])


def output_folders(names: Iterable[str]) -> set[str]:
    """Folders that a build, a test run or an installer has filled. The name alone proves nothing: ``bin`` often holds the commands of a project."""
    inside: dict[str, list[str]] = defaultdict(list)
    dotnet, sources = set(), set()
    for n in names:
        parts = n.split("/")
        if _DOTNET.search(parts[-1]):
            dotnet.add("/".join(parts[:-1]))
        for i, part in enumerate(parts[:-1]):
            if part in _PROOF:
                inside["/".join(parts[:i + 1])].append("/".join(parts[i + 1:]))
                break  # the outermost decides for everything below it
        else:
            sources.add(n.rsplit(".", 1)[0])
    out = set()
    for folder, files in inside.items():
        parent, _, name = folder.rpartition("/")
        proof = _PROOF[name]
        if name in ("bin", "obj") and parent in dotnet or proof is not None and any(proof.match(f) for f in files):
            out.add(folder)
        elif name in ("dist", "build", "out"):
            code = [f for f in files if re.search(r"\.(js|css|mjs|cjs|d\.ts)$", f)]
            again = sum(f"{parent}/{src}/{re.sub(r'(.d.ts|.[^.]+)$', '', f)}".lstrip("/") in sources for f in code for src in ("src", "lib"))
            made = sum(bool(_OUTPUT.search(f)) for f in files)  # one bundled tool does not make a folder of scripts an output
            if made * 8 >= len(files) and made or code and again * 2 > len(code):  # or compiled from the source beside it
                out.add(folder)
    return out


def read_archive(fh: BinaryIO, cfg: Settings, skipped: Skipped, index: Callable[[str, BinaryIO], int] | None = None) -> Iterator[tuple[str, bytes | None, int]]:
    """Yield (path, content, size). Content is None for files recorded but not kept.

    Indexes that compilers wrote (``*.scip``) are no source. They are handed to ``index``, which returns how many bytes it read.
    """
    try:
        check_directory(fh, cfg.max_archive_entries)
        fh.seek(0)
        zf = zipfile.ZipFile(fh)
        infos = zf.infolist()
    except ArchiveError:
        raise
    except (zipfile.BadZipFile, struct.error, ValueError, OSError, NotImplementedError) as exc:
        raise ArchiveError("This file is not a readable ZIP archive.") from exc
    if len(infos) > cfg.max_archive_entries:
        raise ArchiveError(f"The archive has more than {cfg.max_archive_entries:,} entries.")
    budget = cfg.max_unpacked_mb << 20
    names: dict[str, zipfile.ZipInfo] = {}
    for info in infos:
        if info.is_dir():
            continue
        if info.flag_bits & 0x1:
            raise ArchiveError("The archive is password protected.")
        name = safe_name(info.filename)
        if name is None or stat.S_ISLNK(info.external_attr >> 16):
            skipped.unsafe += 1
            continue
        names[name] = info
    if not names:
        raise ArchiveError("The archive contains no files.")
    tops = {n.split("/", 1)[0] for n in names}
    strip = len(tops) == 1 and all("/" in n for n in names)
    # One very regular file is normal in a large repository (a table of test data). A bomb is an archive that is mostly that.
    dense = sum(i.file_size for i in names.values()) > sum(max(1, i.compress_size) for i in names.values()) * cfg.max_compression_ratio / 5
    outputs = output_folders(names)
    kept = 0
    wanted = _choose(names, strip, cfg.max_files)
    for name, info in names.items():
        path = name.split("/", 1)[1] if strip else name
        parts = path.split("/")
        if any(p in SKIP_DIRS or p.endswith(".egg-info") for p in parts[:-1]) or parts[-1] in SKIP_FILES:
            skipped.dependencies += 1
            continue
        folders = name.split("/")[:-1]
        if any(p in _PROOF and "/".join(folders[:i + 1]) in outputs for i, p in enumerate(folders)):
            skipped.dependencies += 1
            continue
        if SECRET_FILES.search(path):
            skipped.secrets.append(path)
            continue
        if parts[-1].lower().endswith(".scip"):
            if index is not None:
                try:
                    with zf.open(info) as entry:
                        budget -= index(path, entry)
                except (zipfile.BadZipFile, zlib.error, lzma.LZMAError, RuntimeError, OSError, EOFError, NotImplementedError, ValueError) as exc:
                    raise ArchiveError(f"The archive is damaged near “{path}”.") from exc
                if budget < 0:
                    raise ArchiveError(f"The archive unpacks to more than {cfg.max_unpacked_mb} MB.")
            continue
        ext = parts[-1].rsplit(".", 1)[-1].lower() if "." in parts[-1] else ""
        if ext in BINARY_EXT:
            skipped.binary += 1
            continue
        if re.search(r"\.min\.(js|css)$|\.map$|\.bundle\.js$", parts[-1]):
            skipped.dependencies += 1
            continue
        if kept >= cfg.max_files or wanted is not None and name not in wanted:
            skipped.over_limit += 1
            continue
        notebook = is_notebook(path)  # most of a notebook is pictures, which are not kept
        limit = (max(cfg.max_file_mb, NOTEBOOK_MB) if notebook else cfg.max_file_mb) << 20
        if info.file_size > limit:
            skipped.too_large.append(path)
            yield path, None, info.file_size
            kept += 1
            continue
        if dense and info.file_size > 1 << 20 and info.file_size > max(1, info.compress_size) * cfg.max_compression_ratio:
            raise ArchiveError("The archive expands far beyond its size, which is typical of a decompression bomb.")
        try:
            with zf.open(info) as entry:
                data = entry.read(limit + 1)
        except (zipfile.BadZipFile, zlib.error, lzma.LZMAError, RuntimeError, OSError, EOFError, NotImplementedError, ValueError) as exc:
            raise ArchiveError(f"The archive is damaged near “{path}”.") from exc
        budget -= len(data)
        if budget < 0 or len(data) > limit:
            raise ArchiveError(f"The archive unpacks to more than {cfg.max_unpacked_mb} MB.")
        if looks_binary(data):
            skipped.binary += 1
            continue
        kept += 1
        if notebook and (script := readable(data)) is not None:
            data = script
        yield path, to_utf8(data), len(data)
