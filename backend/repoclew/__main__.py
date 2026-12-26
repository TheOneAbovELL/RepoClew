"""Command line: repoclew [serve|api|worker|migrate|reset-password|backup|restore|health|mcp|watch|make-secret].

Without a command it does what a person on their own computer wants: start everything and open the browser."""

from __future__ import annotations

import argparse
import getpass
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

WATCH_HELP = """Import a folder, then watch it and make a new version when files have changed and then stayed the same for a moment.

Left out: what an import always leaves out (dependencies, build output, caches, pictures and other binary files, files with
secrets such as .env and private keys), files over the size limit, links to other places, and what .gitignore files say. Of
.gitignore these forms are understood, in every folder: * ? [abc] and ** in patterns, a / at the start or in the middle to
tie a pattern to its folder, a / at the end for folders only, ! to take something back, # for comments and \\ before a
character that stands for itself. Not read: .git/info/exclude and the settings of your computer. A file that Git tracks
although a pattern matches it is left out as well.

If FOLDER itself is a Git repository, its history is sent too: numbers of changed lines, dates and names of people.
E-mail addresses are replaced before anything is stored. Changes that are not committed are part of the version."""


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    from .db import set_statistics

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    command.upgrade(cfg, "head")
    set_statistics()


def main() -> None:
    from . import __version__

    p = argparse.ArgumentParser(prog="repoclew", description="Understand unfamiliar code. Without a command: start RepoClew on this computer and open it in the browser.")
    p.add_argument("--version", action="version", version=f"RepoClew {__version__}")
    sub = p.add_subparsers(dest="cmd", metavar="command")
    for name, text in (("serve", "Migrate, then run the API and one worker together"), ("api", "Run only the API"), ("worker", "Run only a worker"), ("migrate", "Bring the database up to date")):
        s = sub.add_parser(name, help=text)
        if name in ("serve", "api"):
            s.add_argument("--host", default="127.0.0.1")
            s.add_argument("--port", type=int, default=None, help="8000 when nothing is given; the next free one if a program already uses it" if name == "serve" else "8000 when nothing is given")
            s.add_argument("--reload", action="store_true")
            s.add_argument("--workers", type=int, default=1)
        if name == "serve":
            s.add_argument("--open", action=argparse.BooleanOptionalAction, default=None, help="Open the browser when it is ready")
        if name == "worker":
            s.add_argument("--follow", action="store_true", help=argparse.SUPPRESS)  # stop when standard input closes
    r = sub.add_parser("reset-password", help="Set a new password for an account")
    r.add_argument("email")
    b = sub.add_parser("backup", help="Write the database and all stored files to one archive")
    b.add_argument("file", type=Path, help="Path of the archive, or - for standard output")
    b = sub.add_parser("restore", help="Load an archive into an empty database and storage")
    b.add_argument("file", type=Path, help="Path of the archive, or - for standard input")
    h = sub.add_parser("health", help="Exit with 0 when the API or the worker is healthy (for container health checks)")
    h.add_argument("part", choices=("api", "worker"))
    h.add_argument("--port", type=int, default=8000)
    m = sub.add_parser("mcp", help="Let a coding assistant on this computer ask about chosen repositories (Model Context Protocol)")
    m.add_argument("--account", required=True, help="Email address of the account that owns them")
    m.add_argument("--repository", action="append", required=True, help="Name of a repository to show; can be repeated. What the assistant reads may leave this computer")
    w = sub.add_parser("watch", help="Import a folder and keep its repository up to date while files change", description=WATCH_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    w.add_argument("folder", type=Path, help="The folder of one project")
    w.add_argument("--account", required=True, help="Email address of the account that gets the repository")
    w.add_argument("--repository", default="", help="Name or id of the repository; without it, the name of the folder. It is made when it does not exist")
    w.add_argument("--once", action="store_true", help="Import the folder once and stop. If no server is running, the import runs in this process")
    k = sub.add_parser("make-secret", help="Write a new random secret to each file that does not exist yet (for containers)")
    k.add_argument("file", nargs="+", type=Path)
    a = p.parse_args(sys.argv[1:] or ["serve"])
    if a.cmd not in ("health", "make-secret"):
        from .config import get_settings

        os.environ["REPOCLEW_LANGUAGE"] = get_settings().language  # before the lessons are loaded, here and in the processes that are started
    if a.cmd is None:
        p.error("choose a command")
    if a.cmd == "migrate":
        migrate()
    elif a.cmd == "worker":
        stop = threading.Event()
        if a.follow:
            threading.Thread(target=_follow, args=(stop,), daemon=True).start()
        from .worker import run

        run(stop)
    elif a.cmd == "reset-password":
        _reset(a.email)
    elif a.cmd in ("backup", "restore"):
        from . import backup

        try:
            print(backup.piped(a.cmd) if str(a.file) == "-" else backup.create(a.file) if a.cmd == "backup" else backup.restore(a.file), file=sys.stderr)
        except backup.BackupError as exc:
            sys.exit(str(exc))
    elif a.cmd == "mcp":
        from .mcp import main as assistant

        assistant(a.account, a.repository)
    elif a.cmd == "watch":
        from .watch import main as watch

        sys.exit(watch(a.folder, a.account, a.repository, a.once))
    elif a.cmd == "make-secret":
        from .config import kept_secret

        for file in a.file:
            kept_secret(file)
            file.chmod(0o644)  # another container with another user reads it; the volume is the boundary
    elif a.cmd == "health":
        sys.exit(0 if _healthy(a.part, a.port) else 1)
    else:
        _serve(a)


def synchronised_folder(cfg) -> str:  # noqa: ANN001
    """A warning when a live SQLite database lies in a folder that another program copies while it is in use."""
    service = next((x for part in cfg.data_dir.resolve().parts for x in ("OneDrive", "Dropbox", "Google Drive", "iCloudDrive") if part.lower().startswith(x.lower())), "")
    if not service or not cfg.database_url.startswith("sqlite"):
        return ""
    return f"Warning: the data folder {cfg.data_dir} is synchronised by {service}, which can damage a database in use. Set REPOCLEW_DATA_DIR to a folder outside it."


def _free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as s:
        if sys.platform != "win32":  # there it would allow a second program on the same port
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def _port(a: argparse.Namespace) -> int:
    """The port that was asked for, or the first free one from 8000 on when nobody asked."""
    if a.port:
        if not _free(a.host, a.port):
            sys.exit(f"Port {a.port} is used by another program. Choose another one with --port.")
        return a.port
    port = next((n for n in range(8000, 8020 if a.cmd == "serve" else 8001) if _free(a.host, n)), 0)
    return port or sys.exit("Port 8000 is used by another program. Choose another one with --port.")


def _open_when_ready(url: str, port: int, stop: threading.Event) -> None:
    import webbrowser

    while not stop.wait(0.5):
        if _healthy("api", port):
            print(f"\nRepoClew is ready: {url}\nKeep this window open. Ctrl+C stops it.\n", file=sys.stderr)
            webbrowser.open(url)
            return


def _serve(a: argparse.Namespace) -> None:
    import uvicorn

    from .config import IN_SOURCE, get_settings

    port = _port(a)
    if a.cmd == "serve" and "REPOCLEW_PUBLIC_URL" not in os.environ and "public_url" not in get_settings().model_fields_set and port != 8000:
        os.environ["REPOCLEW_PUBLIC_URL"] = f"http://localhost:{port}"
        get_settings.cache_clear()
    # uvicorn believes X-Forwarded-For from this machine unless told otherwise.
    proxy = {"proxy_headers": True, "forwarded_allow_ips": "*"} if get_settings().trust_proxy else {"proxy_headers": False}
    stop = threading.Event()
    keeper = None
    if warning := synchronised_folder(get_settings()):
        print(warning, file=sys.stderr)
    if a.cmd == "serve":
        migrate()
        keeper = threading.Thread(target=_keep_worker, args=(stop,))
        keeper.start()
        if a.open or a.open is None and not IN_SOURCE and sys.stderr.isatty():
            threading.Thread(target=_open_when_ready, args=(f"http://localhost:{port}", port, stop), daemon=True).start()
    try:
        uvicorn.run("repoclew.main:create_app", factory=True, host=a.host, port=port, reload=a.reload, workers=a.workers, access_log=False, server_header=False, **proxy)
    finally:
        stop.set()
        if keeper:
            keeper.join()


def _follow(stop: threading.Event) -> None:
    """Standard input is a pipe from "serve". It closes when that process ends, however it ends."""
    if sys.platform == "win32":
        # Never block in a read here: Windows then blocks every child process that inherits
        # this pipe while it starts, because it queues all operations on the same handle.
        import _winapi
        import msvcrt

        pipe = msvcrt.get_osfhandle(0)
        try:
            while True:
                _winapi.PeekNamedPipe(pipe, 0)
                time.sleep(0.5)
        except OSError:
            pass
    else:
        while os.read(0, 1024):
            pass
    stop.set()


def _keep_worker(stop: threading.Event, command: tuple[str, ...] = ("-m", "repoclew", "worker", "--follow"), pause: float = 3) -> None:
    """Run the worker next to the API and start it again if it ever ends."""
    while not stop.is_set():
        child = subprocess.Popen([sys.executable, *command], stdin=subprocess.PIPE)
        while child.poll() is None and not stop.wait(0.5):
            pass
        if child.poll() is None:
            child.stdin.close()  # asks it to give a running import back to the queue and stop
            try:
                child.wait(15)
            except subprocess.TimeoutExpired:
                child.kill()
        else:
            print("The worker ended and is being started again", file=sys.stderr)
            stop.wait(pause)


def _healthy(part: str, port: int) -> bool:
    if part == "worker":
        from .logs import heartbeat_file

        f = heartbeat_file()
        return f.exists() and time.time() - f.stat().st_mtime < 60
    from urllib.request import urlopen

    try:
        with urlopen(f"http://127.0.0.1:{port}/readyz", timeout=5) as r:
            return r.status == 200
    except OSError:
        return False


def _reset(email: str) -> None:
    from sqlalchemy import delete, select

    from .api.schemas import _password
    from .db import session_scope
    from .models import AuthSession, User
    from .security import audit, hash_password

    with session_scope() as db:
        user_id = db.scalar(select(User.id).where(User.email == email.strip().lower()))
    if user_id is None:
        sys.exit("No account has that email.")
    pw = getpass.getpass("New password: ")
    try:
        _password(pw)
    except ValueError as exc:
        sys.exit(str(exc))
    if len(pw) > 200:
        sys.exit("Use at most 200 characters.")
    if getpass.getpass("The same password again: ") != pw:
        sys.exit("The two passwords are different. Nothing was changed.")
    hashed = hash_password(pw)
    with session_scope() as db:
        db.get(User, user_id).password_hash = hashed
        db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
        audit(db, "password_reset", None, user_id)
    print("Password changed. All sessions were signed out.")


if __name__ == "__main__":
    main()
