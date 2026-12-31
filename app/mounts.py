"""File systems of the host: which ones there are, which ones to show and how full they are. Only reads.

The kernel lists them in /proc/1/mountinfo. ZFS needs special care: every dataset is a file system of its own and
reports only its own data, so a pool looks almost empty unless its datasets are added up.
"""
import os
import re
import subprocess
import threading
import time

import config
from host import ROOT, run
from texts import Text

LOCAL = {"ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "bcachefs", "f2fs", "jfs", "reiserfs", "vfat", "exfat", "ntfs", "ntfs3", "fuseblk"}
# A server that is gone blocks every access to these, so they are only offered and not switched on by themselves
REMOTE = {"nfs", "nfs4", "cifs", "smb3", "ceph", "9p", "fuse.sshfs", "fuse.rclone", "fuse.glusterfs", "fuse.s3fs"}
POOLED = {"fuse.mergerfs", "fuse.unionfs"}   # show the same space as the disks behind them
SMALL = ("/boot", "/efi")                    # filled by the system itself
INNER = re.compile(r"^/(proc|sys|dev|run|snap|var/lib/(docker|containers|kubelet|lxc|lxd|incus)|var/snap)(/|$)|/\.snapshots(/|$)")
EVERY = 60


def parse(info):
    """The mounted file systems in the text of mountinfo, without those the kernel, containers or bind mounts add."""
    out = {}
    for line in info.splitlines():
        left, _, right = line.partition(" - ")
        f, r = left.split(), right.split()
        if len(f) < 5 or len(r) < 2:
            continue
        root, path, source = (re.sub(r"\\(\d{3})", lambda m: chr(int(m[1], 8)), x) for x in (f[3], f[4], r[1]))
        kind = r[0]
        # Btrfs mounts subvolumes, everywhere else a root other than / is a folder that is mounted a second time
        if kind not in LOCAL | REMOTE | POOLED or root != "/" and kind != "btrfs" or INNER.search(path):
            continue
        out[path] = {"path": path, "kind": kind, "source": source, "remote": kind in REMOTE}
    return sorted(out.values(), key=lambda m: m["path"])


def volume(m):
    """What a file system shares its space with: the pool for ZFS, otherwise the device."""
    return ("zfs", m["source"].split("/")[0]) if m["kind"] == "zfs" else (m["kind"], m["source"])


def choose(found):
    """The file systems to show if nobody chose: one per pool or device, as [name, path]."""
    out, seen = [], set()
    for m in sorted(found, key=lambda m: (m["path"] != "/", m["path"].count("/"), m["path"])):
        if m["remote"] or m["kind"] in POOLED or m["path"].startswith(SMALL) or volume(m) in seen:
            continue
        seen.add(volume(m))
        out.append([title(m), m["path"]])
    return out or [["System", "/"]]


def title(m):
    """A name for a file system."""
    if m["path"] == "/":
        return "System"
    name = m["source"] if m["kind"] == "zfs" and "/" not in m["source"] else os.path.basename(m["path"]) or m["path"]
    return re.sub(r"[,=]", " ", name).strip() or Text("Data")


def space(path):
    """Fill level of one file system in bytes."""
    s = os.statvfs(ROOT + path)
    return {"total": s.f_blocks * s.f_frsize, "used": (s.f_blocks - s.f_bfree) * s.f_frsize, "free": s.f_bavail * s.f_frsize}


def percent(used, free):
    """Percentage as in df: without the blocks ext4 keeps for root."""
    return round(100 * used / (used + free or 1), 1)


def parse_zfs(text):
    """{dataset: used, own data, snapshots, below, free} from "zfs list -Hp"."""
    out = {}
    for line in text.splitlines():
        f = line.split("\t")
        if len(f) == 6:
            out[f[0]] = dict(zip(("used", "own", "snaps", "below", "free"), (int(x) if x.isdigit() else 0 for x in f[1:]), strict=True))
    return out


class Mounts:
    """The file systems, looked up again once a minute, and their fill levels."""
    def __init__(self):
        """Nothing is read before somebody asks."""
        self.found, self.zfs, self.read_at, self.asking = [], {}, 0, None

    def refresh(self):
        """Reads the list again if it is older than a minute."""
        if time.monotonic() - self.read_at < EVERY and self.read_at:
            return
        self.read_at = time.monotonic()
        try:
            with open("/proc/1/mountinfo", errors="replace") as f:
                self.found = parse(f.read())
        except OSError:
            self.found = []
        if any(m["kind"] == "zfs" for m in self.found) and os.path.exists("/dev/zfs") and not (self.asking and self.asking.is_alive()):
            self.asking = threading.Thread(target=self._ask, daemon=True)
            self.asking.start()

    def _ask(self):
        """Asks ZFS in the background: with a pool that hangs, the program never answers and must not stop the sampling."""
        try:
            self.zfs = parse_zfs(run("zfs", "list", "-Hp", "-t", "filesystem,volume", "-o", "name,used,usedbydataset,usedbysnapshots,usedbychildren,avail"))
        except (OSError, subprocess.SubprocessError) as e:
            self.zfs = {}
            print(f"File systems (zfs): {type(e).__name__}", flush=True)

    def level(self, path):
        """Fill level of a file system. A ZFS dataset includes everything below it."""
        out, m = space(path), next((m for m in self.found if m["path"] == path), None)
        if m and m["kind"] == "zfs":
            if z := self.zfs.get(m["source"]):
                out["used"], out["free"] = z["used"], z["free"]
            else:   # without the program at least the mounted datasets count, snapshots are missing then
                for c in self.found:
                    if c["kind"] == "zfs" and c["source"].startswith(m["source"] + "/"):
                        try:
                            out["used"] += space(c["path"])["used"]
                        except OSError:
                            pass
            out["total"] = out["used"] + out["free"]
        return {**out, "pct": percent(out["used"], out["free"])}

    def shown(self):
        """[name, path] of the file systems to show: those chosen, or one per pool and device."""
        return config.MOUNTS or choose(self.found)

    def levels(self):
        """The fill levels for overview, tile and alerts."""
        self.refresh()
        out = []
        for name, path in self.shown():
            try:
                out.append({"name": name, "path": path, **self.level(path)})
            except OSError:
                pass
        return out

    def snapshot(self):
        """Everything that is mounted, with the datasets below, for the detailed view and the settings."""
        self.refresh()
        shown, own, out = {p: n for n, p in self.shown()}, {p: n for n, p in choose(self.found)}, []
        for m in self.found:
            one = {**m, "name": shown.get(m["path"], ""), "title": title(m), "pick": m["path"] in own, "volume": "/".join(volume(m)[1:])}
            if not m["remote"] or m["path"] in shown:
                try:
                    one.update(self.level(m["path"]))
                except OSError:
                    pass
            if z := self.zfs.get(m["source"]) if m["kind"] == "zfs" else None:
                one.update(own=z["own"], snaps=z["snaps"], below=z["below"])
            out.append(one)
        # A chosen folder does not have to be a mount point
        for path, name in shown.items():
            if path not in {m["path"] for m in self.found}:
                try:
                    out.append({"path": path, "kind": "", "source": "", "remote": False, "name": name, "title": name, "volume": path, **self.level(path)})
                except OSError:
                    out.append({"path": path, "kind": "", "source": "", "remote": False, "name": name, "title": name, "volume": path, "lost": True})
        volumes = [{"name": n, **{k: z[k] for k in ("used", "own", "snaps", "free")}} for n, z in self.zfs.items() if n not in {m["source"] for m in self.found}][:100]
        return {"auto": not config.MOUNTS, "mounts": out, "hidden": volumes}
