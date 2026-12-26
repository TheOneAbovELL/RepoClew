"""Stand-ins for analysis that misbehaves. Analysis processes import them, so they live in their own module."""

from __future__ import annotations

import os

from hostile import hang

from codescope.services import analysis_jobs as real


def explain(items, sources):  # noqa: ANN001, ANN201
    if any(b"HANG" in s for s in sources):
        hang()
    if any(b"CRASH" in s for s in sources):
        os._exit(7)
    if any(b"RAISE" in s for s in sources):
        raise ValueError("a bug")
    return real.run_explain(items, sources)


def control_flow(language, source, line):  # noqa: ANN001, ANN201
    hang()


def data_flow(language, source, line, name):  # noqa: ANN001, ANN201
    hang()
