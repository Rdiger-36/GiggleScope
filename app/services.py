"""Queries the services. Every adapter returns key figures and entries in the same form."""
import base64
import errno
import ipaddress
import json
import os
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import config
import definitions
import texts
from collector import scope_of
from definitions import Faulty
from texts import Number, Text


class SameHost(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only on the same host, otherwise it would carry the credentials somewhere else."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Refuses other hosts and the way back from https to http."""
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if old.hostname != new.hostname or old.scheme == "https" != new.scheme:
            raise Faulty(Text("redirects to another address"))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def ask(url, headers=None, auth=None, data=None, timeout=8):
    """Opens an address. With auth it answers digest and basic authentication, with data it sends a POST."""
    req = urllib.request.Request(url, data, headers={"Accept": "application/json", **(headers or {})})
    handlers = [urllib.request.ProxyHandler({}), SameHost()]
    if auth:
        pm = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        pm.add_password(None, url, *auth)
        digest = urllib.request.HTTPDigestAuthHandler(pm)
        digest.retried = 5   # one attempt, by default it sends a wrong password six times
        handlers += [digest, urllib.request.HTTPBasicAuthHandler(pm)]
    opener = urllib.request.build_opener(*handlers)
    try:
        return opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        # Some programs, such as AdGuard Home, refuse without naming a way to sign in. They expect basic authentication
        if not auth or e.code != 401 or e.headers.get("WWW-Authenticate"):
            raise
    req.add_header("Authorization", "Basic " + base64.b64encode(":".join(auth).encode()).decode())
    return opener.open(req, timeout=timeout)


def get(url, headers=None, auth=None):
    """Fetches JSON."""
    with ask(url, headers, auth) as r:
        return json.load(r)


_sessions = {}


def session(place, sign_in, query):
    """Runs a query for a program that wants a sign-in first. sign_in returns what the query has to bring along.

    The sign-in is kept and renewed once when the program does not accept it any more.
    """
    for fresh in (False, True):
        if fresh or place not in _sessions:
            _sessions[place] = sign_in()
        try:
            return query(_sessions[place])
        except urllib.error.HTTPError as e:
            if fresh or e.code not in (401, 403):
                raise


def num(v, default=0.0):
    """A number, or the default."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def sane_kbps(v):
    """Plex does not know the bitrate of live TV and reports a placeholder of 21 Gbit/s then."""
    v = num(v)
    return round(v) if 0 < v < 1_000_000 else None


def mbit(kbps):
    """A data rate in words, empty if unknown."""
    return Number(kbps / 1000, 1, "Mbit/s") if kbps else ""


def stream(app, user, title, transcode, kbps=None, pos=0, dur=0, device="", paused=False, remote=None, note=""):
    """A running playback in the common form."""
    return {"app": app, "user": user or "?", "title": title or "?", "transcode": bool(transcode), "kbps": sane_kbps(kbps),
            "pct": round(100 * num(pos) / num(dur), 1) if num(dur) else None, "device": device, "paused": bool(paused),
            "remote": remote, "note": note}


def item(title, sub="", pct=None, right="", tone=""):
    """An entry of a service in the common form."""
    return {"title": title, "sub": sub, "pct": pct, "right": right, "tone": tone}


def sabnzbd(u, key):
    """Queue and speed of SABnzbd."""
    q = get(f"{u}/api?" + urllib.parse.urlencode({"mode": "queue", "limit": 20, "output": "json", "apikey": key("SABNZBD_API_KEY")}))
    if "queue" not in q:
        raise RuntimeError(q.get("error", Text("unexpected answer")))
    q = q["queue"]
    bps = num(q.get("kbpersec")) * 1024
    items = [item(s["filename"], texts.join(" · ", (s.get("cat", ""), Text("{0} left", s.get("timeleft", "")))), num(s.get("percentage")), s.get("sizeleft", ""))
             for s in q.get("slots", [])]
    dl = [{"app": "SABnzbd", "title": i["title"], "pct": i["pct"], "sub": i["sub"], "bps": bps if n == 0 else 0}
          for n, i in enumerate(items) if q.get("status") == "Downloading"][:5]
    return {"kpis": [[Text("Status"), {"Downloading": Text("downloading"), "Idle": Text("idle"), "Paused": Text("paused")}.get(q.get("status"), q.get("status"))],
                     [Text("Speed"), f"{bps * 8 / 1e6:.0f} Mbit/s"], [Text("Waiting"), q.get("noofslots_total", len(items))], [Text("Remaining"), q.get("sizeleft", "0")]],
            "items": items, "downloads": dl}


def plex(u, key):
    """Playbacks in Plex."""
    h = {"X-Plex-Token": key("PLEX_TOKEN")} if key("PLEX_TOKEN") else {}
    out, who = [], []
    for m in get(f"{u}/status/sessions", h)["MediaContainer"].get("Metadata", []):
        t, p, s = m.get("TranscodeSession") or {}, m.get("Player") or {}, m.get("Session") or {}
        title = ": ".join(x for x in (m.get("grandparentTitle"), m.get("title")) if x)
        live = str(m.get("live")) == "1"
        video = t.get("videoDecision") == "transcode"
        note = texts.join(" · ", [Text("video is converted") if video else Text("only audio is converted") if t.get("audioDecision") == "transcode" else Text("direct stream"), *(["GPU"] if t.get("transcodeHwEncoding") else [])]) if t else ""
        out.append(stream("Plex", (m.get("User") or {}).get("title"), Text("Live TV: {0}", title) if live else title, video or t.get("audioDecision") == "transcode", s.get("bandwidth"),
                          m.get("viewOffset"), m.get("duration"), p.get("title", ""), p.get("state") == "paused", s.get("location") == "wan", note))
        out[-1]["live"], out[-1]["video"] = live, video
        who.append(((p.get("remotePublicAddress") if s.get("location") == "wan" else p.get("address")) or "", (m.get("User") or {}).get("title") or ""))
    return {"kpis": [[Text("Streams"), len(out)], [Text("Transcodes"), sum(s["transcode"] for s in out)]], "streams": out, "who": who}


def mediabrowser(app, u, headers):
    """Playbacks in Jellyfin and Emby, which share this interface."""
    out, who = [], []
    for s in get(f"{u}/Sessions?activeWithinSeconds=120", headers):
        who.append((s.get("RemoteEndPoint") or "", s.get("UserName") or ""))
        i = s.get("NowPlayingItem")
        if not i:
            continue
        ps, ti = s.get("PlayState") or {}, s.get("TranscodingInfo") or {}
        video = bool(ti) and not ti.get("IsVideoDirect")
        title = ": ".join(x for x in (i.get("SeriesName"), i.get("Name")) if x)
        if i.get("Type") == "TvChannel":
            title = Text("Live TV: {0}", title)
        note = texts.join(" · ", [Text("video is converted") if video else Text("direct stream") if ti.get("IsAudioDirect") else Text("only audio is converted"), *(["GPU"] if ti.get("HardwareAccelerationType") not in (None, "none") else [])]) if ti else ""
        out.append(stream(app, s.get("UserName"), title, ps.get("PlayMethod") == "Transcode", num(ti.get("Bitrate") or i.get("Bitrate")) / 1000,
                          ps.get("PositionTicks"), i.get("RunTimeTicks"), s.get("DeviceName", ""), ps.get("IsPaused"), None, note))
    return {"kpis": [[Text("Streams"), len(out)], [Text("Transcodes"), sum(s["transcode"] for s in out)]], "streams": out, "who": who}


def jellyfin(u, key):
    """Playbacks in Jellyfin."""
    return mediabrowser("Jellyfin", u, {"Authorization": f'MediaBrowser Token="{key("JELLYFIN_API_KEY")}"'})


def emby(u, key):
    """Playbacks in Emby."""
    return mediabrowser("Emby", u, {"X-Emby-Token": key("EMBY_API_KEY")})


QBIT = {"downloading": Text("downloading"), "forcedDL": Text("downloading"), "metaDL": Text("looking for details"), "forcedMetaDL": Text("looking for details"), "stalledDL": Text("waiting for sources"), "queuedDL": Text("waiting"), "checkingDL": Text("being checked"),
        "uploading": Text("seeding"), "forcedUP": Text("seeding"), "stalledUP": Text("seeding"), "error": Text("error"), "missingFiles": Text("files missing"), "moving": Text("being moved")}


def speed(bps):
    """Bytes per second as a data rate."""
    return Number(num(bps) * 8 / 1e6, 1, "Mbit/s")


def torrents(app, rows, down, up, waiting):
    """Downloads of a torrent program in the common form. rows: (title, state, progress, received per second, sent per second, faulty, loading)."""
    rows = sorted(rows, key=lambda x: (not x[5], not x[6], -x[3], -x[4]))[:50]
    return {"kpis": [[Text("Receive"), speed(down)], [Text("Send"), speed(up)], [Text("Downloading"), sum(x[6] for x in rows)], [Text("Waiting"), waiting]],
            "items": [item(t, state, pct, speed(rx) if load else f"↑ {speed(tx)}", "bad" if bad else "") for t, state, pct, rx, tx, bad, load in rows],
            "downloads": [{"app": app, "title": t, "pct": pct, "sub": state, "bps": rx} for t, state, pct, rx, _, bad, load in rows if load and not bad][:5]}


def qbittorrent(u, key):
    """Torrents in qBittorrent."""
    who = (key("QBITTORRENT_USER"), key("QBITTORRENT_PASSWORD"))

    def sign_in():
        """The cookie of a new session."""
        with ask(f"{u}/api/v2/auth/login", {"Referer": u}, data=urllib.parse.urlencode({"username": who[0], "password": who[1]}).encode()) as r:
            if r.read(20).strip() == b"Fails.":   # older versions refuse with 200
                raise urllib.error.HTTPError(u, 401, "", None, None)
            return (r.headers.get("Set-Cookie") or "").split(";")[0]

    def query(cookie):
        """Speeds and torrents that are not finished or are busy."""
        h = {"Cookie": cookie} if cookie else {}
        return get(f"{u}/api/v2/transfer/info", h), get(f"{u}/api/v2/torrents/info?filter=downloading&limit=100", h), get(f"{u}/api/v2/torrents/info?filter=active&limit=100", h), get(f"{u}/api/v2/torrents/info?filter=errored&limit=20", h)
    info, *lists = session(("qbittorrent", u, *who), sign_in, query)
    rows = {t["hash"]: t for part in lists for t in part}.values()
    wait = sum(t["state"] in ("queuedDL", "stalledDL", "checkingDL", "metaDL") for t in rows)
    return torrents("qBittorrent", [(t["name"], QBIT.get(t["state"], Text("stopped|torrent")), round(100 * num(t["progress"]), 1), num(t["dlspeed"]), num(t["upspeed"]), t["state"] in ("error", "missingFiles"),
                                     t["state"] in ("downloading", "forcedDL")) for t in rows], info["dl_info_speed"], info["up_info_speed"], wait)


def transmission(u, key):
    """Torrents in Transmission."""
    who = (key("TRANSMISSION_USER"), key("TRANSMISSION_PASSWORD"))
    body = json.dumps({"method": "torrent-get", "arguments": {"fields": ["name", "status", "percentDone", "rateDownload", "rateUpload", "errorString"]}}).encode()
    place = ("transmission", u)
    for _ in range(2):
        try:
            with ask(f"{u}/transmission/rpc", {"X-Transmission-Session-Id": _sessions.get(place, ""), "Content-Type": "application/json"}, who if who[0] else None, body) as r:
                rows = json.load(r)["arguments"]["torrents"]
            break
        except urllib.error.HTTPError as e:
            # The first answer names the session every request has to carry
            if e.code != 409 or not e.headers.get("X-Transmission-Session-Id"):
                raise
            _sessions[place] = e.headers["X-Transmission-Session-Id"]
    else:
        raise Faulty(Text("cannot sign in"))
    words = {0: Text("stopped|torrent"), 1: Text("waiting for a check"), 2: Text("being checked"), 3: Text("waiting"), 4: Text("downloading"), 5: Text("waiting"), 6: Text("seeding")}
    busy = [t for t in rows if t["status"] in (1, 2, 3, 4) or t["errorString"] or t["rateUpload"]]
    return torrents("Transmission", [(t["name"], t["errorString"] or words.get(t["status"], ""), round(100 * num(t["percentDone"]), 1), num(t["rateDownload"]), num(t["rateUpload"]), bool(t["errorString"]), t["status"] == 4) for t in busy],
                    sum(num(t["rateDownload"]) for t in rows), sum(num(t["rateUpload"]) for t in rows), sum(t["status"] in (1, 3) for t in rows))


def pihole(u, key):
    """Queries in Pi-hole from version 6 on."""
    password = key("PIHOLE_PASSWORD")

    def sign_in():
        """The id of a new session, empty if Pi-hole has no password."""
        with ask(f"{u}/api/auth", {"Content-Type": "application/json"}, data=json.dumps({"password": password}).encode()) as r:
            return json.load(r)["session"].get("sid") or ""

    def query(sid):
        """Statistics and state."""
        h = {"X-FTL-SID": sid} if sid else {}
        return get(f"{u}/api/stats/summary", h), get(f"{u}/api/dns/blocking", h)
    try:
        d, state = session(("pihole", u, password), sign_in, query) if password else query("")
    except urllib.error.HTTPError as e:
        if password or e.code != 401:
            raise
        raise Faulty(Text("Password needed. Without one Pi-hole only answers at its IP address"))
    q, on = d["queries"], state.get("blocking") == "enabled"
    return {"kpis": [[Text("Queries"), q["total"]], [Text("Blocked queries"), Number(num(q["percent_blocked"]), 1, "%")], [Text("Devices"), d["clients"]["active"]], [Text("Domains on lists"), d["gravity"]["domains_being_blocked"]]],
            "items": [] if on else [item(Text("Blocking is off"), tone="warn")]}


def tracearr(u, key):
    """Playbacks in Tracearr."""
    d = get(f"{u}/api/v1/public/streams", {"Authorization": f"Bearer {key('TRACEARR_API_KEY')}"})
    rows = d.get("data", d) if isinstance(d, dict) else d
    rows = rows if isinstance(rows, list) else []
    s = d.get("summary") or {} if isinstance(d, dict) else {}
    items = [item(": ".join(x for x in (r.get("showTitle"), r.get("mediaTitle")) if x) or "?", " · ".join(str(x) for x in (r.get("username"), r.get("serverName")) if x),
                  right="Transcode" if r.get("isTranscode") else Text("Direct")) for r in rows]
    return {"kpis": [[Text("Streams"), s.get("total", len(rows))], [Text("Transcodes"), s.get("transcodes", sum(bool(r.get("isTranscode")) for r in rows))]], "items": items}


def tdarr(u, key):
    """Conversions in Tdarr."""
    items, nodes = [], get(f"{u}/api/v2/get-nodes")
    for n in nodes.values():
        for w in (n.get("workers") or {}).values():
            items.append(item(os.path.basename(str(w.get("file", "?"))), texts.join(" · ", (w.get("workerType", ""), f"{num(w.get('fps')):.0f} fps", Text("{0} left", w.get("ETA", "?")))),
                              num(w.get("percentage"))))
    queue = sum(num(v) for n in nodes.values() for v in (n.get("queueLengths") or {}).values())
    return {"kpis": [[Text("Active"), len(items)], [Text("Waiting"), int(queue)], [Text("Nodes"), len(nodes)]], "items": items, "jobs": items}


ARR = {"downloading": Text("being downloaded"), "importPending": Text("import pending"), "importBlocked": Text("import blocked"), "importing": Text("being imported"), "imported": Text("imported"),
       "failedPending": Text("failed"), "failed": Text("failed"), "queued": Text("waiting"), "paused": Text("paused"), "completed": Text("finished"), "delay": Text("delayed")}


def arr(name):
    """The adapter for Sonarr and Radarr, which share their interface."""
    def run(u, key):
        """Queue and messages of one instance."""
        h = {"X-Api-Key": key(name)}
        q, health = get(f"{u}/api/v3/queue?pageSize=30", h), get(f"{u}/api/v3/health", h)
        rows = q.get("records", [])
        items = [item(x.get("message", "?"), Text("System message"), tone="bad" if x.get("type") == "error" else "warn") for x in health]
        items += [item(r.get("title", "?"), ARR.get(r.get("trackedDownloadState") or r.get("status"), str(r.get("trackedDownloadState") or r.get("status", ""))),
                       round(100 * (1 - num(r.get("sizeleft")) / num(r["size"])), 1) if num(r.get("size")) else None, r.get("timeleft") or "",
                       "warn" if r.get("trackedDownloadStatus") == "warning" else "") for r in rows]
        return {"kpis": [[Text("Queue"), q.get("totalRecords", len(rows))], [Text("Messages"), len(health)]], "items": items}
    return run


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Takes a redirect as the answer."""

    def redirect_request(self, *args):
        """Follows none."""
        return None


def reachable(u, key):
    """Any service with a web address: does it answer, and how fast? Nothing secret is sent, so a certificate of its own is fine."""
    trust = ssl.create_default_context()
    trust.check_hostname, trust.verify_mode = False, ssl.CERT_NONE
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=trust))
    start = time.monotonic()
    try:
        with opener.open(urllib.request.Request(u, headers={"User-Agent": "GiggleScope"}), timeout=8) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
        e.close()
    if code >= 500:
        raise Faulty(Text("answers with HTTP {0}", code))
    return {"kpis": [[Text("State"), Text("reachable")], [Text("Response time"), f"{(time.monotonic() - start) * 1000:.0f} ms"]]}


