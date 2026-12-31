"""What this installation is, and whether there is a newer version.

The check is one GET without credentials to the GitHub releases of the project. It sends nothing about the server,
downloads nothing and installs nothing. UPDATE_CHECK=off prevents it.
"""
import json
import os
import platform
import re
import threading
import time
import urllib.error
import urllib.request

import config
import definitions
import host
import modules
import services
from texts import Text

PROJECT = "https://github.com/Rdiger-36/GiggleScope"
RELEASES = PROJECT.replace("github.com", "api.github.com/repos") + "/releases"
VERSION = r"\d+\.\d+\.\d+(-[\w.]+)?"
KEEP, PAUSE = 6 * 3600, 60   # GitHub allows few requests without credentials, so even the button waits a minute
START = time.time()
_last, _lock = {}, threading.Lock()


def order(version):
    """A key to sort versions by. 1.3.0-dev.2 comes before 1.3.0, and dev.10 after dev.9."""
    core, _, suffix = version.strip().removeprefix("v").partition("-")
    numbers = [int(x) if x.isdigit() else 0 for x in core.split(".")]
    parts = [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in suffix.split(".")] if suffix else []
    return (numbers + [0, 0, 0])[:3], not suffix, parts


def early(version):
    """Is this a pre-release? Everything before 1.0.0 is one, like every version with a suffix."""
    return version.startswith("0.") or "-" in version


def fetch(path):
    """An answer of GitHub about the releases."""
    req = urllib.request.Request(RELEASES + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "GiggleScope"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read(3_000_000))


def newest():
    """(version, address) of the newest release this installation should know. GitHub leaves pre-releases out of "latest"."""
    rows = fetch("?per_page=30") if early(config.VERSION) else [fetch("/latest")]
    found = [(str(d["tag_name"]).removeprefix("v"), str(d.get("html_url", ""))) for d in rows if not d.get("draft")]
    # A version with a suffix is only of interest to somebody who already runs one
    found = [f for f in found if re.fullmatch(VERSION, f[0]) and ("-" not in f[0] or "-" in config.VERSION)]
    return max(found, key=lambda f: order(f[0]), default=None)


def update(force=False):
    """{state, latest, url, checked}. The state is off, none, error, new, ahead or current. No internet is a result, not a failure."""
    if config.UPDATE_CHECK == "off":
        return {"state": "off"}
    with _lock:
        if _last and time.time() - _last["checked"] < (PAUSE if force else KEEP):
            return dict(_last)
        out = {"state": "error", "latest": "", "url": "", "checked": time.time()}
        try:
            if found := newest():
                latest, url = found
                new, own = order(latest), order(config.VERSION)
                out.update(latest=latest, url=url if url.startswith(PROJECT + "/") else "", state="new" if new > own else "ahead" if new < own else "current")
            else:
                out["state"] = "none"
        except urllib.error.HTTPError as e:
            # GitHub answers the same for a project without a release and for a private one
            out.update(state="none" if e.code == 404 else "error", why=f"HTTP {e.code}")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            out["why"] = type(getattr(e, "reason", e)).__name__
        _last.clear()
        _last.update(out)
        return out


def system():
    """Name of the distribution on the host."""
    try:
        with open(host.find("/etc/os-release", "/usr/lib/os-release") or "/etc/os-release") as f:
            return (re.search(r'^PRETTY_NAME="?([^"\n]+)', f.read(), re.M) or ["", Text("unknown")])[1]
    except OSError:
        return Text("unknown")


def memory():
    """Memory GiggleScope itself uses, in bytes."""
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except OSError:
        return None


def stored():
    """Bytes of everything in the data folder."""
    try:
        return sum(e.stat().st_size for e in os.scandir(config.DATA_DIR) if e.is_file())
    except OSError:
        return None


def facts():
    """The installation at a glance."""
    return {"version": config.VERSION, "early": early(config.VERSION), "image": config.BUILD, "python": platform.python_version(), "system": system(), "kernel": platform.release(), "machine": platform.machine(),
            "uptime": round(time.time() - START), "memory": memory(), "data": stored(), "project": PROJECT, "check": config.UPDATE_CHECK}


def diagnostics(state, errors):
    """Facts for a bug report. Names of settings and kinds of services only: no values, addresses, names or credentials."""
    # The name of a file of the user could give something away
    own = {k[0] for k in services.KNOWN} | {n.rsplit(".", 1)[0] for n in os.listdir(definitions.BUNDLED)}
    return {**{k: v for k, v in facts().items() if k != "project"},
            "parts": {"on": sorted(modules.ENABLED), "found": sorted(modules.FOUND)},
            "settings": {"environment": sorted(n for n in config.SETTINGS if config.locked(n)), "page": sorted(n for n in config.SETTINGS if n in config.STORED and not config.locked(n))},
            "services": [{"kind": s["kind"] if s["kind"] in own else "custom", "state": state.get(s["id"], {}).get("state", "off")} for s in services.configured()],
            "unreadable": sorted(errors)}
