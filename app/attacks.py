"""Attack protection: CrowdSec and Fail2ban, both brought into the same form. Only reads their databases."""
import collections
import datetime as dt
import ipaddress
import json
import os
import re
import sqlite3
import time

import config
from host import ROOT
from logs import clean
from texts import Text

# Source: (name, {systemd unit: what it does}, database)
KNOWN = {
    "crowdsec": ("CrowdSec", {"crowdsec.service": Text("Detection"), "crowdsec-firewall-bouncer.service": Text("Bans in the firewall")}, config.CROWDSEC_DB),
    "fail2ban": ("Fail2ban", {"fail2ban.service": Text("Detection and bans")}, ROOT + config.FAIL2BAN_DB),
}


def stamp(s, exact=False):
    """CrowdSec stores UTC with up to nine decimal places."""
    t = dt.datetime.fromisoformat(s[:19].replace(" ", "T") + "+00:00").timestamp()
    m = re.match(r"\.\d+", s[19:]) if exact else None
    return t + float(m[0]) if m else t


def private(ip):
    """Is this an address or network from the private range?"""
    try:
        return ipaddress.ip_network(ip, strict=False).is_private
    except ValueError:
        return False


def summary(rows, bans, now, **extra):
    """Numbers and rankings every source shows the same way. A row has t, what, ip, country, net, hits, id and took."""
    week = [r for r in rows if now - r["t"] < 7 * 86400]
    today = dt.date.fromtimestamp(now)
    per_day = collections.Counter(dt.date.fromtimestamp(r["t"]) for r in rows)
    top = lambda k: collections.Counter(r[k] for r in week if r[k]).most_common(6)
    return {"bans": [{"ip": ip, "until": t} for ip, t in sorted(bans.items(), key=lambda b: -b[1])],
            "own_net": sorted(ip for ip in bans if private(ip)), "hour": sum(now - r["t"] < 3600 for r in rows), "day": sum(now - r["t"] < 86400 for r in rows),
            "week": len(week), "ips": len({r["ip"] for r in week}), "days": [[str(d), per_day[d]] for d in (today - dt.timedelta(i) for i in range(6, -1, -1))],
            "kinds": top("what"), "countries": top("country"), "last": [{**r, "until": bans.get(r["ip"])} for r in rows[:40]], **extra}


def requests(db, ids):
    """Single requests per attack, equal ones merged. CrowdSec keeps about ten per attack at most."""
    out = {i: {"reqs": {}, "agents": [], "hosts": []} for i in ids}
    for i, text in db.execute(f"SELECT alert_events, serialized FROM events WHERE alert_events IN ({','.join('?' * len(ids))}) ORDER BY id", ids):
        try:
            m = {x["key"]: x["value"] for x in json.loads(text)}
        except (ValueError, KeyError, TypeError):
            continue
        a, host, agent, user = out[i], m.get("target_fqdn", ""), m.get("http_user_agent", ""), m.get("target_user") or m.get("username") or ""
        if host and host not in a["hosts"]:
            a["hosts"].append(clean(host, 100))
        if agent and agent != "-" and clean(agent, 250) not in a["agents"]:
            a["agents"].append(clean(agent, 250))
        what = m.get("http_path") or (f"Sign-in as {user}" if user else "")
        if what:
            r = a["reqs"].setdefault((m.get("http_verb", ""), what), {"verb": clean(m.get("http_verb", ""), 12), "path": clean(what, 400), "codes": [], "n": 0})
            r["n"] += 1
            code = m.get("http_status", "")
            if code.isdigit() and int(code) not in r["codes"]:
                r["codes"].append(int(code))
    return {i: {**a, "reqs": list(a["reqs"].values())[:20], "agents": a["agents"][:4]} for i, a in out.items()}


def crowdsec(now):
    """Bans and detected attacks from the CrowdSec database."""
    db = sqlite3.connect(f"file:{config.CROWDSEC_DB}?mode=ro", uri=True, timeout=5)
    try:
        cur = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        bans = {}
        for value, until in db.execute("SELECT value, until FROM decisions WHERE until > ? AND origin NOT IN ('CAPI', 'lists') AND simulated = 0", (cur,)):
            bans[value] = max(bans.get(value, 0), stamp(until))
        shared = db.execute("SELECT count(DISTINCT value) FROM decisions WHERE until > ? AND origin IN ('CAPI', 'lists')", (cur,)).fetchone()[0]
        rows = [{"t": stamp(t), "what": s.split("/")[-1], "ip": ip, "country": c or "", "net": n or "", "hits": e or 0, "id": i, "took": max(0, stamp(z, True) - stamp(b, True)) if b and z else None} for i, t, s, ip, c, n, e, b, z in db.execute(
            "SELECT id, created_at, scenario, source_ip, source_country, source_as_name, events_count, started_at, stopped_at FROM alerts WHERE source_ip <> '' AND simulated = 0 ORDER BY id DESC LIMIT 5000")]
        more = requests(db, [r["id"] for r in rows[:40]])
    finally:
        db.close()
    res = summary(rows, bans, now, shared=shared)
    res["last"] = [{**r, **more[r["id"]]} for r in res["last"]]
    return res


def copy(path):
    """A database of the host, opened in memory. SQLite resolves /proc/1/root itself and would search inside the container."""
    for _ in range(5):
        if not os.path.exists(path + "-journal"):   # exists while something is being written
            break
        time.sleep(0.2)
    if os.stat(path).st_size > 100_000_000:
        raise OSError("database is too large")
    with open(path, "rb") as f:
        data = f.read()
    db = sqlite3.connect(":memory:")
    db.deserialize(data)
    return db


def fail2ban(now, path=KNOWN["fail2ban"][2]):
    """Bans from the Fail2ban database. It forgets them after dbpurgeage, one day by default."""
    db = copy(path)
    try:
        bans = {ip: t + b if b >= 0 else now + 10 * 365 * 86400 for ip, t, b in db.execute("SELECT ip, timeofban, bantime FROM bips WHERE bantime < 0 OR timeofban + bantime > ?", (now,))}
        rows = []
        for i, jail, ip, t, data in db.execute("SELECT rowid, jail, ip, timeofban, data FROM bans WHERE ip <> '' ORDER BY timeofban DESC LIMIT 5000"):
            d = json.loads(data or "{}") or {}
            # A match is a log line, either as text or split into parts
            lines = ["".join(map(str, m)) if isinstance(m, list) else str(m) for m in d.get("matches") or []]
            rows.append({"t": t, "what": jail, "ip": ip, "country": "", "net": "", "hits": d.get("failures") or 0, "id": f"f{i}", "took": None, "agents": [], "hosts": [],
                         "reqs": [{"verb": "", "path": clean(x, 400), "codes": [], "n": 1} for x in lines[:20]]})
    finally:
        db.close()
    return summary(rows, bans, now, shared=None)


READ = {"crowdsec": crowdsec, "fail2ban": fail2ban}
