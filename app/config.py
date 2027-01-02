"""Every setting in one place. No other module reads the environment.

Values come from environment variables, then from the settings page (gigglescope.db), then from the defaults, and are
checked once at start. An empty variable counts as not set. A variable that is set locks the field on the settings page.
Secrets are read at the moment of use through secret(), so they never sit in a module that gets printed or dumped.
"""
import ipaddress
import json
import os
import re
import sys

import texts

VERSION = "0.2.5"
BUILD = os.environ.get("GIGGLESCOPE_BUILD", "")   # set by the publish workflow, empty for an image somebody built


def text(v):
    """A plain string."""
    return v.strip()


def url(v):
    """An http or https address without a trailing slash."""
    if not re.fullmatch(r"https?://[^\s/]+(/\S*)?", v.strip()):
        raise ValueError("expected an address such as http://host:1234")
    return v.strip().rstrip("/")


def urls(v):
    """One or more addresses."""
    return tuple(dict.fromkeys(url(x) for x in v.split(",") if x.strip())) or (url(v),)


def port(v):
    """A TCP port."""
    n = int(v)
    if not 0 < n < 65536:
        raise ValueError("expected a port from 1 to 65535")
    return n


def server(v):
    """Name or address of a server, optionally with a port."""
    if v and not re.fullmatch(r"[\w.-]+(:\d{1,5})?", v.strip()):
        raise ValueError("expected host or host:port")
    return v.strip()


def positive(v):
    """A whole number above zero."""
    n = int(v)
    if n < 1:
        raise ValueError("expected a whole number above zero")
    return n


def percent(v):
    """A whole number from 1 to 100."""
    if not 0 < int(v) <= 100:
        raise ValueError("expected a number from 1 to 100")
    return int(v)


def origin(v):
    """The address of a website without a path. It ends up in a header, so nothing else may follow."""
    if not re.fullmatch(r"https?://[\w.-]+(:\d{1,5})?/?", v.strip()):
        raise ValueError("expected an address such as https://dashboard.example.com")
    return v.strip().rstrip("/")


TAKEN = {"api", "health", "terminal", "oidc", "login", "logout", "settings", "static"}


def slug(v):
    """The last part of an address on this page. Files have a dot, so it cannot collide with them."""
    v = v.strip().strip("/")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", v) or v in TAKEN:
        raise ValueError("expected up to 40 lowercase letters, digits and hyphens")
    return v


def choice(*options):
    """A parser that accepts exactly one of the options."""
    def parse(v):
        """The option, if it is one."""
        if v.strip() not in options:
            raise ValueError(f"expected one of {', '.join(options)}")
        return v.strip()
    return parse


def some(*options):
    """A parser for a list that contains nothing but the options. "none" stands for an empty list."""
    def parse(v):
        """The chosen options."""
        chosen = [] if v.strip() == "none" else words(v)
        if unknown := set(chosen) - set(options):
            raise ValueError(f"unknown: {', '.join(sorted(unknown))}. Possible are {', '.join(options)}")
        return chosen
    return parse


def words(v):
    """A comma separated list, empty entries dropped."""
    return [x.strip() for x in v.split(",") if x.strip()]


def pairs(v):
    """Comma separated entries of the form key=value, in their order."""
    out = []
    for x in words(v):
        key, sep, value = x.partition("=")
        if not sep or not key.strip() or not value.strip():
            raise ValueError(f"expected key=value, got {x!r}")
        out.append([key.strip(), value.strip()])
    return out


def colors(*names):
    """A parser for name=#rrggbb. The values end up in a style, so nothing else may pass."""
    def parse(v):
        """{name: color}."""
        out = {}
        for k, c in pairs(v):
            if k not in names or not re.fullmatch(r"#[0-9a-fA-F]{6}", c):
                raise ValueError(f"expected a color such as {names[0]}=#338ced. Possible are {', '.join(names)}")
            out[k] = c.lower()
        return out
    return parse


def ports(v):
    """Port numbers with the name to show for them."""
    return {port(k): name for k, name in pairs(v)}


def networks(v):
    """Comma separated networks in CIDR notation."""
    return [ipaddress.ip_network(x) for x in words(v)]


def addresses(v):
    """Comma separated IP addresses."""
    return {str(ipaddress.ip_address(x)) for x in words(v)}


def remotes(v):
    """Comma separated IP addresses in their order, "none" stands for an empty list."""
    return [] if v.strip() == "none" else [str(ipaddress.ip_address(x)) for x in words(v)]


# Parts that can be switched off and their sources, app/modules.py knows how to find them
MODULES = ("services", "gpu", "storage", "storage.zfs", "storage.btrfs", "storage.mdraid", "tasks", "backups", "websites",
           "protection", "protection.crowdsec", "protection.fail2ban", "updates", "updates.apt", "updates.report", "alerts", "logs",
           "visits", "visits.proxy", "visits.login", "visits.ssh", "visits.direct", "visits.samba", "terminal")


def modules(v):
    """Names of parts."""
    if unknown := set(words(v)) - set(MODULES):
        raise ValueError(f"unknown: {', '.join(sorted(unknown))}. Possible are {', '.join(MODULES)}")
    return words(v)


