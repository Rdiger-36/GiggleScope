#!/usr/bin/env python3
"""Asks for addresses and credentials of the services, checks them and stores them in .env.

Run on the server, only for an installation with docker/.env:
                                         scripts/configure.py          menu
                                         scripts/configure.py --check  only check, change nothing
                                         scripts/configure.py --test   send a test message through every channel for alerts
"""
import getpass
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCKER = os.path.join(ROOT, "docker")
ENV = os.path.join(DOCKER, ".env")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "app"))


def load():
    """The values from .env, quotes and escapes resolved."""
    vals = {}
    if os.path.exists(ENV):
        with open(ENV) as f:
            for line in f:
                m = re.match(r"([A-Z][A-Z0-9_]*)=(.*)", line.rstrip("\n"))
                if m:
                    v = m[2].strip()
                    if len(v) > 1 and v[0] == v[-1] == '"':
                        v = re.sub(r"\\(.)", r"\1", v[1:-1])
                    elif len(v) > 1 and v[0] == v[-1] == "'":
                        v = v[1:-1]
                    vals[m[1]] = v
    return vals


# The modules below read their settings while they are imported
os.environ["SERVICES_DIR"] = os.path.join(DOCKER, "services")
os.environ.update(load())
import notify  # noqa: E402
import services  # noqa: E402

# Where the key is found, for some services also the file in the container and the pattern to look for
HELP = {
    "sabnzbd": ("SABnzbd: Config, General, API Key", "/config/sabnzbd.ini", r"^api_key\s*=\s*(\S+)"),
    "sonarr": ("Sonarr: Settings, General, API Key", "/config/config.xml", r"<ApiKey>([^<]+)<"),
    "radarr": ("Radarr: Settings, General, API Key", "/config/config.xml", r"<ApiKey>([^<]+)<"),
    "lidarr": ("Lidarr: Settings, General, API Key", "/config/config.xml", r"<ApiKey>([^<]+)<"),
    "prowlarr": ("Prowlarr: Settings, General, API Key", "/config/config.xml", r"<ApiKey>([^<]+)<"),
    "bazarr": ("Bazarr: Settings, General, API Key", None, None),
    "seerr": ("Seerr: Settings, General, API Key", None, None),
    "tautulli": ("Tautulli: Settings, Web Interface, API key", None, None),
    "emby": ("Emby: Settings, API Keys, create a new key", None, None),
    "homeassistant": ("Home Assistant: Profile, Security, Long-lived access tokens", None, None),
    "immich": ("Immich: Account Settings, API Keys, of an admin", None, None),
    "nextcloud": ("Nextcloud: occ config:app:set serverinfo token --value <text of your own>", None, None),
    "paperless": ("Paperless-ngx: My Profile, API Auth Token", None, None),
    "jellyfin": ("Jellyfin: Dashboard, API Keys, create a new key", None, None),
    "gotify": ("Gotify: Apps, Create Application, for example “GiggleScope”, then copy its token (not one from Clients)", None, None),
    "tracearr": ("Tracearr: Settings, key for the public API", None, None),
}


def gotify(url, key):
    """Gotify rejects an empty message but checks the key first, so checking delivers nothing."""
    try:
        notify.gotify("", "", 0, url, key("GOTIFY_TOKEN"))
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
    # A client token may list apps, an app token may not. Only the app token can send
    try:
        urllib.request.urlopen(urllib.request.Request(url + "/application", headers={"X-Gotify-Key": key("GOTIFY_TOKEN")}), timeout=10).close()
    except urllib.error.HTTPError:
        pass
    else:
        raise RuntimeError("This is a client token, the token of an app is needed")
    return {"kpis": [("Alerts", "switched on")]}


# Id, display name, container, required credentials, adapter
SERVICES = [(sid, name, services.config.service(sid, "CONTAINER", cont), need, fn) for sid, name, cont, need, _, fn in services.kinds() if sid != "generic"]
SERVICES.append(("gotify", "Gotify", services.config.service("gotify", "CONTAINER", "gotify"), ["GOTIFY_TOKEN"], gotify))
VISIBLE = {n for s in SERVICES for n in s[3] if n.endswith("_USER")}


def merge(text, vals):
    """The content of .env with new values. Comments, order and untouched lines stay as they are."""
    old, out, done = load(), [], set()
    for line in text.splitlines():
        m = re.match(r"([A-Z][A-Z0-9_]*)=", line)
        if m and m[1] in vals:
            done.add(m[1])
            if vals[m[1]] != old.get(m[1]):
                line = entry(m[1], vals[m[1]])
        out.append(line)
    return "\n".join(out + [entry(k, v) for k, v in vals.items() if k not in done]) + "\n"


def entry(key, value):
    """One line of .env. Compose would take a bare $ for a variable."""
    return f"{key}=" + ('"' + re.sub(r'([\\"$])', r"\\\1", value) + '"' if value else "")


def save(vals):
    """Writes a second file first, so that an interruption cannot damage the old .env."""
    text = ""
    if os.path.exists(ENV):
        with open(ENV) as f:
            text = f.read()
    new = merge(text, vals)
    tmp = ENV + ".new"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(new)
    os.replace(tmp, ENV)


