"""GiggleScope: serves the page and the measurements. It changes nothing on the server, only its own settings.

The one exception is the terminal: it runs in a container of its own and is only passed through here.
"""
import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
from html import escape

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.middleware.gzip import GZipMiddleware

import api_login
import api_settings
import config
import logs
import modules
import terminal
import texts
import web
from alerts import Alerts, Memory
from collector import Collector
from health import Health
from history import DAYS, History
from networks import Networks
from pulse import Pulse
from security import Security
from services import Services
from tasks import Tasks
from texts import Text
from visits import Visits
from web import JSONResponse, User, admin, factor, part, signed_in, tile_reader

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TYPES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png"}


def assets():
    """{address: type} of everything in the folder except the pages. Only what is listed here is ever served."""
    names = [os.path.relpath(os.path.join(folder, f), STATIC).replace(os.sep, "/") for folder, _, files in os.walk(STATIC) for f in files]
    return {n: TYPES[os.path.splitext(n)[1]] for n in sorted(names) if os.path.splitext(n)[1] in TYPES}


# Scripts, styles and pictures contain no measurements, the sign-in page needs them too
FILES = assets()

col = Collector(gpu=modules.on("gpu"))
hist = History(os.path.join(config.DATA_DIR, "history.db"))
svc = Services(col, modules.on("services"))
pulse = Pulse(col)
networks = Networks(col)
tasks = Tasks(modules.on("tasks"))
hist.services = svc


def moved(old, new):
    """Renames a file from before 0.2.0 in the data folder, together with what SQLite keeps next to it."""
    old, new = (os.path.join(config.DATA_DIR, n) for n in (old, new))
    if os.path.exists(old) and not os.path.exists(new):
        # The file itself comes last, so an interrupted move goes on at the next start
        for end in ("-wal", "-shm", ""):
            if os.path.exists(old + end):
                os.replace(old + end, new + end)


moved("zustand.json", "memory.json")
moved("zugriffe.db", "visits.db")
memory = Memory(os.path.join(config.DATA_DIR, "memory.json"))
health = Health(col, tasks, memory)
security = Security(health, memory)
svc.ran = lambda name: name in memory.d["ran"]
alerts = Alerts(col, health, tasks, memory, security, svc)
VISITS_DB = os.path.join(config.DATA_DIR, "visits.db")
visits = Visits(VISITS_DB, col, health, svc) if modules.on("visits") or os.path.exists(VISITS_DB) else None
web.containers = lambda: col.containers

app = FastAPI(default_response_class=JSONResponse, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=3)
app.add_middleware(web.Guard)
web.install_errors(app)
app.add_exception_handler(subprocess.SubprocessError, lambda r, e: JSONResponse({"error": Text("not readable")}, 502))
app.include_router(api_login.api)
app.include_router(api_settings.api)


def on_minute(m):
    """Hands a finished minute to history and alerts."""
    hist.add(m)
    alerts.minute(m)


col.on_minute = on_minute


def read(name):
    """A file of the page."""
    with open(os.path.join(STATIC, name), "rb") as f:
        return f.read()


PAGE_TEXTS = sorted({json.loads(m) for n in FILES if n.endswith(".js") for m in re.findall(r'\bsay\(\s*("(?:[^"\\]|\\.)*")', read(n).decode())})   # what the scripts ask for


def words(html):
    """A page in the language of the visitor. [[Overview]] stands for the translation of Overview."""
    lang = texts.current.get()
    return re.sub(r"\[\[(.+?)\]\]", lambda m: lang if m[1] == "lang" else escape(texts.Text(m[1]).to(lang)), html)


def style(tile=False):
    """The chosen colors for the body of a page. They win over those of the style sheet, light and dark."""
    out = {f"--{k}": c for k, c in config.COLORS.items() if k != "accent"}
    if accent := config.COLORS.get("accent"):
        rgb = [int(accent[i:i + 2], 16) for i in (1, 3, 5)]
        r, g, b = (x / 3294.6 if x <= 10 else ((x / 255 + 0.055) / 1.055) ** 2.4 for x in rgb)
        # Above this brightness dark text has more contrast than white text (WCAG)
        light = 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.2
        out |= {"--accent": accent, "--c1": accent, "--sel": accent + "22", "--heat": " ".join(map(str, rgb)), "--button": accent,
                "--button2": "#" + "".join(f"{round(x * 0.86):02x}" for x in rgb), "--on": "#191919" if light else "#ffffff"}
    if tile and "tile" not in config.COLORS_IN:
        out |= {f"--{k}": "var(--c2)" if k == "tx" else "var(--c1)" for k in ("cpu", "mem", "gpu", "rx", "tx")}
    return ";".join(f"{k}:{v}" for k, v in out.items())


