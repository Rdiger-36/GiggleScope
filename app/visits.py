"""Who accesses the server? Evaluates the logs of the reverse proxy, the login service and SSH, plus direct connections.

Container logs often reach back a few hours only. That is why GiggleScope counts itself: one row per hour, address
and website. Requested subpages are not stored, for Samba only the folders and no file names.
"""
import datetime as dt
import glob
import ipaddress
import json
import os
import re
import socket
import sqlite3
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.request

import access
import config
import modules
import texts
from collector import DOCKER, FOUND_NETS, connections, own_prefixes, read, scope_of, sockets
from geo import Geo
from host import ROOT, find, journal
from logs import clean
from smb import Samba

DAYS = config.VISIT_DAYS
PROXY, LOGIN = config.PROXY_CONTAINER, config.AUTH_CONTAINER
PORTS = {139: "File sharing (Samba)", 445: "File sharing (Samba)", **config.PORT_NAMES}
SSHD = re.compile(r"^(\S+) \S+ sshd(?:-session)?\[\d+\]: (.*)")
SSH_OK = re.compile(r"Accepted (\S+) for (\S+) from (\S+) port")
SSH_BAD = re.compile(r"(?:Failed \S+ for|Invalid user|Connection (?:closed|reset) by authenticating user) (?!invalid user)(\S*) ?(?:from )?([0-9a-fA-F.:]+) port")
SSH_NONE = re.compile(r"Connection (?:closed|reset) by ([0-9a-fA-F.:]+) port")
KINDS = ("ok", "redir", "denied", "missing", "error")
DEVICES = [("HomeAssistant", "Home Assistant"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("AppleTV|Apple TV|tvOS", "Apple TV"), ("Android.*TV|BRAVIA|GoogleTV", "Android TV"), ("Android", "Android"),
           ("Macintosh|Mac OS X|macOS", "Mac"), ("Windows", "Windows-PC"), ("CrOS", "Chromebook"), ("Linux|X11", "Linux")]
BOTS = re.compile(r"(?i)([\w.-]*(?:bot|crawler|spider|inspect|scan|zgrab|nuclei|masscan|curl|wget|python-requests|python-httpx|aiohttp|go-http-client|okhttp|java|headless)[\w.-]*)")


def from_terminal(ip):
    """Does the address belong to the network of the built-in terminal?"""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a.version == n.version and a in n for n in config.TERMINAL_NET)


def ssh_event(msg):
    """(user, address, how, worked) from a message of sshd, None if it is about something else."""
    if a := SSH_OK.search(msg):
        return a[2], a[3], "SSH: key" if a[1] == "publickey" else "SSH: password", 1
    if a := SSH_BAD.search(msg):
        return a[1], a[2], "SSH", 0
    if a := SSH_NONE.search(msg):
        return "", a[1], "SSH: disconnected without signing in", 0
    return None


def kind(code):
    """Sorts a status code into one of KINDS."""
    if code < 300 or code in (304, 499):   # 499: the visitor hung up
        return "ok"
    if code < 400:
        return "redir"
    if code in (401, 403, 407, 429, 444):
        return "denied"
    return "missing" if code < 500 else "error"


def moment(s):
    """Docker and syslog: a time with up to nine decimal places, the result is in nanoseconds."""
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)", s)
    base = dt.datetime.fromisoformat(m[1] + ("+00:00" if m[3] == "Z" else m[3]))
    return int(base.timestamp()) * 10**9 + int((m[2] or "0")[:9].ljust(9, "0"))


def frames(resp):
    """Docker packs every line into a block with an 8 byte header."""
    while len(head := resp.read(8)) == 8:
        yield resp.read(int.from_bytes(head[4:], "big")).decode(errors="replace")