def check(svc, vals):
    """(ok, text). Queries the service with the same adapter as the page."""
    sid, _, _, need, fn = svc
    url = vals.get(sid.upper() + "_URL", "")
    if not url or any(not vals.get(n) for n in need):
        return None, "not set up"
    try:
        r = fn(url.rstrip("/"), vals.get)
        return True, "connected, " + ", ".join(f"{k}: {v}" for k, v in r["kpis"][:3])
    except urllib.error.HTTPError as e:
        return False, "credentials rejected" if e.code in (401, 403) else f"service answers with HTTP {e.code}"
    except Exception as e:
        # The message could contain the address including the key
        text = str(e) if type(e) is RuntimeError else type(getattr(e, "reason", e)).__name__
        for n in need:
            text = text.replace(vals[n], "***")
        return False, f"not readable ({text})"


def overview(vals):
    """Lists all services with their state."""
    print()
    for i, s in enumerate(SERVICES, 1):
        ok, text = check(s, vals)
        print(f"  {i}  {s[1]:<12} {'✓' if ok else '–' if ok is None else '✗'} {text}")
    print()


def find(svc):
    """Reads the key from the configuration of the container."""
    _, path, pattern = HELP[svc[0]]
    r = subprocess.run(["docker", "exec", svc[2], "cat", path], capture_output=True, text=True, timeout=15)
    m = re.search(pattern, r.stdout, re.M)
    return m[1] if m else None


def yes(q):
    """Asks a question, Enter means yes."""
    return input(q + " [Y/n] ").strip().lower() in ("", "y", "yes", "j", "ja")


def setup(svc, vals):
    """Asks for address and credentials of one service and stores them after a check."""
    sid, name, cont, need, _ = svc
    where, path, _ = HELP.get(sid, ("Only needs an address", None, None))
    print(f"\n{name}\n  {where}")
    new = dict(vals)
    key = sid.upper() + "_URL"
    address = input(f"  Address{f' [{vals[key]}]' if vals.get(key) else ', for example http://192.0.2.10:8080'} (- = delete): ").strip()
    if address:
        new[key] = "" if address == "-" else address.rstrip("/")
    found = path and yes(f"  Read the key straight from the container {cont}?") and find(svc)
    if found:
        new[need[0]] = found
        print(f"  Found, ends with …{found[-4:]}")
    else:
        if path:
            print("  Then by hand:")
        for n in need:
            hint = "empty = keep, - = delete" if vals.get(n) else "empty = skip"
            v = (input if n in VISIBLE else getpass.getpass)(f"  {n} ({hint}): ").strip()
            if v == "-":
                new[n] = ""
            elif v:
                new[n] = v
    if new == vals:
        print("  Nothing changed.")
        return False
    ok, text = check(svc, new)
    print(f"  {'✓' if ok else '–' if ok is None else '✗'} {text}")
    if ok is False and input("  Save anyway? [y/N] ").strip().lower() not in ("y", "yes", "j", "ja"):
        return False
    vals.clear()
    vals.update(new)
    save(vals)
    print("  Saved.")
    if sid == "gotify" and ok and yes("  Send a test message?"):
        try:
            notify.gotify("GiggleScope", "Alerts are set up.", 5, vals["GOTIFY_URL"], vals["GOTIFY_TOKEN"])
            print("  Sent.")
        except OSError as e:
            print(f"  Not sent ({getattr(e, 'code', None) or type(e).__name__}).")
    return True


def restart():
    """Recreates the containers so that they pick up the new values."""
    print("\nGiggleScope is restarting …")
    r = subprocess.run(["docker", "compose", "up", "-d", "--force-recreate"], cwd=DOCKER, capture_output=True, text=True)
    print("Done." if r.returncode == 0 else "Restart failed:\n" + r.stderr[-800:])


def test():
    """Sends a test message through every channel for alerts."""
    names = notify.channels()
    failed = notify.send("GiggleScope", "Alerts are set up.", 5)
    for name in names:
        print(f"  {name}: " + (f"not sent ({failed[name]})" if name in failed else "sent"))
    if not names:
        print("  No channel is set up. docs/configuration.md, section Alerts, lists all of them.")


def main():
    """The menu."""
    if "--test" in sys.argv:
        return test()
    vals, changed = load(), False
    if "--check" in sys.argv:
        return overview(vals)
    print("Setting up GiggleScope. Keys and passwords stay invisible while you enter them.")
    try:
        while True:
            overview(vals)
            c = input("Choose a number, a = all that are missing, Enter = done: ").strip().lower()
            if not c:
                break
            if c == "a":
                for s in SERVICES:
                    if not all(vals.get(n) for n in [s[0].upper() + "_URL", *s[3]]):
                        changed |= setup(s, vals)
            elif c.isdigit() and 1 <= int(c) <= len(SERVICES):
                changed |= setup(SERVICES[int(c) - 1], vals)
            else:
                print("Please choose a number from the list.")
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    if changed:
        restart()


if __name__ == "__main__":
    main()
