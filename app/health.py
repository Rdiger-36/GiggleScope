"""State of the server: storage, snapshots, backups, stopped containers, websites. Only reads."""
import datetime as dt
import http.client
import json
import re
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import access
import backups
import config
import engines
import modules
import storage
from collector import read
from tasks import systemctl
from texts import Text

STOPPED = ("exited", "dead", "created")

# Retired websites: still visible, but without an alert
RETIRED = set(config.RETIRED_SITES)


class Direct(http.client.HTTPSConnection):
    """Asks the reverse proxy directly, independent of DNS."""
    def connect(self):
        """Connects to SITES_IP and keeps the certificate."""
        s = socket.create_connection((config.SITES_IP, 443), self.timeout)
        self.sock = self._context.wrap_socket(s, server_hostname=self.host)
        c = self.sock.getpeercert()
        self.cert = [dict(x[0] for x in c["subject"]).get("commonName", "?"), ssl.cert_time_to_seconds(c["notAfter"])]


CTX = ssl.create_default_context()


def ask(site):
    """Opens a website and reports status, duration and certificate."""
    t0 = time.monotonic()
    c = Direct(site, timeout=12, context=CTX)
    try:
        c.request("GET", "/", headers={"User-Agent": "GiggleScope", "Accept": "text/html"})
        code = c.getresponse().status
        return {"code": code, "ms": round((time.monotonic() - t0) * 1000), "ok": code < 500, "why": "" if code < 500 else f"HTTP {code}", "cert": c.cert}
    except ssl.SSLCertVerificationError:
        return {"code": None, "ms": None, "ok": False, "why": Text("certificate not valid")}
    except TimeoutError:
        return {"code": None, "ms": None, "ok": False, "why": Text("no answer in 12 s")}
    except (OSError, http.client.HTTPException) as e:
        return {"code": None, "ms": None, "ok": False, "why": Text("no connection ({0})", type(e).__name__)}
    finally:
        c.close()


def internet():
    """Is one of the remote ends in INTERNET_CHECK there? None if there are none to ask."""
    if not config.INTERNET_CHECK:
        return None
    for ip in config.INTERNET_CHECK:
        try:
            t0 = time.monotonic()
            socket.create_connection((ip, 443), 5).close()
            return {"ok": True, "ms": round((time.monotonic() - t0) * 1000)}
        except OSError:
            pass
    return {"ok": False, "ms": None}


