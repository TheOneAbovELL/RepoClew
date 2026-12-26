"""Relational schema. See docs/DATABASE_DESIGN.md for the diagram."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_id() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator):
    """Always UTC. SQLite drops time zones, and PostgreSQL answers in the time zone of its connection."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):  # noqa: ANN001
        return value.astimezone(UTC) if value is not None and value.tzinfo is not None else value

    def process_result_value(self, value, dialect):  # noqa: ANN001
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


NOT_ANALYSED = "Not analysed"  # start of File.note for files that must not be parsed again on request
BigPk = BigInteger().with_variant(Integer, "sqlite")


class Base(DeclarativeBase):
    type_annotation_map = {datetime: UTCDateTime, dict: JSON, list: JSON}


def _id() -> Mapped[str]:
    return mapped_column(String(32), primary_key=True, default=new_id)


def _fk(target: str, nullable: bool = False, ondelete: str = "CASCADE", index: bool = True) -> Mapped[str]:
    return mapped_column(ForeignKey(target, ondelete=ondelete), nullable=nullable, index=index)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = _id()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    plan: Mapped[str] = mapped_column(String(20), default="free")
    preferences: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(default=now)
    email_verified_at: Mapped[datetime | None] = mapped_column(nullable=True)


class MailToken(Base):
    """A link that was sent by e-mail. Only its hash is stored, and it works once."""

    __tablename__ = "mail_tokens"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id")
    purpose: Mapped[str] = mapped_column(String(10))  # verify | reset
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    expires_at: Mapped[datetime]


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(default=now)
    last_seen_at: Mapped[datetime] = mapped_column(default=now)
    expires_at: Mapped[datetime]


class GithubCredential(Base):
    __tablename__ = "github_credentials"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    login: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))  # token | oauth
    token_encrypted: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = _id()
    owner_id: Mapped[str] = _fk("users.id")
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(600), default="")
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)
    repositories: Mapped[list[Repository]] = relationship(back_populates="project", passive_deletes=True, order_by="Repository.created_at")


class ProjectMember(Base):
    """Somebody besides the owner who may see a project. The owner has no row here."""

    __tablename__ = "project_members"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(10))  # reader | editor
    created_at: Mapped[datetime] = mapped_column(default=now)


class Invitation(Base):
    """A link that lets one person into a project. Only its hash is stored."""

    __tablename__ = "project_invitations"
    id: Mapped[str] = _id()
    project_id: Mapped[str] = _fk("projects.id")
    role: Mapped[str] = mapped_column(String(10))
    label: Mapped[str] = mapped_column(String(120), default="")  # who it is meant for, in the words of the owner
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    expires_at: Mapped[datetime]


class Reason(Base):
    """Why a piece of code is the way it is, written by a person. It belongs to a name and not to a line, so it stays when lines move."""

    __tablename__ = "reasons"
    __table_args__ = (UniqueConstraint("repository_id", "path", "name"),)
    id: Mapped[str] = _id()
    repository_id: Mapped[str] = _fk("repositories.id")
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author: Mapped[str] = mapped_column(String(120), default="")
    path: Mapped[str] = mapped_column(String(1000))  # empty for the whole repository
    name: Mapped[str] = mapped_column(String(400), default="")  # qualified name of a function or type; empty for a file or folder
    text: Mapped[str] = mapped_column(Text)
    code_hash: Mapped[str] = mapped_column(String(64), default="")  # of the code when the text was written
    updated_at: Mapped[datetime] = mapped_column(default=now)


class RuleSet(Base):
    """Which parts of a repository may rely on which, as its people wrote it down."""

    __tablename__ = "rule_sets"
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), primary_key=True)
    rules: Mapped[list] = mapped_column(default=list)
    author: Mapped[str] = mapped_column(String(120), default="")
    updated_at: Mapped[datetime] = mapped_column(default=now)


