"""Who uses which Samba share, as which user and in which folder?

Samba starts a process of its own per device. Its title names the address, its working folder the share,
its user id the user and its open files the path. Samba itself needs no change for that.
For shares with "force user" the name used to sign in is only in the log, if samba-login-names.sh is on.
Very short accesses can be missed, because the check runs only every few seconds.
"""
import datetime as dt
import ipaddress
import json
import os
import re

from host import ROOT, find

PROC = "/proc"
CLIENT = re.compile(r"smbd: client \[([0-9a-fA-F.:]+)\]")
INTERNAL = ("/run/", "/var/", "/dev/", "/etc/", "/usr/", "/proc/", "/sys/", "/tmp/")
WRITE, FOLDER = 0o3, 0o200000   # O_WRONLY or O_RDWR, O_DIRECTORY


def text(path):
    """The content of a file, empty if it cannot be read."""
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def tidy(s, size=300):
    """File names are up to the user: printable characters only, no broken bytes."""
    s = "".join(c if c.isprintable() else " " for c in s.encode("utf-8", "replace").decode())
    return s if len(s) <= size else s[:size] + " …"


def shares(conf):
    """{name: (folder, preset user)} from smb.conf"""
    out, name = {}, None
    for line in conf.splitlines():
        line = line.strip()
        if not line or line[0] in "#;":
            continue
        if line[0] == "[" and "]" in line:
            name = line[1:line.index("]")].strip()
            if name.lower() not in ("global", "homes", "printers", "print$"):
                out[name] = ["", ""]
        elif name in out and "=" in line:
            k, v = line.split("=", 1)
            k, v = re.sub(r"\s+", "", k.lower()), v.strip()
            if k in ("path", "directory"):
                out[name][0] = os.path.normpath(v)
            elif k == "forceuser":
                out[name][1] = v
    return {k: tuple(v) for k, v in out.items() if v[0]}


def inside(path, folder):
    """Is the path the folder itself or below it?"""
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def place(rel, is_folder):
    """Folder of a path. Time Machine creates thousands of pieces, only the backup as a whole counts there."""
    parts = [p for p in rel.split("/") if p]
    for i, p in enumerate(parts):
        if p.endswith((".sparsebundle", ".backupbundle")):
            return "/".join(parts[:i + 1]), True
    return "/".join(parts if is_folder else parts[:-1]), False


def plain(ip):
    """An address without the IPv4 in IPv6 notation."""
    a = ipaddress.ip_address(ip)
    return str(getattr(a, "ipv4_mapped", None) or a)


def login(line):
    """(address, port, time, user) of a successful sign-in from the Samba log"""
    if '"type": "Authentication"' not in line:
        return None
    try:
        d = json.loads(line)
        a = d["Authentication"]
        if a["status"] != "NT_STATUS_OK" or not a["clientAccount"] or a["becameAccount"] in (None, "", "nobody"):
            return None
        ip, port = a["remoteAddress"].split(":", 1)[1].rsplit(":", 1)
        return plain(ip), int(port), dt.datetime.strptime(d["timestamp"], "%Y-%m-%dT%H:%M:%S.%f%z").timestamp(), tidy(a["becameAccount"], 60)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return None