class Health:
    """Collects the state from all sources."""
    def __init__(self, collector, tasks, memory):
        """Starts one background loop per source."""
        self.col, self.tasks, self.mem = collector, tasks, memory
        self.stores, self.repos, self.failed_units, self.errors = {}, [], [], {}
        self.conts, self.info = [], {}
        self.crash, self.kill, self.ooms, self.intended = {}, {}, [], {}
        self.sites, self.net, self.sites_t = {}, None, None
        self.names = set()   # websites that exist, the visits need them even without checks
        self.vm_oom = None
        jobs = [(self._containers, 15), (self._units, 60)]
        jobs += [(getattr(self, "_" + source), 60) for source in modules.sources("storage")]
        jobs += [(self._backup, 60)] if modules.on("backups") else []
        jobs += [(self._sites, config.SITES_EVERY)] if modules.on("websites") else [(self._known, config.SITES_EVERY)] if modules.on("visits") else []
        for fn, every in jobs:
            threading.Thread(target=self._loop, args=(fn, every), daemon=True).start()
        for url in config.DOCKER_URL:
            threading.Thread(target=self._events, args=(url,), daemon=True).start()

    def _loop(self, fn, every):
        """Repeats a query and notes when it fails."""
        name = fn.__name__
        while True:
            try:
                fn()
                self.errors.pop(name, None)
            except Exception as e:
                if name not in self.errors:
                    print(f"Health ({name}): {type(e).__name__}: {e}", flush=True)
                self.errors[name] = True
            time.sleep(every)

    def _zfs(self):
        """ZFS pools and snapshots."""
        self.stores["zfs"] = storage.zfs()

    def _btrfs(self):
        """Btrfs file systems and the snapshots of snapper."""
        self.stores["btrfs"] = storage.btrfs()

    def _mdraid(self):
        """Linux software RAID."""
        self.stores["mdraid"] = storage.mdraid()

    @property
    def pools(self):
        """The pools of all sources."""
        return [p for found, _ in list(self.stores.values()) for p in found]

    @property
    def snaps(self):
        """The snapshots of all sources."""
        return [s for _, found in list(self.stores.values()) for s in found]

    def _backup(self):
        """Age of the backup repositories."""
        out = []
        for name, folder in config.BACKUP_REPOS:
            kind, t = backups.look(folder)
            out.append({"name": name, "kind": kind, "t": t})
        self.repos = out

    def _units(self):
        """Failed system services and out-of-memory kills."""
        self.failed_units = [u["unit"] for u in json.loads(systemctl("list-units", "--state=failed", "-o", "json") or "[]")]
        n = int((re.search(r"^oom_kill (\d+)", read("/proc/vmstat"), re.M) or [0, 0])[1])
        if self.vm_oom is not None and n > self.vm_oom and not any(time.time() - t < 150 for t, _ in self.ooms):
            self.ooms.append((time.time(), None))
        self.vm_oom = n

    # ---------- Containers ----------
    def _containers(self):
        """All containers, stopped ones with exit code and time."""
        data, errors = engines.listing(stopped=True)
        if errors:
            raise OSError(next(iter(errors.values())))
        out, now = [], time.time()
        for c in data:
            cid, name, state = c["Id"], c["Names"][0].lstrip("/"), c["State"]
            key = (state, c["Status"].split(" ")[0])
            old = self.info.get(cid)
            if state != "running" and (not old or old["key"] != key):
                with engines.ask(cid, "json") as r:
                    d = json.load(r)
                end = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", d["State"].get("FinishedAt", ""))
                old = self.info[cid] = {"key": key, "exit": d["State"].get("ExitCode"), "oom": d["State"].get("OOMKilled"),
                                        "policy": d["HostConfig"]["RestartPolicy"]["Name"],
                                        "end": dt.datetime.fromisoformat(end[1] + "+00:00").timestamp() if end and end[1][:4] != "0001" else None}
            if state == "running":
                self.info.pop(cid, None)
                self.mem.ran(name)
                old = {}
            crashes = [t for t in self.crash.get(name, []) if now - t < 86400]
            code = old.get("exit")
            out.append({"id": cid[:12], "name": name, "state": state, "image": c["Image"], "unhealthy": "(unhealthy)" in c["Status"],
                        "exit": code, "oom": old.get("oom"), "policy": old.get("policy"), "end": old.get("end"), "crashes": len(crashes),
                        "loop": sum(now - t < 900 for t in crashes) >= 3,
                        # If nobody saw it end, the exit code decides: 0, 137 and 143 are an ordinary stop
                        "intended": self.intended.get(name, code in (0, 137, 143)) and not old.get("oom")})
        self.conts = out
        for cid in set(self.info) - {c["Id"] for c in data}:
            del self.info[cid]

    def _events(self, url):
        """Follows the container events of an engine."""
        q = urllib.parse.urlencode({"filters": json.dumps({"type": ["container"], "event": ["die", "oom", "kill"]})})
        while True:
            try:
                with urllib.request.urlopen(f"{url}/events?{q}", timeout=3600) as r:
                    for line in r:
                        d = json.loads(line)
                        self._event(d.get("Action"), d["Actor"]["Attributes"].get("name", "?"), d.get("time") or time.time(), d["Actor"]["Attributes"], engines.name(url) == "Podman" and d["Actor"]["ID"])
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                pass
            time.sleep(3)

    def _event(self, action, name, t, attr, podman=""):
        """Tells an ordinary stop from a crash. podman: id of the container if Podman runs it."""
        if action == "kill":
            self.kill[name] = t
        elif action == "oom":
            self.ooms = [x for x in self.ooms if t - x[0] < 86400] + [(t, name)]
        elif action == "die":
            # docker stop, updates and backups send a signal first, a crash does not
            self.intended[name] = t - self.kill.get(name, 0) < 90
            if podman and not self.intended[name] and attr.get("exitCode") in ("137", "143"):
                # podman stop announces nothing, and neither does Podman tell about a lack of memory
                try:
                    with engines.ask(podman, "json") as r:
                        oom = json.load(r)["State"].get("OOMKilled")
                except (OSError, ValueError, KeyError, http.client.HTTPException):
                    oom = False   # removed right after it ended
                if oom:
                    self._event("oom", name, t, attr)
                self.intended[name] = not oom
            if not self.intended[name] and attr.get("exitCode") != "0":
                self.crash[name] = [x for x in self.crash.get(name, []) if t - x < 86400] + [t]

    # ---------- Websites ----------
    def _site_names(self):
        """The websites from SITES plus those the reverse proxy serves below SITE_DOMAIN."""
        if not (config.PROXY_CONTAINER and config.SITE_DOMAIN):
            return sorted(set(config.SITES))
        find = lambda: next((c["pid"] for c in self.col.snap.get("groups", []) if c["name"] == config.PROXY_CONTAINER), None)
        pid = find()
        if not pid:
            time.sleep(10)
            pid = find()
        if not pid:
            return list(self.sites) or sorted(set(config.SITES))
        hosts = {h for c in self.col.containers.values() for h in c["hosts"]}
        return sorted(access.sites(f"/proc/{pid}/root", config.SITE_DOMAIN, hosts) | set(config.SITES))

    def _known(self):
        """Only the names of the websites, without opening them."""
        self.names = set(self._site_names())

    def _sites(self):
        """Checks all websites, failed ones a second time."""
        names = self._site_names()
        self.net = internet()
        with ThreadPoolExecutor(6) as ex:
            res = dict(zip(names, ex.map(ask, names)))
            again = [n for n in names if not res[n]["ok"] and self.mem.site_ok(n)]
            if again:
                # A single failure does not count
                time.sleep(20)
                res.update(zip(again, ex.map(ask, again)))
        now = time.time()
        for n, r in res.items():
            r["name"], old = n, self.sites.get(n)
            r["since"] = old["since"] if old and old["ok"] == r["ok"] else now
            if r["ok"]:
                self.mem.site_ok(n, True)
            r["known"] = self.mem.site_ok(n) and n not in RETIRED
        self.sites, self.sites_t, self.names = res, now, set(res)

    # ---------- Output ----------
    def snapshot(self):
        """The state for the page."""
        jobs = [t for t in self.tasks.snapshot()["tasks"] if any(p in t["cmd"] for p in config.BACKUP_PATHS) or t["name"] in config.BACKUP_TASKS or not config.BACKUP_TASKS and backups.JOB.match(t["name"])] if modules.on("backups") else []
        return {"pools": self.pools, "snaps": self.snaps, "snap_age": config.SNAPSHOT_HOURS * 3600, "repos": self.repos,
                "backups": [{k: t[k] for k in ("name", "note", "last", "took", "next", "since", "failed", "kind")} for t in jobs],
                "stopped": [c for c in self.conts if c["state"] != "running" or c["unhealthy"] or c["crashes"]],
                "running": sum(c["state"] == "running" for c in self.conts), "failed_units": self.failed_units,
                "ooms": [{"t": t, "name": n} for t, n in self.ooms if time.time() - t < 86400],
                "sites": sorted(self.sites.values(), key=lambda s: (s["ok"], s["name"])), "sites_t": self.sites_t, "internet": self.net,
                "errors": sorted(self.errors)}
