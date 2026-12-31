"""Which parts of GiggleScope are switched on, and from which sources they read.

A part is a topic such as storage. Its sources are the programs behind it, such as zfs or btrfs, written storage.zfs.
What is off is not queried, has no menu entry and its addresses answer with 404. Processes, performance, history,
containers and system services are always there.

Whatever GiggleScope finds is on by default. Parts in ASK can reveal more than the state of the server and stay off until
MODULES_ON names them. MODULES_OFF wins over what was found, with "all" only MODULES_ON counts.
"""
import os
import sys

import config
import graphics
import services
from host import ROOT, find, program
from texts import Text

exists = os.path.exists
# Part: (what the log calls it, is it there?). A part with sources is there if one of them is
FIND = {
    "services": ("Services", lambda: bool(services.configured())),
    "gpu": ("Graphics card", graphics.present),
    "storage": ("File systems", None),
    "tasks": ("Tasks", lambda: bool(find("/run/systemd/system", "/etc/crontab"))),
    "backups": ("Backups", lambda: bool(config.BACKUP_REPOS) or FIND["tasks"][1]()),
    "websites": ("Websites", lambda: bool(config.SITES or config.PROXY_CONTAINER and config.SITE_DOMAIN)),
    "protection": ("Attack protection", None),
    "updates": (Text("Updates"), None),
    "alerts": ("Alerts", lambda: True),
    "logs": ("Logs", lambda: True),
    "visits": ("Visits", None),
    "terminal": ("Terminal", lambda: exists(config.TERMINAL_SOCKET)),
}
SOURCES = {
    "storage.zfs": lambda: exists("/dev/zfs") and bool(program("zpool")),
    "storage.btrfs": lambda: exists("/sys/fs/btrfs") and any("-" in n for n in os.listdir("/sys/fs/btrfs")),
    "storage.mdraid": lambda: any(exists(f"/sys/block/{n}/md") for n in os.listdir("/sys/block")) if exists("/sys/block") else False,
    "protection.crowdsec": lambda: exists(config.CROWDSEC_DB),
    # The database outlives the service, a Fail2ban that was switched off on purpose must not raise an alert
    "protection.fail2ban": lambda: exists(ROOT + config.FAIL2BAN_DB) and bool(find("/run/fail2ban", "/etc/systemd/system/multi-user.target.wants/fail2ban.service")),
    "updates.apt": lambda: exists("/host/var/lib/dpkg/status"),
    "updates.report": lambda: bool(find(config.UPDATES_REPORT)),
    "visits.proxy": lambda: bool(config.PROXY_CONTAINER),
    "visits.login": lambda: bool(config.AUTH_CONTAINER),
    "visits.ssh": lambda: True,
    "visits.direct": lambda: True,
    "visits.samba": lambda: bool(find("/etc/samba/smb.conf")),
}
ASK = {"logs", "visits", "terminal"}
# Source: (where the host has it, the Compose file that lets GiggleScope see it)
FILES = {"gpu": ("/dev/nvidia0", "compose.nvidia.yml"), "storage.zfs": ("/dev/zfs", "compose.zfs.yml"), "protection.crowdsec": ("/var/lib/crowdsec/data", "compose.crowdsec.yml"),
         "updates.apt": ("/var/lib/dpkg/status", "compose.apt.yml")}


def hint(name, images=()):
    """What to do so that a missing part or source is found, empty if this server simply does not have it."""
    if name in FOUND:
        return ""
    if name in FILES and (find(FILES[name][0]) or name == "protection.crowdsec" and any("crowdsec" in i for i in images)):
        return Text("This server has it, but GiggleScope cannot see it yet. Add {0} to COMPOSE_FILE in docker/.env, or uncomment its lines in stack.yml, then start GiggleScope again.", FILES[name][1])
    if name == "updates.report" and not find("/var/lib/dpkg/status") and any(program(p) for p in ("dnf", "zypper", "pacman")):
        return Text("Run this once on the server: {0}", "sudo scripts/updates-report.sh on")
    if name == "protection.fail2ban" and exists(ROOT + config.FAIL2BAN_DB):
        return Text("Fail2ban is installed but not running.")
    return {"visits.proxy": Text("Enter the container of the proxy under Sign-in."), "visits.login": Text("Enter the container of the login service in the settings below."), "websites": Text("Enter a domain or addresses in the settings below."),
            "services": Text("Connect the first one under Services.")}.get(name, "")