class Repository(Base):
    __tablename__ = "repositories"
    id: Mapped[str] = _id()
    project_id: Mapped[str] = _fk("projects.id")
    name: Mapped[str] = mapped_column(String(160))
    source: Mapped[str] = mapped_column(String(10))  # zip | github | local | sample
    source_ref: Mapped[str] = mapped_column(String(300), default="")
    branch: Mapped[str] = mapped_column(String(200), default="")
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    current_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("repository_versions.id", ondelete="SET NULL", use_alter=True, name="fk_repo_current_version"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    last_opened_at: Mapped[datetime | None] = mapped_column(nullable=True)
    project: Mapped[Project] = relationship(back_populates="repositories")


class RepositoryVersion(Base):
    """One immutable snapshot of a repository's contents."""

    __tablename__ = "repository_versions"
    __table_args__ = (UniqueConstraint("repository_id", "number"),)
    id: Mapped[str] = _id()
    repository_id: Mapped[str] = _fk("repositories.id")
    number: Mapped[int]
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued | indexing | readable (files stored, analysis goes on) | ready | failed
    commit_sha: Mapped[str] = mapped_column(String(64), default="")
    branch: Mapped[str] = mapped_column(String(200), default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    engine_version: Mapped[str] = mapped_column(String(20), default="")
    stats: Mapped[dict] = mapped_column(default=dict)
    overview: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(default=now)
    indexed_at: Mapped[datetime | None] = mapped_column(nullable=True)


class File(Base):
    __tablename__ = "files"
    __table_args__ = (UniqueConstraint("version_id", "path"),)
    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    version_id: Mapped[str] = _fk("repository_versions.id", index=False)
    path: Mapped[str] = mapped_column(String(1000))
    language: Mapped[str] = mapped_column(String(30), default="")
    size: Mapped[int]
    lines: Mapped[int] = mapped_column(default=0)
    sha: Mapped[str] = mapped_column(String(64))
    # where the bytes live: a slice of a pack in object storage; empty when not stored
    pack: Mapped[str] = mapped_column(String(200), default="")
    pack_offset: Mapped[int] = mapped_column(BigInteger, default=0)
    pack_length: Mapped[int] = mapped_column(default=0)
    parse_pack: Mapped[str] = mapped_column(String(200), default="")
    parse_offset: Mapped[int] = mapped_column(BigInteger, default=0)
    parse_length: Mapped[int] = mapped_column(default=0)
    parsed: Mapped[bool] = mapped_column(default=False)
    has_errors: Mapped[bool] = mapped_column(default=False)
    is_test: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(String(240), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    importance: Mapped[float] = mapped_column(Float, default=0)

    @property
    def analysable(self) -> bool:
        """False when analysis was stopped for taking too long or crashing: do not analyse this file in the API process either."""
        return not self.note.startswith(NOT_ANALYSED)


class Symbol(Base):
    __tablename__ = "symbols"
    __table_args__ = (Index("ix_symbols_version_name", "version_id", "name"), Index("ix_symbols_file", "file_id", "start_line"))
    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    version_id: Mapped[str] = _fk("repository_versions.id", index=False)
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"))
    parent_id: Mapped[int | None] = mapped_column(BigPk, nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))
    start_line: Mapped[int]
    end_line: Mapped[int]
    name_line: Mapped[int]
    signature: Mapped[str] = mapped_column(Text, default="")
    doc: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_source: Mapped[str] = mapped_column(String(16), default="none")
    exported: Mapped[bool] = mapped_column(default=False)
    params: Mapped[list] = mapped_column(default=list)
    bases: Mapped[list] = mapped_column(default=list)
    meta: Mapped[dict] = mapped_column(default=dict)


class Relationship(Base):
    __tablename__ = "relationships"
    __table_args__ = (Index("ix_rel_version_kind", "version_id", "kind"),)
    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    version_id: Mapped[str] = _fk("repository_versions.id", index=False)
    kind: Mapped[str] = mapped_column(String(12))
    src_file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True)
    dst_file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True)
    src_symbol_id: Mapped[int | None] = mapped_column(ForeignKey("symbols.id", ondelete="CASCADE"), nullable=True, index=True)
    dst_symbol_id: Mapped[int | None] = mapped_column(ForeignKey("symbols.id", ondelete="CASCADE"), nullable=True, index=True)
    line: Mapped[int] = mapped_column(default=0)
    confidence: Mapped[float]
    provenance: Mapped[str] = mapped_column(String(80), default="")
    label: Mapped[str] = mapped_column(String(300), default="")


class Endpoint(Base):
    __tablename__ = "endpoints"
    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    version_id: Mapped[str] = _fk("repository_versions.id")
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(600))
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True)
    line: Mapped[int]
    framework: Mapped[str] = mapped_column(String(40))
    handler: Mapped[str] = mapped_column(String(200), default="")
    symbol_id: Mapped[int | None] = mapped_column(ForeignKey("symbols.id", ondelete="SET NULL"), nullable=True, index=True)
    confidence: Mapped[float] = mapped_column(default=1.0)
    note: Mapped[str] = mapped_column(String(200), default="", server_default="")  # why the address is not certain

    @property
    def doubt(self) -> str:
        """To be said wherever the address is shown. Empty when the source settles it."""
        return "" if self.confidence >= 0.95 else self.note or "the address is not certain"


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_queue", "status", "priority", "created_at"),)
    id: Mapped[str] = _id()
    kind: Mapped[str] = mapped_column(String(20))
    repository_id: Mapped[str] = _fk("repositories.id")
    version_id: Mapped[str | None] = mapped_column(ForeignKey("repository_versions.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id: Mapped[str] = _fk("users.id")
    payload: Mapped[dict] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(10), default="queued")  # queued | running | done | failed
    priority: Mapped[int] = mapped_column(default=5)
    size: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")  # bytes of the archive; small imports do not wait for large ones
    stage: Mapped[str] = mapped_column(String(20), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0)
    message: Mapped[str] = mapped_column(String(300), default="")
    error: Mapped[str] = mapped_column(String(600), default="")
    attempts: Mapped[int] = mapped_column(default=0)
    worker: Mapped[str] = mapped_column(String(80), default="")
    heartbeat_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)


