"""Addresses of the settings page. Everything here needs an admin.

Whatever decides who gets in also needs a second factor. Credentials only ever go in, no answer contains one. They stay
tied to their address: with a new address they have to be entered again, so nobody can have them sent somewhere else.
"""
import json
import os
import re
import secrets
import threading
import time
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import about
import alerts
import config
import definitions
import modules
import notify
import oidc
import services
import texts
import web
from accounts import ROLES, Refused, check_name, digest
from texts import Text
from web import User, accounts, admin, factor, store

api = APIRouter(prefix="/api/settings")
# Who gets in and with what
SIGN_IN = ("LOGIN_WAYS", "SESSION_HOURS", "SECOND_FACTOR", "TRUSTED_SECOND_FACTOR", "READ_GROUP", "ALLOWED_GROUP", "PUBLIC_URL", "EMBED_IN",
           "OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "OIDC_SCOPES", "OIDC_GROUPS_CLAIM", "PROXY_CONTAINER", "USER_HEADER", "GROUPS_HEADER", "NAME_HEADER")
SECRETS = ("GOTIFY_TOKEN", "NTFY_TOKEN", "TELEGRAM_TOKEN", "WEBHOOK_URL", "SMTP_USER", "SMTP_PASSWORD", "OIDC_CLIENT_SECRET")
# Address and the credentials that are sent there
BOUND = {"GOTIFY_URL": ("GOTIFY_TOKEN",), "NTFY_URL": ("NTFY_TOKEN",), "SMTP_SERVER": ("SMTP_PASSWORD",), "OIDC_ISSUER": ("OIDC_CLIENT_SECRET",)}
# Names for the log of changes, everything else appears under its own name
LABELS = {"MODULES_ON": Text("Views"), "MODULES_OFF": Text("Views"), "LOGIN_WAYS": Text("Allowed ways to sign in"), "SESSION_HOURS": Text("Duration of a sign-in"), "SECOND_FACTOR": Text("Duty to use a second factor"),
          "HISTORY_DAYS": Text("Retention of the history"), "VISIT_DAYS": Text("Retention of the visits"), "MOUNTS": Text("File systems"), "QUIET_ALERTS": Text("Choice of messages"),
          "OIDC_CLIENT_SECRET": Text("Client secret for OIDC"), "EMBED_IN": Text("Dashboard with the tile"), "TILE_PATH": Text("Address of the tile"), "TILE_TITLE": Text("Name of the tile"), "TILE_LINK": Text("Target of the tile"), "TILE_SHOW": Text("Content of the tile"), "TILE_LOOK": Text("Colors of the tile"), "COLORS": Text("Colors"), "COLORS_IN": Text("Views with colors of their own"),
          "ALERT_LANGUAGE": Text("Language of the messages"), "SITES": Text("Further addresses"), "SITE_DOMAIN": Text("Domain"), "SITES_EVERY": Text("Check every"), "SITES_IP": Text("Address of the reverse proxy"), "RETIRED_SITES": Text("Websites without alerts"),
          "BACKUP_REPOS": Text("Folders with backups"), "BACKUP_TASKS": Text("Further backup tasks"), "BACKUP_PATHS": Text("Commands that count as a backup"), "SNAPSHOT_HOURS": Text("Alert without a new snapshot after"), "SNAPSHOT_NAMES": Text("Beginning of the snapshot names"),
          "AUTH_CONTAINER": Text("Container of the login service"), "TERMINAL_IDLE": Text("Disconnect after"), "CVE_LOOKUP": Text("Look up vulnerabilities"), "LIMIT_DISK": Text("Limit for storage"), "LIMIT_CPU": Text("Limit for CPU"), "LIMIT_CERT": Text("Limit for certificates")}
FIELDS = [n for n in config.SETTINGS if n not in config.ENV_ONLY and n not in ("MODULES_ON", "MODULES_OFF")]
saving = threading.Lock()
measured = lambda: ({}, {})   # main.py puts in a function that returns the state of the services and what could not be read
retry = lambda ident: False   # main.py puts in the function that asks a service again at once
restart = lambda: None   # main.py puts in the function that starts the program again


class Values(BaseModel):
    """Changed settings. None goes back to the default. modules lists every part that shall be on."""
    values: dict[str, str | None] = Field({}, max_length=100)
    modules: list[str] | None = Field(None, max_length=60)


class Service(BaseModel):
    """A connected service. Credentials that were not entered again are left out."""
    kind: str = Field(max_length=40)
    name: str = Field(max_length=60)
    url: str = Field(max_length=300)
    container: str = Field("", max_length=100)
    secrets: dict[str, str] = Field({}, max_length=5)


class Program(BaseModel):
    """The description of a program. With an address it is tried out or connected at once, ident names a connected service whose credentials may be used."""
    text: str = Field(max_length=30_000)
    url: str = Field("", max_length=300)
    secrets: dict[str, str] = Field({}, max_length=5)
    ident: str = Field("", max_length=60)


class Account(BaseModel):
    """A new local account or a change. Without a password it stays as it is."""
    name: str = Field("", max_length=100)
    password: str = Field("", max_length=500)
    role: str = Field("read", max_length=10)
    blocked: bool = False
    drop_factor: bool = False


class Channel(BaseModel):
    """Which channel shall send a test message."""
    name: str = Field(max_length=20)


def changed(user, what):
    """Logs a change and starts the program again so that it applies."""
    store.log(user.name, what)
    restart()
    return {"restart": True}


def bound(wanted):
    """Keeps credentials at their address: they go with it, and a new one needs them again."""
    place = lambda name, v: v if name == "SMTP_SERVER" else urllib.parse.urlsplit(v or "")[:2]
    for address, keys in BOUND.items():
        old, new = config.raw(address) or None, wanted.get(address)
        if address not in wanted or old and new and place(address, old) == place(address, new):
            continue
        for k in keys:
            if config.locked(k):
                raise HTTPException(400, {"text": Text("{0} is set in the environment, so {1} belongs there as well.", k, address), "field": address})
            if not new:
                wanted[k] = None
            elif config.secret(k) and not wanted.get(k):
                raise HTTPException(400, {"text": Text("A new address needs the credentials to be entered again."), "field": k})


def apply(user, wanted, names=None):
    """Checks new settings and stores them together or not at all."""
    unknown = set(wanted) - {*FIELDS, *SECRETS}
    if unknown or any(v is not None and (len(v) > 4000 or not v.replace("\n", "").isprintable()) for v in wanted.values()):
        raise HTTPException(400, Text("Unknown setting or characters that are not allowed"))
    if fixed := [n for n in wanted if config.locked(n)]:
        raise Refused(Text("{0} is set in the environment.", ", ".join(fixed)))
    wanted = {n: v.strip() or None if v else None for n, v in wanted.items()}
    wanted = {n: v for n, v in wanted.items() if v != (config.raw(n) or None)}
    if set(wanted) & set(SIGN_IN) and not user.mfa:
        raise HTTPException(403, Text("Changes to the sign-in need a sign-in with a second factor"))
    parsed, problems = config.load({n: v for n, v in wanted.items() if v and n in config.SETTINGS})
    if problems:
        raise HTTPException(400, {"text": Text("This value does not fit."), "field": problems[0].split(":")[0]})
    bound(wanted)
    if names is not None:
        if set(names) - set(config.MODULES):
            raise HTTPException(400, Text("Unknown view"))
        wanted.update(parts(names))
    now = lambda n: parsed[n] if n in wanted else getattr(config, n)
    if set(wanted) & set(SIGN_IN):
        ways = now("LOGIN_WAYS")
        # A mistake in the other two ways would only show after it is too late
        if not ("local" in ways and accounts.admins()) and not (user.way in ways and not set(wanted) & set(SIGN_IN) - {"LOGIN_WAYS", "SESSION_HOURS", "SECOND_FACTOR", "READ_GROUP", "EMBED_IN"}):
            raise Refused(Text("You could not get in any more. First create a local admin account and allow local accounts."))
    if not wanted:
        return {"restart": False}
    store.save(wanted, SECRETS)
    if set(wanted) & (set(SIGN_IN) - {"EMBED_IN", "SESSION_HOURS", "SECOND_FACTOR", "PUBLIC_URL"}):
        # Roles come from the groups at sign-in, so these users have to sign in again
        store.run("DELETE FROM sessions WHERE hash <> ? AND account IN (SELECT id FROM accounts WHERE way = 'oidc')", user.session)
    return changed(user, Text("Changed: {0}", texts.join(", ", dict.fromkeys(LABELS.get(n, n) for n in wanted))))


def parts(names):
    """The two settings that switch on exactly these parts."""
    now = modules.ENABLED
    names = {n for n in names if not modules.fixed(n) or n in now} | {n for n in now if modules.fixed(n)}
    names = {n for n in names if "." not in n or n.split(".")[0] in names}
    if names == now:
        return {}
    on, off = modules.wish(names, modules.FOUND, config.MODULES_OFF if config.locked("MODULES_OFF") else None)
    if config.locked("MODULES_ON"):
        on = config.MODULES_ON
    try:
        modules.resolve(on, off, modules.FOUND)
    except ValueError:
        raise Refused(Text("This choice contradicts the environment.")) from None
    new = {"MODULES_ON": ",".join(on) or None, "MODULES_OFF": ",".join(off) or None}
    return {n: v for n, v in new.items() if not config.locked(n) and v != (config.raw(n) or None)}


@api.get("")
def read(user: User = Depends(admin)):
    """Everything the page shows, credentials only as set or not set."""
    files, faults = services.described()
    names = lambda k: k[3] or services.OPTIONAL.get(k[0], [])
    known = services.kinds()
    need = {k[0]: names(k) for k in known}
    return {
        "mfa": user.mfa, "way": user.way, "tile_key": bool(web.tile_key()),
        "fields": {n: {"value": config.raw(n), "default": config.SETTINGS[n][1], "locked": config.locked(n)} for n in FIELDS},
        "environment": [n for n in config.ENV_ONLY if n != "SECRET_KEY"],
        "secrets": {n: {"set": bool(config.secret(n)), "locked": config.locked(n)} for n in SECRETS},
        "modules": [{"id": n, "on": modules.on(n), "found": n in modules.FOUND or n == "terminal" and modules.FIND[n][1](), "ask": n in modules.ASK, "locked": modules.fixed(n), "hint": modules.hint(n, [c.get("image", "") for c in web.containers().values()])} for n in config.MODULES],
        "kinds": [{"id": k[0], "name": k[1], "container": k[2], "need": names(k), "optional": k[0] in services.OPTIONAL, "labels": files[k[0]].labels if k[0] in files else {}} for k in known],
        "faults": faults, "programs": programs(files), "examples": examples(),
        "services": [{**{k: s[k] for k in ("id", "kind", "name", "url", "container", "locked")}, "secrets": [n for n in need.get(s["kind"], []) if s["key"](n)] if not s["locked"] else []} for s in services.configured()],
        "channels": notify.channels(), "alerts": [{"name": n, "text": t, "keys": k} for n, t, k in alerts.KINDS],
        "accounts": [{**{k: a[k] for k in ("id", "way", "name", "role", "seen")}, "factor": bool(a["totp"]), "blocked": bool(a["blocked"]), "own": a["id"] == user.ident} for a in store.rows("SELECT * FROM accounts ORDER BY name COLLATE NOCASE")],
        "changes": [{**dict(r), "what": texts.recall(r["what"])} for r in store.rows("SELECT t, who, what FROM changes ORDER BY id DESC LIMIT 100")],
    }


def todo():
    """[id, title, explanation, page of the settings] of what a new installation still lacks, without what somebody dismissed."""
    done = store.settings().get("TODO_DONE", "").split(",")
    steps = [
        ("messages", modules.on("alerts") and not notify.channels(), Text("Get messages on your phone"), Text("Without a channel alerts appear on this page only."), "alerts"),
        ("services", not services.configured(), Text("Connect services"), Text("For playbacks and downloads, and an alert when one does not answer."), "services"),
        ("websites", not modules.on("websites"), Text("Check websites"), Text("Reports outages and certificates that expire."), "views/websites"),
        ("proxy", bool(config.PUBLIC_URL) and not config.PROXY_CONTAINER, Text("Name the reverse proxy"), Text("Otherwise all visitors look like one, and failed sign-ins lock out everybody."), "signin"),
    ]
    return [{"id": i, "title": title, "text": text, "at": at} for i, missing, title, text, at in steps if missing and i not in done]


@api.get("/todo")
def open_steps(user: User = Depends(admin)):
    """What the overview suggests after the setup."""
    return todo()


@api.delete("/todo/{ident}")
def dismiss(ident: str, user: User = Depends(admin)):
    """Hides one suggestion for good."""
    with saving:
        if ident not in {s["id"] for s in todo()}:
            raise HTTPException(404, Text("unknown"))
        done = store.settings().get("TODO_DONE", "")
        store.save({"TODO_DONE": f"{done},{ident}".strip(",")}, SECRETS)
    return todo()


@api.put("")
def write(d: Values, user: User = Depends(admin)):
    """Stores changed settings."""
    with saving:
        return apply(user, d.values, d.modules)


# ---------- Key for the tile ----------
@api.post("/tile-key")
def new_tile_key(user: User = Depends(factor)):
    """Creates the key for the tile, an earlier one stops working. Only its digest is stored, so this answer alone contains it."""
    key = secrets.token_urlsafe(32)
    with saving:
        store.save({web.TILE_KEY: digest(key)}, SECRETS)
        store.log(user.name, Text("Key for the tile created"))
    return {"key": key}


@api.delete("/tile-key")
def drop_tile_key(user: User = Depends(factor)):
    """Removes the key for the tile."""
    with saving:
        if web.tile_key():
            store.save({web.TILE_KEY: None}, SECRETS)
            store.log(user.name, Text("Key for the tile removed"))
    return {"ok": True}


# ---------- Services ----------
def service(d, old=None, kind=None):
    """Checks a service and returns (address, credentials, kind)."""
    kind = kind or next((k for k in services.kinds() if k[0] == d.kind), None)
    if not kind or old and old["kind"] != d.kind:
        raise HTTPException(400, Text("Unknown service"))
    try:
        url = config.url(d.url)
    except ValueError:
        raise HTTPException(400, {"text": Text("An address looks like this: http://192.0.2.10:8096"), "field": "url"}) from None
    names = [*kind[3], *services.OPTIONAL.get(d.kind, [])]
    new = {n: v.strip() for n, v in d.secrets.items() if n in names and v.strip()}
    if any(not v.isprintable() for v in new.values()):
        raise HTTPException(400, Text("Characters in the credentials that are not allowed"))
    if old and urllib.parse.urlsplit(old["url"])[:2] == urllib.parse.urlsplit(url)[:2]:
        new = {**old["secrets"], **new}
    if missing := [n for n in kind[3] if not new.get(n)]:
        text = Text("A new address needs the credentials to be entered again.") if old and old["secrets"].get(missing[0]) else Text("Something is missing here.")
        raise HTTPException(400, {"text": text, "field": missing[0]})
    return url, new, kind


def stored(ident):
    """A service from the database."""
    if not (s := next((s for s in config.SERVICES if s["id"] == ident), None)):
        raise HTTPException(404, Text("unknown"))
    return s


@api.post("/services/test")
def test_service(d: Service, ident: str = "", user: User = Depends(admin)):
    """Queries a service with the entered values without storing them."""
    url, secrets, kind = service(d, stored(ident) if ident else None)
    try:
        kind[5](url, lambda n: secrets.get(n, ""))
        return {"ok": True, "text": Text("connected")}
    except Exception as e:
        return {"ok": False, "text": services.problem(e)}


@api.post("/services")
def add_service(d: Service, user: User = Depends(admin)):
    """Connects a further service."""
    url, secrets, _ = service(d)
    with saving:
        return changed(user, Text("Service “{0}” added", insert(d, url, secrets)))


def insert(d, url, secrets):
    """Stores a new service and returns its name."""
    # The usual name stays with the first one, other modules find Plex by it
    taken, ident, n = {s["id"] for s in services.configured()} | {r["id"] for r in store.rows("SELECT id FROM services")}, d.kind, 1
    while ident in taken:
        ident, n = f"{d.kind}-{n + 1}", n + 1
    name = check_name(d.name)
    store.run("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)", ident, d.kind, name, url, d.container.strip(), store.vault.close(json.dumps(secrets), "service:" + ident))
    return name


@api.put("/services/{ident}")
def change_service(ident: str, d: Service, user: User = Depends(admin)):
    """Changes a service."""
    with saving:
        url, secrets, _ = service(d, stored(ident))
        name = check_name(d.name)
        store.run("UPDATE services SET name = ?, url = ?, container = ?, secrets = ? WHERE id = ?", name, url, d.container.strip(), store.vault.close(json.dumps(secrets), "service:" + ident), ident)
        return changed(user, Text("Service “{0}” changed, credentials replaced", name) if any(d.secrets.values()) else Text("Service “{0}” changed", name))


@api.post("/services/{ident}/retry")
def ask_again(ident: str, user: User = Depends(admin)):
    """Asks a service again that is waiting after failures."""
    if not retry(ident):
        raise HTTPException(404, Text("unknown"))
    return {"ok": True}


@api.delete("/services/{ident}")
def drop_service(ident: str, user: User = Depends(admin)):
    """Removes a service."""
    with saving:
        s = stored(ident)
        store.run("DELETE FROM services WHERE id = ?", ident)
        return changed(user, Text("Service “{0}” removed", s['name']))


# ---------- Programs ----------
# A description decides which addresses are asked and shows the answers, so all of this needs a second factor
def programs(files):
    """All described programs with their place: page, file or built (part of GiggleScope)."""
    shipped = {n.rsplit(".", 1)[0] for n in os.listdir(definitions.BUNDLED)}
    try:
        folder = {n.rsplit(".", 1)[0] for n in os.listdir(config.SERVICES_DIR) if n.endswith((".yml", ".yaml"))}
    except OSError:
        folder = set()
    out = []
    for ident in sorted(shipped | set(config.PROGRAMS) | (folder & set(files))):
        place = "file" if ident in folder else "page" if ident in config.PROGRAMS else "built"
        text = config.PROGRAMS[ident] if place == "page" else definitions.content(os.path.join(definitions.BUNDLED, ident + ".yml")).decode() if place == "built" else ""
        out.append({"id": ident, "name": files[ident].name if ident in files else ident, "place": place, "text": text, "shipped": ident in shipped})
    return out


def examples():
    """[name, text] to start from."""
    return [[Text("Empty template with explanations"), definitions.content(os.path.join(definitions.EXAMPLES, "start.yml")).decode()]]


def described(text, ident=""):
    """The definition in a text. Without an id it gets one from its name."""
    try:
        d = services.describe(ident or "new", text)
        return d if ident else services.describe(definitions.ident_of(d.name), text)
    except definitions.Faulty as e:
        raise HTTPException(400, {"text": Text("The name needs at least two letters and begins with one") if texts.reason(e) == definitions.BAD_NAME else texts.reason(e), "field": "text"}) from None


@api.post("/programs/try")
def try_program(d: Program, program: str = "", user: User = Depends(factor)):
    """Checks a description. With an address it asks the service once and returns what would be shown and every field of the answer."""
    found = described(d.text, program)
    out = {"name": found.name, "need": [{"id": n, "name": t} for n, t in found.labels.items()]}
    if not d.url.strip():
        return out
    url, secrets, _ = service(Service(kind=found.id, name=found.name, url=d.url, secrets=d.secrets), stored(d.ident) if d.ident else None, services.kind_of(found))
    try:
        data = found.answers(url, lambda n: secrets.get(n, "")) if found.requests else {}
        shown = found.result(url, data) if found.requests else found.reachable(url, None)
    except Exception as e:
        return {**out, "ok": False, "text": services.problem(e)}

    def clean(v):
        """A service may repeat a credential in its answer, it must not get back to the page that way."""
        if isinstance(v, str):
            for s in secrets.values():
                v = v.replace(s, "***") if len(s) > 3 and s in v else v
        return [clean(x) for x in v] if isinstance(v, list) else {k: clean(x) for k, x in v.items()} if isinstance(v, dict) else v
    return {**out, "ok": True, "text": Text("connected"), "kpis": clean(shown["kpis"]), "items": clean(shown.get("items", [])[:10]), "fields": clean(definitions.fields(data))}


@api.post("/programs")
def add_program(d: Program, user: User = Depends(factor)):
    """Stores a new description and connects the service."""
    with saving:
        found = described(d.text)
        if found.id in services.described()[0] or store.row("SELECT 1 FROM programs WHERE id = ?", found.id):
            raise HTTPException(400, {"text": Text("There already is a program “{0}”. Please choose another name.", found.name), "field": "text"})
        new = Service(kind=found.id, name=found.name, url=d.url, secrets=d.secrets)
        url, secrets, _ = service(new, None, services.kind_of(found))
        check_name(new.name)
        store.run("INSERT INTO programs VALUES (?, ?)", found.id, d.text)
        insert(new, url, secrets)
        return changed(user, Text("Own program “{0}” added", found.name))


@api.put("/programs/{ident}")
def change_program(ident: str, d: Program, user: User = Depends(factor)):
    """Changes a description. One that comes with GiggleScope gets a version of its own."""
    with saving:
        place = next((p["place"] for p in programs(services.described()[0]) if p["id"] == ident), "")
        if place not in ("page", "built"):
            raise Refused(Text("This description is a file on the server and is changed there.")) if place else HTTPException(404, Text("unknown"))
        found = described(d.text, ident)
        store.run("INSERT OR REPLACE INTO programs VALUES (?, ?)", ident, d.text)
        return changed(user, Text("Own program “{0}” changed", found.name))


@api.delete("/programs/{ident}")
def drop_program(ident: str, user: User = Depends(factor)):
    """Removes a description. The one that comes with GiggleScope counts again if there is one."""
    with saving:
        if not store.row("SELECT 1 FROM programs WHERE id = ?", ident):
            raise HTTPException(404, Text("unknown"))
        if not os.path.exists(os.path.join(definitions.BUNDLED, ident + ".yml")) and (used := store.row("SELECT name FROM services WHERE kind = ?", ident)):
            raise Refused(Text("The service “{0}” uses this description. Remove the service first.", used['name']))
        store.run("DELETE FROM programs WHERE id = ?", ident)
        return changed(user, Text("Own program “{0}” removed", ident))


# ---------- Accounts ----------
def last_admin(ident):
    """Refuses to take away the last way in."""
    if not accounts.admins(ident):
        raise Refused(Text("This is the last local admin account. It has to stay."))


@api.post("/accounts")
def add_account(d: Account, user: User = Depends(factor)):
    """Creates a local account."""
    a = accounts.get(accounts.create(d.name, d.password, d.role))
    store.log(user.name, Text("Account “{0}” created ({1})", a['name'], ROLES[a['role']]))
    return {"ok": True}


@api.put("/accounts/{ident}")
def change_account(ident: int, d: Account, user: User = Depends(factor)):
    """Changes role, password, block or second factor of another account."""
    if not (a := accounts.get(ident)):
        raise HTTPException(404, Text("unknown"))
    if ident == user.ident:
        raise Refused(Text("Change your own account in “My account”."))
    with store.lock:
        if a["way"] == "local":
            if d.role not in ROLES:
                raise HTTPException(400, Text("Unknown role"))
            if a["role"] == "admin" and not a["blocked"] and (d.role != "admin" or d.blocked):
                last_admin(ident)
            store.run("UPDATE accounts SET role = ? WHERE id = ?", d.role, ident)
            if d.password:
                accounts.set_password(ident, d.password)
            if d.drop_factor:
                accounts.drop_factor(ident)
        store.run("UPDATE accounts SET blocked = ? WHERE id = ?", int(d.blocked), ident)
        accounts.end_all(ident)
    what = [w for w, yes in ((Text("role {0}", ROLES[d.role]), a["way"] == "local" and a["role"] != d.role), (Text("new password"), d.password), (Text("second factor removed"), d.drop_factor),
                             (Text("blocked") if d.blocked else Text("unblocked"), bool(a["blocked"]) != d.blocked)) if yes]
    store.log(user.name, Text("Account “{0}” changed: {1}", a["name"], texts.join(", ", what) or Text("signed out everywhere")))
    return {"ok": True}


@api.delete("/accounts/{ident}")
def drop_account(ident: int, user: User = Depends(factor)):
    """Removes an account."""
    if not (a := accounts.get(ident)):
        raise HTTPException(404, Text("unknown"))
    if ident == user.ident:
        raise Refused(Text("Only another admin can remove your own account."))
    with store.lock:
        if a["way"] == "local" and a["role"] == "admin" and not a["blocked"]:
            last_admin(ident)
        store.run("DELETE FROM accounts WHERE id = ?", ident)
    store.log(user.name, Text("Account “{0}” removed", a['name']))
    return {"ok": True}


# ---------- Checks ----------
@api.post("/channels/test")
def test_channel(d: Channel, user: User = Depends(admin)):
    """Sends a test message through one stored channel."""
    if d.name not in notify.channels():
        raise HTTPException(404, Text("unknown"))
    why = notify.send(Text("GiggleScope: test message").to(config.ALERT_LANGUAGE), Text("This channel works.").to(config.ALERT_LANGUAGE), 3, [d.name]).get(d.name)
    return {"ok": not why, "text": Text("not delivered ({0})", why) if why else Text("delivered|message")}


@api.post("/oidc/test")
def test_oidc(d: Values, user: User = Depends(factor)):
    """Asks a login service for its description."""
    try:
        oidc.provider(config.url(d.values.get("OIDC_ISSUER") or config.OIDC_ISSUER))
        return {"ok": True, "text": Text("login service found")}
    except ValueError:
        return {"ok": False, "text": Text("address is missing or not valid")}
    except oidc.Unreachable as e:
        return {"ok": False, "text": texts.reason(e)}


# ---------- Info ----------
@api.get("/info", dependencies=[Depends(admin)])
def info():
    """What this installation is."""
    return about.facts()


@api.get("/update", dependencies=[Depends(admin)])
def update(force: bool = False):
    """Whether GitHub has a newer version, from memory unless force asks again."""
    return about.update(force)


@api.get("/diagnostics", dependencies=[Depends(admin)])
def diagnostics():
    """Facts for a bug report without values, addresses and names."""
    return about.diagnostics(*measured())


@api.post("/restart")
def restart_now(user: User = Depends(admin)):
    """Starts GiggleScope again, for example to look anew for what the server offers."""
    return changed(user, Text("Restart of GiggleScope"))


# ---------- Copy ----------
@api.get("/copy")
def export(user: User = Depends(admin)):
    """All stored settings and descriptions of programs without credentials, accounts and the key for the tile."""
    values = {r["name"]: r["value"] for r in store.rows("SELECT * FROM settings WHERE NOT secret AND name <> ?", web.TILE_KEY)}
    # An address may carry a password in front of the host
    clean = lambda v: re.sub(r"(https?://)[^/@\s]*@", r"\1", v)
    return {"gigglescope": config.VERSION, "created": time.strftime("%Y-%m-%d %H:%M"), "settings": {n: clean(v) for n, v in values.items()},
            "services": [{**{k: s[k] for k in ("kind", "name", "container")}, "url": clean(s["url"])} for s in config.SERVICES],
            "programs": {r["id"]: r["text"] for r in store.rows("SELECT * FROM programs ORDER BY id")}}


class Copy(BaseModel):
    """The settings of a copy. Services are listed only for looking up, their credentials are missing."""
    settings: dict[str, str] = Field(max_length=100)
    programs: dict[str, str] = Field({}, max_length=50)


@api.post("/copy")
def restore(d: Copy, user: User = Depends(admin)):
    """Takes over the settings and descriptions of a copy. What the environment sets or does not exist any more is left out."""
    with saving:
        have = {r["id"]: r["text"] for r in store.rows("SELECT * FROM programs")}
        new = {i: t for i, t in d.programs.items() if have.get(i) != t}
        if new and not user.mfa:
            raise HTTPException(403, Text("This backup contains your own programs. That needs a sign-in with a second factor."))
        for ident, text in new.items():
            try:
                services.describe(ident, text)
            except definitions.Faulty as e:
                raise Refused(Text("Own program “{0}” in this backup: {1}", ident[:40], e)) from None
        known = {n: v for n, v in d.settings.items() if n in FIELDS and not config.locked(n)}
        names = None
        if {"MODULES_ON", "MODULES_OFF"} & set(d.settings) and not any(map(config.locked, ("MODULES_ON", "MODULES_OFF"))):
            try:
                names = modules.resolve(config.modules(d.settings.get("MODULES_ON", "")), config.modules_off(d.settings.get("MODULES_OFF", "")), modules.FOUND)
            except ValueError:
                raise Refused(Text("The choice of views in this backup does not fit.")) from None
        done = apply(user, known, names)
        for ident, text in new.items():
            store.run("INSERT OR REPLACE INTO programs VALUES (?, ?)", ident, text)
        return changed(user, Text("Own programs from a backup: {0}", ', '.join(new))) if new else done