def page(html, user):
    """The page without the menu entries this user does not get to see. The script reads the rest from the body."""
    names = user.parts()
    keep = lambda m: m[0] if names & set(m[1].split()) else ""
    html = re.sub(r' *<(?:a|div)\b[^>]*data-needs="([^"]+)"[^>]*>.*?</(?:a|div)>\n', keep, html)
    return html.replace("<body>", f'<body data-modules="{" ".join(sorted(names))}" data-role="{user.role}" data-way="{user.way}" data-charts="{" ".join(config.COLORS_IN)}"{" data-mfa" if user.mfa else ""}>')


@app.get("/")
def index(request: Request):
    """The page itself, or the sign-in for everybody else."""
    user = web.identify(request)
    html = page(read("index.html").decode(), user) if user else read("login.html").decode()
    return Response(words(html.replace("<body", f'<body style="{style()}"', 1)), media_type="text/html")


@app.get("/kachel")   # the address before 0.2.0, dashboards may still use it
@app.get("/tile")
def tile(request: Request):
    """The tile for a dashboard. It alone may be embedded by another website.

    A key stands behind the # of the address, which browsers never send. So with a key in use everybody gets the empty tile, without name and target, and its script asks for the values."""
    known = bool(web.identify(request))
    facts = {"show": " ".join(config.TILE_SHOW), "look": config.TILE_LOOK, **({"title": config.TILE_TITLE, "link": config.TILE_LINK} if known else {"guest": "1"})}
    body = f'<body style="{style(tile=True)}"' + "".join(f' data-{k}="{escape(v)}"' for k, v in facts.items()) + ">"
    html = read("tile.html").decode().replace("<body>", body) if known or web.tile_key() else f'<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="/tile.css">{body}<p>[[Not signed in]]. <a href="/" target="_blank" rel="noopener">[[Open GiggleScope]]</a>'
    return Response(words(html), media_type="text/html", headers={"X-Embed": "1"})


if config.TILE_PATH != "tile":   # the usual address stays, dashboards may already use it
    app.get("/" + config.TILE_PATH)(tile)


@app.get("/health")
def alive():
    """Does GiggleScope still measure?"""
    ok = time.time() - col.snap.get("t", 0) < 60
    return JSONResponse({"ok": ok}, 200 if ok else 503)


@app.get("/api/now")
def now(user: User = Depends(signed_in)):
    """The current values."""
    col.touch()
    return JSONResponse({**col.snap, **svc.snapshot(), **tasks.snapshot(), **alerts.snapshot(), "user": user.name})


@app.get("/api/tile", dependencies=[Depends(tile_reader)])
def tile_values():
    """The values for the tile. No touch(): a dashboard is often open all day and must not keep the fast sampling going."""
    h = col.snap.get("host")
    if not h:
        return JSONResponse({})
    pts = pulse.read()
    last = pts[-1] if pts else [col.snap.get("t", 0), h["cpu"], 0, h["rx"], h["tx"]]
    nics = h["nics"].values()
    return JSONResponse({
        "t": last[0], "cpu": last[1], "mem": last[2], "rx": last[3], "tx": last[4], "gpu": col.gpu.busiest() if modules.on("gpu") else None, "temp": h["temps"].get("CPU"), "fs": h["fs"],
        "spec": {"cpu": h["cpu_name"], "threads": len(h["cores"]), "mhz": h["mhz"], "ram": h["mem"]["total"], "swap": h["mem"]["swap"], "swap_total": h["mem"]["swap_total"],
                 "link": max([n["speed"] for n in nics] or [0]), "rx_total": sum(n["rx_total"] for n in nics), "tx_total": sum(n["tx_total"] for n in nics), "uptime": h["uptime"]},
        "alerts": len(alerts.snapshot()["alerts"]), "points": pts, "title": config.TILE_TITLE, "link": config.TILE_LINK})


@app.get("/api/ring", dependencies=[Depends(signed_in)])
def ring():
    """The samples of the last minutes."""
    return JSONResponse(list(col.ring))


@app.get("/api/networks", dependencies=[Depends(signed_in)])
def virtual_networks():
    """The virtual networks with their containers, asked for only while that view is open."""
    return JSONResponse(networks.snapshot())


@app.get("/api/mounts", dependencies=[Depends(signed_in)])
def file_systems():
    """All file systems of the host, asked for only while they are on screen."""
    return JSONResponse(col.mounts.snapshot())


@app.get("/api/detail")
def detail(pid: int | None = None, group: str | None = None, user: User = Depends(signed_in)):
    """Everything about one process or group."""
    d = col.detail(pid, group)
    if not d:
        raise HTTPException(404, Text("no longer running"))
    # Open shares name people and addresses, so they belong to the visits
    if "visits.samba" in user.parts() and {"smbd.service", "smb.service"} & {d.get("proc", {}).get("group"), d.get("group", {}).get("id")}:
        d["smb"] = visits.shares(d["proc"]["pid"] if "proc" in d else None)
    if user.role != "admin" and d.get("proc"):
        d["proc"] = {k: v for k, v in d["proc"].items() if k != "cmd"}   # command lines may contain credentials
    return JSONResponse(d)