class Explanation(Base):
    """Cached explanations. The key covers source, range, level, context and engine, so a stale hit is impossible."""

    __tablename__ = "explanations"
    __table_args__ = (UniqueConstraint("repository_id", "key"),)
    id: Mapped[str] = _id()
    repository_id: Mapped[str] = _fk("repositories.id")
    key: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(20))
    engine: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict]
    created_at: Mapped[datetime] = mapped_column(default=now)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = _id()
    repository_id: Mapped[str] = _fk("repositories.id")
    user_id: Mapped[str] = _fk("users.id")
    title: Mapped[str] = mapped_column(String(160), default="New conversation")
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now)
    messages: Mapped[list[Message]] = relationship(passive_deletes=True, order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    conversation_id: Mapped[str] = _fk("conversations.id")
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(default=list)
    engine: Mapped[str] = mapped_column(String(80), default="")
    version_id: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(default=now)


class LessonProgress(Base):
    __tablename__ = "lesson_progress"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), primary_key=True)
    lesson: Mapped[str] = mapped_column(String(80), primary_key=True)
    done: Mapped[bool] = mapped_column(default=False)
    answers: Mapped[dict] = mapped_column(default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class Note(Base):
    """A bookmark, with optional text, on a range of lines."""

    __tablename__ = "notes"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id")
    repository_id: Mapped[str] = _fk("repositories.id")
    path: Mapped[str] = mapped_column(String(1000))
    start_line: Mapped[int]
    end_line: Mapped[int]
    snippet: Mapped[str] = mapped_column(String(400), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    shared: Mapped[bool] = mapped_column(Boolean, default=False)  # visible for everybody in the project
    created_at: Mapped[datetime] = mapped_column(default=now)


class Tour(Base):
    """A guided tour that a person wrote. Each stop also keeps what is needed to find its place again in a later version."""

    __tablename__ = "tours"
    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    user_id: Mapped[str] = _fk("users.id")
    repository_id: Mapped[str] = _fk("repositories.id")
    title: Mapped[str] = mapped_column(String(160))
    text: Mapped[str] = mapped_column(Text, default="")
    stops: Mapped[list] = mapped_column(default=list)
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class ReadingPlaces(Base):
    """The last places where a person was in a repository, newest first."""

    __tablename__ = "reading_places"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), primary_key=True)
    places: Mapped[list] = mapped_column(default=list)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("version_id", "kind"),)
    id: Mapped[str] = _id()
    repository_id: Mapped[str] = _fk("repositories.id")
    version_id: Mapped[str] = _fk("repository_versions.id")
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(160))
    content: Mapped[str] = mapped_column(Text)
    engine: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(default=now)


class UsageRecord(Base):
    __tablename__ = "usage_records"
    __table_args__ = (Index("ix_usage_user_time", "user_id", "created_at"),)
    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    user_id: Mapped[str] = _fk("users.id", index=False)
    repository_id: Mapped[str | None] = mapped_column(ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True)
    feature: Mapped[str] = mapped_column(String(30))
    engine: Mapped[str] = mapped_column(String(80))
    provider_id: Mapped[str | None] = mapped_column(ForeignKey("ai_providers.id", ondelete="SET NULL"), nullable=True)
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cached: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=now)


class AiProvider(Base):
    """A model provider that a person set up for their own repositories, with their own key."""

    __tablename__ = "ai_providers"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = _fk("users.id")
    vendor: Mapped[str] = mapped_column(String(20))
    base_url: Mapped[str] = mapped_column(String(300), default="")  # only where the person enters it
    key_encrypted: Mapped[str] = mapped_column(Text, default="")
    key_hint: Mapped[str] = mapped_column(String(8), default="")
    model: Mapped[str] = mapped_column(String(160), default="")
    fast_model: Mapped[str] = mapped_column(String(160), default="")  # for short tasks; empty: the same
    position: Mapped[int] = mapped_column(default=0)
    enabled: Mapped[bool] = mapped_column(default=True)
    fallback: Mapped[bool] = mapped_column(default=False)  # may be used when the one before it fails
    input_tokens: Mapped[int] = mapped_column(default=0)  # most text for one request; 0: what suits the vendor
    daily_tokens: Mapped[int] = mapped_column(default=0)  # 0: no limit of our own
    status: Mapped[str] = mapped_column(String(12), default="")  # ok, or the kind of the last failure
    status_text: Mapped[str] = mapped_column(String(300), default="")
    status_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(40))
    target: Mapped[str] = mapped_column(String(200), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(default=now)


class IdBlock(Base):
    """The next free id of a table. An import takes the ids of all its rows at once, so rows that refer
    to each other are written in one pass, and unchanged rows are copied to a new version by adding a constant."""

    __tablename__ = "id_blocks"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    next: Mapped[int] = mapped_column(BigInteger, default=1)


class RateCounter(Base):
    """Fixed-window counters, shared by every API process."""

    __tablename__ = "rate_counters"
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    window: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    count: Mapped[int] = mapped_column(default=0)
