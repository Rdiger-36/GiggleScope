"""Everything between a request and an answer: who is asking, what they may do, protective headers and limits."""
import dataclasses
import hmac
import ipaddress
import os
import re
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse as PlainJSON

import config
import engines
import modules
import texts
from accounts import Accounts, Limiter, Refused, digest
from store import Store
from texts import Text

LARGEST = 256 * 1024   # only a copy of the settings with many descriptions comes near that
CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'self'; base-uri 'none'; form-action 'self'; object-src 'none'"
ADMIN_ONLY = {"logs", "visits", "terminal"}   # parts hidden from accounts that may only look
FACTOR = {"logs", "terminal"}                 # parts that also ask for a second factor
TILE_KEY = "TILE_KEY_HASH"                    # where the database keeps the digest of the key for the tile

store = Store(config.DATA_DIR, config.secret("SECRET_KEY"))
accounts = Accounts(store, config.SESSION_HOURS)
limiter = Limiter()
containers = dict   # main.py puts in a function that returns the containers Docker knows


class JSONResponse(PlainJSON):
    """JSON in the language of the visitor."""

    def render(self, content):
        """Translates everything in it that has a translation."""
        lang = texts.current.get()
        return super().render(content if lang == "en" else texts.translate(content, lang))


@dataclasses.dataclass
class User:
    """Who is asking."""
    name: str
    role: str
    way: str
    mfa: bool
    ident: int = 0
    session: str = ""

    def parts(self):
        """The parts this user gets to see."""
        return modules.ENABLED if self.role == "admin" else {m for m in modules.ENABLED if m.split(".")[0] not in ADMIN_ONLY}


def from_proxy(c):
    """Does the connection come from the proxy container? Only then its headers count, anybody else could make them up."""
    return bool(config.PROXY_CONTAINER) and c.client and any(k["name"] == config.PROXY_CONTAINER and c.client.host in k["ips"] for k in list(containers().values()))


def own_name(group=""):
    """Name of the container GiggleScope runs in, for commands a page shows. The usual one while Docker has not answered.

    group: control group to read instead of the own one."""
    return containers().get(engines.container_id(group or engines.group()), {}).get("name") or "gigglescope"


def own_engine():
    """The command of the engine that runs GiggleScope: docker or podman."""
    return "podman" if os.path.exists("/run/.containerenv") else "docker"


def address(c):
    """Address of the visitor. The proxy appends it at the end, everything before that comes from the visitor."""
    if from_proxy(c):
        try:
            return str(ipaddress.ip_address(c.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip()))
        except ValueError:
            pass
    return c.client.host if c.client else "?"


def encrypted(c):
    """Did the browser use https?"""
    public = urlsplit(config.PUBLIC_URL)
    return from_proxy(c) and c.headers.get("x-forwarded-proto", "") == "https" or public.scheme == "https" and c.headers.get("host", "") == public.netloc


def cookie(c, name):
    """Name of a cookie. With https the browser itself makes sure that no other website can set it."""
    return ("__Host-" if encrypted(c) else "") + "gigglescope_" + name


def set_cookie(c, answer, name, value, seconds):
    """Sets a cookie no script can read, or removes it with an empty value."""
    answer.set_cookie(cookie(c, name), value, max_age=seconds if value else 0, httponly=True, samesite="lax", secure=encrypted(c), path="/")


def role_of(groups):
    """The role for groups from a proxy or login service, empty if they give no access."""
    return "admin" if config.ALLOWED_GROUP and config.ALLOWED_GROUP in groups else "read" if config.READ_GROUP and config.READ_GROUP in groups else ""


def proxy_name(c):
    """The user a proxy vouches for, empty if there is none."""
    return c.headers.get(config.USER_HEADER, "") if "proxy" in config.LOGIN_WAYS and from_proxy(c) else ""


def identify(c):
    """The user behind a request or WebSocket, None if nobody is signed in."""
    s = accounts.session(c.cookies.get(cookie(c, "session"), ""))
    if s and s["way"] in config.LOGIN_WAYS:
        return User(s["name"], s["role"], s["way"], bool(s["mfa"]), s["id"], s["hash"])
    if name := proxy_name(c):
        role = role_of({g.strip() for g in re.split(r"[,|]", c.headers.get(config.GROUPS_HEADER, ""))})
        if role:
            return User((c.headers.get(config.NAME_HEADER) or name)[:80], role, "proxy", "proxy" in config.TRUSTED_SECOND_FACTOR)
    return None


def signed_in(request: Request):
    """Lets only signed-in users pass."""
    if not (user := identify(request)):
        raise HTTPException(401, Text("Not signed in"))
    return user


def tile_key():
    """The digest of the key for the tile, empty if there is none."""
    row = store.row("SELECT value FROM settings WHERE name = ?", TILE_KEY)
    return row["value"] if row else ""


