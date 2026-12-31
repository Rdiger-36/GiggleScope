"""Redundant storage: ZFS, Btrfs and Linux software RAID, all brought into the same form. Only reads.

A pool: id, label, name, state (ONLINE if healthy), data_errors, devs, scrub, scan and, if known, size, used and frag.
"""
import datetime as dt
import glob
import os
import re

import config
import texts
from host import ROOT, run
from texts import Number, Text

SYS = "/sys"
AUTO = tuple(config.SNAPSHOT_NAMES)


def text(path):
    """The content of a small file without line break, empty if it cannot be read."""
    try:
        with open(path, errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def number(s):
    """The first whole number of a text, otherwise zero."""
    m = re.match(r"\d+", s)
    return int(m[0]) if m else 0


def progress(word, percent):
    """What a pool is doing and how far it got."""
    return word if percent is None else texts.join(", ", (word, Number(percent, unit="%")))


# ---------- ZFS ----------
def parse_pool(text):
    """One section of "zpool status -p"."""
    get = lambda k: (re.search(rf"^\s*{k}: (.*)$", text, re.M) or [None, ""])[1].strip()
    p = {"id": get("pool"), "label": Text("ZFS pool"), "name": get("pool"), "state": get("state"), "data_errors": "" if get("errors") == "No known data errors" else get("errors"),
         "devs": [], "scrub": None, "scan": ""}
    for m in re.finditer(r"^\t( *)(\S+)\s+([A-Z]+)\s+(\d+)\s+(\d+)\s+(\d+)(.*)$", text, re.M):
        p["devs"].append({"depth": len(m[1]) // 2, "name": m[2], "state": m[3], "err": [int(m[i]) for i in (4, 5, 6)], "note": m[7].strip()})
    scan = re.search(r"^\s*scan: (.*(?:\n\t.*)*)", text, re.M)
    if scan:
        s = scan[1]
        done = re.search(r"([\d.]+)% done(?:, (\S+) to go)?", s)
        end = re.search(r"(scrub repaired|resilvered) (\S+) in (.+?) with (\d+) errors on (.+)", s)
        if "in progress" in s:
            p["scan"] = progress(Text("scrub running") if s.startswith("scrub") else Text("resilver running"), done and float(done[1]))
        elif end:
            when = dt.datetime.strptime(end[5].strip(), "%a %b %d %H:%M:%S %Y").timestamp()
            p["scrub"] = {"t": when, "repaired": end[2], "errors": int(end[4]), "took": end[3], "kind": "Scrub" if end[1][0] == "s" else "Resilver"}
    return p


def zfs():
    """(pools, snapshots) of ZFS, read with the host's own programs."""
    out = [parse_pool(part) for part in re.split(r"(?m)^(?=\s*pool: )", run("zpool", "status", "-p")) if "pool:" in part]
    size = {f[0]: f for f in (l.split("\t") for l in run("zpool", "list", "-Hp").splitlines())}
    for p in out:
        f = size.get(p["name"])
        if f:
            p.update(size=int(f[1]), used=int(f[2]), frag=int(f[6]))
    best, n = {}, {}
    for line in run("zfs", "list", "-t", "snapshot", "-Hp", "-o", "name,creation").splitlines():
        name, t = line.split("\t")
        ds, snap = name.split("@", 1)
        n[ds] = n.get(ds, 0) + 1
        if snap.startswith(AUTO):
            best[ds] = max(best.get(ds, 0), int(t))
    return out, [{"id": d, "name": d, "last": t, "n": n[d]} for d, t in sorted(best.items())]


# ---------- Btrfs ----------
def parse_scrub(text):
    """The state file btrfs scrub writes: one line per device. None if no run has finished."""
    rows = [dict(x.split(":", 1) for x in line.split("|")[1:] if ":" in x) for line in text.splitlines()[1:]]
    rows = [r for r in rows if r.get("finished") == "1"]
    if not rows:
        return None
    total = lambda k: sum(number(r.get(k, "")) for r in rows)
    return {"t": max(number(r.get("t_start", "")) + number(r.get("duration", "")) for r in rows), "repaired": Text("{0} errors", total('corrected_errors')),
            "errors": total("uncorrectable_errors") + total("super_errors"), "took": "", "kind": "Scrub"}


def btrfs_mounts(info):
    """{device: [mount points]} of all Btrfs file systems from mountinfo."""
    out = {}
    for line in info.splitlines():
        left, _, right = line.partition(" - ")
        f, r = left.split(), right.split()
        if len(f) > 4 and len(r) > 1 and r[0] == "btrfs":
            out.setdefault(r[1], []).append(re.sub(r"\\(\d{3})", lambda m: chr(int(m[1], 8)), f[4]))
    return out


def node(device):
    """Name of a device as sysfs calls it. LUKS and LVM hide it behind a link."""
    try:
        return os.path.basename(os.readlink(ROOT + device))
    except OSError:
        return os.path.basename(device)


def snapper(folder):
    """(time of the latest, number) of the automatic snapshots snapper keeps in a file system."""
    last, n = 0, 0
    for path in glob.glob(glob.escape(folder.rstrip("/")) + "/.snapshots/*/info.xml"):
        n, info = n + 1, text(path)
        date = re.search(r"<date>([\d: -]+)</date>", info)
        if date and "<cleanup>timeline</cleanup>" in info:
            last = max(last, dt.datetime.fromisoformat(date[1] + "+00:00").timestamp())
    return last, n


def btrfs():
    """(file systems, snapshots) of Btrfs from sysfs, no program and no rights needed."""
    out, snaps, mounts = [], [], btrfs_mounts(text("/proc/1/mountinfo"))
    for base in sorted(glob.glob(SYS + "/fs/btrfs/*-*-*-*-*")):
        uuid, names = os.path.basename(base), sorted(os.listdir(base + "/devices"))
        where = [m for d, l in mounts.items() if node(d) in names for m in l]
        name = text(base + "/label") or min(where, key=len, default=uuid[:8])
        devs = []
        for d in sorted(glob.glob(base + "/devinfo/*"), key=lambda p: number(os.path.basename(p))):
            stats = dict(l.split() for l in text(d + "/error_stats").splitlines() if len(l.split()) == 2)
            e = lambda *k: sum(number(stats.get(x, "")) for x in k)
            devs.append({"depth": 1, "name": Text("Device {0}", os.path.basename(d)) if len(names) > 1 or not names else names[0], "state": "UNAVAIL" if text(d + "/missing") == "1" else "ONLINE",
                         "err": [e("read_errs"), e("write_errs", "flush_errs"), e("corruption_errs", "generation_errs")], "note": ""})
        p = {"id": "btrfs:" + uuid, "label": "Btrfs", "name": name, "state": "DEGRADED" if any(d["state"] != "ONLINE" for d in devs) else "ONLINE", "data_errors": "",
             "devs": devs, "scrub": parse_scrub(text(f"{ROOT}/var/lib/btrfs/scrub.status.{uuid}")), "scan": ""}
        if where:
            v = os.statvfs(ROOT + where[0])
            p.update(size=v.f_blocks * v.f_frsize, used=(v.f_blocks - v.f_bfree) * v.f_frsize)
        out.append(p)
        for m in sorted(set(where)):
            last, n = snapper(ROOT + m)
            if last:
                snaps.append({"id": "btrfs:" + m, "name": m, "last": last, "n": n})
    return out, snaps


# ---------- Linux software RAID ----------
def mdraid():
    """(arrays, no snapshots) of Linux software RAID from sysfs."""
    out = []
    for base in sorted(glob.glob(SYS + "/block/md*/md")):
        name, state = os.path.basename(os.path.dirname(base)), text(base + "/array_state")
        if state in ("", "clear", "inactive"):
            continue
        devs = []
        for d in sorted(glob.glob(base + "/dev-*")):
            s = text(d + "/state").split(",")
            devs.append({"depth": 1, "name": os.path.basename(d)[4:], "state": "FAULTED" if "faulty" in s else "ONLINE" if "in_sync" in s else "AVAIL",
                         "err": [number(text(d + "/errors")), 0, 0], "note": ""})
        action, done = text(base + "/sync_action"), re.match(r"(\d+) / (\d+)", text(base + "/sync_completed"))
        word = {"check": Text("check running"), "repair": Text("repair running"), "resync": Text("sync running"), "recover": Text("recovery running"), "reshape": Text("reshape running")}.get(action, "")
        out.append({"id": "mdraid:" + name, "label": f"RAID ({text(base + '/level')})", "name": name, "state": "DEGRADED" if number(text(base + "/degraded")) else "ONLINE", "data_errors": "",
                    "devs": devs, "scrub": None, "scan": progress(word, done and round(100 * int(done[1]) / max(1, int(done[2])))) if word else "", "size": number(text(f"{SYS}/block/{name}/size")) * 512})
    return out, []


READ = {"zfs": zfs, "btrfs": btrfs, "mdraid": mdraid}
