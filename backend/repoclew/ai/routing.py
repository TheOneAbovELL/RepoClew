"""Which model provider answers, and what happens when it cannot.

A person's own providers come first, in the order they chose. The operator's provider is used
only by people who have none of their own. The next provider in the list is tried only where
its owner allowed that: another company would see the code, and it may cost money.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import session_scope
from ..models import AiProvider, Project, Repository, UsageRecord, User, now
from ..security import decrypt
from .providers import (
    AIUnavailable,
    AnthropicProvider,
    Completion,
    OpenAICompatibleProvider,
    Provider,
    Usage,
    get_provider,
)
from .vendors import VENDORS

log = logging.getLogger("repoclew.ai")
QUICK = {"summary", "quick"}  # tasks for the fast model, where one is chosen
SHORT_WAIT = 5.0  # seconds that somebody who waits for an answer does not mind
_clients: OrderedDict[tuple, Provider] = OrderedDict()
_paused: dict[str, tuple[float, str]] = {}  # provider -> until when it is left alone, and why
_guard = threading.Lock()


def estimate(text: str) -> int:
    """Tokens of a text, rather too many than too few: code has about three to four characters for each."""
    return len(text) // 3


def allowed(row: AiProvider) -> bool:
    mode = get_settings().own_providers
    return row.vendor in VENDORS and (mode == "any" or mode == "known" and row.vendor not in ("ollama", "custom"))


def label_of(row: AiProvider, model: str = "") -> str:
    v = VENDORS[row.vendor]
    return f"{v.name if row.vendor != 'custom' else row.base_url.split('//')[-1].split('/')[0]} ({model or row.model})"[:80]


def client_for(row: AiProvider, model: str = "") -> Provider:
    """The client of one stored provider. Clients keep their connections, so they are reused until the row changes."""
    model = model or row.model
    key = (row.id, row.updated_at, model)
    with _guard:
        if key in _clients:
            _clients.move_to_end(key)
            return _clients[key]
    v, secret = VENDORS[row.vendor], decrypt(row.key_encrypted) if row.key_encrypted else ""
    if secret is None:
        raise AIUnavailable("The stored key can no longer be read, because the secret key of this server was changed. Enter it again.", "key")
    s, base = get_settings(), v.base_url if row.vendor not in ("ollama", "custom") else row.base_url or v.base_url
    budget = row.input_tokens or v.input_tokens
    made: Provider = AnthropicProvider(model, secret, base, s.ai_effort, s.ai_timeout_seconds, label_of(row, model), budget=budget) if v.protocol == "anthropic" else OpenAICompatibleProvider(
        model, secret, base, s.ai_timeout_seconds, label_of(row, model), budget=budget, output=v.output_tokens, output_field=v.output_field, check=v.check)
    with _guard:
        _clients[key] = made
        while len(_clients) > 64:
            _clients.popitem(last=False)
    return made


@dataclass
class Candidate:
    id: str | None  # None: the operator's
    make: Callable[[], Provider]
    label: str
    used_up: bool = False


class Route:
    """Looks like one provider. ``label``, ``model`` and ``provider_id`` tell which one answered in the end."""

    def __init__(self, candidates: list[Candidate], user_id: str = "", repo_id: str | None = None):
        self.candidates, self.at, self.user_id, self.repo_id = candidates, 0, user_id, repo_id
        self.budget = 0
        try:
            self.budget = candidates[0].make().budget
        except AIUnavailable:
            self.budget = 4_000

    @property
    def provider_id(self) -> str | None:
        return self.candidates[self.at].id

    @property
    def own(self) -> bool:
        return self.provider_id is not None

    @property
    def label(self) -> str:
        return self.candidates[self.at].label

    @property
    def name(self) -> str:
        return self.provider_id or "operator"

    @property
    def model(self) -> str:
        return self.label

    def structured(self, system: str, prompt: str, schema: dict) -> Completion:
        done, = self._try(estimate(system + prompt + str(schema)), lambda p: iter([p.structured(system, prompt, schema)]))  # read to its end, where the success is noted
        return done

    def stream(self, system: str, messages: list[dict[str, str]], usage: Usage) -> Iterator[str]:
        return self._try(estimate(system + "".join(m["content"] for m in messages)), lambda p: p.stream(system, messages, usage))

    def _try(self, size: int, ask: Callable[[Provider], Iterator]) -> Iterator:
        first: AIUnavailable | None = None
        for at, c in enumerate(self.candidates):
            self.at, begun = at, False
            try:
                for turn in (0, 1):
                    try:
                        self._ready(c, size)
                        for part in ask(c.make()):
                            begun = True
                            yield part
                        _worked(c)
                        return
                    except AIUnavailable as exc:
                        if begun or turn or not exc.again or exc.wait > SHORT_WAIT or not (exc.kind == "down" or exc.kind == "limit" and exc.wait > 0 and not _pause_of(c.id)):
                            raise
                        time.sleep(exc.wait or 0.5)
            except AIUnavailable as exc:
                _failed(c, exc)
                if exc.usage is not None:
                    self._spent(c, exc.usage)
                if begun:  # half an answer cannot be continued by somebody else
                    raise
                first = first or exc
        self.at = 0
        assert first is not None
        raise first

    def _spent(self, c: Candidate, usage: Usage) -> None:
        """An answer that could not be used was charged all the same, so it counts for the daily limits."""
        with session_scope() as db:
            known = c.id if c.id and db.scalar(select(AiProvider.id).where(AiProvider.id == c.id)) else None
            if self.user_id and (known or c.id is None):
                db.add(UsageRecord(user_id=self.user_id, repository_id=self.repo_id, feature="unusable", engine=c.label[:80], provider_id=known, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens))

    @staticmethod
    def _ready(c: Candidate, size: int) -> None:
        if c.used_up:
            raise AIUnavailable(f"{c.label} has reached the daily limit that you set.", "limit")
        if wait := _pause_of(c.id):
            raise AIUnavailable(f"{c.label} is limiting requests and can be used again in {_in_words(wait)}.", "limit")
        if size > c.make().budget * 1.25:
            raise AIUnavailable(f"This was too much text for {c.label}.", "size")


def _in_words(seconds: float) -> str:
    return f"{max(1, round(seconds))} seconds" if seconds < 90 else f"{round(seconds / 60)} minutes" if seconds < 5_400 else f"{round(seconds / 3600)} hours"


def _pause_of(pid: str | None) -> float:
    until, _ = _paused.get(pid or "", (0.0, ""))
    return max(0.0, until - time.time())


def pause_seconds(pid: str) -> int:
    return round(_pause_of(pid))


def forget(pid: str) -> None:
    """After a change of its settings a provider starts afresh."""
    _paused.pop(pid, None)
    with _guard:
        for k in [k for k in _clients if k[0] == pid]:
            del _clients[k]


def note(pid: str | None, status: str, text: str = "") -> None:
    if pid is None:
        return
    with session_scope() as db:
        db.execute(update(AiProvider).where(AiProvider.id == pid, (AiProvider.status != status) | (AiProvider.status_text != text[:300])).values(status=status, status_text=text[:300], status_at=now()))


def _worked(c: Candidate) -> None:
    _paused.pop(c.id or "", None)
    note(c.id, "ok")


def _failed(c: Candidate, exc: AIUnavailable) -> None:
    if exc.kind == "limit" and not c.used_up and not _pause_of(c.id):
        _paused[c.id or ""] = (time.time() + max(exc.wait, 20.0), "limit")
    if exc.kind not in ("size", "refused", "format") and not (exc.kind == "limit" and exc.wait == 0 and _pause_of(c.id) and c.used_up):
        note(c.id, exc.kind, str(exc))


def used_today(db: Session, pid: str) -> int:
    q = select(func.coalesce(func.sum(UsageRecord.input_tokens + UsageRecord.output_tokens), 0)).where(UsageRecord.provider_id == pid, UsageRecord.created_at > now() - timedelta(days=1))
    return int(db.scalar(q) or 0)


def own_rows(db: Session, user_id: str) -> list[AiProvider]:
    rows = db.scalars(select(AiProvider).where(AiProvider.user_id == user_id).order_by(AiProvider.position, AiProvider.created_at))
    return [r for r in rows if allowed(r)]


def usable(db: Session, user_id: str) -> list[AiProvider]:
    """The providers that can receive this person's code, in order."""
    rows = [r for r in own_rows(db, user_id) if r.enabled and r.model]
    return rows[:1] + [r for r in rows[1:] if r.fallback]


