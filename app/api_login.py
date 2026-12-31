"""Addresses for signing in, for the first account and for one's own account."""
import io
import secrets
import threading
import time
import urllib.parse

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

import config
import oidc
import texts
import web
from accounts import Refused, new_seed
from texts import Text
from web import JSONResponse, User, accounts, limiter, signed_in, store

api = APIRouter()
# What a browser has proven so far, before it gets a session: {token: {stage, account, seed, setup, until}}
steps, lock = {}, threading.Lock()


class Login(BaseModel):
    """Name and password."""
    name: str = Field(max_length=100)
    password: str = Field(max_length=500)


class Code(BaseModel):
    """A code from an app, a recovery code or the code for the first account."""
    code: str = Field(max_length=40)
    password: str = Field("", max_length=500)


class Password(BaseModel):
    """The change of one's own password."""
    old: str = Field(max_length=500)
    new: str = Field(max_length=500)


def step(request, *stages):
    """What this browser has proven, if it is at one of the stages."""
    with lock:
        s = steps.get(request.cookies.get(web.cookie(request, "step"), ""))
    if not s or s["until"] < time.time() or s["stage"] not in stages:
        raise HTTPException(409, Text("The sign-in has expired. Please start again."))
    return s


def forward(request, body, **state):
    """Answers and remembers the next stage for ten minutes under a new token."""
    token, answer = secrets.token_urlsafe(32), JSONResponse(body)
    with lock:
        for k in [k for k, v in steps.items() if v["until"] < time.time()] + list(steps)[:-500]:
            steps.pop(k, None)
        steps.pop(request.cookies.get(web.cookie(request, "step"), ""), None)
        steps[token] = {"until": time.time() + 600, "seed": "", "setup": False, **state}
    web.set_cookie(request, answer, "step", token, 600)
    return answer


def enter(request, account, mfa, answer=None, **body):
    """Starts the session and ends the stages before it."""
    answer = answer or JSONResponse({"next": "done", **body})
    token = accounts.open(account, mfa, request.headers.get("user-agent", ""), web.address(request))
    with lock:
        steps.pop(request.cookies.get(web.cookie(request, "step"), ""), None)
    web.set_cookie(request, answer, "session", token, config.SESSION_HOURS * 3600)
    web.set_cookie(request, answer, "step", "", 0)
    return answer


def needs_factor(role):
    """Does a local account with this role have to use a second factor?"""
    return config.SECOND_FACTOR == "all" or config.SECOND_FACTOR == "admins" and role == "admin"


def setup_open():
    """May the first account be created here? Not if somebody could already get in through a proxy or OIDC."""
    return "local" in config.LOGIN_WAYS and accounts.empty() and not (config.PROXY_CONTAINER and "proxy" in config.LOGIN_WAYS) and not (oidc.ready() and "oidc" in config.LOGIN_WAYS)


def seed_answer(name, seed):
    """Seed and picture for an authenticator app."""
    out = io.BytesIO()
    label = urllib.parse.quote(name)
    segno.make(f"otpauth://totp/GiggleScope:{label}?secret={seed}&issuer=GiggleScope", error="m").save(out, kind="svg", scale=4, border=3, xmldecl=False, svgns=True, dark="#000", light="#fff")
    return {"seed": " ".join(seed[i:i + 4] for i in range(0, len(seed), 4)), "qr": out.getvalue().decode()}


@api.get("/api/gate")
def gate(request: Request):
    """What the sign-in page may offer."""
    if setup_open():
        accounts.setup_code()
        return {"setup": True, "ways": [], "container": web.own_name(), "engine": web.own_engine()}
    ways = [w for w in config.LOGIN_WAYS if w == "local" and not accounts.empty() or w == "oidc" and oidc.ready()]
    return {"setup": False, "ways": ways, "denied": web.proxy_name(request)[:80]}


