"""Which function answers which intent. Every one of them reads the graph, says the answer first and cites what it states."""

from __future__ import annotations

from collections.abc import Callable

from . import change_answers, data_answers, list_answers, repository, run_answers, subject_answers
from .task import Task

Handler = Callable[[Task], None]
HANDLERS: dict[str, Handler] = {
    "what": subject_answers.what, "where": subject_answers.where, "callers": subject_answers.callers, "callees": subject_answers.callees, "how": subject_answers.what, "topic": subject_answers.what, "flow": run_answers.flow, "path": run_answers.path, "start": run_answers.start, "impact": change_answers.impact, "why": change_answers.why, "tested": change_answers.tested, "failure": change_answers.failure,
    "compare": change_answers.compare, "versions": change_answers.versions, "changes": data_answers.changes, "stored": data_answers.stored, "settings": data_answers.settings, "endpoints": list_answers.endpoints, "protected": run_answers.protected, "before": run_answers.before, "listing": list_answers.listing, "list": list_answers.list_things,
    **{name: (lambda t, fn=fn: fn(t.a, t.c.text)) for name, fn in repository.HANDLERS.items()},
}


__all__ = ["HANDLERS"]