def _shared(db: Session, user_id: str) -> Provider | None:
    """The operator's provider, for people without one of their own. Switching one's own off must not send code to another company,
    and neither must a new rule of the server that forbids it: the rows are counted, whether they are allowed or not."""
    return None if db.scalar(select(AiProvider.id).where(AiProvider.user_id == user_id).limit(1)) else get_provider()


def route(db: Session, user: User, repo: Repository, task: str = "answer") -> Route | None:
    """Who answers, when the owner of the repository allowed it at all."""
    if not repo.ai_enabled:
        return None
    if db.scalar(select(Project.owner_id).where(Project.id == repo.project_id)) != user.id:
        p = get_provider()  # the owner agreed to the provider of this server, not to that of everybody who may read the project
        return Route([Candidate(None, lambda: p, p.label)], user.id, repo.id) if p is not None else None
    rows = usable(db, user.id)
    if rows:
        out = []
        for r in rows:
            db.expunge(r)  # it is read again while no transaction is open
            model = r.fast_model if task in QUICK and r.fast_model else r.model
            out.append(Candidate(r.id, lambda r=r, model=model: client_for(r, model), label_of(r, model), bool(r.daily_tokens) and used_today(db, r.id) >= r.daily_tokens))
        return Route(out, user.id, repo.id)
    p = _shared(db, user.id)
    return Route([Candidate(None, lambda: p, p.label)], user.id, repo.id) if p is not None else None


def receivers(db: Session, user_id: str) -> list[str]:
    """Everyone who would see code of a repository for which AI is on."""
    rows = usable(db, user_id)
    if rows:
        return [label_of(r) for r in rows]
    p = _shared(db, user_id)
    return [p.label] if p is not None else []


__all__ = ["Route", "allowed", "client_for", "estimate", "forget", "label_of", "note", "own_rows", "pause_seconds", "receivers", "route", "usable", "used_today"]