# Credentials a program can do without
OPTIONAL = {"plex": ["PLEX_TOKEN"], "transmission": ["TRANSMISSION_USER", "TRANSMISSION_PASSWORD"]}
# Id, display name, usual container name, required credentials, seconds between queries, adapter
KNOWN = [
    ("sabnzbd", "SABnzbd", "sabnzbd", ["SABNZBD_API_KEY"], 4, sabnzbd),
    ("plex", "Plex", "plex", [], 5, plex),
    ("emby", "Emby", "emby", ["EMBY_API_KEY"], 5, emby),
    ("qbittorrent", "qBittorrent", "qbittorrent", ["QBITTORRENT_USER", "QBITTORRENT_PASSWORD"], 5, qbittorrent),
    ("transmission", "Transmission", "transmission", [], 5, transmission),
    ("pihole", "Pi-hole", "pihole", ["PIHOLE_PASSWORD"], 30, pihole),
    ("jellyfin", "Jellyfin", "jellyfin", ["JELLYFIN_API_KEY"], 5, jellyfin),
    ("tracearr", "Tracearr", "tracearr", ["TRACEARR_API_KEY"], 10, tracearr),
    ("sonarr", "Sonarr", "sonarr", ["SONARR_API_KEY"], 15, arr("SONARR_API_KEY")),
    ("radarr", "Radarr", "radarr", ["RADARR_API_KEY"], 15, arr("RADARR_API_KEY")),
    ("tdarr", "Tdarr", "tdarr", [], 10, tdarr),
    ("generic", Text("Other service"), "", [], 30, reachable),
]


