"""Reads the GeoLite2 files CrowdSec keeps up to date anyway. A small reader for the MMDB format, no extra package."""
import ipaddress
import mmap
import os

MARK = b"\xab\xcd\xefMaxMind.com"


class Mmdb:
    """One MMDB file, mapped into memory."""
    def __init__(self, path):
        """Opens the file and reads its description."""
        self.path, self.mtime = path, os.stat(path).st_mtime
        with open(path, "rb") as f:
            self.b = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        i = self.b.rfind(MARK) + len(MARK)
        if i < len(MARK):
            raise ValueError("no MMDB file")
        self.base = i
        m = self._data(i)[0]
        self.nodes, self.bits, self.v6 = m["node_count"], m["record_size"], m["ip_version"] == 6
        self.size = self.nodes * self.bits // 4
        self.base = self.size + 16

    def _node(self, n, side):
        """Left or right branch of a tree node."""
        w = self.bits // 4
        r = self.b[n * w:n * w + w]
        if self.bits == 28:
            return ((r[3] >> 4) << 24 | int.from_bytes(r[:3])) if not side else (r[3] & 15) << 24 | int.from_bytes(r[4:7])
        return int.from_bytes(r[w // 2 * side:w // 2 * (side + 1)])

    def _data(self, i):
        """(value, next position) at a position of the data section."""
        c = self.b[i]
        i += 1
        t = c >> 5
        if t == 1:   # pointer
            s, v = c >> 3 & 3, c & 7
            n = s + 1
            raw = int.from_bytes(self.b[i:i + n])
            p = raw if s == 3 else (v << 8 * n | raw) + (0, 2048, 526336)[s]
            return self._data(self.base + p)[0], i + n
        if t == 0:
            t = 7 + self.b[i]
            i += 1
        n = c & 31
        if n > 28:
            k = n - 28
            n = (29, 285, 65821)[k - 1] + int.from_bytes(self.b[i:i + k])
            i += k
        if t == 7:
            out = {}
            for _ in range(n):
                key, i = self._data(i)
                out[key], i = self._data(i)
            return out, i
        if t == 11:
            out = []
            for _ in range(n):
                v, i = self._data(i)
                out.append(v)
            return out, i
        if t == 14:
            return bool(n), i
        raw = self.b[i:i + n]
        return (raw.decode(errors="replace") if t == 2 else int.from_bytes(raw) if t in (5, 6, 9, 10) else None), i + n

    def get(self, ip):
        """The record of an address, empty if there is none."""
        ip = ipaddress.ip_address(ip)
        if ip.version == 6 and not self.v6:
            return {}
        # IPv4 lives below ::/96 in the IPv6 tree
        width = 128 if self.v6 else 32
        n, v = 0, int(ip)
        for k in range(width - 1, -1, -1):
            n = self._node(n, v >> k & 1)
            if n >= self.nodes:
                return {} if n == self.nodes else self._data(n - self.nodes + self.size)[0]
        return {}


class Geo:
    """City, country and network of an address."""
    def __init__(self, folder):
        """Expects both files in the folder, opened on first use."""
        self.files, self.cache, self.open = (folder + "/GeoLite2-City.mmdb", folder + "/GeoLite2-ASN.mmdb"), {}, {}

    def _get(self, path, ip):
        """Asks a file and opens it again after an update."""
        db = self.open.get(path)
        if not db or db.mtime != os.stat(path).st_mtime:
            db = self.open[path] = Mmdb(path)
            self.cache.clear()
        return db.get(ip)

    def look(self, ip):
        """The place of an address, empty fields if unknown."""
        if ip not in self.cache:
            try:
                c, a = self._get(self.files[0], ip), self._get(self.files[1], ip)
                name = lambda d: (d.get("names") or {}).get("de") or (d.get("names") or {}).get("en") or ""
                r = {"city": name(c.get("city") or {}), "country": (c.get("country") or c.get("registered_country") or {}).get("iso_code") or "",
                     "net": a.get("autonomous_system_organization") or ""}
            except (OSError, ValueError, IndexError, KeyError):
                return {"city": "", "country": "", "net": ""}
            if len(self.cache) > 5000:
                self.cache.clear()
            self.cache[ip] = r
        return self.cache[ip]
