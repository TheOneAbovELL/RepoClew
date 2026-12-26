"""Saying exactly what is not there. Every statement here is about what was looked for, never about more than that."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select

from ..intel.overview import is_secondary
from ..models import File
from ..services.graph import RepoGraph
from .retrieval import GENERIC, _index, qualifiers, subject, terms
from .traverse import Place, places
from .vocabulary import SIMILAR, stem
from .words import FRAME


@dataclass(frozen=True)
class Capability:
    """Something programs commonly do, with the traces it leaves in source when it is there."""

    name: str
    asks: str  # how a question refers to it
    traces: tuple[str, ...]  # words to search the text for; matched with ``pattern``
    pattern: str
    files: str = ""
    looked: str = ""  # what was looked for, in words


CAPABILITIES = (
    Capability("GraphQL", r"\bgraph.?ql\b", ("graphql", "graphene", "strawberry"), r"graphql|graphene|strawberry", r"\.(graphql|gql)$", "a GraphQL library, a schema file or a resolver"),
    Capability("WebSocket connections", r"\bweb.?sockets?\b", ("websocket", "socket.io"), r"websocket|socket\.io", "", "a WebSocket library or handler"),
    Capability("code that sends e-mail", r"\be-?mails?\b.*\b(?:sent|send|sends|sending|deliver\w*|notif\w*)\b|\b(?:send|sends|sent|sending)\b.*\be-?mails?\b", ("smtp", "sendmail", "send_mail", "send_email", "sendemail", "email", "nodemailer", "sendgrid", "mailgun", "MimeMessage", "MailMessage", "mailer"), r"smtp|send_?(?:e_?)?mails?|e_?mail_?(?:send|client|service|sender)|\bmail\.send|nodemailer|sendgrid|mailgun|mimemessage|mailmessage|mailer", "", "an e-mail library, an SMTP connection or a function that sends mail"),
    Capability("push notifications", r"\bpush notifications?\b", ("push_notification", "pushnotification", "firebase", "apns", "webpush"), r"push_?notification|firebase.*messag|\bapns|web.?push", "", "a push service such as FCM, APNs or Web Push"),
    Capability("OAuth", r"\boauth\b|\bsingle sign.?on\b|\bsso\b|\bsaml\b", ("oauth", "openid", "saml"), r"oauth|openid|saml", "", "an OAuth, OpenID or SAML library or handler"),
    Capability("two-factor authentication", r"\b(?:two|2|multi)[- ]?factor\b|\b(?:2|m)fa\b|\btotp\b", ("totp", "two_factor", "twofactor", "2fa", "pyotp", "authenticator"), r"\b(?:totp|two_?factor|2fa|mfa|pyotp|authenticator)\b", "", "one-time codes (TOTP), a two-factor library or a second sign-in step"),
    Capability("a sign-in", r"\blog(?:ged)?[- ]?in\b|\bsign(?:ed)?[- ]?in\b|\blogin\b|\bauthenticat\w*\b", ("login", "sign_in", "signin", "authenticat", "SecurityFilterChain", "check_password", "verify_password"), r"login|sign_?in|authenticat|SecurityFilterChain|(?:check|verify)_password", "", "a login or sign-in function, password handling or a security library"),
    Capability("background jobs", r"\b(?:background|scheduled?|cron|async) (?:jobs?|tasks?|work\w*)\b|\bschedul\w*\b.*\bjobs?\b|\bjob queue\b", ("celery", "cron", "scheduler", "sidekiq", "bullmq", "queue", "worker", "@Scheduled"), r"celery|\bcron|schedul|sidekiq|bull(?:mq)?\b|\bqueue|\bworker|@Scheduled", "", "a scheduler, a job queue or a worker"),
    Capability("a message broker", r"\bkafka\b|\brabbitmq\b|\bmessage (?:broker|queue|bus)\b", ("kafka", "rabbitmq", "amqp", "pika", "nats"), r"kafka|rabbitmq|amqp|\bpika\b|\bnats\b", "", "a Kafka, RabbitMQ or other broker client"),
    Capability("database migrations", r"\bmigrations?\b", ("migration", "alembic", "flyway", "liquibase"), r"migration|alembic|flyway|liquibase", r"(^|/)migrations?/", "a migrations folder or a migration tool"),
    Capability("database access", r"\b(?:database|postgres\w*|mysql|sqlite|mongo\w*|sql)\b", ("sqlalchemy", "psycopg", "sqlite3", "mysql", "mongoose", "knex", "prisma", "gorm", "database/sql", "jdbc", "CREATE TABLE", "datasource", "db.connect"), r"sqlalchemy|psycopg|sqlite3|mysql|mongoose|knex|prisma|gorm|database/sql|jdbc|create table|datasource|\bdb\.connect", r"\.(sql|prisma)$", "a database library, a connection or a table definition"),
    Capability("caching", r"\bcach(?:e[sd]?|ing)\b", ("cache", "redis", "memcache"), r"cache|redis|memcache", "", "a cache, Redis or Memcached"),
    Capability("translations of the interface", r"\btranslat\w*\b.*\b(?:languages?|interface|texts?|messages?|ui|pages?)\b|\b(?:i18n|l10n|internationali[sz]ation|locali[sz]ation)\b", ("i18n", "gettext", "locale", "translat"), r"i18n|gettext|\blocale|translat", r"(^|/)(locales?|i18n|translations?|lang)/", "translation files, a locale setting or an i18n library"),
    Capability("payments", r"\b(?:payments?|billing|charg(?:e|ed|ing))\b", ("payment", "stripe", "paypal", "braintree", "checkout", "billing"), r"payment|stripe|paypal|braintree|billing", "", "a payment provider or billing code"),
    Capability("a React interface", r"\breact\b", ("react",), r"[\"']react(?:-dom)?[\"'/]", r"\.(jsx|tsx)$", "React as a dependency, an import of it or JSX files"),
    Capability("a Vue interface", r"\bvue\b", ("vue",), r"[\"']vue[\"'/]", r"\.vue$", "Vue as a dependency, an import of it or .vue files"),
    Capability("Docker", r"\bdocker\b|\bcontainer image\b", ("docker",), r"docker", r"(^|/)(Dockerfile|docker-compose[\w.\-]*|compose\.ya?ml)$", "a Dockerfile or a Compose file"),
    Capability("rate limiting", r"\brate.?limit\w*\b|\bthrottl\w*\b", ("rate_limit", "ratelimit", "rate-limit", "throttl"), r"rate[_-]?limit|throttl", "", "a rate limiter or throttling"),
)


def capability_of(question: str) -> Capability | None:
    return next((c for c in CAPABILITIES if re.search(c.asks, question, re.I)), None)


@dataclass
class Traces:
    code: list[Place]
    elsewhere: list[Place]  # documentation and tests
    files: list[str]
    complete: bool


def traces(g: RepoGraph, c: Capability) -> Traces:
    """Where a capability shows in the program itself, and where it is only mentioned."""
    found, aside, whole, stop = [], [], True, 0
    for needle in c.traces:
        rows, complete = places(g, needle, c.pattern, 120, case=False)
        whole &= complete
        found += [p for p in rows if not p.test and not p.prose and not _lock(p.path)]
        aside += [p for p in rows if p.test or p.prose]
        stop += 1
        if len({p.path for p in found}) >= 3 or not complete:
            break
    names = []
    if c.files:
        names = [p for p in g.db.scalars(select(File.path).where(File.version_id == g.v.id, File.is_test.is_(False)).order_by(File.path).limit(60_000)) if re.search(c.files, p, re.I)][:20]
    return Traces(found, aside, names, whole)


def beside(path: str) -> bool:
    """Files that carry words without being the program: lock files, change logs, translations, styles."""
    return _lock(path) or bool(re.search(r"\.(?:css|scss|sass|less|svg|xml|json|ya?ml|properties)$", path, re.I))


def _lock(path: str) -> bool:
    return bool(re.search(r"(^|/)(?:mvnw|gradlew)(?:\.\w+)?$|(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|uv\.lock|poetry\.lock|Cargo\.lock|go\.sum|composer\.lock)$|(^|/)(changelog|changes|history|news)[\w.]*$|\.pot?$", path, re.I))


@dataclass
class Gap:
    """A word of the question that the program does not use."""

    word: str
    mentions: list[Place]  # in documentation or tests only
    weight: float


def gaps(g: RepoGraph, question: str, present: bool = False) -> tuple[list[Gap], float]:
    """``present`` says that the capability the question names has traces, so its own word is no gap. Gives (words without any trace in the program, share of the question's subject that they make up)."""
    ix, about = _index(g.v.id), subject(g, question)
    aside = qualifiers(question)
    cap = capability_of(question)
    out: list[Gap] = []
    known = lost = 0.0
    for raw in dict.fromkeys(re.findall(r"[A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*", question)):
        parts = [t for t in terms(raw) if t in about]
        if parts and set(parts) <= FRAME and set(about) - FRAME:
            continue  # "step by step" and "from the route to" ask for a kind of answer; the subject is another word
        if not parts or present and cap is not None and not raw[0].isupper() and any(re.fullmatch(cap.asks, x, re.I) for x in (raw, raw.lower())):
            continue
        joined = len(parts) > 1 or "-" in raw  # GraphQL is one subject, although "graph" alone may occur
        worth = 0.3 if set(parts) <= aside else 1.0
        seen = any(x in ix.postings and w >= 0.7 and _in_program(ix, x) for t in parts for x, w in ix.variants(t).items())
        if not seen and not joined:  # another word for it counts when the program uses several of them
            seen = any(sum(x in ix.postings and _in_program(ix, x, 0.8) for x in SIMILAR.get(t, ())) >= 2 for t in parts)
        if seen and not joined:
            known += worth
            continue
        forms_ = {raw, raw.replace("-", " "), raw.replace("-", "_"), raw.replace("-", "")} if joined else {re.sub(r"i$", "", stem(raw.lower())) if len(raw) > 4 else raw.lower()}
        near: list[Place] = []  # a style sheet says how something looks, not what the program does
        whole = True
        for x in forms_:
            rows, complete = places(g, x, rf"(?<![A-Za-z]){re.escape(x)}" if not joined else "", 60, case=False)
            near += rows
            whole &= complete
        if any(not p.test and not p.prose and not _lock(p.path) and not re.search(r"\.(?:css|scss|sass|less|svg)$", p.path) for p in near) or not whole:  # a search that ran out of time proves nothing
            known += worth
            continue
        lost += worth
        out.append(Gap(raw, near, worth))
    return out, lost / (known + lost) if known + lost else 0.0


def _in_program(ix, t: str, least: float = 0.36) -> bool:  # noqa: ANN001
    ids = ix.postings[t][0]
    return any(ix.prior.get(i, 0) >= least for i in ids[:400])


__all__ = ["CAPABILITIES", "GENERIC", "Capability", "Gap", "Traces", "beside", "capability_of", "gaps", "is_secondary", "traces"]