def described():
    """({id: definition}, [what is wrong with a file]) of the services described in a file."""
    return definitions.load({k[0] for k in KNOWN}, get, reachable)


def describe(ident, text):
    """The definition in a text from the settings page. Raises Faulty with the reason."""
    d = definitions.build(ident, text, {k[0] for k in KNOWN}, get, reachable)
    if isinstance(d, Faulty):
        raise d
    return d


def kind_of(d):
    """A definition in the form of KNOWN."""
    return d.id, d.name, d.container, list(d.secrets.values()), d.every, d.query


def kinds():
    """Every kind of service: those in code, then those from files, the one for any service last."""
    files = [kind_of(d) for d in described()[0].values()]
    return sorted(KNOWN[:-1] + files, key=lambda k: k[1].lower()) + KNOWN[-1:]


def missing(u, key):
    """Stands in for a service whose file is gone or faulty."""
    raise Faulty(Text("The description of this service is missing or faulty"))


def configured():
    """All services with an address: from the environment with the usual name as id, then from the settings page.

    container is what somebody chose: a name, @other for another device, @server for this server without a container or
    nothing. usual is the name such a container mostly has.
    """
    known = kinds()
    out = [{"id": sid, "kind": sid, "name": name, "container": config.service(sid, "CONTAINER"), "usual": cont, "url": url, "need": need, "every": every, "fn": fn, "locked": True,
            "key": config.secret if any(sid == k[0] for k in KNOWN) else lambda n: os.environ.get(n, "")}
           for sid, name, cont, need, every, fn in known if sid != "generic" and (url := config.service(sid, "URL"))]
    taken, by_id = {s["id"] for s in out}, {k[0]: k for k in known}
    for s in config.SERVICES:
        if s["id"] not in taken:
            _, _, usual, need, every, fn = by_id.get(s["kind"], ("", "", "", [], 60, missing))
            out.append({**{k: s[k] for k in ("id", "kind", "name", "container", "url")}, "usual": usual, "need": need, "every": every, "fn": fn, "key": lambda n, own=s["secrets"]: own.get(n, ""), "locked": False})
    return out


