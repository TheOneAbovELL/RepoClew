"""New passwords and confirmed addresses by e-mail. The mail server is a small one of our own on this machine: nothing leaves it."""

from __future__ import annotations

import base64
import email
import re
import socketserver
import threading
import time
from datetime import timedelta
from email import policy

import pytest


class _Session(socketserver.StreamRequestHandler):
    """Enough of SMTP for smtplib: one message for each connection."""

    def handle(self) -> None:
        say = lambda line: self.wfile.write(line.encode() + b"\r\n")  # noqa: E731
        say("220 stand-in")
        to, signed = [], ""
        while line := self.rfile.readline().decode().strip():
            word = line.upper()
            if word.startswith("EHLO"):
                self.wfile.write(b"250-stand-in\r\n250 AUTH PLAIN\r\n")
            elif word.startswith("AUTH PLAIN"):
                signed = base64.b64decode(line.split()[2]).decode()
                say("235 ok")
            elif word.startswith("RCPT"):
                to.append(re.search(r"<(.*)>", line)[1])
                say("250 ok")
            elif word == "DATA":
                say("354 go on")
                data = b""
                while (part := self.rfile.readline()) != b".\r\n":
                    data += part
                self.server.got.append({"to": to, "signed": signed, "message": email.message_from_bytes(data, policy=policy.default)})
                say("250 ok")
            elif word == "QUIT":
                say("221 bye")
                return
            else:
                say("250 ok")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True


@pytest.fixture
def post(app, monkeypatch):
    """The messages that have arrived. Settings point at the stand-in."""
    from repoclew.config import get_settings

    server = _Server(("127.0.0.1", 0), _Session)
    server.got = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name, value in {"smtp_host": "127.0.0.1", "smtp_port": server.server_address[1], "smtp_security": "none", "smtp_user": "mailer", "smtp_password": "not-a-real-one", "smtp_from": "RepoClew <no-reply@example.com>", "public_url": "http://code.example"}.items():
        monkeypatch.setattr(get_settings(), name, value)
    yield server.got
    server.shutdown()
    server.server_close()


def link(message: dict, page: str) -> str:
    return re.search(rf"http://code\.example/{page}/#([\w-]+)", message["message"].get_content())[1]


def new(new_client, name: str, password: str = "correct horse battery"):
    c = new_client()
    r = c.post("/api/auth/register", json={"email": f"{name}@example.com", "password": password, "name": name})
    return c, r


def test_a_new_password_by_mail(new_client, post):
    person, _ = new(new_client, "forgetful")
    other = new_client()
    assert person.get("/api/me").status_code == 200
    post.clear()
    assert other.post("/api/auth/forgot", json={"email": " Forgetful@Example.com "}, headers={"Host": "evil.example"}).json() == {"sent": True}
    (m,) = post
    assert m["to"] == ["forgetful@example.com"] and m["signed"] == "\0mailer\0not-a-real-one" and "evil.example" not in m["message"].as_string()
    token = link(m, "reset")
    assert other.post("/api/auth/reset", json={"token": token, "password": "short"}).status_code == 422
    assert other.post("/api/auth/reset", json={"token": token, "password": "a brand new password"}).status_code == 204
    assert person.get("/api/me").status_code == 401, "whoever was signed in is signed out"
    assert other.post("/api/auth/login", json={"email": "forgetful@example.com", "password": "correct horse battery"}).status_code == 401
    assert other.post("/api/auth/login", json={"email": "forgetful@example.com", "password": "a brand new password"}).json()["email_verified"] is True
    assert other.post("/api/auth/reset", json={"token": token, "password": "yet another password"}).status_code == 400, "a link works once"


def test_nobody_learns_who_has_an_account(new_client, post):
    new(new_client, "known-person")
    post.clear()
    c = new_client()
    a, b = (c.post("/api/auth/forgot", json={"email": e}) for e in ("known-person@example.com", "nobody-at-all@example.com"))
    assert (a.status_code, a.json()) == (b.status_code, b.json()) == (202, {"sent": True})
    assert [m["to"] for m in post] == [["known-person@example.com"]]