@api.post("/api/login")
def login(request: Request, d: Login):
    """First step: name and password."""
    if "local" not in config.LOGIN_WAYS:
        raise HTTPException(404, Text("switched off"))
    ip = web.address(request)
    left = limiter.attempt(ip, d.name)
    a = accounts.by_password(d.name, d.password)
    if not a:
        wait = Text("After one more attempt signing in is locked for 15 minutes.") if left == 1 else Text("After {0} more attempts signing in is locked for 15 minutes.", left) if left else Text("Signing in is locked for 15 minutes now.")
        raise Refused(Text("User name or password is wrong. {0}", wait))
    limiter.worked(ip, d.name)
    if a["totp"]:
        return forward(request, {"next": "code", "name": a["name"]}, stage="code", account=a["id"])
    if needs_factor(a["role"]):
        return forward(request, {"next": "enroll", "name": a["name"]}, stage="enroll", account=a["id"])
    return enter(request, a["id"], False)


@api.post("/api/login/code")
def login_code(request: Request, d: Code):
    """Second step: a code from the app or a recovery code."""
    s = step(request, "code")
    a, ip = accounts.get(s["account"]), web.address(request)
    if not a or a["blocked"]:
        raise HTTPException(409, Text("The sign-in has expired. Please start again."))
    limiter.attempt(ip, a["name"])
    if not accounts.right_code(a["id"], d.code):
        raise Refused(Text("The code is wrong or was already used."))
    limiter.worked(ip, a["name"])
    return enter(request, a["id"], True)


def unenrolled(s):
    """Refuses if the account got a second factor or a block in the meantime. The password alone must not replace it."""
    a = accounts.get(s["account"])
    if not a or a["totp"] or a["blocked"]:
        raise HTTPException(409, Text("The sign-in has expired. Please start again."))


@api.post("/api/login/seed")
def login_seed(request: Request):
    """Offers a second factor to somebody who has to set one up before getting in."""
    s = step(request, "enroll")
    unenrolled(s)
    s["seed"] = s["seed"] or new_seed()
    return {**seed_answer(accounts.get(s["account"])["name"], s["seed"]), "later": s["setup"]}


@api.post("/api/login/enroll")
def login_enroll(request: Request, d: Code):
    """Switches the second factor on and signs in."""
    s = step(request, "enroll")
    unenrolled(s)
    limiter.attempt(ip := web.address(request))
    codes = accounts.enroll(s["account"], s["seed"], d.code) if s["seed"] else None
    if not codes:
        raise Refused(Text("The code is wrong. Do both devices show the right time?"))
    limiter.worked(ip)
    store.log(accounts.get(s["account"])["name"], Text("Second factor set up"))
    return enter(request, s["account"], True, recovery=codes, setup=s["setup"])


@api.post("/api/login/later")
def login_later(request: Request):
    """Puts the second factor off, possible only while setting up."""
    s = step(request, "enroll")
    if not s["setup"]:
        raise HTTPException(403, Text("This account needs a second factor"))
    return enter(request, s["account"], False, setup=True)


@api.post("/api/setup/code")
def setup_code(request: Request, d: Code):
    """Proves access to the log of the container."""
    if not setup_open():
        raise HTTPException(404, Text("switched off"))
    limiter.attempt(ip := web.address(request), "setup")
    if not accounts.right_setup_code(d.code):
        raise Refused(Text("The one-time code is wrong or has expired."))
    limiter.worked(ip, "setup")
    return forward(request, {"next": "account"}, stage="account")


@api.post("/api/setup/account")
def setup_account(request: Request, d: Login):
    """Creates the first admin."""
    step(request, "account")
    with store.lock:   # two browsers must not both create a first account
        if not setup_open():
            raise HTTPException(404, Text("switched off"))
        ident = accounts.create(d.name, d.password, "admin")
    accounts.code_until = 0
    if (lang := texts.current.get()) != config.ALERT_LANGUAGE and not config.locked("ALERT_LANGUAGE"):
        # Whoever sets it up in one language wants the messages in it as well
        store.save({"ALERT_LANGUAGE": lang}, ())
        config.STORED["ALERT_LANGUAGE"] = config.ALERT_LANGUAGE = lang
    store.log(accounts.get(ident)["name"], Text("First account created"))
    return forward(request, {"next": "enroll"}, stage="enroll", account=ident, setup=True)


@api.get("/oidc/start")
def oidc_start(request: Request):
    """Sends the browser to the login service."""
    if "oidc" not in config.LOGIN_WAYS or not oidc.ready():
        raise HTTPException(404, Text("switched off"))
    try:
        url, state = oidc.start(callback(request))
    except oidc.Unreachable as e:
        print(f"OIDC: {e}", flush=True)
        return RedirectResponse("/#oidc-failed", 303)
    answer = RedirectResponse(url, 303)
    web.set_cookie(request, answer, "oidc", state, 600)
    return answer