def problem(e):
    """A failed query in words. Error texts may contain the address including the key, so only the kind is shown."""
    if isinstance(e, Faulty):
        return texts.reason(e)
    if isinstance(e, urllib.error.HTTPError):
        return Text("credentials rejected") if e.code in (401, 403) else Text("answers with HTTP {0}", e.code)
    cause = getattr(e, "reason", e)
    for kind, text in ((ConnectionRefusedError, Text("not reachable, connection refused")), (TimeoutError, Text("no answer")), (socket.gaierror, Text("name not found")), (ssl.SSLCertVerificationError, Text("certificate not valid"))):
        if isinstance(cause, kind):
            return text
    if getattr(cause, "errno", None) in (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EHOSTDOWN):
        return Text("device not reachable")
    return Text("query failed ({0})", type(cause).__name__)


# Seconds before each of the five further attempts after a failure
OFFLINE = (10, 30, 60, 120, 300)
# Many programs lock out an address after a few wrong passwords, hence the long breaks
REFUSED = (60, 300, 900, 1800, 3600)
LATER = 600   # between two attempts once a service counts as offline


class Services:
    """Queries every configured service in a thread of its own."""
    def __init__(self, collector, active=True):
        """Starts the queries. A service without an address does not appear at all."""
        self.col, self.state, self.wake = collector, {}, {}
        self.ips, self.found = {}, {}   # addresses and detected containers of the services
        self.ran = lambda name: False   # main.py puts in a function that knows the containers of earlier times
        for s in configured() if active else []:
            lacks = [n for n in s["need"] if not s["key"](n)]
            self.state[s["id"]] = {**{k: s[k] for k in ("id", "kind", "name", "container", "usual", "url")}, "state": "setup" if lacks else "wait", "missing": lacks, "kpis": [], "items": []}
            if not lacks:
                self.wake[s["id"]] = threading.Event()
                threading.Thread(target=self._loop, args=(s,), daemon=True).start()

    def _loop(self, s):
        """Queries one service, less often while nobody is watching and with growing breaks after failures.

        After five further attempts the service counts as lost, which raises an alert. One that is offline is still asked now
        and then, refused credentials are not sent again until somebody asks for it.
        """
        fails, since, wake = {}, 0, self.wake[s["id"]]
        base = {k: self.state[s["id"]][k] for k in ("id", "kind", "name", "container", "usual", "url", "missing")}
        while True:
            if fails or s["id"] not in self.ips:
                self._resolve(s)
            try:
                self.state[s["id"]] = {**base, "state": "ok", "items": [], **s["fn"](s["url"], s["key"]), "t": time.time()}
                fails, since = {}, 0
                idle = time.time() - self.col.last_view > 20
                pause = max(s["every"], 30) if idle else s["every"]
            except Exception as e:
                refused = isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 429)
                n = fails[refused] = fails.get(refused, 0) + 1
                since, steps = since or time.time(), REFUSED if refused else OFFLINE
                lost = n > len(steps)
                pause = steps[n - 1] if not lost else None if refused else LATER
                self.state[s["id"]] = {**base, "state": "error", "error": problem(e), "kpis": [], "items": [], "since": since, "lost": lost, "refused": refused,
                                       "tries": min(n, len(steps)), "next": time.time() + pause if pause else 0}
            if wake.wait(pause):
                wake.clear()
                fails = {}

    def _resolve(self, s):
        """Notes the addresses behind the name in the address of a service."""
        try:
            self.ips[s["id"]] = {x[4][0].split("%")[0] for x in socket.getaddrinfo(urllib.parse.urlsplit(s["url"]).hostname, None, type=socket.SOCK_STREAM)}
        except (OSError, UnicodeError):
            pass

    def place(self, s):
        """Where a service runs: (container, other, server or nothing if unknown, name of the container)."""
        want, running = s["container"], {c["name"]: c for c in list(self.col.containers.values())}
        if want in ("@other", "@server"):
            return want[1:], ""
        if want in running or want and self.ran(want):
            return "container", want
        url, ips = urllib.parse.urlsplit(s["url"]), self.ips.get(s["id"], set())
        port = f":{url.port or (443 if url.scheme == 'https' else 80)}→"
        scopes = {scope_of(ipaddress.ip_address(ip), getattr(self.col, "prefixes", ())) for ip in ips}
        hit = next((n for n, c in running.items() if n == url.hostname or ips & set(c["ips"])), None)
        if not hit and "internal" in scopes:
            hit = next((n for n, c in running.items() if any(port in p and p.endswith("/tcp") for p in c["ports"])), None)
        if hit:
            self.found[s["id"]] = hit
        # A container that was found before and is gone now has stopped
        if hit := hit or self.found.get(s["id"]):
            return "container", hit
        if scopes == {"LAN"}:
            return "other", ""
        if s["usual"] in running or s["usual"] and self.ran(s["usual"]):
            return "container", s["usual"]
        return "server" if "internal" in scopes else "", ""

    def retry(self, ident):
        """Asks a service again at once. Returns whether it exists."""
        if ident in self.wake:
            self.wake[ident].set()
        return ident in self.wake

    def snapshot(self):
        """All services for the page, playbacks and downloads collected."""
        st = [{**s, **dict(zip(("place", "container"), self.place(s)))} for s in list(self.state.values())]
        names = {ip: c["name"] for c in self.col.containers.values() for ip in c["ips"]}
        # Programs know other containers only by their address
        st = [{**s, "items": [{**i, "sub": texts.join(" · ", [names.get(x, x) for x in texts.split(i["sub"], " · ")])} for i in s["items"]]} for s in st]
        # Only the TV server knows channel and data rate. They can be matched only when there is exactly one candidate
        px = next((s for s in st if s["id"] == "plex"), {})
        plex_tv = [x for s in st for x in s.get("live", []) if names.get(x["host"]) == px.get("container")]
        live = [x for x in px.get("streams", []) if x["live"]]
        if len(plex_tv) == len(live) == 1:
            c, x = plex_tv[0], live[0]
            fixed = {**x, "title": Text("Live TV {0}: {1}", c["channel"], x["title"].values[0]), "kbps": x["kbps"] or (None if x["video"] else round(c["kbps"]) or None)}
            px = {**px, "streams": [fixed if y is x else y for y in px["streams"]]}
        st = [px if s["id"] == "plex" else s for s in st]
        pick = lambda k: [x for s in st for x in s.get(k, [])]
        return {"services": [{k: v for k, v in s.items() if k not in ("streams", "downloads", "jobs", "live", "who", "usual")} for s in st],
                "streams": pick("streams"), "downloads": pick("downloads"), "jobs": pick("jobs")}
