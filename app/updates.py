"""Pending updates and restarts. Only reads, installs nothing.

apt: simulated against the package lists of the host.
report: a file that scripts/updates-report.sh lets the host write, for dnf, zypper and pacman.
"""
import glob
import os
import re
import subprocess

import config
import cves
from host import ROOT, find

HOST = "/host"
APT = ["apt-get", "-o", f"Dir={HOST}", "-o", f"Dir::State::status={HOST}/var/lib/dpkg/status", "-o", "Dir::Cache::pkgcache=",
       "-o", "Dir::Cache::srcpkgcache=", "-o", "Debug::NoLocking=1", "-s", "dist-upgrade"]


def parse_updates(text):
    """Lines such as "Inst rsyslog [old] (new source, source [amd64])"."""
    out = []
    for m in re.finditer(r"^Inst (\S+) (?:\[([^\]]+)\] )?\((\S+) ([^)]*)\)", text, re.M):
        out.append({"name": m[1], "old": m[2] or "", "new": m[3], "sec": bool(re.search(r"-security|UbuntuESM", m[4])), "cves": [], "exploited": []})
    return sorted(out, key=lambda p: (not p["sec"], p["name"]))


def version(name):
    """Numbers of a version for comparing."""
    return [int(x) for x in re.findall(r"\d+", name)]


def mtime(path):
    """When a file was changed, None if it does not exist."""
    return os.stat(path).st_mtime if path and os.path.exists(path) else None


def flavour(release):
    """The words of a kernel release. Kernels with different words, such as lts and hardened, are not comparable."""
    return " ".join(re.findall(r"[a-z]+", release))


def kernel(running, root=ROOT):
    """Running and newest installed kernel, and since when a restart has been due."""
    images = {os.path.basename(p)[8:]: p for p in glob.glob(root + "/boot/vmlinuz-*")} | {p.split("/")[-2]: p for p in glob.glob(root + "/usr/lib/modules/*/vmlinuz")}
    newest = max((k for k in images if flavour(k) == flavour(running)), key=version, default=running)
    due = mtime(root + "/run/reboot-required") or (mtime(images[newest]) if version(newest) > version(running) else None)
    # Arch replaces the modules of the running kernel, from then on it cannot load any
    if not due and os.path.isdir(root + "/usr/lib/modules") and os.listdir(root + "/usr/lib/modules") and not os.path.isdir(f"{root}/usr/lib/modules/{running}"):
        due = mtime(root + "/usr/lib/modules")
    pkgs = []
    if os.path.exists(root + "/run/reboot-required.pkgs"):
        with open(root + "/run/reboot-required.pkgs") as f:
            pkgs = sorted(set(f.read().split()))
    return {"kernel": running, "newest": newest, "reboot": due, "reboot_pkgs": pkgs}


def apt():
    """Pending packages on Debian and Ubuntu."""
    r = subprocess.run(APT, capture_output=True, text=True, timeout=90, env=config.child_env(LC_ALL="C"))
    if r.returncode:
        raise OSError(r.stderr.strip()[:200])
    conf = subprocess.run(["apt-config", "-o", f"Dir={HOST}", "dump"], capture_output=True, text=True, timeout=20, env=config.child_env(LC_ALL="C")).stdout
    return {"list": parse_updates(r.stdout), "checked": mtime(HOST + "/var/lib/apt/periodic/update-success-stamp") or mtime(HOST + "/var/lib/apt/lists"),
            "sec_known": True, "auto": bool(re.search(r'^APT::Periodic::Unattended-Upgrade "[1-9]', conf, re.M))}


def parse_report(text):
    """The report: name, old version, new version, 1, 0 or - for a security update and on some systems the numbers of the vulnerabilities, separated by tabs."""
    rows = [line.split("\t") for line in text.splitlines() if line and line[0] != "#"]
    rows = [r for r in rows if len(r) in (4, 5)]
    out = [{"name": n, "old": old, "new": new, "sec": sec == "1", "cves": cves.NUMBER.findall(more[0]) if more else [], "exploited": []} for n, old, new, sec, *more in rows]
    known = "# security yes" in text.splitlines()
    return {"list": sorted(out, key=lambda p: (not p["sec"], p["name"])), "sec_known": known, "auto": False}


def report():
    """Pending packages from the report of the host."""
    path = find(config.UPDATES_REPORT)
    if not path:
        raise FileNotFoundError("scripts/updates-report.sh on has not been run yet")
    with open(path, errors="replace") as f:
        return {**parse_report(f.read()), "checked": mtime(path)}


READ = {"apt": apt, "report": report}


def vulnerabilities(source, up):
    """Adds what the pending security updates fix, if that is switched on. Takes up to a minute the first time."""
    cves.add(up["list"], APT[1:-2] if source == "apt" else None)


def updates(source):
    """Everything about updates from one source."""
    return {**READ[source](), **kernel(os.uname().release)}