def callback(request):
    """The address the login service sends the browser back to."""
    return (config.PUBLIC_URL or f"{'https' if web.encrypted(request) else 'http'}://{request.headers['host']}") + "/oidc/callback"


@api.get("/oidc/callback")
def oidc_callback(request: Request, state: str = "", code: str = ""):
    """Takes the answer of the login service."""
    if "oidc" not in config.LOGIN_WAYS or not oidc.ready():
        raise HTTPException(404, Text("switched off"))
    try:
        subject, name, groups, mfa = oidc.finish(state, request.cookies.get(web.cookie(request, "oidc"), ""), code)
        role = web.role_of(groups)
        if not role:
            print(f"OIDC: {name} is in none of the allowed groups", flush=True)
            return RedirectResponse("/#oidc-group", 303)
        a = accounts.from_oidc(subject, name, role)
    except (oidc.Unreachable, Refused) as e:
        print(f"OIDC: {e}", flush=True)
        return RedirectResponse("/#oidc-failed", 303)
    answer = enter(request, a["id"], mfa or "oidc" in config.TRUSTED_SECOND_FACTOR, RedirectResponse("/", 303))
    web.set_cookie(request, answer, "oidc", "", 0)
    return answer


# ---------- One's own account ----------
def local(user: User = Depends(signed_in)):
    """Lets only users with a local account pass."""
    if user.way != "local":
        raise HTTPException(400, Text("The login service manages this account"))
    return user


def prove(request, user, password):
    """Asks for the password again before something important."""
    limiter.attempt(ip := web.address(request), user.name)
    a = accounts.by_password(user.name, password)
    if not a or a["id"] != user.ident:
        raise Refused(Text("The password is wrong."))
    limiter.worked(ip, user.name)


@api.post("/api/logout")
def logout(request: Request, user: User = Depends(signed_in)):
    """Ends the session."""
    accounts.end(user.session, user.ident)
    answer = JSONResponse({"ok": True})
    web.set_cookie(request, answer, "session", "", 0)
    return answer


@api.get("/api/me")
def me(user: User = Depends(signed_in)):
    """One's own account with the devices it is signed in on."""
    a = accounts.get(user.ident) if user.ident else None
    rows = accounts.sessions(user.ident) if a else []
    return {"name": user.name, "role": user.role, "way": user.way, "mfa": user.mfa, "factor": bool(a and a["totp"]), "required": user.way == "local" and needs_factor(user.role),
            "sessions": [{"id": s["hash"][:16], "agent": s["agent"], "ip": s["ip"], "seen": s["seen"], "own": s["hash"] == user.session} for s in rows]}


@api.delete("/api/me/sessions/{ident}")
def end_session(ident: str, user: User = Depends(signed_in)):
    """Signs one device out."""
    for s in accounts.sessions(user.ident):
        if s["hash"][:16] == ident:
            accounts.end(s["hash"], user.ident)
    return {"ok": True}


@api.put("/api/me/password")
def own_password(request: Request, d: Password, user: User = Depends(local)):
    """Changes the password, all other devices are signed out."""
    prove(request, user, d.old)
    accounts.set_password(user.ident, d.new, user.session)
    store.log(user.name, Text("Own password changed"))
    return {"ok": True}


@api.post("/api/me/factor/seed")
def own_seed(request: Request, user: User = Depends(local)):
    """Offers a seed for a second factor."""
    seed = new_seed()
    return forward(request, seed_answer(user.name, seed), stage="own", account=user.ident, seed=seed)


@api.post("/api/me/factor")
def own_factor(request: Request, d: Code, user: User = Depends(local)):
    """Switches the second factor on or replaces it."""
    s = step(request, "own")
    prove(request, user, d.password)
    codes = accounts.enroll(user.ident, s["seed"], d.code) if s["account"] == user.ident else None
    if not codes:
        raise Refused(Text("The code is wrong. Do both devices show the right time?"))
    accounts.end_all(user.ident, user.session)
    store.run("UPDATE sessions SET mfa = 1 WHERE hash = ?", user.session)
    store.log(user.name, Text("Second factor set up"))
    return {"recovery": codes}