def tile_reader(request: Request):
    """Lets signed-in users pass and whoever sends the key for the tile. Only for the values of the tile.

    Wrong keys are not counted: 256 random bits cannot be guessed, and an outdated dashboard would lock out everybody behind its address."""
    way, _, key = request.headers.get("authorization", "").partition(" ")
    known = tile_key()
    if not (known and way.lower() == "bearer" and hmac.compare_digest(digest(key.strip()), known)):
        signed_in(request)


def admin(user: User = Depends(signed_in)):
    """Lets only admins pass."""
    if user.role != "admin":
        raise HTTPException(403, Text("This needs an admin account"))
    return user


def factor(user: User = Depends(admin)):
    """Lets only admins pass who used a second factor."""
    if not user.mfa:
        raise HTTPException(403, Text("This needs a sign-in with a second factor. Set it up in Settings, My account."))
    return user


def part(*names):
    """Answers only while one of the parts is on."""
    def check():
        """The check for one address."""
        if not any(map(modules.on, names)):
            raise HTTPException(404, Text("switched off"))
    return Depends(check)


class Guard:
    """Wraps the whole application: host names, foreign websites, size of a request and protective headers."""

    def __init__(self, app):
        """Takes the application."""
        self.app = app

    @staticmethod
    def refuse(scope, head):
        """The reason to turn a request down, None if there is none."""
        if scope["path"] == "/health":
            return None
        name = lambda netloc: urlsplit("//" + netloc).hostname or ""
        try:
            # Foreign websites must not read the values through a rebound DNS name
            if name(head.get("host", "")) not in config.ALLOWED_HOSTS:
                return 403, Text("Host not allowed")
            if scope["type"] == "websocket" or scope["method"] not in ("GET", "HEAD"):
                # A foreign website could otherwise use the sign-in of its visitor
                if name(urlsplit(head.get("origin", "")).netloc) != name(head["host"]) or head.get("sec-fetch-site", "same-origin") != "same-origin":
                    return 403, Text("Origin not allowed")
            # Browsers send this header across websites only after asking first, and nobody answers that
            if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD") and head.get("x-gigglescope") != "1":
                return 403, Text("Origin not allowed")
            if int(head.get("content-length", 0)) > LARGEST:
                return 413, Text("Request too large")
        except ValueError:
            return 400, Text("invalid request")
        return None

    async def __call__(self, scope, receive, send):
        """Handles one request."""
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        head = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        cookies = dict(c.strip().partition("=")[::2] for c in head.get("cookie", "").split(";"))
        texts.current.set(texts.wanted(cookies.get("gigglescope_lang"), head.get("accept-language", "")))
        no, size = self.refuse(scope, head), 0
        if no and scope["type"] == "websocket":
            await receive()
            return await send({"type": "websocket.close", "code": 1008})

        async def limited():
            """Counts what arrives, a sender may leave out the length."""
            nonlocal size
            m = await receive()
            size += len(m.get("body", b""))
            if scope["type"] == "http" and size > LARGEST:
                raise HTTPException(413, Text("Request too large"))
            return m

        async def headed(m):
            """Adds the protective headers unless the answer brings its own."""
            if m["type"] == "http.response.start":
                own = {k.lower() for k, _ in m["headers"]}
                embed = b"x-embed" in own
                extra = {"cache-control": "no-store", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "content-security-policy": CSP}
                if embed and config.EMBED_IN:
                    extra["content-security-policy"] = CSP.replace("frame-ancestors 'self'", "frame-ancestors 'self' " + config.EMBED_IN)
                else:
                    extra["x-frame-options"] = "SAMEORIGIN"
                m["headers"] = [h for h in m["headers"] if h[0].lower() != b"x-embed"] + [(k.encode(), v.encode()) for k, v in extra.items() if k.encode() not in own]
            await send(m)
        if no:
            return await JSONResponse({"error": no[1]}, no[0])(scope, receive, headed)
        await self.app(scope, limited, headed)


def install_errors(app):
    """Answers errors in one form and never repeats what was sent, it may contain a password."""
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as Plain

    def plain(_, e):
        """An error with a text, some also name the field it belongs to."""
        if isinstance(e.detail, dict):
            return JSONResponse({"error": e.detail["text"], "field": e.detail["field"]}, e.status_code)
        return JSONResponse({"error": Text("unknown") if e.detail in ("Not Found", "Method Not Allowed") else e.detail}, e.status_code)
    app.add_exception_handler(Plain, plain)
    app.add_exception_handler(RequestValidationError, lambda r, e: JSONResponse({"error": Text("invalid request")}, 400))
    app.add_exception_handler(Refused, lambda r, e: JSONResponse({"error": texts.reason(e)}, 400))
    app.add_exception_handler(ValueError, lambda r, e: JSONResponse({"error": Text("invalid request")}, 400))
    app.add_exception_handler(OSError, lambda r, e: JSONResponse({"error": Text("not readable")}, 502))