def ptr(ip):
    """Device name from the router, which knows the names of its clients."""
    name = b"".join(bytes([len(x)]) + x.encode() for x in ipaddress.ip_address(ip).reverse_pointer.split(".")) + b"\0"
    q = struct.pack(">HHHHHH", 7, 256, 1, 0, 0, 0) + name + struct.pack(">HH", 12, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(1.5)
        s.connect((config.ROUTER_IP, 53))
        s.send(q)
        r = s.recv(1500)
    if r[3] & 15 or not struct.unpack(">H", r[6:8])[0]:
        return ""
    i, out = len(q) + 12, []   # pointer to the question, type, class, lifetime, length
    while i < len(r) and 0 < r[i] < 64:
        out.append(r[i + 1:i + 1 + r[i]].decode(errors="replace"))
        i += r[i] + 1
    return clean(out[0], 60) if out else ""


def device(agent):
    """(device, is it a bot) from a browser identification."""
    m = BOTS.search(agent)
    if m and "HomeAssistant" not in agent:
        return clean(m[1], 40), True
    return next((n for rx, n in DEVICES if re.search(rx, agent)), ""), False


class Visits:
    """Collects who accessed what and evaluates it."""
    def __init__(self, path, collector, health, services):
        """Opens the database and starts one background loop per source."""
        self.col, self.health, self.svc, self.lock = collector, health, services, threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS visits (h INTEGER, ip TEXT, src TEXT, site TEXT, ok INTEGER, redir INTEGER, denied INTEGER, missing INTEGER, error INTEGER, bytes INTEGER, first INTEGER, last INTEGER, PRIMARY KEY (h, ip, src, site)) WITHOUT ROWID;
          CREATE TABLE IF NOT EXISTS hints (h INTEGER, ip TEXT, site TEXT, PRIMARY KEY (h, ip, site)) WITHOUT ROWID;
          CREATE TABLE IF NOT EXISTS agents (ip TEXT, agent TEXT, last INTEGER, PRIMARY KEY (ip, agent)) WITHOUT ROWID;
          CREATE TABLE IF NOT EXISTS users (ip TEXT, user TEXT, app TEXT, last INTEGER, PRIMARY KEY (ip, user, app)) WITHOUT ROWID;
          CREATE TABLE IF NOT EXISTS logins (h INTEGER, ip TEXT, user TEXT, what TEXT, ok INTEGER, n INTEGER, last INTEGER, PRIMARY KEY (h, ip, user, what, ok)) WITHOUT ROWID;
          CREATE TABLE IF NOT EXISTS devices (ip TEXT PRIMARY KEY, mac TEXT, name TEXT, asked INTEGER, last INTEGER) WITHOUT ROWID;
          CREATE TABLE IF NOT EXISTS smb (h INTEGER, ip TEXT, share TEXT, path TEXT, user TEXT, forced INTEGER, folder TEXT, wr INTEGER, last INTEGER, PRIMARY KEY (h, ip, share, user, folder)) WITHOUT ROWID;
          CREATE TABLE IF NOT EXISTS state (k TEXT PRIMARY KEY, v TEXT) WITHOUT ROWID;""")
        # Up to 0.1.3 the server itself was called intern
        for table in ("visits", "hints", "agents", "users", "logins", "smb"):
            self.db.execute(f"UPDATE OR REPLACE {table} SET ip = 'internal' WHERE ip = 'intern'")
        self.db.commit()
        self.pos = {k: json.loads(v) for k, v in self.db.execute("SELECT k, v FROM state")}
        self.geo = Geo(config.GEOIP_DIR or os.path.dirname(config.CROWDSEC_DB))
        self.errors, self.seen, self.names, self.cache, self.known = {}, {}, {}, {}, {}
        self.mine, self.born, self.nets = set(), time.time(), 0
        self.smb, self.folders, self.flushed = Samba(collector.users, lambda pid: self._peers(pid)), {}, 0
        self._own()
        jobs = [(self._tidy, 3600)]   # also while switched off, so that old addresses do not stay forever
        if modules.on("visits"):
            jobs += [(self._people, 60)]
            ways = {"proxy": (self._web, 15), "login": (self._auth, 15), "ssh": (self._ssh, 15), "direct": (self._direct, 30), "samba": (self._smb, 4)}
            jobs += [ways[source] for source in modules.sources("visits")]
        for fn, every in jobs:
            threading.Thread(target=self._loop, args=(fn, every), daemon=True).start()

    def _loop(self, fn, every):
        """Repeats a query and notes when it fails."""
        name = fn.__name__
        while True:
            try:
                fn()
                self.errors.pop(name, None)
            except Exception as e:
                if name not in self.errors:
                    print(f"Visits ({name}): {type(e).__name__}: {e}", flush=True)
                self.errors[name] = True
            time.sleep(max(every, 30) if name in self.errors else every)

    # ---------- Collecting ----------
    def scope(self, ip):
        """internal: the server itself and its containers."""
        if from_terminal(ip):
            return "LAN"   # sign-ins through the built-in terminal should be visible
        if len(FOUND_NETS) != self.nets:   # Docker has a new network, some addresses may belong to it
            self.nets = len(FOUND_NETS)
            self.known.clear()
        if ip not in self.known:
            if len(self.known) > 20000:
                self.known.clear()
            a = ipaddress.ip_address(ip)
            a = getattr(a, "ipv4_mapped", None) or a
            own = a.version == 6 and (any(a in n for n in config.DOCKER_NETS_V6) or a.is_link_local) or str(a) in self.mine
            self.known[ip] = "internal" if own else scope_of(a, self.col.prefixes)
        return self.known[ip]

    def site(self, name):
        """Known websites only, otherwise any attacker could fill the list with made-up names."""
        name = name.lower().rstrip(".")
        return name if name and name == config.SITE_DOMAIN or name in self.health.names else ""

    def lines(self, container, key):
        """New lines since the last time, across a restart of GiggleScope as well."""
        if not self.health.names and time.time() - self.born < 300:
            return   # requests can only be assigned once the websites are known
        since = self.pos.get(key) or int((time.time() - DAYS * 86400) * 1e9)
        # Caddy writes its requests to the error output
        errors = key == "auth" or any("caddy" in c["image"] for c in self.col.containers.values() if c["name"] == container)
        url = f"{DOCKER}/containers/{container}/logs?stdout=1&stderr={int(errors)}&timestamps=1&since={since // 10**9}.{since % 10**9:09d}"
        with urllib.request.urlopen(url, timeout=60) as r:
            for f in frames(r):
                t, _, text = f.partition(" ")
                try:
                    t = moment(t)
                except (TypeError, ValueError):
                    continue
                if t > since:
                    yield t, text

    def files(self, pos):
        """New lines of the files in PROXY_LOGS inside the proxy container. Notes in pos how far each was read."""
        pid = next((g["pid"] for g in self.col.snap.get("groups", []) if g["name"] == PROXY and g.get("pid")), None)
        if not pid or not self.health.names and time.time() - self.born < 300:
            return
        oldest = int((time.time() - DAYS * 86400) * 1e9)
        for path in sorted({p for pattern in config.PROXY_LOGS for p in glob.glob(f"/proc/{pid}/root{pattern}")}):
            name = path.split("/root", 1)[1]
            with open(path, "rb") as f:
                st = os.fstat(f.fileno())
                ino, off = pos.get(name, (st.st_ino, max(0, st.st_size - 50_000_000)))
                f.seek(off if ino == st.st_ino and off <= st.st_size else 0)
                off = f.tell()
                for raw in f:
                    if not raw.endswith(b"\n"):
                        break   # still being written
                    off += len(raw)
                    text = raw.decode(errors="replace").rstrip()
                    t = access.when(text)
                    if t and t > oldest:
                        yield t, text
                pos[name] = [st.st_ino, off]

    def write(self, key, pos, visits=None, hints=(), agents=(), users=(), logins=None):
        """Adds up counters and stores how far a log was read, in one transaction."""
        with self.lock, self.db:
            if visits:
                self.db.executemany("""INSERT INTO visits VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET ok=ok+excluded.ok, redir=redir+excluded.redir, denied=denied+excluded.denied,
                    missing=missing+excluded.missing, error=error+excluded.error, bytes=bytes+excluded.bytes, last=max(last, excluded.last)""", [(*k, *v) for k, v in visits.items()])
            self.db.executemany("INSERT OR IGNORE INTO hints VALUES (?,?,?)", hints)
            self.db.executemany("INSERT INTO agents VALUES (?,?,?) ON CONFLICT DO UPDATE SET last=excluded.last", agents)
            self.db.executemany("INSERT INTO users VALUES (?,?,?,?) ON CONFLICT DO UPDATE SET last=max(last, excluded.last)", users)
            if logins:
                self.db.executemany("INSERT INTO logins VALUES (?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n, last=max(last, excluded.last)", [(*k, *v) for k, v in logins.items()])
            if key:
                self.db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, json.dumps(pos)))
                self.pos[key] = pos

    def _web(self):
        """Requests from the log of the reverse proxy."""
        last, visits, agents, users, pos = 0, {}, {}, {}, dict(self.pos.get("files") or {})
        for ns, text in self.files(pos) if config.PROXY_LOGS else self.lines(PROXY, "web"):
            last = max(last, ns)
            found = access.request(text)
            if not found:
                continue
            ip, user, code, size, ref, agent, host = found
            try:
                scope = self.scope(ip)
            except ValueError:
                continue
            t = ns // 10**9
            if scope == "internal":
                ip, site = "internal", ""
            else:
                r = re.match(r"https?://([\w.-]+)", ref)
                site = self.site(host) if host else self.site(r[1]) if r else ""
                if len(agent) > 5 and len([1 for a in agents if a[0] == ip]) < 5:
                    agents[ip, clean(agent, 250)] = t
                # The name in the log is merely claimed by the visitor, so it counts only within the LAN and on success
                if user not in ("-", "") and scope == "LAN" and code < 300:
                    users[ip, clean(user, 80), "Website"] = t
            v = visits.setdefault((t // 3600 * 3600, ip, "web", site), [0] * 6 + [t, t])
            if code < 500 or not any(q in text for q in config.QUIET_REQUESTS):
                v[KINDS.index(kind(code))] += 1
            v[5] += size
            v[7] = max(v[7], t)
        if last or pos != (self.pos.get("files") or {}):
            self.write(*(("files", pos) if config.PROXY_LOGS else ("web", last)), visits, agents=[(*k, t) for k, t in agents.items()], users=[(*k, t) for k, t in users.items()])

    def _auth(self):
        """Sign-ins and checks from the log of the login service."""
        last, hints, users, logins = 0, set(), {}, {}
        for ns, text in self.lines(LOGIN, "auth"):
            last, t = max(last, ns), ns // 10**9
            what, *rest = access.login(text) or [None]
            try:
                if what == "check":
                    user, ip, site = rest
                    if self.scope(ip) != "internal":
                        if s := self.site(site):
                            hints.add((t // 3600 * 3600, ip, s))
                        if user:
                            users[ip, clean(user, 80), "Authelia"] = t
                elif what == "login":
                    user, ip, how, ok, service = rest
                    ip = str(ipaddress.ip_address(ip))
                    k = (t // 3600 * 3600, ip, clean(user, 80), f"{service}: {how}", int(ok))
                    logins[k] = [logins.get(k, [0])[0] + 1, t]
                    if ok and service != "Authelia" and user and self.scope(ip) != "internal":   # Authelia names the user with every check
                        users[ip, clean(user, 80), service] = t
            except ValueError:
                continue   # no valid address
        if last:
            self.write("auth", last, hints=hints, users=[(*k, t) for k, t in users.items()], logins=logins)

    def _ssh(self):
        """Sign-ins from the log file of the host, or from the journal where there is none with exact times."""
        path = find("/var/log/auth.log", "/var/log/secure")
        if path and re.match(r"\d{4}-\d\d-\d\dT", read(path)[:20]):
            key, pos, lines = "ssh", *self.ssh_file(path)
        else:
            key, pos, lines = "sshj", *self.ssh_journal()
        logins, users = {}, {}
        for t, msg in lines:
            if not (found := ssh_event(msg)):
                continue
            user, ip, what, ok = found
            try:
                if self.scope(ip) == "internal":
                    continue
            except ValueError:
                continue
            k = (t // 3600 * 3600, ip, clean(user, 80), what, ok)
            logins[k] = [logins.get(k, [0])[0] + 1, t]
            if ok:
                users[ip, clean(user, 80), "SSH"] = t
        if pos != self.pos.get(key):
            self.write(key, pos, users=[(*k, t) for k, t in users.items()], logins=logins)

    def ssh_file(self, path):
        """(position, new lines as (time, message)) of a log file, across a rotation."""
        pos = self.pos.get("ssh") or [0, 0]
        parts = [(path, 0)]
        st = os.stat(path)
        if st.st_ino == pos[0] and st.st_size >= pos[1]:
            parts = [(path, pos[1])]
        elif pos[0] and os.path.exists(path + ".1") and os.stat(path + ".1").st_ino == pos[0]:
            parts.insert(0, (path + ".1", pos[1]))   # rest of the file that was just rotated
        out, off = [], 0
        for p, off in parts:
            with open(p, "rb") as f:
                f.seek(off)
                for raw in f:
                    if not raw.endswith(b"\n"):
                        break
                    off += len(raw)
                    if m := SSHD.match(raw.decode(errors="replace")):
                        try:
                            out.append((moment(m[1]) // 10**9, m[2]))
                        except (TypeError, ValueError):
                            continue
        return [st.st_ino, off], out

    def ssh_journal(self):
        """(position, new messages as (time, message)) of the systemd journal."""
        pos, out = self.pos.get("sshj"), []
        r = subprocess.run(["journalctl", "-D", journal(), "-o", "json", "--output-fields=MESSAGE", "-q", "-t", "sshd", "-t", "sshd-session",
                            *(["--after-cursor", pos] if pos else ["--since", f"-{DAYS} days"])], capture_output=True, text=True, timeout=60, errors="replace")
        if r.returncode:
            if pos:   # the entry it points to may have been removed
                self.pos.pop("sshj")
            raise OSError(r.stderr.strip()[:200])
        for line in r.stdout.splitlines():
            d = json.loads(line)
            pos = d["__CURSOR"]
            if isinstance(d.get("MESSAGE"), str):
                out.append((int(d["__REALTIME_TIMESTAMP"]) // 10**6, d["MESSAGE"]))
        return pos, out

    def _direct(self):
        """New TCP connections that bypass the reverse proxy, for example Samba or a media server within the LAN."""
        self._own()
        now, t, visits = {}, int(time.time()), {}
        spaces = {"": 1}
        for g in self.col.snap.get("groups", []):
            if g["kind"] == "container" and g["name"] != PROXY and g.get("pid"):
                full = next((c for i, c in self.col.containers.items() if i.startswith(g["id"])), None)
                if full and full["netmode"] != "host" and not full["netmode"].startswith("container:"):
                    spaces[g["name"]] = g["pid"]
        for name, pid in spaces.items():
            ports = {}
            for f in ("tcp", "tcp6"):
                for line in read(f"/proc/{pid}/net/{f}").split("\n")[1:]:
                    p = line.split()
                    if len(p) > 9 and p[3] == "0A":
                        ports[int(p[1].split(":")[1], 16)] = p[9]
            for c in connections(pid, self.col.prefixes):
                if c["lport"] in ports and self.scope(c["ip"]) != "internal":
                    now[c["ip"], c["port"], c["lport"], name or self._service(c["lport"], ports[c["lport"]])] = t
        for k in now:
            v = visits.setdefault((t // 3600 * 3600, k[0], "direct", k[3]), [0] * 6 + [t, t])
            v[0] += k not in self.seen
        self.seen = now
        self.write(None, None, visits)

    def _smb(self):
        """Samba: share, user and folder. Collected every few seconds, written once a minute."""
        t = int(time.time())
        for s in self.smb.scan():
            if self.scope(s["ip"]) == "internal":
                continue
            for folder, wr in (s["folders"] or {"": False}).items():
                k = (t // 3600 * 3600, s["ip"], s["share"], s["path"], s["user"], int(s["forced"]))
                if (*k, folder) not in self.folders and sum(x[:6] == k for x in self.folders) >= 100:
                    folder = folder.split("/")[0]   # for example while whole folder trees are copied
                old = self.folders.get((*k, folder), (0, 0))
                self.folders[*k, folder] = (int(old[0] or wr), t)
        if self.folders and t - self.flushed >= 60:
            with self.lock, self.db:
                self.db.executemany("INSERT INTO smb VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET forced=min(forced, excluded.forced), wr=max(wr, excluded.wr), last=max(last, excluded.last)", [(*k, *v) for k, v in self.folders.items()])
            self.folders, self.flushed = {}, t

    def _peers(self, pid):
        """Remote ends of a process as (address, port)."""
        mine = sockets(pid)
        return [(str(ipaddress.ip_address(c["ip"])), c["port"]) for c in connections(pid, self.col.prefixes) if c["inode"] in mine]

    def named(self, ip):
        """Device name of an address, for IPv6 through the hardware address."""
        with self.lock:
            r = self.db.execute("SELECT mac, name FROM devices WHERE ip = ?", (ip,)).fetchone() or ("", "")
            if not r[1] and r[0]:
                r = self.db.execute("SELECT mac, name FROM devices WHERE mac = ? AND name != '' ORDER BY last DESC", (r[0],)).fetchone() or r
        return r[1] or ""

    def shares(self, pid=None):
        """Samba connections open right now, with device names."""
        return [{**s, "name": self.named(s["ip"])} for s in self.smb.sessions(pid)]

    def _service(self, port, inode):
        """Name of the service behind a port of the host."""
        if port in PORTS:
            return PORTS[port]
        if self.names.get(port, ("",))[0] != inode:
            p = next((p for p in self.col.snap.get("procs", []) if p["kind"] != "kernel" and inode in sockets(p["pid"])), None)
            g = p and next((g for g in self.col.snap.get("groups", []) if g["id"] == p["group"]), None)
            if not g:
                return f"Port {port}"
            self.names[port] = (inode, g["name"])
        return self.names[port][1]

    def _own(self):
        """Keeps the addresses of the server up to date."""
        # Containers with an address of their own in the LAN belong to the server as well
        mine = {str(ipaddress.ip_address(int(line.split()[0], 16))) for line in read("/proc/net/if_inet6").splitlines()} | {ip for c in self.col.containers.values() for ip in c["ips"]}
        if mine != self.mine:
            self.mine, self.known = mine, {}
            self.col.prefixes = own_prefixes()   # the line gets a new IPv6 network every now and then

    def _people(self):
        """User names from Plex, Jellyfin and Emby, device names and hardware addresses from the LAN."""
        t, users = int(time.time()), {}
        for sid, app in (("plex", "Plex"), ("jellyfin", "Jellyfin"), ("emby", "Emby")):
            for ip, user in self.svc.state.get(sid, {}).get("who", []):
                try:
                    if user and self.scope(ip) != "internal":
                        users[str(ipaddress.ip_address(ip)), clean(user, 80), app] = t
                except ValueError:
                    pass
        r = subprocess.run(["ip", "neigh", "show"], capture_output=True, text=True, timeout=10)
        macs = dict(re.findall(r"^(\S+) dev \S+ lladdr (\S+)", r.stdout, re.M))
        with self.lock:
            asked = dict(self.db.execute("SELECT ip, asked FROM devices"))
            for ip, in self.db.execute("SELECT DISTINCT ip FROM visits WHERE h > ? UNION SELECT ip FROM logins WHERE h > ?", (t - 86400, t - 86400)):
                if ip != "internal" and ":" not in ip:
                    macs.setdefault(ip, "")   # not connected right now, the router still knows the name
        rows = []
        for ip, mac in macs.items():
            if self.scope(ip) != "LAN":
                continue
            name = None
            if config.ROUTER_IP and ":" not in ip and t - (asked.get(ip) or 0) > 6 * 3600:
                try:
                    name = ptr(ip)
                except OSError:
                    pass
            rows.append((ip, mac, name, t if name is not None else 0, t))
        with self.lock, self.db:
            self.db.executemany("""INSERT INTO devices VALUES (?,?,?,?,?) ON CONFLICT DO UPDATE SET mac=coalesce(nullif(excluded.mac, ''), mac), name=coalesce(nullif(excluded.name, ''), name),
                asked=max(asked, excluded.asked), last=excluded.last""", rows)
        self.write(None, None, users=[(*k, x) for k, x in users.items()])

    def _tidy(self):
        """Removes everything older than VISIT_DAYS."""
        old = int(time.time()) - DAYS * 86400
        with self.lock, self.db:
            for table, col in (("visits", "h"), ("hints", "h"), ("logins", "h"), ("smb", "h"), ("agents", "last"), ("users", "last"), ("devices", "last")):
                self.db.execute(f"DELETE FROM {table} WHERE {col} < ?", (old,))
            self.db.execute("DELETE FROM agents WHERE (ip, agent) IN (SELECT ip, agent FROM (SELECT ip, agent, row_number() OVER (PARTITION BY ip ORDER BY last DESC) n FROM agents) WHERE n > 6)")

    # ---------- Evaluating ----------
    def home(self):
        """The public address of the own line from HOME_IP_FILE, if set."""
        found = read(ROOT + config.HOME_IP_FILE).split() if config.HOME_IP_FILE else []
        return found[0] if found else ""

    def snapshot(self, hours):
        """The evaluation for the page, at most 8 seconds old."""
        hours = 24 if hours <= 24 else DAYS * 24
        now = time.time()
        if now - self.cache.get(hours, (0,))[0] > 8:
            self.cache[hours] = (now, self._build(int(now) - hours * 3600, hours))
        return {**self.cache[hours][1], "errors": sorted(self.errors)}

    def _build(self, start, hours):
        """Puts together visitors, sign-ins and totals of a period."""
        h0 = start // 3600 * 3600
        with self.lock:
            q = lambda s, *a: self.db.execute(s, a).fetchall()
            rows = q("SELECT h, ip, src, site, ok, redir, denied, missing, error, bytes, first, last FROM visits WHERE h >= ? ORDER BY h", h0)
            hints, logins = q("SELECT DISTINCT ip, site FROM hints WHERE h >= ?", h0), q("SELECT ip, user, what, ok, n, last FROM logins WHERE h >= ? ORDER BY last DESC", h0)
            agents, users = q("SELECT ip, agent FROM agents ORDER BY last DESC"), q("SELECT ip, user, app FROM users WHERE last >= ? ORDER BY last DESC", start)
            macs = {ip: (mac, name) for ip, mac, name in q("SELECT ip, mac, name FROM devices")}
            files = q("SELECT ip, share, path, user, forced, folder, max(wr), max(last) FROM smb WHERE h >= ? GROUP BY ip, share, path, user, forced, folder ORDER BY max(last) DESC", h0)
            first = q("SELECT min(first) FROM visits WHERE src = 'web'")[0][0]
        named = {mac: name for ip, (mac, name) in macs.items() if name and mac}
        own = {macs[ip][0] for ip in self.mine if ip in macs and macs[ip][0]}
        home, out, line, inside = self.home(), {}, {}, 0

        def hidden(ip):
            """The server itself and its containers do not count as visitors."""
            return not from_terminal(ip) and (ip == "internal" or self.scope(ip) == "internal" or macs.get(ip, ("",))[0] in own)

        def visitor(ip):
            """The entry an address belongs to, created if needed."""
            scope, mac = self.scope(ip), "Terminal" if from_terminal(ip) else macs.get(ip, ("",))[0]
            # Devices change their IPv6 address all the time. Within the LAN the hardware address helps, elsewhere the /64 of the line
            net = "" if scope == "LAN" or ":" not in ip else str(ipaddress.ip_network(ip + "/64", strict=False))
            key = scope == "LAN" and mac or net or ip
            v = out.get(key)
            if not v:
                v = out[key] = {"id": key, "scope": scope, "name": "GiggleScope Terminal" if from_terminal(ip) else macs.get(ip, ("", ""))[1] or named.get(mac, "") if scope == "LAN" else "", "ips": [], "users": [], "agents": [], "sites": {}, "direct": {}, "smb": {}, "logins": [0, 0],
                                **{k: 0 for k in KINDS}, "bytes": 0, "first": 1 << 40, "last": 0, "home": ip == home, **(self.geo.look(ip) if scope == "Internet" else {"city": "", "country": "", "net": ""})}
            if ip not in v["ips"]:
                v["ips"].append(ip)
            return v

        for h, ip, src, site, *n, size, a, b in rows:
            if hidden(ip):
                inside += sum(n)
                continue
            v = visitor(ip)
            v["first"], v["last"] = min(v["first"], a), max(v["last"], b)
            if src == "direct":
                site = texts.recall(site)
                v["direct"][site] = v["direct"].get(site, 0) + n[0]
                continue
            for k, x in zip(KINDS, n):
                v[k] += x
            v["bytes"] += size
            s = v["sites"].setdefault(site, [0, 0])
            s[0] += n[0] + n[1]
            s[1] += n[2] + n[3] + n[4]
            p = line.setdefault(h, [0, 0, 0])
            p[0] += n[0] + n[1]
            p[1] += n[2] + n[3]
            p[2] += n[4]
        entries = []
        for ip, user, what, ok, n, last in logins:
            if hidden(ip):
                continue
            v = visitor(ip)
            v["logins"][0 if ok else 1] += n
            v["first"], v["last"] = min(v["first"], last), max(v["last"], last)
            if len(entries) < 40:
                entries.append({"t": last, "user": user, "what": texts.recall(what), "ok": bool(ok), "n": n, "id": v["id"], "ip": ip})
        for ip, share, path, user, forced, folder, wr, last in files:
            if hidden(ip):
                continue
            v = visitor(ip)
            v["first"], v["last"] = min(v["first"], last), max(v["last"], last)
            # Without a user: a connection with no access going on, belongs to the known entry
            s = v["smb"].setdefault((share, path), {"share": share, "path": path, "users": [], "forced": bool(forced), "folders": {}, "last": 0, "live": False})
            if s["forced"] and not forced and user:   # the real name is known, the preset one no longer counts
                s["forced"], s["users"] = False, []
            if user and user not in s["users"] and bool(forced) == s["forced"]:
                s["users"].append(user)
            s["last"] = max(s["last"], last)
            f = s["folders"].setdefault(folder, [folder, 0, 0])
            f[1], f[2] = max(f[1], wr), max(f[2], last)
        for x in self.smb.live:
            if not hidden(x["ip"]) and (s := visitor(x["ip"])["smb"].get((x["share"], x["path"]))):
                s["live"] = True
        ids = {ip: v for v in out.values() for ip in v["ips"]}
        for ip, site in hints:
            if ip in ids:
                ids[ip]["sites"].setdefault(site, [0, 0])
        for ip, user, app in users:
            if ip in ids and [user, texts.recall(app)] not in ids[ip]["users"]:
                ids[ip]["users"].append([user, texts.recall(app)])
        for ip, agent in agents:
            if ip in ids and agent not in ids[ip]["agents"] and len(ids[ip]["agents"]) < 6:
                ids[ip]["agents"].append(agent)
        for v in out.values():
            found = [device(a) for a in v["agents"]]
            v["device"], v["bot"] = next((d for d in found if d[0]), ("", False))
            v["sites"] = sorted(([k, *x] for k, x in v["sites"].items()), key=lambda s: (not s[0], -s[1] - s[2]))[:40]
            v["smb"] = [{**s, "folders": sorted(s["folders"].values(), key=lambda f: -f[2])[:15], "more": max(0, len(s["folders"]) - 15)} for s in sorted(v["smb"].values(), key=lambda s: (not s["live"], -s["last"]))]
            v["direct"] = sorted(([k, n] for k, n in v["direct"].items()), key=lambda s: -s[1])
        people = sorted(out.values(), key=lambda v: -v["last"])
        good = lambda v: v["ok"] or v["direct"] or v["smb"] or v["logins"][0]
        for e in entries:
            v = out[e["id"]]
            e.update(name=v["name"], scope=v["scope"], city=v["city"], country=v["country"], net=v["net"], home=v["home"])
        total = {"lan": sum(v["scope"] == "LAN" for v in people), "in": sum(v["scope"] != "LAN" and bool(good(v)) for v in people), "out": sum(v["scope"] != "LAN" and not good(v) for v in people),
                 "ok": sum(p[0] for p in line.values()), "fail": sum(p[1] for p in line.values()), "error": sum(p[2] for p in line.values()), "internal": inside,
                 "login_ok": sum(x[4] for x in logins if x[3] and not hidden(x[0])), "login_bad": sum(x[4] for x in logins if not x[3] and not hidden(x[0]))}
        return {"hours": hours, "since": first, "days": DAYS, "total": total, "line": [[h, *line.get(h, [0, 0, 0])] for h in range(max(h0, (first or h0) // 3600 * 3600), int(time.time()) + 1, 3600)],
                "people": people[:300], "more": max(0, len(people) - 300), "logins": entries}
