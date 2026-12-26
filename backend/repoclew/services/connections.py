"""How repositories of one project fit together, worked out from their summaries.

Pure functions: ``connect`` gets what ``offers`` found in each repository and returns links, places without a partner and
what cannot be known. Every lookup goes through an index by the shape of an address or by an exact name.

A link is ``verified`` when both ends are proven and only one partner fits, ``strong`` when one end is worked out, and
``possible`` when something fits but others could too. A name that merely looks alike makes no link.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
from collections import defaultdict
from dataclasses import dataclass, field

from . import offers_text as T

MAX_LINKS = 5000
MAX_ANSWERS = 5  # repositories named for one request when several fit
MAX_UNMATCHED = 300
ORDER = {"verified": 0, "strong": 1, "possible": 2}
_NEUTRAL = re.compile(r"^(?:api|rest|v\d+(?:\.\d+)?|internal|public)$", re.I)
GENERAL = set("health healthz healthcheck healthy ping status ready readyz readiness live livez liveness login logout signin signout signup register auth token refresh me version info metrics docs openapi.json swagger graphql favicon.ico robots.txt "
              "sitemap.xml search home index test tests hello callback webhook webhooks upload uploads config settings static assets public about error errors".split())
GENERAL_EVENTS = set("message messages event events job jobs task tasks default queue queues topic topics notification notifications update updates updated created deleted create delete change changes changed test tests hello status email emails mail log logs data result results request response "
                     "input output main high low error errors progress user users done complete completed process send notify".split())
GENERAL_HOSTS = set("app api web backend frontend server service services proxy gateway nginx client main worker db database postgres mysql redis cache mongo rabbitmq kafka node python".split())
GENERAL_PACKAGES = set("app web api backend frontend server client service worker shared common utils util core lib library main root project monorepo workspace example examples demo test tests my-app myapp website site docs package module".split())
GENERAL_DATABASES = set("app db database data test tests testdb test_db dev development prod production main default postgres mysql mongo mongodb root mydb my_db mydatabase admin local public user users".split())
COMMON_TABLES = set("user_roles user_role role_permissions user_permissions order_items order_item order_lines cart_items line_items api_keys api_key audit_log audit_logs access_tokens refresh_tokens password_resets password_reset_tokens failed_jobs job_batches schema_migrations alembic_version "
                    "flyway_schema_history ar_internal_metadata user_sessions user_profiles user_settings blog_posts post_tags product_categories knex_migrations knex_migrations_lock personal_access_tokens cache_locks auth_user auth_group auth_permission".split())
_SHARED_SPACE = re.compile(r"^(?:google|grpc|envoy|validate|buf|opentelemetry|gogoproto|k8s)(?:\.|$)")
_COPY = re.compile(r"(^|/)(third_?party|vendor|external|generated|gen|clients?|copied)(/|$)", re.I)


@dataclass
class Repo:
    """One repository with its summary."""

    id: str
    name: str
    offer: dict
    slug: str = ""  # owner/name on GitHub, when it was imported from there
    given: dict[str, list[tuple[dict, dict, int]]] = field(default_factory=lambda: defaultdict(list))  # setting -> (address, service, line) from Compose files anywhere
    databases: list[dict] = field(default_factory=list)

    @property
    def slugs(self) -> set[str]:
        return {self.slug.lower(), *self.offer["slugs"]} - {""}


@dataclass
class Goal:
    """Where an address leads. ``how``: sure, named, port, maybe; or outside, other, unknown when it leads to no repository here."""

    how: str
    repo: Repo | None = None
    note: str = ""


def place(x: dict, line: str = "line") -> dict:
    return {"path": x["path"], "line": x.get(line) or 1, "id": x.get("id")}


def steps(route: str) -> list[str]:
    return [s for s in route.strip("/").split("/") if s]


def _open(step: str) -> bool:
    return "{" in step


def general(route: str) -> bool:
    """Whether many programs have this address: ``/health``, ``/api/login``, ``/users``."""
    words = [s.lower() for s in steps(route) if not _open(s) and not _NEUTRAL.match(s)]
    return not words or len(words) == 1 and words[0] in GENERAL


@dataclass
class Fit:
    repo: Repo
    endpoint: dict
    exact: bool
    literal: int  # words that are equal
    guessed: bool  # an unknown part of the request stands where the route has a word


class Routes:
    """Every address that is answered, found by one of its words and how far that word is from the end."""

    def __init__(self, repos: list[Repo]):
        self.rows: list[tuple[Repo, dict, list[str]]] = []
        self.by: dict[tuple[int, str], list[int]] = defaultdict(list)
        for r in repos:
            for e in r.offer["endpoints"]:
                if e["page"]:
                    continue
                parts = steps(e["route"])
                n = len(self.rows)
                self.rows.append((r, e, parts))
                for i, s in enumerate(reversed(parts)):
                    if not _open(s):
                        self.by[(i, s.lower())].append(n)
                if not parts:
                    self.by[(0, "")].append(n)

    def fits(self, method: str, route: str, only: Repo | None = None, but: Repo | None = None, loose: bool = False) -> dict[str, Fit]:
        """The best route of each repository. ``loose`` also accepts that one side has a prefix which the other does not show."""
        want = steps(route)
        words = [(i, s.lower()) for i, s in enumerate(reversed(want)) if not _open(s)]
        telling = [w for w in words if not _NEUTRAL.match(w[1])] or words or ([(0, "")] if not want else [])
        found: dict[str, Fit] = {}
        near = min((self.by.get(w, []) for w in telling), key=len, default=[]) if not loose and len(telling) < 2 else sorted({n for w in telling for n in self.by.get(w, [])})
        for n in near:
            r, e, parts = self.rows[n]
            if e["method"] not in (method, "ANY", "ALL") or only is not None and r is not only or r is but:
                continue
            exact = len(parts) == len(want)
            if not exact and (not loose or abs(len(parts) - len(want)) > 3):
                continue
            literal, guessed, ok = 0, False, True
            for a, b in zip(reversed(want), reversed(parts), strict=False):
                if a == b and not _open(a) or e["nocase"] and a.lower() == b.lower():
                    literal += not _NEUTRAL.match(a) or 0
                elif _open(b):
                    continue
                elif _open(a):
                    guessed = True
                else:
                    ok = False
                    break
            if not ok or want and not literal and any(not _open(s) for s in want) and any(not _open(s) for s in parts) and not all(_NEUTRAL.match(s) for s in want if not _open(s)):
                continue
            fit = Fit(r, e, exact, literal, guessed)
            old = found.get(r.id)
            if old is None or _better(fit, method) > _better(old, method):
                found[r.id] = fit
        return found


def _better(f: Fit, method: str) -> tuple:
    return f.exact, not f.guessed, f.literal, f.endpoint["method"] == method, f.endpoint["confidence"]


class Connector:
    def __init__(self, repos: list[Repo]):
        self.repos = repos
        self.links: list[dict] = []
        self.unmatched: list[dict] = []
        self.limits: list[str] = []
        self.missed = self.outside = 0
        self.truncated = False
        self.names: dict[str, list[Repo]] = defaultdict(list)
        self.by_slug: dict[str, list[Repo]] = defaultdict(list)
        for r in repos:
            self.names[r.name.lower()].append(r)
            for s in r.slugs:
                self.by_slug[s].append(r)
            r.databases = [d for d in r.offer["databases"] if "of" not in d]
            r.given.clear()
        self.routes = Routes(repos)
        self.services = self._services()
        self.ports: dict[int, set[str]] = defaultdict(set)
        for r in repos:
            for p in r.offer["ports"]:
                self.ports[p].add(r.id)
        for s in self.services:
            if s["to"] is not None and s["how"] in ("sure", "named"):
                for p in s["ports"]:
                    self.ports[p].add(s["to"].id)
        self.by_id = {r.id: r for r in repos}

    # -- writing down ------------------------------------------------------------
    def link(self, a: Repo, b: Repo, kind: str, title: str, level: str, why: str, source: dict, target: dict, both: bool = False, **more: object) -> None:
        if a is b:
            return
        if len(self.links) >= MAX_LINKS:
            self.truncated = True
            return
        self.links.append({"from": a.id, "to": b.id, "kind": kind, "title": title[:300], "level": level, "why": why, "source": source, "target": target, "both": both} | more)

    def alone(self, r: Repo, kind: str, text: str, at: dict, why: str) -> None:
        if len(self.unmatched) >= MAX_UNMATCHED:
            self.missed += 1
        else:
            self.unmatched.append({"repository": r.id, "kind": kind, "text": text[:300], "path": at["path"], "line": at.get("line") or 1, "why": why})

    @staticmethod
    def front(r: Repo) -> dict:
        return {"path": r.offer["front"], "line": 1, "id": None}

    # -- containers and hosts -----------------------------------------------------------
    def _services(self) -> list[dict]:
        """Every service of a Compose file or Kubernetes manifest with the repository that it runs, when that is known."""
        makers: dict[str, set[str]] = defaultdict(set)
        for r in self.repos:
            for n in r.offer["images"]:
                makers[n].add(r.id)
            for s in r.offer["services"]:
                if s.get("inside") and s["image"] and (n := T.image_name(s["image"])):
                    makers[n].add(r.id)
        ids = {r.id: r for r in self.repos}
        out = []
        for r in self.repos:
            for s in r.offer["services"]:
                to, how, why, line = None, "", "", s["line"]
                image = T.image_name(s["image"]) if s["image"] else ""
                if s.get("inside"):
                    to, how = r, "sure"
                elif s.get("slug"):
                    to, how, why, line = self._one(self.by_slug.get(s["slug"], [])), "sure", "It is built from the address of this repository.", s["build_line"]
                elif s.get("folder", "").startswith("../"):
                    folder = re.sub(r"^(?:\.\./)+", "", s["folder"]).split("/")[0]
                    to, how, why, line = self._one(self.names.get(folder.lower(), [])), "named", f"It is built from the folder {s['build']} beside this repository, which has the name of that repository.", s["build_line"]
                elif image and len(makers.get(image, ())) == 1:
                    to, how, why, line = ids[next(iter(makers[image]))], "sure", f"It runs the image {image}, which that repository builds.", s["image_line"]
                elif image and image in self.by_slug:
                    to, how, why, line = self._one(self.by_slug[image]), "sure", f"It runs the image {image}, which has the owner and name of that repository.", s["image_line"]
                elif "/" in image and (same := self._one(self.names.get(image.split("/")[-1], []))) is not None:
                    to, how, why, line = same, "maybe", f"It runs an image called {image}. Only the name fits; nothing here shows that this repository builds it.", s["image_line"]
                if to is None and s.get("folder", "").startswith("../"):
                    self.alone(r, "service", s["name"], {"path": s["path"], "line": s["build_line"]}, f"It is built from {s['build']}, and no repository here has the name of that folder.")
                row = {"host": s["name"].lower(), "in": r, "to": to, "how": how if to else "", "path": s["path"], "line": line, "ports": s["ports"], "kind": s["how"], "why": why}
                out.append(row)
                if to is not None and how != "maybe":
                    for name, url, at in s.get("gives", ()):
                        to.given[name].append((url, row, at))
                    if to is not r:
                        to.databases += [d for d in r.offer["databases"] if d.get("of") == s["name"] and d["path"] == s["path"]]
                    else:
                        r.databases += [d for d in r.offer["databases"] if d.get("of") == s["name"] and d["path"] == s["path"]]
        return out

    @staticmethod
    def _one(found: list[Repo]) -> Repo | None:
        return found[0] if len(found) == 1 else None

    def goal(self, a: Repo, url: dict) -> Goal:
        """Which repository answers at an address, as seen from ``a``."""
        host, port = url["host"], url["port"]
        if host in T.LOCAL:
            at = self.ports.get(port, set())
            if port in (0, 80, 443) or len(at) != 1:
                return Goal("unknown", note=f"port {port} on the same computer" + (", which several repositories use" if len(at) > 1 else ""))
            to = self.by_id[next(iter(at))]
            return Goal("port", to, f"{to.name} is the only repository here that uses port {port}.")
        short = host.split(".")[0] if ".svc" in host or host.endswith((".local", ".internal")) and host.count(".") == 1 else host
        near = [s for s in self.services if s["host"] == short]
        if not near:
            return Goal("outside" if "." in short else "unknown", note=host)
        files = {(s["in"].id, s["path"]) for s in self.services if s["to"] is a}
        groups = ([s for s in near if (s["in"].id, s["path"]) in files], [s for s in near if s["in"] is a], near)
        i, group = next((i, g) for i, g in enumerate(groups) if g)
        to = {s["to"].id for s in group if s["to"]}
        if not to:
            return Goal("other", note=host)
        s = min((s for s in group if s["to"]), key=lambda s: ("sure", "named", "maybe").index(s["how"]))
        where = f"{s['kind']} calls {s['to'].name} {short} in {s['path']}, line {s['line']}{'' if s['in'] is s['to'] else ' of ' + s['in'].name}."
        if len(to) > 1 or i == 2 and short in GENERAL_HOSTS:
            return Goal("maybe", s["to"], where + (" Other files give this name to something else." if len(to) > 1 else " The name is so general that it can mean another program."))
        return Goal(s["how"], s["to"], where)

    def address_of(self, a: Repo, base: dict) -> tuple[Goal, str, str]:
        """(where a variable leads, the path that it adds, how that is known)."""
        env, tried = base.get("env") or "", []
        for url, s, line in a.given.get(env, ()):
            g = self.goal(a, url)
            tried.append((g, url["path"], f"{env} is set in {s['path']}, line {line}{'' if s['in'] is a else ' of ' + s['in'].name}. "))
        for x in a.offer["settings"] if env else ():
            if x["name"] == env and x["url"] and x["how"] == "file":
                tried.append((self.goal(a, x["url"]), x["url"]["path"], f"{env} is set in {x['path']}, line {x['line']}. "))
        if base.get("url"):
            tried.append((self.goal(a, base["url"]), base["url"]["path"], f"The default of {env} says so. " if env else ""))
        return min(tried, key=lambda t: ("sure", "named", "port", "maybe", "other", "outside", "unknown").index(t[0].how), default=(Goal("unknown", note=env or "a value that is not written here"), "", ""))

    # -- requests -----------------------------------------------------------------------
    def requests(self) -> None:
        for a in self.repos:
            for q in a.offer["requests"]:
                self._request(a, q)
            for p in a.offer["proxies"]:
                self._passes_on(a, p)

    def _where(self, a: Repo, q: dict) -> tuple[Goal | None, str, str]:
        if q.get("url"):
            return self.goal(a, q["url"]), q["url"]["path"], ""
        if q.get("base"):
            return self.address_of(a, q["base"])
        return (Goal("unknown", note="an address that is not written here"), "", "") if q.get("unknown") else (None, "", "")

    def _request(self, a: Repo, q: dict) -> None:
        goal, prefix, how = self._where(a, q)
        route = "/" + "/".join([*steps(prefix), *steps(q["route"])])
        title = f"{q['method']} {route}"
        if goal is not None and goal.how in ("other", "outside"):
            self.outside += not q["own"]
            return
        settled = goal is not None and goal.how in ("sure", "named", "port")
        if settled and goal.repo is a or q["own"] and not settled:
            return
        if settled and (goal.how != "port" or goal.repo.id in self.routes.fits(q["method"], route, only=goal.repo) or self._matching(goal.repo, route)):
            self._settled(a, q, goal, route, title, how)
            return
        if settled:  # the port alone does not say which program is meant when that one has no such address
            goal = Goal("unknown", note=f"port {(q.get('url') or q['base']['url'] or {}).get('port', '')} on the same computer")
        if goal is None or goal.how == "unknown":
            for p in self._matching(a, route):
                if self._through(a, q, a, p, route, title):
                    return
        hidden = goal is not None and goal.how == "unknown" and not prefix
        fits = self.routes.fits(q["method"], route, but=a)
        gates = [(g, p) for g in self.repos if g is not a for p in self._matching(g, route)[:1] if p["prefix"]] if steps(route) else []
        behind = {to.repo.id for g, p in gates if (to := self._target(g, p)).repo is not None and to.how != "maybe"}
        direct = {i: f for i, f in fits.items() if i not in behind}
        if len(gates) == 1 and not direct and self._through(a, q, *gates[0], route, title, sure=False):
            return
        if not fits and (hidden or goal is None):
            fits = self.routes.fits(q["method"], route, but=a, loose=True) if hidden else {i: f for i, f in self.routes.fits(q["method"], route, but=a, loose=True).items() if f.endpoint["doubt"]}
        if goal is not None and goal.how == "maybe":
            fits = {i: f for i, f in fits.items() if goal.repo.id == i} or fits
        if not fits:
            why = f"It goes to {goal.note}. " if goal is not None and goal.note and goal.how == "unknown" else ""
            self.alone(a, "api", title, q, why + "No repository here has an address that fits.")
            return
        ranked = sorted(fits.values(), key=lambda f: (*(-int(x) for x in _better(f, q["method"])[:3]), f.repo.name))
        for f in ranked[:MAX_ANSWERS]:
            level, why = self._judge(q, route, f, len(fits), goal)
            self.link(a, f.repo, "api", title, level, why, place(q), place(f.endpoint))

    @staticmethod
    def _judge(q: dict, route: str, f: Fit, answers: int, goal: Goal | None) -> tuple[str, str]:
        """How sure it is that a route answers a request whose server is not named."""
        e = f.endpoint
        said = "Method and address fit." if f.exact else "The end of the address fits. What stands before it is not known."
        if answers > 1:
            return "possible", f"{said} {answers} repositories here answer this address, and nothing settles which of them is meant."
        if general(route) or general(e["route"]):
            return "possible", f"{said} The address is so general that another program can be meant."
        if goal is not None and goal.how == "maybe":
            return "possible", f"{said} {goal.note}"
        if not f.exact:
            return ("strong" if f.literal > 1 else "possible"), f"{said} No other repository here fits."
        words = sum(not _open(s) for s in steps(route))
        notes = ["No other repository here answers it."]
        if goal is not None:
            notes.append(f"The server itself is not known: it is {goal.note}.")
        if f.guessed:
            notes.append("A part of the request is only known while the program runs.")
        if e["doubt"]:
            notes.append(f"The address of the route is not certain: {e['doubt']}.")
        sure = goal is None and not f.guessed and not e["doubt"] and e["confidence"] >= 0.95 and words > 1
        if goal is None and words < 2:
            notes.append("It is one word only, so the link is not proven.")
        return "verified" if sure else "strong", " ".join([said, *notes])

    def _settled(self, a: Repo, q: dict, goal: Goal, route: str, title: str, how: str) -> None:
        to = goal.repo
        fit = self.routes.fits(q["method"], route, only=to).get(to.id)
        if fit is None or fit.guessed:
            for p in self._matching(to, route):
                if self._through(a, q, to, p, route, title):
                    return
        loose = fit or self.routes.fits(q["method"], route, only=to, loose=True).get(to.id)
        if loose is None:
            self.alone(a, "api", title, q, f"It goes to {to.name}, where no such address was found. {how}{goal.note}")
            return
        e = loose.endpoint
        others = [] if goal.how != "port" else [i for i in self.routes.fits(q["method"], route, but=a) if i != to.id]
        sure = loose.exact and not loose.guessed and not e["doubt"] and e["confidence"] >= 0.95 and goal.how in ("sure", "port") and not others
        said = "Method and address fit." if loose.exact else "The end of the address fits, not its beginning."
        level = "verified" if sure else "strong" if loose.exact or loose.literal > 1 else "possible"
        self.link(a, to, "api", title, level, " ".join(x for x in (said, how.strip(), goal.note, f"The address of the route is not certain: {e['doubt']}." if e["doubt"] else "", "A part of the request is only known while the program runs." if loose.guessed else "") if x), place(q), place(e))

    # -- proxies and gateways --------------------------------------------------------------
    @staticmethod
    def _matching(g: Repo, route: str) -> list[dict]:
        return sorted((p for p in g.offer["proxies"] if not p["prefix"] or route == p["prefix"] or route.startswith(p["prefix"] + "/")), key=lambda p: -len(p["prefix"]))

    def _target(self, g: Repo, p: dict) -> Goal:
        if p.get("url"):
            return self.goal(g, p["url"])
        return self.address_of(g, p["base"])[0] if p.get("base") else Goal("unknown")

    def _through(self, a: Repo, q: dict, g: Repo, p: dict, route: str, title: str, sure: bool = True) -> bool:
        """A request that a proxy of ``g`` passes on. False when it leads to nothing that is known here."""
        goal = self._target(g, p)
        if goal.repo is None or goal.repo is a:
            return goal.repo is a
        rest = route[len(p["prefix"]):] or "/"
        extra = (p.get("url") or (p.get("base") or {}).get("url") or {}).get("path", "")
        ways = [f"{p['to'].rstrip('/')}{rest}"] if p.get("to") else [route, rest]
        fit = next((f for w in ways if (f := self.routes.fits(q["method"], (extra + w) or "/", only=goal.repo).get(goal.repo.id))), None)
        via = f"{'Its own proxy' if g is a else g.name} passes {p['prefix'] or 'every address'}{'/…' if p['prefix'] else ''} on to it ({p['path']}, line {p['line']}). {goal.note}"
        proven = sure and goal.how in ("sure", "port")
        if g is not a:
            level = "possible" if goal.how == "maybe" else "verified" if proven and fit else "strong"
            self.link(a, g, "api", title, level, f"{g.name} takes requests below {p['prefix'] or '/'} and passes them on to {goal.repo.name}." + ("" if sure else " No other repository here answers this address."), place(q), place(p))
        if fit is None:
            if g is a:
                self.alone(a, "api", title, q, f"{via} No such address was found there.")
            return True
        e = fit.endpoint
        level = "possible" if goal.how == "maybe" else "verified" if proven and fit.exact and not fit.guessed and not e["doubt"] and e["confidence"] >= 0.95 else "strong"
        self.link(a, goal.repo, "api", title, level, f"Method and address fit. {via}", place(q), place(e))
        return True

    def _passes_on(self, g: Repo, p: dict) -> None:
        goal = self._target(g, p)
        if goal.repo is None or goal.repo is g:
            return
        heads = [h for h in (p["prefix"], p.get("to") or "") if h.strip("/")]
        below = next((e for e in goal.repo.offer["endpoints"] if any(e["route"] == h or e["route"].startswith(h.rstrip("/") + "/") for h in heads)), None)
        if goal.how == "port" and below is None:
            return
        level = {"sure": "verified", "named": "strong", "port": "strong"}.get(goal.how, "possible")
        self.link(g, goal.repo, "api", f"{p['prefix'] or ''}/…", level, f"Requests below {p['prefix'] or '/'} are passed on. {goal.note}", place(p), place(below) if below else self.front(goal.repo), proxy=True)

    # -- packages --------------------------------------------------------------------------
    def packages(self) -> None:
        makers: dict[tuple[str, str], list[tuple[Repo, dict]]] = defaultdict(list)
        for r in self.repos:
            for p in r.offer["packages"]:
                if p["name"]:
                    makers[(p["eco"], T.norm(p["eco"], p["name"]))].append((r, p))
        for a in self.repos:
            told = set()
            for m in a.offer["packages"]:
                for name, line, given in m["needs"]:
                    found = makers.get((m["eco"], T.norm(m["eco"], name)), [])
                    if not found or any(r is a for r, _ in found):
                        continue
                    if given and (s := T.slug(given) or given.removeprefix("github:").lower()) and (exact := [x for x in found if s in x[0].slugs]):
                        found = exact
                    repos = {r.id for r, _ in found}
                    for r, p in found[:MAX_ANSWERS]:
                        if (r.id, p["name"]) in told:
                            continue
                        told.add((r.id, p["name"]))
                        plain = "/" not in name and "." not in name and ":" not in name and name.lower() in GENERAL_PACKAGES
                        level = "possible" if len(repos) > 1 or plain and not given else "strong" if p["private"] and not given else "verified"
                        why = f"{m['path']} asks for {name}, and {p['path']} gives this name to the package." + (f" {len(repos)} repositories here use the name." if len(repos) > 1 else " The name is so general that another package can be meant." if plain and not given else
                              " It is marked as private or has no published name, so it has to be installed from its folder." if p["private"] and not given else "") + " Which version is installed is not checked."
                        self.link(a, r, "package", p["name"], level, why, {"path": m["path"], "line": line, "id": None}, {"path": p["path"], "line": p["line"], "id": None}, package=p["name"])
                        self._uses(a, r, p, level)

    def _uses(self, a: Repo, r: Repo, p: dict, level: str) -> None:
        """Places that import the package, with the name that they take from it. ``want`` is looked up in the index afterwards."""
        eco, name, folder = p["eco"], p["name"], posixpath.dirname(p["path"])
        classes = {(pack, posixpath.splitext(posixpath.basename(f))[0]): f for pack, f in r.offer["java"] if f.endswith((".java", ".kt"))} if eco == "maven" else {}
        home = {pack: f for pack, f in reversed(r.offer["java"]) if f.endswith(".cs") and (not folder or f.startswith(folder + "/"))} if eco == "nuget" else {}
        files = {f for _, f in r.offer["java"] if f.endswith(".php")} if eco == "composer" else set()
        ends = {"npm": (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte"), "python": (".py", ".pyi"), "go": (".go",), "cargo": (".rs",), "maven": (".java", ".kt", ".kts"), "gem": (".rb",), "nuget": (".cs",), "composer": (".php",)}.get(eco)
        for module, places in a.offer["imports"].items() if ends else ():
            hint = ""
            if eco == "npm" and (module == name or module.startswith(name + "/")):
                hint = module[len(name):].strip("/")
            elif eco == "python" and ((root := module.split(".")[0]) in p.get("roots", ()) or T.norm(eco, root) == T.norm(eco, name)):
                hint = "/".join(module.split(".")[1:])
            elif eco == "go" and (module == name or module.startswith(name + "/")):
                hint = module[len(name):].strip("/")
            elif eco == "cargo" and re.split(r"::", module)[0] == name.replace("-", "_"):
                hint = ""
            elif eco == "gem" and (module == name or module.startswith(name + "/")):
                hint = module[len(name):].strip("/")
            elif eco == "maven" and tuple(module.rpartition(".")[::2]) in classes:
                pack, _, cls = module.rpartition(".")
                for path, line, _ in places:
                    if path.endswith(ends):
                        self.link(a, r, "package", f"{cls} from {name}", level, f"{module} is a class of this package.", {"path": path, "line": line, "id": None}, {"path": classes[(pack, cls)], "line": 1, "id": None}, want=cls, exact=classes[(pack, cls)], package=name)
                continue
            elif eco == "nuget" and module in home:
                for path, line, _ in places:
                    if path.endswith(ends):
                        self.link(a, r, "package", f"{module} from {name}", level, f"The file uses the namespace {module}, which {home[module]} of this package declares.", {"path": path, "line": line, "id": None}, {"path": home[module], "line": 1, "id": None}, package=name)
                continue
            elif eco == "composer" and (space := max((s for s in p.get("folders", ()) if module.startswith(s[0])), key=lambda s: len(s[0]), default=None)):
                cls, where = module.rsplit("\\", 1)[-1], posixpath.normpath(posixpath.join(folder, space[1], *module[len(space[0]):].split("\\"))) + ".php"
                if where not in files:
                    continue
                for path, line, _ in places:
                    if path.endswith(ends):
                        self.link(a, r, "package", f"{cls} from {name}", level, f"{module} lies in {where} of this package, as its composer.json says.", {"path": path, "line": line, "id": None}, {"path": where, "line": 1, "id": None}, want=cls, exact=where, package=name)
                continue
            else:
                continue
            for path, line, names in places:
                if not path.endswith(ends):
                    continue
                known = [n for n in names if n not in ("*", "default")]
                for n in known or [""]:
                    self.link(a, r, "package", f"{n} from {name}" if n else f"{name} as a whole", level, f"The file imports {n or 'the package'} from {module}.", {"path": path, "line": line, "id": None}, {"path": p["path"], "line": p["line"], "id": None}, want=n, folder=folder, hint=hint, package=name)

    # -- events ------------------------------------------------------------------------------
    def events(self) -> None:
        takes: dict[str, list[tuple[Repo, dict]]] = defaultdict(list)
        for r in self.repos:
            for e in r.offer["events"]:
                if e["role"] == "receive":
                    takes[e["name"].rsplit(".", 1)[-1] if e["task"] else e["name"]].append((r, e))
        paired: set[int] = set()
        for a in self.repos:
            for e in a.offer["events"]:
                if e["role"] != "send":
                    continue
                for r, x in takes.get(e["name"].rsplit(".", 1)[-1] if e["task"] else e["name"], ()):
                    if e["task"] != x["task"] or e["task"] and not (x["name"] == e["name"] or not x["stated"] and x["name"].endswith("." + e["name"])):
                        continue
                    if r is a:
                        paired |= {id(e), id(x)}
                        continue
                    mine, theirs = set(e["broker"] or a.offer["brokers"]), set(x["broker"] or r.offer["brokers"])
                    if not (same := mine & theirs):
                        continue
                    paired |= {id(e), id(x)}
                    named = bool(e["broker"] and x["broker"])
                    vague = e["name"].lower() in GENERAL_EVENTS
                    why = f"{a.name} sends {e['name']} and {r.name} waits for it, both through {' or '.join(sorted(same))}. " + ("The name is so general that another program can be meant." if vague else "That both use the same server is not shown by the source.")
                    if not named:
                        why += " In one of the two files the kind of server is not named, so it was taken from the rest of the repository."
                    self.link(r, a, "event", e["name"], "possible" if vague or not named else "strong", why, place(x), place(e), both=True)
        for r in self.repos:
            for e in r.offer["events"]:
                if id(e) not in paired and e["broker"] and (e["role"] == "send" or not e["task"]):
                    self.alone(r, "event", e["name"], e, "Nothing here waits for it." if e["role"] == "send" else "Nothing here sends it.")

    # -- gRPC --------------------------------------------------------------------------------
    def calls(self) -> None:
        """A client of a gRPC service and the repository that serves it. Only names that a .proto file here defines are services."""
        defined: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))  # name -> package -> repositories
        for r in self.repos:
            for t in r.offer["types"]:
                if t["sort"] == "service" and not _SHARED_SPACE.match(t["package"]):
                    defined[t["name"]][t["package"]].add(r.id)
                    defined[t["name"].removesuffix("Service")][t["package"]].add(r.id)
        serves: dict[str, dict[str, dict]] = defaultdict(dict)
        for r in self.repos:
            for x in r.offer.get("rpcs", ()):
                if x["role"] == "serves" and x["name"] in defined:
                    serves[x["name"].removesuffix("Service")].setdefault(r.id, x)
        for a in self.repos:
            for x in a.offer.get("rpcs", ()):
                if x["role"] != "asks" or x["name"] not in defined:
                    continue
                found = serves[x["name"].removesuffix("Service")]
                if a.id in found:
                    continue
                if not found:
                    self.alone(a, "api", f"gRPC {x['name']}", x, "No repository here serves it.")
                    continue
                packages = defined[x["name"]]
                for rid, there in list(found.items())[:MAX_ANSWERS]:
                    both = next((p for p, who in packages.items() if {a.id, rid} <= who), None)
                    level = "possible" if len(found) > 1 or len(packages) > 1 and both is None else "verified" if both is not None else "strong"
                    why = (f"Both have the service {both + '.' if both else ''}{x['name']} in a .proto file" if both is not None else f"The service {x['name']} is defined in a .proto file of this project") + f", {a.name} makes a client for it and {self.by_id[rid].name} serves it." + (f" {len(found)} repositories here serve it." if len(found) > 1 else "")
                    self.link(a, self.by_id[rid], "api", f"gRPC {x['name']}", level, why, place(x), place(there))

    # -- stored data -----------------------------------------------------------------------------
    def data(self) -> None:
        tables: dict[str, dict[str, dict]] = defaultdict(dict)
        for r in self.repos:
            for t in r.offer["tables"]:
                old = tables[t["name"].lower()].get(r.id)
                if old is None or t["made"] and not old["made"]:
                    tables[t["name"].lower()][r.id] = t
        shared: dict[tuple[str, str], tuple[bool, dict, dict] | None] = {}
        for name, by in tables.items():
            if not 2 <= len(by) <= 10:
                continue
            ids = list(by)
            for i, x in enumerate(ids):
                for y in ids[i + 1:]:
                    if (x, y) not in shared:
                        shared[(x, y)] = self._same_database(self.by_id[x], self.by_id[y])
                    same = shared[(x, y)]
                    a, b = (x, y) if not by[x]["made"] and by[y]["made"] else (y, x)
                    if same is not None:
                        if not same[0]:
                            continue
                        d, other = same[1], same[2]
                        level = "verified" if d["host"] and d["host"] == other["host"] and "." in d["host"] and d["host"] not in T.LOCAL else "strong"
                        why = f"Both store {by[x]['name']} and name the database {d['name']} ({d['path']}, line {d['line']}; {other['path']}, line {other['line']})."
                    elif len(by) == 2 and "_" in name.strip("_") and name not in COMMON_TABLES and not re.match(r"^(django|auth|account|active_storage|wp|oauth)_", name):
                        level, why = "possible", f"Both store something called {by[x]['name']}. Nothing shows that it is the same database."
                    else:
                        continue
                    self.link(self.by_id[a], self.by_id[b], "data", by[x]["name"], level, why, place(by[a]), place(by[b]), both=True)

    @staticmethod
    def _same_database(x: Repo, y: Repo) -> tuple[bool, dict, dict] | None:
        """(whether it is the same one, where each side names it). None when one side names none that says anything."""
        a, b = ([d for d in r.databases if d["name"].lower() not in GENERAL_DATABASES] for r in (x, y))
        if not a or not b:
            return None
        for d in a:
            for o in b:
                if (d["engine"], d["name"].lower()) == (o["engine"], o["name"].lower()):
                    far = d["host"] != o["host"] and "." in d["host"] and "." in o["host"] and not {d["host"], o["host"]} & T.LOCAL
                    return not far, d, o
        return False, a[0], b[0]

    # -- types and schema files ---------------------------------------------------------------------
    def types(self) -> None:
        files: dict[str, dict[str, dict]] = defaultdict(dict)
        named: dict[tuple, dict[str, dict]] = defaultdict(dict)
        copies = set()
        for r in self.repos:
            for s in r.offer["schemas"]:
                if not re.search(r"(^|/)(google|grpc|third_party)/", s["path"]):
                    files[s["sha"]].setdefault(r.id, s)
            for t in r.offer["types"]:
                if not _SHARED_SPACE.match(t["package"]):
                    named[(t["sort"], t["package"], t["name"])].setdefault(r.id, t)
        for by in files.values():
            for a, b in self._pairs(by):
                copies.add((a.id, by[a.id]["path"], b.id, by[b.id]["path"]))
                self.link(a, b, "type", posixpath.basename(by[b.id]["path"]), "verified", "The two schema files have exactly the same contents.", place(by[a.id]), place(by[b.id]), both=True)
        for (sort, package, name), by in named.items():
            for a, b in self._pairs(by):
                x, y = by[a.id], by[b.id]
                if (a.id, x["path"], b.id, y["path"]) in copies:
                    continue
                if sort == "entity":
                    if not x.get("extends") and not y.get("extends"):
                        continue
                    if y.get("extends"):
                        a, b, x, y = b, a, y, x
                    self.link(a, b, "type", name, "strong", f"{a.name} extends the GraphQL type {name}, and {b.name} defines it. Both mark it with a key, as parts of one graph do.", place(x), place(y), both=True)
                else:
                    self.link(a, b, "type", f"{package}.{name}", "strong", f"Both define the {sort} {name} in the package {package}, but the files differ, so one can be older than the other.", place(x), place(y), both=True)

    def _pairs(self, by: dict[str, dict]) -> list[tuple[Repo, Repo]]:
        """(the one with the copy, the one with the original), as far as the folders say. Many equal copies are linked to one."""
        if len(by) < 2:
            return []
        order = sorted(by, key=lambda i: (bool(_COPY.search(by[i]["path"])), not self.by_id[i].offer["endpoints"], [r.id for r in self.repos].index(i)))
        return [(self.by_id[i], self.by_id[order[0]]) for i in order[1:]]

    # -- settings, containers and pipelines --------------------------------------------------------------
    def settings(self) -> None:
        asked = {(x["from"], x["to"]) for x in self.links if x["kind"] == "api"}
        for a in self.repos:
            told: set[tuple] = set()
            for s in sorted(a.offer["settings"], key=lambda s: (s["how"] == "file", s["how"] == "read")):
                base = {"env": s["name"], "url": s["url"] if s["how"] != "file" else None}
                goal, _, how = self.address_of(a, base)
                if goal.repo is None:
                    host = (s["url"] or {}).get("host", "")
                    if goal.how == "unknown" and host and "." not in host and host not in T.LOCAL and (s["name"], "") not in told:
                        told.add((s["name"], ""))
                        self.alone(a, "config", s["name"], s, f"It points to {host}, and no Compose file or manifest here says what that is.")
                    continue
                if goal.repo is a or (s["name"], goal.repo.id) in told:
                    continue
                if goal.how == "port" and (a.id, goal.repo.id) not in asked:
                    continue  # many programs use port 8000: without a request that fits, the number says nothing
                told.add((s["name"], goal.repo.id))
                level = {"sure": "verified", "named": "strong", "port": "strong"}.get(goal.how, "possible")
                at = next((x for x in self.services if x["to"] is goal.repo and x["in"] is goal.repo and x["host"] == (s["url"] or {}).get("host")), None)
                self.link(a, goal.repo, "config", s["name"], level, f"{how}{goal.note}".strip(), place(s), {"path": at["path"], "line": at["line"], "id": None} if at else self.front(goal.repo))

    def containers(self) -> None:
        for s in self.services:
            if s["to"] is not None and s["to"] is not s["in"]:
                level = {"sure": "verified", "named": "strong"}.get(s["how"], "possible")
                self.link(s["in"], s["to"], "service", s["host"], level, s["why"], {"path": s["path"], "line": s["line"], "id": None}, self.front(s["to"]))
        for a in self.repos:
            for u in a.offer["uses"]:
                found = self.by_slug.get(u["slug"], [])
                what = "The pipeline uses" if u["how"] == "pipeline" else "It contains"
                if len(found) == 1:
                    self.link(a, found[0], "service", u["slug"], "verified", f"{what} the repository {u['slug']}.", {"path": u["path"], "line": u["line"], "id": None}, self.front(found[0]))
                elif not found and (same := self._one(self.names.get(u["slug"].split("/")[-1], []))) is not None and not same.slugs:
                    self.link(a, same, "service", u["slug"], "possible", f"{what} a repository {u['slug']}. Only the name fits; where this one comes from is not known.", {"path": u["path"], "line": u["line"], "id": None}, self.front(same))

    def run(self) -> dict:
        for step in (self.requests, self.calls, self.packages, self.events, self.data, self.types, self.settings, self.containers):
            step()
        limits = ["Links come from what the source and its settings say. Addresses that are put together while the program runs, and settings of the real environment, are not seen.",
                  "Tests, examples and documentation are left out."]
        if self.outside:
            limits.append(f"{self.outside} request{'s go' if self.outside > 1 else ' goes'} to servers that are not one of these repositories.")
        if self.missed:
            limits.append(f"{self.missed} more places without a partner are not listed.")
        cut = [r.name for r in self.repos if r.offer["cut"]]
        if cut:
            limits.append(f"Only the first 5,000 places of a kind were compared in {', '.join(cut[:5])}.")
        return {"links": number(self.links), "unmatched": self.unmatched, "limits": limits, "truncated": self.truncated or bool(cut) or bool(self.missed)}


def number(links: list[dict]) -> list[dict]:
    """Give each link an id that stays the same while the place keeps its file and the link its name."""
    seen: dict[str, int] = defaultdict(int)
    out = []
    for x in sorted(links, key=lambda x: (ORDER[x["level"]], x["kind"], x["title"], x["source"]["path"], x["source"]["line"], x["target"]["path"], x["target"]["line"])):
        raw = "\0".join((x["from"], x["to"], x["kind"], x["title"], x["source"]["path"], x["target"]["path"]))
        seen[raw] += 1
        out.append(x | {"id": hashlib.sha256(f"{raw}\0{seen[raw]}".encode()).hexdigest()[:16]})
    return out


def connect(repos: list[Repo]) -> dict:
    return Connector(repos).run() if len(repos) > 1 else {"links": [], "unmatched": [], "limits": ["Connections need at least two repositories that have finished indexing."], "truncated": False}


__all__ = ["ORDER", "Repo", "connect", "general"]
