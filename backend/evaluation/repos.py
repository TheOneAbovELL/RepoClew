"""Fetch the evaluated repositories at pinned commits. Archives are only ever read, never unpacked into the project."""

from __future__ import annotations

import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
SAMPLES = HERE.parents[1] / "samples"
REPOS: dict[str, dict] = json.loads((HERE / "repos.json").read_text("utf-8"))


def cache_dir() -> Path:
    d = Path(os.environ.get("EVALUATION_REPOS") or Path(tempfile.gettempdir()) / "codescope-evaluation")
    d.mkdir(parents=True, exist_ok=True)
    return d


def archive(name: str) -> bytes:
    """The repository as a ZIP with one top folder. Downloaded from GitHub when it is not cached yet."""
    spec = REPOS[name]
    if "sample" in spec:
        root, buf = SAMPLES / spec["sample"], io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(root.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    z.write(f, f"{name}/{f.relative_to(root).as_posix()}")
        return buf.getvalue()
    for candidate in (cache_dir() / f"{name}-{spec['commit'][:12]}.zip", cache_dir() / f"{name}.zip"):
        if candidate.is_file():
            with zipfile.ZipFile(candidate) as z:  # GitHub writes the commit into the archive comment
                if z.comment.decode("ascii", "replace") == spec["commit"]:
                    return candidate.read_bytes()
    import httpx

    r = httpx.get(f"https://codeload.github.com/{spec['github']}/zip/{spec['commit']}", timeout=120, follow_redirects=False)
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        if z.comment.decode("ascii", "replace") != spec["commit"]:
            raise RuntimeError(f"{name}: the archive is not the pinned commit")
    (cache_dir() / f"{name}-{spec['commit'][:12]}.zip").write_bytes(r.content)
    return r.content


def contents(data: bytes) -> dict[str, bytes]:
    """Files of an archive without its top folder."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {i.filename.split("/", 1)[1]: z.read(i) for i in z.infolist() if not i.is_dir() and "/" in i.filename}


def pack(files: dict[str, bytes], top: str = "repo") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p, d in files.items():
            z.writestr(f"{top}/{p}", d)
    return buf.getvalue()