def resolve(on, off, found):
    """The names of all parts and sources that are on. Raises ValueError for wishes that contradict each other."""
    on, off, found = set(on), set(off), set(found)
    part = lambda name: name.split(".")[0]
    if both := {n for n in on if n in off or part(n) in off}:
        raise ValueError(f"{', '.join(sorted(both))} is in MODULES_ON, but MODULES_OFF switches it off")
    res = {part(n) for n in on} | (set() if "all" in off else {n for n in found if "." not in n} - ASK - off)
    for p in sorted(res):
        # With "all" a part that is named through its sources only gets no others
        wanted = found if p in on or "all" not in off else set()
        sources = {n for n in on | (wanted - off) if n.startswith(p + ".")}
        if not sources and p not in on and any(n.startswith(p + ".") for n in SOURCES):
            res.discard(p)
        res |= sources
    return res


def detect():
    """Everything that is there."""
    there = {n for n, look in SOURCES.items() if look()}
    return there | {n.split(".")[0] for n in there} | {n for n, (_, look) in FIND.items() if look and look()}


def wish(names, found, off=None):
    """(MODULES_ON, MODULES_OFF) that lead to exactly these names. What is found later still switches itself on.

    off is given when the environment sets MODULES_OFF. Then everything else has to be named.
    """
    names = set(names)
    if off is not None:
        return sorted(n for n in names if not {n, n.split(".")[0]} & set(off)), off
    on = {n for n in names if n in ASK or n not in found}
    off = {n for n in found if n not in names and n not in ASK and ("." not in n or n.split(".")[0] in names)}
    return sorted(on), sorted(off)


def fixed(name):
    """The variable in the environment that decides about this part, empty if the settings page may."""
    part = name.split(".")[0]
    if config.locked("MODULES_OFF") and ({name, part} & set(config.MODULES_OFF) or "all" not in config.MODULES_OFF and name in FOUND and name not in ASK):
        return "MODULES_OFF"
    if config.locked("MODULES_ON") and (name in config.MODULES_ON or name in ASK or name not in FOUND or "all" in config.MODULES_OFF):
        return "MODULES_ON"
    return ""


def report():
    """What is on, what was found but is off, and what is missing, as lines for the log."""
    def label(names):
        """The parts in words, with their sources in brackets."""
        out = []
        for p, (text, _) in FIND.items():
            own = [n for n in SOURCES if n in names and n.startswith(p + ".")]
            if p in names or own:
                out.append(f"{text} ({', '.join(own) or p})")
        return ", ".join(out) or "none"
    lines = [f"Parts on: {label(ENABLED)}"]
    if idle := FOUND - ENABLED:
        lines.append(f"Found, but off: {label(idle)}. Switch them on with MODULES_ON")
    if lost := ENABLED - FOUND:
        lines.append(f"Switched on, but not found: {label(lost)}")
    return lines


def on(name):
    """Is this part or source switched on? A misspelled name is a mistake in the code and fails."""
    if name not in FIND and name not in SOURCES:
        raise KeyError(name)
    return name in ENABLED


def sources(part):
    """The sources of a part that are on, without the name of the part."""
    return [n.split(".")[1] for n in SOURCES if n.startswith(part + ".") and n in ENABLED]


FOUND = detect()
try:
    ENABLED = resolve(config.MODULES_ON, config.MODULES_OFF, FOUND)
except ValueError as e:
    if {"MODULES_ON", "MODULES_OFF"} & set(config.STORED):
        # The environment changed after the choice on the settings page was saved, and it has precedence
        print(f"The stored choice of views contradicts the environment and is ignored: {e}", flush=True)
        ENABLED = resolve(*([] if name in config.STORED and not config.locked(name) else getattr(config, name) for name in ("MODULES_ON", "MODULES_OFF")), FOUND)
    else:
        sys.exit(f"GiggleScope cannot start. Please correct these settings:\n  {e}")