class Mute(BaseModel):
    """For how many hours no message is sent, 0 ends it."""
    hours: int = Field(ge=0, le=168)


@app.post("/api/alerts/mute", dependencies=[part("alerts")])
def mute(d: Mute, user: User = Depends(admin)):
    """Pauses messages, for example during maintenance."""
    alerts.mute(d.hours)
    web.store.log(user.name, Text("Messages muted for {0} h", d.hours) if d.hours else Text("Messages are sent again"))
    return alerts.snapshot()


@app.get("/api/health", dependencies=[Depends(signed_in)])
def state():
    """Storage, containers, backups and websites."""
    return JSONResponse(health.snapshot())


@app.get("/api/security", dependencies=[part("protection", "updates", "websites"), Depends(signed_in)])
def protection():
    """Attack protection, updates and certificates."""
    return JSONResponse(security.snapshot())


@app.get("/api/visits", dependencies=[part("visits"), Depends(admin)])
def visitors(hours: int = 24):
    """Who used which page."""
    return JSONResponse(visits.snapshot(hours))


@app.get("/api/logs", dependencies=[part("logs"), Depends(factor)])
def log(id: str = ""):
    """The last lines of a container or system service, only for identifiers GiggleScope itself knows."""
    if any(c["id"] == id for c in health.conts):
        return JSONResponse(logs.fetch("container", id))
    if any(g["id"] == id and g["kind"] == "system" and id.endswith(".service") for g in col.snap.get("groups", [])) or id in health.failed_units:
        return JSONResponse(logs.fetch("unit", id))
    raise HTTPException(404, Text("unknown"))


@app.get("/api/history", dependencies=[Depends(signed_in)])
def history(hours: int = 24):
    """The course of the last hours or days."""
    return JSONResponse(hist.range(max(1, min(24 * DAYS, hours))))


@app.get("/terminal/{name:path}", dependencies=[part("terminal"), Depends(factor)])
def terminal_page(name: str):
    """The page of ttyd."""
    if (path := "/terminal/" + name) not in terminal.PATHS:
        raise HTTPException(404, Text("unknown"))
    try:
        body = terminal.fetch(path)
    except OSError:
        raise HTTPException(502, Text("Terminal not reachable")) from None
    return Response(body, media_type=terminal.PATHS[path], headers={"Content-Security-Policy": terminal.CSP})


@app.websocket("/terminal/ws")
async def terminal_socket(ws: WebSocket):
    """The connection of the terminal. The origin was checked by Guard already."""
    def allowed():
        """Is this still an admin with a second factor?"""
        user = web.identify(ws)
        return user if user and user.role == "admin" and user.mfa and modules.on("terminal") else None
    if not (user := await asyncio.to_thread(allowed)):
        return await ws.close(1008)
    await terminal.bridge(ws, "".join(c for c in f"{user.name} from {web.address(ws)}" if c.isprintable())[:120], allowed)


@app.get("/lang.js")
def language():
    """The words of the page in the language of the visitor, and the function that looks them up."""
    lang = texts.current.get()
    found = texts.LANGUAGES[lang]
    facts = {"LANG": lang, "LOCALE": found["locale"], "LANGUAGES": {k: v["name"] for k, v in texts.LANGUAGES.items()}, "WORDS": {k: found["texts"][k] for k in PAGE_TEXTS if k in found["texts"]}}
    return Response("".join(f"const {k} = {json.dumps(v, ensure_ascii=False)};\n" for k, v in facts.items()) + read("lang.js").decode(), media_type="text/javascript")


@app.get("/{name:path}")
def static(name: str):
    """Scripts, styles and pictures."""
    if name not in FILES:
        raise HTTPException(404, Text("unknown"))
    return Response(read(name), media_type=FILES[name])


class Server(uvicorn.Server):
    """The web server, able to end itself for a restart."""
    again = False

    def restart(self):
        """Ends after the current answer is out, then the program starts again with the new settings."""
        self.again = True
        threading.Timer(0.5, setattr, (self, "should_exit", True)).start()


def run():
    """Serves until the container stops."""
    print(f"GiggleScope {config.VERSION} on {config.BIND}:{config.PORT}", flush=True)
    print("\n".join(modules.report()), flush=True)
    if api_login.setup_open():
        web.accounts.setup_code()
    # proxy_headers off: only web.py decides whose headers count
    server = Server(uvicorn.Config(app, host=config.BIND, port=config.PORT, proxy_headers=False, server_header=False, access_log=False, log_level="warning", timeout_graceful_shutdown=3,
                                   ws_max_size=1024 * 1024, ws_per_message_deflate=False, limit_concurrency=200))
    api_settings.restart, api_settings.retry = server.restart, svc.retry
    api_settings.measured = lambda: (svc.state, {**health.errors, **security.errors})
    server.run()
    if server.again:
        print("Restarting with changed settings", flush=True)
        os.execv(sys.executable, [sys.executable, *sys.argv])


if __name__ == "__main__":
    run()
