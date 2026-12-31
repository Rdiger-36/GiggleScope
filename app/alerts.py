"""Alerts: checks a few clear rules and reports each one once, plus an all-clear."""
import collections
import json
import os
import threading
import time
import urllib.parse

import config
import modules
import notify
import texts
from texts import Text

CLEAR = 120   # how long a problem has to be gone before it counts as resolved


# Beginning of a key: the part or source an alert belongs to, the first match counts. Everything else is always on
PART = [(f"{kind}:{source}:", f"storage.{source}") for kind in ("pool", "data", "scrub", "snap") for source in ("btrfs", "mdraid")]
PART += [(kind + ":", "storage.zfs") for kind in ("pool", "data", "scrub", "snap")]
PART += [(f"blind:_{source}", f"storage.{source}") for source in ("zfs", "btrfs", "mdraid")]
PART += [("ownban:fail2ban", "protection.fail2ban"), ("attack:fail2ban", "protection.fail2ban"), ("guard:fail2ban", "protection.fail2ban"), ("blind:fail2ban", "protection.fail2ban")]
PART += [(key, "protection.crowdsec") for key in ("ownban", "attack", "guard:", "blind:crowdsec")]
PART += [("service:", "services"), ("task:", "tasks"), ("site", "websites"), ("internet", "websites"), ("cert:", "websites"), ("blind:_sites", "websites")]
PART += [(key, "updates") for key in ("updates", "aptlist", "reboot", "blind:updates")]


# What the settings page offers to keep quiet: (name, explanation, beginnings of the keys)
KINDS = [
    (Text("Storage and pools"), Text("Errors, full file systems, overdue scrub, missing snapshots"), ("pool:", "data:", "scrub:", "snap:", "fs:")),
    (Text("Containers and system services"), Text("Crashes, restart loops, failures, lack of memory"), ("unit:", "loop:", "down:", "health:", "!oom:", "docker")),
    (Text("Connected services"), Text("Not reachable after five more attempts, or wrong credentials"), ("service:",)),
    (Text("Tasks"), Text("Failed cron jobs, timers and backups"), ("task:",)),
    (Text("Websites"), Text("Outages after two failed attempts and missing internet"), ("site", "internet")),
    (Text("Certificates"), Text("If the automatic renewal does not happen"), ("cert:",)),
    (Text("Updates"), Text("Stuck security updates and a needed restart"), ("updates", "aptlist", "reboot")),
    (Text("Attack protection"), Text("Failure, many attacks, bans in your own network"), ("ownban", "attack", "guard:")),
    (Text("Usage"), Text("CPU, memory and network over 30 minutes"), ("load:",)),
]


def gone(key):
    """Does this alert belong to a part that is switched off?"""
    return not modules.on("alerts") or not next((modules.on(part) for start, part in PART if key.startswith(start)), True)


def ago(s, lasts=False):
    """A duration in words. lasts: it stands on its own, some languages use another form then."""
    n, one, many = (round(s / 60), "1 minute", "{0} minutes") if s < 5400 else (round(s / 3600), "", "{0} hours") if s < 172800 else (round(s / 86400), "", "{0} days|left" if lasts else "{0} days")
    return Text(one) if n == 1 and one else Text(many, n)


class Memory:
    """Remembers across restarts what was already reported and what has ever worked."""

    def __init__(self, path):
        """Loads the remembered state, a missing or broken file means starting afresh."""
        self.path, self.lock = path, threading.Lock()
        try:
            with open(path) as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}
        for k in ("alerts", "ran", "sites", "pending"):
            self.d.setdefault(k, {})
        self.dirty = False

    def ran(self, name):
        """Notes that a container was seen running."""
        with self.lock:
            self.dirty |= name not in self.d["ran"]
            self.d["ran"].setdefault(name, 1)

    def site_ok(self, name, ok=False):
        """Has the website ever answered? With ok=True it is noted as answered."""
        with self.lock:
            if ok and name not in self.d["sites"]:
                self.d["sites"][name], self.dirty = 1, True
            return name in self.d["sites"]

    def pending(self, names):
        """Since when each security update has been waiting."""
        with self.lock:
            old = self.d["pending"]
            self.d["pending"] = {n: old.get(n, time.time()) for n in names}
            self.dirty |= old != self.d["pending"]

    def save(self):
        """Writes the state through a second file, so that an interruption cannot damage it."""
        with self.lock:
            if not self.dirty:
                return
            with open(self.path + ".new", "w") as f:
                json.dump(self.d, f)
            os.replace(self.path + ".new", self.path)
            self.dirty = False


