"""Virtual networks: which bridges exist, which containers are attached and how much passes through.

Everything comes from the kernel and the list of containers, no further permission at Docker is needed. Nothing here
runs until somebody opens the view, only the counters of the host are kept along with the other samples.
"""
import ipaddress
import os
import threading
import time

from collector import net_dev, read

SYS = "/sys/class/net"


def routes(path):
    """[(interface, network)] from a route file, without default routes and single addresses."""
    out = []
    for line in read(path).splitlines()[1:]:
        f = line.split()
        if len(f) > 7 and f[1] != "00000000" and f[7] != "FFFFFFFF":
            address, mask = (ipaddress.ip_address(bytes.fromhex(x)[::-1]) for x in (f[1], f[7]))
            try:
                out.append((f[0], ipaddress.ip_network(f"{address}/{mask}")))
            except ValueError:
                continue
    return out


def bridges(root=SYS):
    """{bridge: its virtual ports}. A real port in a bridge carries the traffic of the server and is left out."""
    try:
        names = sorted(n for n in os.listdir(root) if os.path.isdir(f"{root}/{n}/bridge"))
        return {n: [p for p in os.listdir(f"{root}/{n}/brif") if not os.path.exists(f"{root}/{p}/device")] for n in names}
    except OSError:
        return {}


def within(ip, nets):
    """The interface whose network contains the address, empty if there is none."""
    try:
        return next((n for n, net in nets if ipaddress.ip_address(ip) in net), "")
    except ValueError:
        return ""


def traffic(old, new, ports, seconds):
    """(received, sent) per second as the containers see it: what a port of the bridge sends arrives in the container."""
    both = [(old[p], new[p]) for p in ports if p in old and p in new]
    return tuple(round(sum(max(0, b[i] - a[i]) for a, b in both) / seconds) if seconds > 0 else 0 for i in (1, 0))


class Networks:
    """Puts the networks together on request."""

    def __init__(self, collector):
        """Takes the collector for containers, processes and counters."""
        self.col, self.lock = collector, threading.Lock()
        self.last, self.when = None, 0
        self.before = {}   # (container, interface): (time, received, sent)
        self.ports = {}    # (container, interface): port of the bridge

    def _port(self, key, counters, free, host):
        """The port of the bridge a container is attached to, empty while unknown.

        Both ends count the same bytes the other way round. Equal numbers that occur once are proof enough, and an
        assignment stays until the port is gone.
        """
        if self.ports.get(key) not in free:
            same = [p for p in free if p in host and sum(counters) and host[p] == counters[::-1]]
            self.ports.pop(key, None)
            if len(same) == 1:
                self.ports[key] = same[0]
        return self.ports.get(key, "")

    def snapshot(self):
        """{networks, points}. Several viewers share one result."""
        with self.lock:
            if self.last is None or time.time() - self.when > 1.5:
                self.last, self.when = self._build(), time.time()
            return self.last

    def _build(self):
        """Reads the bridges, then every container in its own network namespace."""
        raw, conts = list(self.col.netraw), dict(self.col.containers)
        host, own, ports = net_dev("/proc/net/dev"), routes("/proc/net/route"), bridges()
        own = [(n, net) for n, net in own if n in ports]
        pids = {g["id"]: g["pid"] for g in self.col.snap.get("groups", []) if g["kind"] == "container"}
        shared, seen, nets = {}, {}, {}
        for c in conts.values():
            if c["netmode"].startswith("container:"):
                shared.setdefault(c["netmode"][10:], []).append(c["name"])
        for b in ports:
            nets[b] = {"id": b, "name": "", "iface": b, "subnet": next((str(net) for n, net in own if n == b), ""), "kind": "bridge", "containers": []}
        for cid, c in sorted(conts.items(), key=lambda x: x[1]["name"].lower()):
            pid = pids.get(cid[:12])
            inside, there = (net_dev(f"/proc/{pid}/net/dev"), routes(f"/proc/{pid}/net/route")) if pid and c["nets"] else ({}, [])
            for n in c["nets"]:
                bridge = within(n["ip"], own)
                # Without a bridge the container has an address of its own in the network of the server
                net = nets.get(bridge) or nets.setdefault(n["id"], {"id": n["id"][:12], "name": "", "iface": "", "subnet": "", "kind": "direct", "containers": []})
                net["name"] = n["name"]
                eth = within(n["ip"], there)
                row = {"id": cid[:12], "name": c["name"], "ip": n["ip"], "iface": eth, "port": "", "rx": None, "tx": None, "shared": sorted(shared.get(cid, []))}
                if eth in inside:
                    key, now, count = (cid, eth), time.time(), inside[eth]
                    seen[key] = (now, *count)
                    if old := self.before.get(key):
                        row["rx"], row["tx"] = (round(max(0, a - b) / (now - old[0])) for a, b in zip(count, old[1:]))
                    row["port"] = self._port(key, count, ports.get(bridge, []), host)
                net["containers"].append(row)
        self.before = seen
        self.ports = {k: v for k, v in self.ports.items() if k in seen}
        points = [{"t": t1, "nets": {b: traffic(a, x, p, t1 - t0) for b, p in ports.items()}} for (t0, a), (t1, x) in zip(raw, raw[1:])]
        for n in nets.values():
            if n["kind"] == "bridge":
                n["rx"], n["tx"] = points[-1]["nets"][n["id"]] if points else (0, 0)
            else:
                n["rx"], n["tx"] = (sum(c[k] or 0 for c in n["containers"]) for k in ("rx", "tx"))
        for i, p in enumerate(points):
            points[i] = {"t": round(p["t"], 1), "nets": {b: v for b, v in p["nets"].items() if any(v)}}
        order = sorted(nets.values(), key=lambda n: (not n["containers"], (n["name"] or n["iface"]).lower()))
        return {"networks": order, "host": sorted(c["name"] for c in conts.values() if c["netmode"] == "host"), "points": points}