def modules_off(v):
    """Names of parts, or "all" for everything that MODULES_ON does not name."""
    return ["all"] if v.strip() == "all" else modules(v)


# Name: (parser, default). docs/configuration.md explains each of them, a test compares the two.
SETTINGS = {
    # Web server
    "BIND": (text, "127.0.0.1"),
    "PORT": (port, "8420"),
    "ALLOWED_HOSTS": (words, "localhost"),
    "PUBLIC_URL": (url, ""),
    "EMBED_IN": (origin, ""),
    # Tile for a dashboard
    "TILE_PATH": (slug, "tile"),
    "TILE_TITLE": (text, ""),
    "TILE_LINK": (url, ""),
    "TILE_SHOW": (some("cpu", "mem", "gpu", "rx", "tx", "disks", "alerts"), "cpu,mem,gpu,rx,tx,disks,alerts"),
    "TILE_LOOK": (choice("dark", "light", "auto"), "dark"),
    # Colors
    "COLORS": (colors("accent", "cpu", "mem", "gpu", "rx", "tx", "disk", "write"), ""),
    "COLORS_IN": (some("tile", "overview", "performance", "history"), "tile,overview,performance,history"),
    # Sign-in
    "LOGIN_WAYS": (some("local", "oidc", "proxy"), "local,oidc"),
    "SESSION_HOURS": (positive, "12"),
    "SECOND_FACTOR": (choice("admins", "all", "optional"), "admins"),
    "TRUSTED_SECOND_FACTOR": (some("oidc", "proxy"), "none"),
    "READ_GROUP": (text, ""),
    "OIDC_ISSUER": (url, ""),
    "OIDC_CLIENT_ID": (text, ""),
    "OIDC_SCOPES": (text, "openid profile groups"),
    "OIDC_GROUPS_CLAIM": (text, "groups"),
    "PROXY_CONTAINER": (text, ""),
    "ALLOWED_GROUP": (text, "admins"),
    "USER_HEADER": (text, "Remote-User"),
    "GROUPS_HEADER": (text, "Remote-Groups"),
    "NAME_HEADER": (text, "Remote-Name"),
    "AUTH_CONTAINER": (text, ""),
    "PROXY_LOGS": (words, ""),
    # Parts
    "MODULES_ON": (modules, ""),
    "MODULES_OFF": (modules_off, ""),
    # Storage
    "DATA_DIR": (text, "/data"),
    "SERVICES_DIR": (text, "/services"),
    "HISTORY_DAYS": (positive, "14"),
    "QUIET_REQUESTS": (words, ""),
    "VISIT_DAYS": (positive, "7"),
    # Host
    "DOCKER_URL": (urls, "http://127.0.0.1:2375"),
    "NICS": (words, ""),
    "MOUNTS": (pairs, ""),
    "HOST_IPS": (addresses, ""),
    "DOCKER_NETS": (networks, "172.16.0.0/12,127.0.0.0/8,::1/128"),
    "DOCKER_NETS_V6": (networks, "fd00::/16"),
    "PORT_NAMES": (ports, "22=SSH"),
    "ROUTER_IP": (text, ""),
    "HOME_IP_FILE": (text, ""),
    # Websites
    "SITE_DOMAIN": (text, ""),
    "SITES": (words, ""),
    "SITES_IP": (text, "127.0.0.1"),
    "SITES_EVERY": (positive, "300"),
    "RETIRED_SITES": (words, ""),
    "INTERNET_CHECK": (remotes, "1.1.1.1,9.9.9.9"),
    # Backups and tasks
    "SNAPSHOT_NAMES": (words, "autosnap_,zfs-auto-snap"),
    "SNAPSHOT_HOURS": (positive, "3"),
    "BACKUP_REPOS": (pairs, ""),
    "BACKUP_PATHS": (words, "/backup"),
    "BACKUP_TASKS": (words, ""),
    # Security
    "CROWDSEC_DB": (text, "/crowdsec/crowdsec.db"),
    "FAIL2BAN_DB": (text, "/var/lib/fail2ban/fail2ban.sqlite3"),
    "UPDATES_REPORT": (text, "/var/lib/gigglescope/updates.tsv"),
    "GEOIP_DIR": (text, ""),
    "CVE_LOOKUP": (choice("on", "off"), "off"),
    # Alerts
    "GOTIFY_URL": (url, ""),
    "NTFY_URL": (url, ""),
    "TELEGRAM_CHAT": (text, ""),
    "APPRISE_URL": (url, ""),
    "SMTP_SERVER": (server, ""),
    "MAIL_FROM": (text, ""),
    "MAIL_TO": (words, ""),
    "ALERT_LANGUAGE": (choice(*texts.LANGUAGES), "en"),
    "QUIET_ALERTS": (words, ""),
    "LIMIT_DISK": (percent, "90"),
    "LIMIT_CPU": (percent, "90"),
    "LIMIT_CERT": (positive, "21"),
    # Updates of GiggleScope itself
    "UPDATE_CHECK": (choice("on", "off"), "on"),
    # Terminal
    "TERMINAL_SOCKET": (text, "/run/terminal/ttyd.sock"),
    "TERMINAL_IDLE": (positive, "1800"),
    "TERMINAL_NET": (networks, ""),
}
SECRETS = ("SABNZBD_API_KEY", "JELLYFIN_API_KEY", "EMBY_API_KEY", "QBITTORRENT_USER", "QBITTORRENT_PASSWORD", "TRANSMISSION_USER", "TRANSMISSION_PASSWORD", "PIHOLE_PASSWORD", "TRACEARR_API_KEY",
           "SONARR_API_KEY", "RADARR_API_KEY", "PLEX_TOKEN", "GOTIFY_TOKEN", "NTFY_TOKEN", "TELEGRAM_TOKEN", "WEBHOOK_URL", "SMTP_USER", "SMTP_PASSWORD",
           "OIDC_CLIENT_SECRET", "SECRET_KEY")


