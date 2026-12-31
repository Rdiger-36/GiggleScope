"""Reads the logs of reverse proxies and login services. The format is recognized by the line itself.

Proxies: BunkerWeb, nginx, SWAG, Apache, Traefik, Caddy and Nginx Proxy Manager. Logins: Authelia, authentik and Keycloak.
"""
import datetime as dt
import glob
import json
import os
import re

# The combined format of nginx and Apache, with or without the site name at the end as BunkerWeb can add it
COMBINED = re.compile(r'^([0-9a-fA-F.:]+) - (.*?) \[[^\]]+\] "[^"]*" (\d{3}) (\d+|-) "([^"]*)" "([^"]*)"(?: site=(\S*))?')
NPM = re.compile(r'^\[[^\]]+\] (?:\S+ \S+ )?(\d{3}) - \S+ \S+ (\S+) ".*?" \[Client ([^\]]+)\] \[Length (\d+)\].*? "([^"]*)" "([^"]*)"$')
CLOCK = re.compile(r"\[(\d\d)/(\w{3})/(\d{4}):(\d\d):(\d\d):(\d\d) ([+-]\d\d)(\d\d)\]")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
CHECK = re.compile(r'Check authorization of subject username=(\S*) groups=\S* ip=(\S+) and object https?://([\w.-]+)')
ATTEMPT = re.compile(r"(Successful|Unsuccessful) (\w+) authentication attempt (?:made )?by user '([^']*)'.*?remote_ip=\"?([0-9a-fA-F.:]+)")
KEYCLOAK = re.compile(r'\btype="?(LOGIN|LOGIN_ERROR)"?,.*?\bipAddress="?([0-9a-fA-F.:]+)"?')
FACTOR = {"1FA": "password", "TOTP": "one-time code", "WebAuthn": "security key", "Duo": "Duo", "Passkey": "Passkey"}


def first(v):
    """The first value of a header, which JSON logs keep as a list."""
    return str(v[0] if isinstance(v, list) and v else v or "")


def as_json(line):
    """The JSON object of a line, empty if it is none."""
    if not line.startswith("{"):
        return {}
    try:
        d = json.loads(line)
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def request(line):
    """(address, user, status, size, referring page, browser, site) of a request, None for any other line."""
    if m := COMBINED.match(line):
        ip, user, code, size, ref, agent, host = m.groups()
        return ip, user, int(code), int(size) if size.isdigit() else 0, ref, agent, host
    if m := NPM.match(line):
        code, host, ip, size, agent, ref = m.groups()
        return ip, "", int(code), int(size), ref, agent, host
    d = as_json(line)
    try:
        if "DownstreamStatus" in d:   # Traefik
            return str(d["ClientHost"]), first(d.get("ClientUsername")), int(d["DownstreamStatus"]), int(d.get("DownstreamContentSize") or 0), first(d.get("request_Referer")), first(d.get("request_User-Agent")), str(d.get("RequestHost") or "")
        if isinstance(r := d.get("request"), dict) and "status" in d:   # Caddy
            head = r.get("headers") or {}
            return str(r.get("client_ip") or r["remote_ip"]), first(d.get("user_id")), int(d["status"]), int(d.get("size") or 0), first(head.get("Referer")), first(head.get("User-Agent")), str(r.get("host") or "").rsplit(":", 1)[0]
    except (KeyError, TypeError, ValueError):
        pass
    return None


def when(line):
    """The time of a line in nanoseconds for logs in files, None if it carries none."""
    if m := CLOCK.search(line):
        try:
            return int(dt.datetime.fromisoformat(f"{m[3]}-{MONTHS.index(m[2]) + 1:02d}-{m[1]}T{m[4]}:{m[5]}:{m[6]}{m[7]}:{m[8]}").timestamp()) * 10**9
        except ValueError:
            return None
    d = as_json(line)
    t = d.get("ts") or d.get("time") or d.get("StartUTC")
    try:
        return int((t if isinstance(t, (int, float)) else dt.datetime.fromisoformat(t).timestamp()) * 10**9)
    except (TypeError, ValueError):
        return None


def login(line):
    """What a login service logged: ("check", user, address, site) for a visit it allowed or refused,
    ("login", user, address, how, worked, service) for a sign-in, None for any other line.
    """
    if m := CHECK.search(line):
        return ("check", *m.groups())
    if m := ATTEMPT.search(line):
        return "login", m[3], m[4], FACTOR.get(m[2], m[2]), m[1] == "Successful", "Authelia"
    if m := KEYCLOAK.search(line):
        user = re.search(r'\busername="?([^",]+)', line)
        return "login", user[1] if user else "", m[2], "sign-in", m[1] == "LOGIN", "Keycloak"
    d = as_json(line)
    if str(d.get("event", "")).lower() == "created event" and d.get("action") in ("login", "login_failed") and d.get("client_ip"):
        ok, ctx, user = d["action"] == "login", d.get("context"), d.get("user")
        name = (user if ok else ctx) if isinstance(user if ok else ctx, dict) else {}
        return "login", str(name.get("username") or ""), str(d["client_ip"]), "sign-in", ok, "authentik"
    return None


def rule_hosts(labels):
    """Host names from the router rules Traefik reads from container labels."""
    rules = " ".join(v for k, v in labels.items() if re.fullmatch(r"traefik\.http\.routers\..+\.rule", k))
    return {h.lower() for part in re.findall(r"Host\(([^)]*)\)", rules) for h in re.findall(r"[`'\"]([\w.-]+)[`'\"]", part)}


def sites(root, domain, hosts=()):
    """Websites below a domain, from the configuration of the proxy whose file system is at root."""
    # BunkerWeb keeps one folder per site
    if own := {os.path.basename(p) for p in glob.glob(f"{root}/etc/nginx/*{glob.escape(domain)}") if os.path.isdir(p)}:
        return own
    names = set(hosts)
    for pattern in ("/etc/nginx/conf.d/*.conf", "/etc/nginx/sites-enabled/*", "/etc/nginx/http.d/*.conf", "/data/nginx/proxy_host/*.conf", "/config/nginx/site-confs/*.conf",
                    "/config/nginx/proxy-confs/*.conf", "/etc/apache2/sites-enabled/*", "/usr/local/apache2/conf/extra/*.conf", "/config/caddy/autosave.json"):
        for path in glob.glob(root + pattern):
            try:
                with open(path, errors="replace") as f:
                    text = f.read(2_000_000)
            except OSError:
                continue
            for found in re.findall(r'^\s*(?:server_name|ServerName|ServerAlias)\s+([^;\n]+)|"host":\s*\[([^\]]*)\]', text, re.M):
                names |= {n.lower() for n in re.findall(r"[\w*.-]+", " ".join(found))}
    return {n for n in names if "*" not in n and (n == domain or n.endswith("." + domain))}