class Alerts:
    """Evaluates the rules, keeps track of active alerts and sends them."""
    def __init__(self, collector, health, tasks, memory, security=None, services=None):
        """Starts checking in the background."""
        self.col, self.health, self.tasks, self.mem, self.sec, self.services = collector, health, tasks, memory, security, services
        self.minutes = collections.deque(maxlen=30)
        self.push = notify.channels()
        self.error = ""
        # Without this a part that was just switched off would send an all-clear for a problem that still exists
        for key in [k for k in memory.d["alerts"] if gone(k)]:
            del memory.d["alerts"][key]
            memory.dirty = True
        threading.Thread(target=self._loop, daemon=True).start()

    def minute(self, m):
        """Takes over one finished minute for the load rules."""
        dt = m["dt"] or 1
        top = {k: max(m["groups"], key=lambda n: m["groups"][n][k], default="") for k in ("cpu", "rx", "tx", "disk")}
        self.minutes.append({"t": m["t"], "top": top, **{k: v / dt for k, v in m["sum"].items()}})

    def rules(self):
        """{key: (severity, title, text, delay in seconds)}. A key starting with ! gets no all-clear."""
        out, now, h, host = {}, time.time(), self.health, self.col.snap.get("host") or {}
        # A blind watchman must not look like a healthy server
        for key, name in (("_zfs", "ZFS"), ("_btrfs", "Btrfs"), ("_mdraid", Text("the software RAID")), ("_containers", Text("the containers")), ("_units", Text("the system services")), ("_sites", Text("the websites"))):
            if key in h.errors:
                out[f"blind:{key}"] = ("warn", Text("GiggleScope cannot query {0}", name), Text("Problems there go unnoticed at the moment."), 900)
        for p in h.pools:
            n, title = p["id"], texts.join(" ", (p["label"], p["name"]))
            bad = [d for d in p["devs"] if d["state"] not in ("ONLINE", "AVAIL") and d["depth"]]
            err = [d for d in p["devs"] if any(d["err"])]
            if p["state"] != "ONLINE":
                out[f"pool:{n}"] = ("bad", texts.join(": ", (title, p["state"])), Text("Affected: {0}", texts.join(", ", [texts.join(" ", (d["name"], f"({d['state']})")) for d in bad]) or Text("unknown")), 0)
            elif bad or err:
                out[f"pool:{n}"] = ("bad", Text("{0}: errors on a disk", title), texts.join(", ", [Text("{0}: {1}, read {2}, write {3}, checksum {4}", d["name"], d["state"], *d["err"][:3]) for d in bad or err]), 0)
            if p["data_errors"]:
                out[f"data:{n}"] = ("bad", Text("{0}: data damaged", title), p["data_errors"], 0)
            if p["scrub"] and p["scrub"]["kind"] == "Scrub" and not p["scan"] and now - p["scrub"]["t"] > 45 * 86400:
                out[f"scrub:{n}"] = ("warn", Text("{0}: scrub overdue", title), Text("The last one was {0} ago.", ago(now - p['scrub']['t'])), 0)
        for s in h.snaps:
            if now - s["last"] > config.SNAPSHOT_HOURS * 3600:
                out[f"snap:{s['id']}"] = ("warn", Text("No new snapshots of {0}", s['name']), Text("The last one is {0} old.", ago(now - s['last'])), 0)
        for f in host.get("fs", []):
            if f["pct"] > config.LIMIT_DISK:
                out[f"fs:{f['name']}"] = ("warn", Text("Storage “{0}” is almost full", f['name']), Text("{0} % used.", round(f["pct"])), 300)
        timers = {t["cmd"]: t for t in self.tasks.timers}
        for t in timers.values():
            if t["failed"]:
                out[f"task:{t['name']}"] = ("bad", Text("Task {0} has failed", t['name']), t["note"], 60)
        for u in h.failed_units:
            if u not in timers:
                out[f"unit:{u}"] = ("bad", Text("System service {0} has failed", u.removesuffix('.service')), f"systemctl status {u}", 120)
        for c in h.conts:
            n = c["name"]
            if c["loop"] or c["state"] == "restarting":
                out[f"loop:{n}"] = ("bad", Text("Container {0} keeps restarting", n), Text("{0} crashes in 24 hours.", c['crashes']), 0 if c["loop"] else 180)
            elif c["state"] in ("exited", "dead") and c["policy"] in ("always", "unless-stopped") and n in self.mem.d["ran"] and c["end"]:
                # Backups and updates stop containers for a moment, that is no problem
                if now - c["end"] > (8100 if c["intended"] else 180):
                    out[f"down:{n}"] = ("warn" if c["intended"] else "bad", Text("Container {0} is not running", n), Text("Stopped for {0}, exit code {1}.", ago(now - c["end"]), c["exit"]) if c["intended"] else Text("Off for {0} after a crash, exit code {1}.", ago(now - c["end"]), c["exit"]), 0)
            if c["unhealthy"]:
                out[f"health:{n}"] = ("bad", Text("Container {0} reports a problem", n), Text("The health check fails."), 600)
        for t, n in h.ooms:
            if now - t < 3600:
                out[f"!oom:{n}:{int(t // 3600)}"] = ("bad", Text("Out of memory in container {0}", n) if n else Text("Out of memory"), Text("The kernel has ended a process."), 0)
        down = [s for s in h.sites.values() if not s["ok"] and s["known"]]
        if h.net and not h.net["ok"]:
            out["internet"] = ("bad", Text("No internet connection"), Text("No answer from {0}.", texts.join(", ", config.INTERNET_CHECK)), 0)
        if len(down) > 5:
            out["sites"] = ("bad", Text("{0} websites not reachable", len(down)), ", ".join(s["name"] for s in down[:12]) + (" …" if len(down) > 12 else ""), 0)
        else:
            for s in down:
                out[f"site:{s['name']}"] = ("bad", Text("{0} is not reachable", s['name']), s["why"], 0)
        if self.services:
            off = {c["name"] for c in h.conts if c["state"] != "running"}
            for s in list(self.services.state.values()):
                key = f"service:{s['id']}"
                place, cont = self.services.place(s)
                if s["state"] in ("ok", "setup") or cont in off:   # a stopped container has a rule of its own
                    continue
                if s.get("lost"):
                    out[key] = ("warn", Text("{0} rejects the credentials", s['name']) if s["refused"] else Text("{0} is not reachable", s['name']),
                                Text("There are no further attempts until the credentials are changed or somebody tries again.") if s["refused"] else texts.join(" ", [Text("{0}, for {1}.", s["error"], ago(now - s["since"])), *([Text("The service runs on another device: {0}", urllib.parse.urlsplit(s["url"]).hostname)] if place == "other" else [])]), 0)
                elif a := self.mem.d["alerts"].get(key):   # after a restart the attempts begin again, that is no repair
                    out[key] = (a["sev"], texts.unpack(a["title"]), texts.unpack(a["text"]), 0)
        if self.col.docker_error:
            out["docker"] = ("bad", Text("{0} does not answer", self.col.docker_error), Text("The list of containers may be out of date."), 180)
        if self.sec:
            out.update(self.security(now))
        m = list(self.minutes)
        if len(m) == 30 and m[-1]["t"] - m[0]["t"] < 2400:
            avg = lambda k: sum(x.get(k, 0) for x in m) / 30
            who = lambda k: collections.Counter(x["top"][k] for x in m).most_common(1)[0][0]
            if avg("cpu") > config.LIMIT_CPU:
                out["load:cpu"] = ("warn", Text("CPU busy for 30 minutes"), Text("{0} % on average, mostly from {1}.", round(avg("cpu")), who("cpu")), 0)
            if avg("mem") > 93:
                out["load:mem"] = ("warn", Text("Memory short for 30 minutes"), Text("{0} % used on average.", round(avg("mem"))), 0)
            for k, word in (("rx", Text("Receive")), ("tx", Text("Send"))):
                if avg(k) * 8 > 400e6:
                    out[f"load:{k}"] = ("warn", Text("High network load for 30 minutes ({0})", word), Text("{0} Mbit/s on average, mostly from {1}.", round(avg(k) * 8 / 1e6), who(k)), 0)
        return out

    def security(self, now):
        """The rules for attack protection, updates and certificates."""
        s, out = self.sec, {}
        for key, name in (("crowdsec", "CrowdSec"), ("fail2ban", "Fail2ban"), ("updates", Text("pending updates"))):
            if key in s.errors:
                out[f"blind:{key}"] = ("warn", Text("GiggleScope cannot query {0}", name), Text("Problems there go unnoticed at the moment."), 900)
        for g in list(s.guards.values()):
            # The keys of CrowdSec have no addition because it was the only source at first
            key = "" if g["id"] == "crowdsec" else ":" + g["id"]
            for unit, _, state in g["units"]:
                if state != "active":
                    out[f"guard:{unit}"] = ("bad", Text("Attack protection is not running: {0}", unit.removesuffix('.service')), Text("New attackers are not banned."), 300)
            if d := g["data"]:
                if d["own_net"]:
                    out["ownban" + key] = ("bad", Text("{0} bans a device in your own network", g['name']), ", ".join(d["own_net"][:5]), 0)
                if d["hour"] >= 60:
                    out["attack" + key] = ("warn", Text("Unusually many attacks"), Text("{0} detected attacks in one hour, the attackers are banned.", d['hour']), 0)
        # Until the vulnerabilities are looked up again, for example after a restart, a known one is not resolved
        if config.CVE_LOOKUP == "on" and not (s.up or {}).get("looked") and (a := self.mem.d["alerts"].get("updates:exploited")):
            out["updates:exploited"] = (a["sev"], texts.unpack(a["title"]), texts.unpack(a["text"]), 0)
        if s.up:
            old = [p["name"] for p in s.up["list"] if p["sec"] and p["since"] and now - p["since"] > 3 * 86400]
            if old:
                out["updates"] = ("warn", Text("Security updates are stuck"), Text("Pending for more than 3 days: {0}{1}", ', '.join(old[:8]), ' …' if len(old) > 8 else ''), 0)
            if hot := [p for p in s.up["list"] if p["exploited"]]:
                out["updates:exploited"] = ("bad", Text("Vulnerability is being exploited, an update is ready"), texts.join(", ", [f"{p['name']} ({', '.join(p['exploited'][:3])})" for p in hot[:6]]), 0)
            if s.up["checked"] and now - s.up["checked"] > 3 * 86400:
                out["aptlist"] = ("warn", Text("Looking for updates does not work"), Text("The last successful one was {0} ago.", ago(now - s.up['checked'])), 0)
            if s.up["reboot"] and now - s.up["reboot"] > 14 * 86400:
                out["reboot"] = ("warn", Text("Server needs a restart"), Text("For {0} updates have been waiting for a restart to take effect.", ago(now - s.up['reboot'])), 0)
        for c in s.certs():
            if c["until"] - now < config.LIMIT_CERT * 86400:
                out[f"cert:{c['name']}:{c['example']}"] = ("bad", Text("Certificate {0} expires soon", c['name']), Text("{0} left, the automatic renewal apparently fails.", ago(max(0, c["until"] - now), True)), 0)
        return out

    def quiet(self, key):
        """Alerts from QUIET_ALERTS appear on the page only, for jobs that already report on their own."""
        return key.startswith(tuple(config.QUIET_ALERTS))

    def mute(self, hours):
        """Sends nothing for so many hours, 0 ends it. Alerts still appear on the page, what is left afterwards is sent then."""
        with self.mem.lock:
            self.mem.d["mute"], self.mem.dirty = time.time() + hours * 3600 if hours else 0, True

    def step(self, now=None):
        """One pass: new alerts, due messages and all-clears."""
        now, active = now or time.time(), self.mem.d["alerts"]
        muted = now < self.mem.d.get("mute", 0)
        found = self.rules()
        for key, (sev, title, text, hold) in found.items():
            a = active.get(key)
            if not a:
                a = active[key] = {"first": now, "sent": False}
            a.update(sev=sev, title=texts.pack(title), text=texts.pack(text), seen=now, due=a["first"] + hold)
            if self.push and not a["sent"] and now >= a["due"] and not muted and not self.quiet(key):
                a["sent"] = self._send(title, text, 8 if sev == "bad" else 5)
        for key in [k for k in active if k not in found]:
            a = active[key]
            # One-off events and single sites covered by the collective alert end silently
            if key[0] == "!" or not a["sent"] or (key.startswith("site:") and ("sites" in found or "sites" in active)):
                if now - a["seen"] >= CLEAR or key[0] == "!":
                    del active[key]
            elif now - a["seen"] >= CLEAR and not muted and self._send(Text("Resolved: {0}", texts.unpack(a["title"])), Text("Duration: {0}", ago(max(60, a["seen"] - a["first"]), True)), 3):
                del active[key]
        self.mem.dirty = True

    def _send(self, *args):
        """Sends and remembers what failed. Returns whether it arrived somewhere, a second try would repeat it there."""
        failed = notify.send(*texts.translate(args, config.ALERT_LANGUAGE))
        self.error = ", ".join(f"{name}: {why}" for name, why in failed.items())
        return len(failed) < len(self.push)

    def _loop(self):
        """Checks every 15 seconds."""
        time.sleep(45)   # every source has to answer once first
        while True:
            try:
                if modules.on("alerts"):
                    self.step()
                self.mem.save()   # the memory also knows which containers and websites ever worked
            except Exception as e:
                print(f"Alerts: {type(e).__name__}: {e}", flush=True)
            time.sleep(15)

    def snapshot(self):
        """The alerts for the page, the severe ones first."""
        now = time.time()
        rows = [{"id": k, "sev": a["sev"], "title": texts.unpack(a["title"]), "text": texts.unpack(a["text"]), "since": a["first"], "sent": a["sent"]}
                for k, a in list(self.mem.d["alerts"].items()) if now >= a.get("due", 0) and now - a["seen"] < 60]
        return {"alerts": sorted(rows, key=lambda a: (a["sev"] != "bad", -a["since"])), "cert_days": config.LIMIT_CERT, "push": self.push, "push_error": self.error, "muted": self.mem.d.get("mute", 0) if self.mem.d.get("mute", 0) > now else 0}