def test_links_end_and_the_newest_counts(new_client, post):
    from sqlalchemy import update

    from repoclew.db import session_scope
    from repoclew.models import MailToken, now

    new(new_client, "twice")
    post.clear()
    c = new_client()
    for _ in range(2):
        c.post("/api/auth/forgot", json={"email": "twice@example.com"})
    first, second = (link(m, "reset") for m in post)
    assert c.post("/api/auth/reset", json={"token": first, "password": "a brand new password"}).status_code == 400
    with session_scope() as db:
        db.execute(update(MailToken).values(expires_at=now() - timedelta(seconds=1)))
    assert c.post("/api/auth/reset", json={"token": second, "password": "a brand new password"}).status_code == 400
    with session_scope() as db:
        assert not db.query(MailToken).filter(MailToken.token_hash.in_([first, second])).count()


def test_one_kind_of_link_does_not_open_the_other_door(new_client, post):
    c, _ = new(new_client, "doors")
    verify = link(post[-1], "verify")
    assert c.post("/api/auth/reset", json={"token": verify, "password": "a brand new password"}).status_code == 400
    assert c.post("/api/auth/verify", json={"token": verify}).status_code == 204 and c.get("/api/me").json()["email_verified"] is True
    assert c.post("/api/auth/verify", json={"token": verify}).status_code == 400


def test_a_mailbox_is_not_flooded(new_client, post):
    new(new_client, "flooded")
    post.clear()
    c = new_client()
    codes = [c.post("/api/auth/forgot", json={"email": "flooded@example.com"}).status_code for _ in range(6)]
    assert codes == [202] * 6 and len(post) == 3


def test_unconfirmed_addresses_stay_outside_when_the_operator_asks_for_it(new_client, post, monkeypatch):
    from repoclew.config import get_settings

    monkeypatch.setattr(get_settings(), "require_verified_email", True)
    c, r = new(new_client, "careful")
    assert (r.status_code, r.json()) == (201, {"confirm": True}) and "set-cookie" not in r.headers
    _, again = new(new_client, "careful", "somebody else entirely")
    assert (again.status_code, again.json()) == (201, {"confirm": True}), "the same answer as for a new address"
    assert [m["message"]["Subject"] for m in post] == ["Confirm your address for RepoClew", "You already have an account at RepoClew"]
    creds = {"email": "careful@example.com", "password": "correct horse battery"}
    assert c.post("/api/auth/login", json=creds).status_code == 403 and c.get("/api/me").status_code == 401
    assert c.post("/api/auth/login", json=creds | {"password": "wrong wrong wrong"}).status_code == 401
    assert c.post("/api/auth/verify", json={"token": link(post[-1], "verify")}).status_code == 204
    assert c.post("/api/auth/login", json=creds).status_code == 200


def test_without_a_mail_server_nothing_is_offered(new_client):
    c, r = new(new_client, "plain")
    assert r.status_code == 201 and c.get("/api/config").json()["mail"] is False
    assert c.post("/api/auth/forgot", json={"email": "plain@example.com"}).status_code == 404
    assert c.post("/api/me/verification").status_code == 404


def test_a_dead_mail_server_harms_nobody(new_client, post, monkeypatch, caplog):
    from repoclew.config import get_settings

    monkeypatch.setattr(get_settings(), "smtp_port", 9)
    started = time.time()
    c, r = new(new_client, "patient")
    assert r.status_code == 201 and c.get("/api/me").status_code == 200 and time.time() - started < 15
    assert "could not be sent" in caplog.text and "patient@example.com" not in "".join(x.getMessage() for x in caplog.records if x.name == "repoclew.mail")


def test_the_operator_cannot_lock_everybody_out(monkeypatch, tmp_path):
    from repoclew.config import Settings

    monkeypatch.setenv("REPOCLEW_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("REPOCLEW_REQUIRE_VERIFIED_EMAIL", "true")
    with pytest.raises(ValueError, match="REPOCLEW_SMTP_HOST"):
        Settings()