class Samba:
    """Follows the connections of the running Samba server."""
    def __init__(self, users, peers=lambda pid: []):
        """peers(pid) returns [(address, port)] of the remote ends of a process."""
        self.users, self.peers, self.known, self.live = users, peers, {}, []
        self.pos, self.logins = (0, 0), {}

    def read_log(self):
        """New lines since the last time. Samba renames the file to log.smbd.old at 5 MB."""
        path = ROOT + "/var/log/samba/log.smbd"
        try:
            st = os.stat(path)
        except OSError:
            return
        if (st.st_ino, st.st_size) == self.pos:
            return
        same = st.st_ino == self.pos[0] and st.st_size >= self.pos[1]
        parts, end = [(path, self.pos[1] if same else 0)], 0
        if not same and os.path.exists(path + ".old"):
            parts.insert(0, (path + ".old", self.pos[1] if self.pos[0] == os.stat(path + ".old").st_ino else 0))
        for p, end in parts:
            with open(p, "rb") as f:
                f.seek(end)
                for raw in f:
                    if not raw.endswith(b"\n"):
                        break   # still being written
                    end += len(raw)
                    if x := login(raw.decode(errors="replace")):
                        self.logins.setdefault(x[:2], []).append(x[2:])
        self.pos = (st.st_ino, end)
        for k in list(self.logins)[:-3000]:
            del self.logins[k]

    def account(self, pid):
        """The name used to sign in. Only entries since the process started, because ports repeat."""
        if not self.logins:
            return ""
        try:
            born = int(re.search(r"^btime (\d+)", text(PROC + "/stat"), re.M)[1]) + int(text(f"{PROC}/{pid}/stat").rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK")
        except (TypeError, ValueError, IndexError):
            return ""
        return " / ".join(sorted({u for peer in self.peers(pid) for t, u in self.logins.get(peer, []) if t >= born - 5}))

    def scan(self):
        """One row per device and share, plus the files open right now."""
        self.read_log()
        conf = shares(text(ROOT + "/etc/samba/smb.conf"))
        main = text(find("/run/samba/smbd.pid", "/run/smbd.pid", "/var/run/samba/smbd.pid") or "").strip()
        pids = text(f"{PROC}/{main}/task/{main}/children").split() if main.isdigit() else []
        out, seen = [], {}
        for pid in pids:
            m = CLIENT.search(text(f"{PROC}/{pid}/cmdline"))
            if not m:
                continue
            try:
                ip = plain(m[1])
                cwd = os.readlink(f"{PROC}/{pid}/cwd")
                fds = os.listdir(f"{PROC}/{pid}/fd")
            except (OSError, ValueError):
                continue   # connection just ended
            uid = re.search(r"^Uid:\s+\d+\s+(\d+)", text(f"{PROC}/{pid}/status"), re.M)
            user = "" if not uid or uid[1] == "0" else self.users.get(uid[1], uid[1])
            mine = seen[pid, ip] = self.known.get((pid, ip), {})   # {folder of the share: user}
            root = next((p for p, _ in conf.values() if p == cwd), None) or (cwd if re.fullmatch(r"/home/[^/]+|/root", cwd) else None)
            if root:
                mine[root] = user or mine.get(root, "")
            rows, real = {}, self.account(pid)
            for r, u in mine.items():
                name, forced = next(((n, f) for n, (p, f) in conf.items() if p == r), (os.path.basename(r), ""))
                rows[r] = {"pid": int(pid), "ip": ip, "share": name, "path": r, "user": forced and real or forced or u, "forced": bool(forced and not real), "files": {}, "folders": {}}
            for fd in fds:
                try:
                    path = os.readlink(f"{PROC}/{pid}/fd/{fd}")
                except OSError:
                    continue
                path = path.removesuffix(" (deleted)")
                if not path.startswith("/") or path.startswith(INTERNAL):
                    continue
                r = max((r for r in rows if inside(path, r)), key=len, default=None)
                if r is None:
                    continue
                flags = re.search(r"^flags:\s+([0-7]+)", text(f"{PROC}/{pid}/fdinfo/{fd}"), re.M)
                flags = int(flags[1], 8) if flags else 0
                is_folder, wr, rel = bool(flags & FOLDER), bool(flags & WRITE), path[len(r):].strip("/")
                folder, bundle = place(rel, is_folder)
                folder, row = tidy(folder), rows[r]
                base = os.path.basename(rel)
                own = is_folder or base == ".DS_Store" or base.startswith("._")   # housekeeping files of macOS do not count
                row["folders"][folder] = row["folders"].get(folder, False) or wr and not own
                if not own:
                    f = row["files"].setdefault(folder if bundle else tidy(rel), [0, False])
                    f[0] += 1
                    f[1] = f[1] or wr
            out += rows.values()
        self.known, self.live = seen, out
        return out

    def sessions(self, pid=None):
        """For display: devices connected right now, at most 30 files per share."""
        out = []
        for s in self.live:
            if pid and s["pid"] != pid:
                continue
            files = sorted(s["files"].items(), key=lambda f: (not f[1][1], f[0].lower()))
            out.append({**{k: s[k] for k in ("pid", "ip", "share", "path", "user", "forced")}, "n": len(files),
                        "files": [[n, *f] for n, f in files[:30]], "folders": sorted(s["folders"])[:12]})
        return out