# Where GiggleScope listens and which files of the host it reads. The settings page neither shows nor changes these
ENV_ONLY = ("BIND", "PORT", "ALLOWED_HOSTS", "DATA_DIR", "SERVICES_DIR", "DOCKER_URL", "PROXY_LOGS", "CROWDSEC_DB", "FAIL2BAN_DB", "UPDATES_REPORT", "GEOIP_DIR", "HOME_IP_FILE",
            "TERMINAL_SOCKET", "TERMINAL_NET", "SECRET_KEY")


def strong(v):
    """Is this good enough as SECRET_KEY?"""
    return not v or len(v) >= 32


def load(env):
    """(values, problems) for the given environment. Problems name the variable, never a secret."""
    values, problems = {}, []
    for name, (parse, default) in SETTINGS.items():
        raw = env.get(name, "").strip() or default
        try:
            # An address may be missing altogether, everything else has a meaning when empty
            values[name] = "" if parse in (url, origin) and not raw else parse(raw)
        except ValueError as e:
            problems.append(f"{name}: {e}")
    return values, problems


def raw(name):
    """The text of a setting from the environment or the settings page, empty if it is in neither."""
    return os.environ.get(name, "").strip() or STORED.get(name, "")


def locked(name):
    """Does the environment set this name? Then the settings page cannot change it."""
    return bool(os.environ.get(name, "").strip())


def secret(name):
    """A credential, read when it is needed. Only names listed in SECRETS exist."""
    if name not in SECRETS:
        raise KeyError(name)
    return os.environ.get(name, "") or STORED.get(name, "")


def service(sid, key, default=""):
    """Address or container name of a service from the environment, for example SONARR_URL and SONARR_CONTAINER."""
    v = os.environ.get(f"{sid.upper()}_{key}", "").strip() or default
    if key != "URL" or not v:
        return v
    try:
        return url(v)
    except ValueError as e:
        sys.exit(f"GiggleScope cannot start. Please correct these settings:\n  {sid.upper()}_URL: {e}")


def child_env(**extra):
    """The environment for programs GiggleScope starts, without any credentials."""
    return {**{k: v for k, v in os.environ.items() if k not in SECRETS and not re.search(r"_(KEY|TOKEN|PASSWORD|SECRET|USER)$", k)}, **extra}


def from_database():
    """(settings, services, descriptions of programs) stored through the settings page. All are empty before the first start."""
    folder = os.environ.get("DATA_DIR", "").strip() or SETTINGS["DATA_DIR"][1]
    if not os.path.exists(os.path.join(folder, "gigglescope.db")):
        return {}, [], {}
    from store import Store
    db = Store(folder, os.environ.get("SECRET_KEY", ""))
    found = []
    for r in db.rows("SELECT * FROM services ORDER BY name COLLATE NOCASE"):
        try:
            found.append({**dict(r), "secrets": json.loads(db.vault.open(r["secrets"], "service:" + r["id"]))})
        except ValueError:
            print(f"The credentials of {r['name']} cannot be decrypted and have to be entered again.", flush=True)
            found.append({**dict(r), "secrets": {}})
    values = {k: v for k, v in db.settings().items() if k in {*SETTINGS, *SECRETS} and k not in ENV_ONLY}
    programs = {r["id"]: r["text"] for r in db.rows("SELECT * FROM programs")}
    db.db.close()
    return values, found, programs


_values, _problems = load(os.environ)
if not strong(os.environ.get("SECRET_KEY", "")):
    _problems.append("SECRET_KEY: expected at least 32 characters")
if _problems:
    sys.exit("GiggleScope cannot start. Please correct these settings:\n  " + "\n  ".join(_problems))
STORED, SERVICES, PROGRAMS = from_database()
# A stored value was checked when it was saved. If it does not fit any more, the start must not fail because of it
for _name in [n for n in STORED if n in SETTINGS and not locked(n)]:
    _one, _bad = load({_name: STORED[_name]})
    if _bad:
        print(f"Stored value is ignored: {_bad[0]}", flush=True)
        STORED.pop(_name)
    else:
        _values[_name] = _one[_name]
globals().update(_values)
