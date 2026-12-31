"""Measures host, processes, containers and GPU. Only reads, changes nothing."""
import ipaddress
import os
import re
import socket
import subprocess
import threading
import time
from collections import deque

import config
import engines
import graphics
from access import rule_hosts
from host import ROOT as HOST, cron_unit
from mounts import Mounts
from texts import Text

CRON = cron_unit()
TICK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
NCPU = os.cpu_count() or 1


def physical_nics(root="/sys/class/net"):
    """Network ports with real hardware behind them, so without bridges, tunnels and virtual ports."""
    try:
        return sorted(n for n in os.listdir(root) if os.path.exists(f"{root}/{n}/device"))
    except OSError:
        return []


def default_nic(path="/proc/net/route"):
    """The port that leads outside. In some virtual machines and system containers no port has hardware of its own."""
    return sorted({f[0] for f in (line.split() for line in read(path).splitlines()[1:]) if len(f) > 7 and f[1] == f[7] == "00000000"})


def host_addresses(family="-4"):
    """The addresses of the server itself, IPv4 unless family is -6."""
    try:
        out = subprocess.run(["ip", "-o", family, "addr", "show", "scope", "global"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return set(re.findall(r"\binet6? ([\da-f.:]+)/", out))


DOCKER_NETS = config.DOCKER_NETS
HOST_IPS = config.HOST_IPS or host_addresses()

# Readable names for system services, the rest keep the name of their systemd unit
UNITS = {"smbd.service": Text("File sharing (Samba)"), "netatalk.service": Text("File sharing (AFP)"), "docker.service": "Docker", "podman.service": "Podman", "containerd.service": "Docker (containerd)",
         "smb.service": Text("File sharing (Samba)"), "ssh.service": "SSH", "sshd.service": "SSH", CRON: Text("Scheduled tasks (cron)"), "crowdsec.service": "CrowdSec", "init.scope": "systemd",
         "sign-ins": Text("Sign-ins (SSH, terminal)")}
# Mixed groups: only the process tells what is running here
MIXED = (CRON, "sign-ins")

SECRET = [
    re.compile(r"(?i)((?:api[-_]?key|token|pass(?:w(?:or)?d|wd)?|secret|auth|credential)s?[\"']?(?:=|:|%3d|\s+)\s*[\"']?)([^\s\"'&]+)"),
    re.compile(r"(://[^/\s:@]*:)([^@/\s]+)(?=@)"),
]
SECRET_DB = re.compile(r"(?<=\s)(-p)(\S+)")  # short form for database programs only, it would hit -pix_fmt and the like otherwise


def mask(cmd):
    """Hides credentials in a command line."""
    for rx in SECRET:
        cmd = rx.sub(r"\1***", cmd)
    return SECRET_DB.sub(r"\1***", cmd) if re.search(r"mysql|mariadb", cmd) else cmd


def read(path, default=""):
    """The content of a file, or the default if it cannot be read."""
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return default


NICS = config.NICS or physical_nics() or default_nic()

# The usual drivers for the temperature of a processor: AMD, Intel, then boards with ARM. The last one is a zone of the firmware
CPU_SENSORS = ("k10temp", "zenpower", "coretemp", "cpu_thermal", "cpu0_thermal", "soc_thermal", "acpitz")
DISK = re.compile(r"(?:[shv]d|xvd)[a-z]+|nvme\d+n\d+|mmcblk\d+")   # whole disks, no partitions


def temperatures(root="/sys/class/hwmon"):
    """{sensor: °C}. The one of the processor is called CPU, whatever its driver is."""
    try:
        chips = sorted(os.listdir(root), key=lambda n: int(re.sub(r"\D", "", n) or 0))
    except OSError:
        return {}
    found = [(i, read(f"{root}/{c}/name").strip(), read(f"{root}/{c}/temp1_input").strip()) for i, c in enumerate(chips, 1)]
    found = [(i, name, round(int(t) / 1000)) for i, name, t in found if name and re.fullmatch(r"-?\d+", t)]
    cpu = min((x for x in found if x[1] in CPU_SENSORS), key=lambda x: CPU_SENSORS.index(x[1]), default=None)
    return {"CPU" if x is cpu else f"{x[1].upper()} {x[0]}": x[2] for x in found}


def cgroup(cid, pid=0):
    """Folder with the counters of a container. The kernel names it for every process, whatever engine, driver or parent it has."""
    base = HOST + "/sys/fs/cgroup"
    if m := re.search(rf"^0::(/\S*{cid}[^/\s]*)", engines.group(pid), re.M):
        return f"{base}{m[1]}/"
    scope = f"{base}/system.slice/docker-{cid}.scope/"
    return scope if os.path.isdir(scope) else f"{base}/docker/{cid}/"


def net_dev(path):
    """{interface: (rx, tx)} from a net/dev file."""
    out = {}
    for line in read(path).split("\n")[2:]:
        if ":" in line:
            name, v = line.split(":", 1)
            v = v.split()
            out[name.strip()] = (int(v[0]), int(v[8]))
    return out


def own_prefixes():
    """The own /64 networks count as LAN although their addresses are globally valid."""
    nets = []
    for line in read("/proc/net/if_inet6").splitlines():
        p = line.split()
        if p[5] in NICS:
            nets.append(ipaddress.ip_network((int(p[0], 16), int(p[2], 16)), strict=False))
    return nets


def hex_ip(h):
    """An address in the notation of /proc/net/tcp."""
    raw = bytes.fromhex(h)
    raw = b"".join(raw[i:i + 4][::-1] for i in range(0, len(raw), 4))
    ip = ipaddress.ip_address(raw)
    return getattr(ip, "ipv4_mapped", None) or ip


FOUND_NETS = []   # networks of Docker that DOCKER_NETS does not name
_gateways = set()


def learn(networks):
    """Notes the networks of Docker on this server: the gateway of such a network is an address of the server itself.

    With macvlan it is the router, so containers with an address in the LAN stay devices of the LAN.
    """
    new = {(n.get(g), n.get(p)) for n in networks for g, p in (("Gateway", "IPPrefixLen"), ("IPv6Gateway", "GlobalIPv6PrefixLen"))} - _gateways
    new = {(g, p) for g, p in new if g and p}
    if not new:
        return
    own = host_addresses() | host_addresses("-6")
    _gateways.update(new)
    FOUND_NETS.extend(ipaddress.ip_network(f"{g}/{p}", strict=False) for g, p in sorted(new) if g in own)


def scope_of(ip, prefixes=()):
    """Where an address belongs: the server itself, the LAN or the internet."""
    if any(ip.version == n.version and ip in n for n in [*DOCKER_NETS, *FOUND_NETS]) or str(ip) in HOST_IPS:
        return "internal"
    if ip.is_private or ip.is_link_local or any(ip.version == n.version and ip in n for n in prefixes):
        return "LAN"
    return "Internet"


def from_cron(pid):
    """Does the process descend from cron?"""
    for _ in range(12):
        raw = read(f"/proc/{pid}/stat")
        if pid < 2 or not raw:
            return False
        r = raw.rfind(")")
        if raw[raw.find("(") + 1:r].lower() in ("cron", "crond"):
            return True
        pid = int(raw[r + 2:].split()[1])
    return False


def sockets(pid):
    """Numbers of the sockets a process holds open."""
    res = set()
    try:
        for fd in os.listdir(f"/proc/{pid}/fd"):
            try:
                m = re.match(r"socket:\[(\d+)\]", os.readlink(f"/proc/{pid}/fd/{fd}"))
            except OSError:
                continue
            if m:
                res.add(m[1])
    except OSError:
        pass
    return res


def connections(pid, prefixes=()):
    """Established TCP connections in the network namespace of pid."""
    out = []
    for f in ("tcp", "tcp6"):
        for line in read(f"/proc/{pid}/net/{f}").split("\n")[1:]:
            p = line.split()
            if len(p) > 9 and p[3] == "01":
                lip, lport = p[1].split(":")
                rip, rport = p[2].split(":")
                ip = hex_ip(rip)
                out.append({"ip": str(ip), "port": int(rport, 16), "lport": int(lport, 16),
                            "scope": scope_of(ip, prefixes), "inode": p[9]})
    return out


class HostNet:
    """Traffic per process in the host network: Samba, SSH, containers with host networking.

    The kernel counts bytes per TCP connection (ss), the socket number leads to the process.
    UDP is not counted.
    """

    def __init__(self):
        """Starts without a sample to compare with."""
        self.prev, self.owner, self.names, self.asked = None, {}, {}, {}

    def read(self, dt, pids, prefixes):
        """{pid: {"rx", "tx", "peers": {ip: bytes/s}, "scopes"}}"""
        try:
            out = subprocess.run(["ss", "-HOtin", "-e", "state", "established"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return {}
        cur, flows = {}, []
        for line in out.splitlines():
            f = line.split()
            ino = re.search(r"\bino:(\d+)", line)
            if len(f) < 4 or not ino:
                continue
            rx, tx = (re.search(k + r":(\d+)", line) for k in ("bytes_received", "bytes_sent"))
            now = (int(rx[1]) if rx else 0, int(tx[1]) if tx else 0)
            cur[ino[1]] = now
            if self.prev is None:
                continue
            old = self.prev.get(ino[1], (0, 0))
            d = [max(0, a - b) / dt for a, b in zip(now, old)]
            if sum(d) < 500:
                continue
            try:
                ip = ipaddress.ip_address(f[3].rsplit(":", 1)[0].strip("[]").split("%")[0])
            except ValueError:
                continue
            ip = getattr(ip, "ipv4_mapped", None) or ip
            scope = scope_of(ip, prefixes)
            if scope != "internal":
                flows.append((ino[1], d, str(ip), scope))
        self.prev = cur
        self.owner = {i: p for i, p in self.owner.items() if i in cur and p in pids}
        if any(i not in self.owner for i, *_ in flows):
            self._owners(pids, {i for i, *_ in flows})
        res = {}
        for ino, d, ip, scope in flows:
            pid = self.owner.get(ino)
            if pid:
                r = res.setdefault(pid, {"rx": 0, "tx": 0, "peers": {}, "scopes": {}})
                r["rx"] += round(d[0])
                r["tx"] += round(d[1])
                r["peers"][ip] = r["peers"].get(ip, 0) + sum(d)
                r["scopes"][scope] = r["scopes"].get(scope, 0) + 1
        return res

    def _owners(self, pids, want):
        """Finds the processes that hold the wanted sockets."""
        for pid in pids:
            try:
                fds = os.listdir(f"/proc/{pid}/fd")
            except OSError:
                continue
            for fd in fds:
                try:
                    link = os.readlink(f"/proc/{pid}/fd/{fd}")
                except OSError:
                    continue
                if link.startswith("socket:[") and link[8:-1] in want:
                    self.owner[link[8:-1]] = pid

    def device(self, ip):
        """Device name from the local DNS. The lookup runs in the background, until then it is the address."""
        if time.time() - self.asked.get(ip, 0) > 3600:
            self.asked[ip] = time.time()
            threading.Thread(target=self._resolve, args=(ip,), daemon=True).start()
        return self.names.get(ip, ip)

    def _resolve(self, ip):
        """Looks up one name and remembers it."""
        try:
            v4 = ip
            if ":" in ip:
                # A device keeps its MAC address within the LAN, which leads to its IPv4 address
                neigh = [l.split() for l in subprocess.run(["ip", "neigh"], capture_output=True, text=True, timeout=5).stdout.splitlines()]
                mac = {l[0]: l[l.index("lladdr") + 1] for l in neigh if "lladdr" in l}
                v4 = next((a for a, m in mac.items() if m == mac.get(ip) and ":" not in a), ip)
            self.names[ip] = v4
            self.names[ip] = socket.gethostbyaddr(v4)[0].split(".")[0]
        except (OSError, subprocess.SubprocessError, ValueError):
            pass


# The physical core each thread belongs to
CORE_OF = [int(read(f"/sys/devices/system/cpu/cpu{i}/topology/core_id").strip() or i) for i in range(NCPU)]


class Collector:
    """Takes the samples and keeps the latest ones in memory."""
    def __init__(self, gpu=True):
        """Reads users and containers once, then samples in the background."""
        self.gpu = graphics.Graphics(gpu)
        self.hostnet = HostNet()
        self.mounts = Mounts()
        self.lock = threading.Lock()
        self.snap = {}
        self.ring = deque(maxlen=150)
        self.netraw = deque(maxlen=151)   # counters of all interfaces, networks.py turns them into rates on request
        self.meta = {}         # pid: facts about the process that never change
        self.prev = {}         # pid: (start, cpu, read, written)
        self.containers = {}   # full id: details
        self.prev_c = {}
        self.prev_host = None
        self.scopes = {}
        self.prefixes = own_prefixes()
        self.users = {}
        self.last_view = 0
        self.started = False
        self.wake = threading.Event()
        self.minute = None
        self.on_minute = None
        self.docker_error = ""
        self._load_users()
        self.poll_docker()
        threading.Thread(target=self._docker_loop, daemon=True).start()
        threading.Thread(target=self._loop, daemon=True).start()

    def _load_users(self):
        """User names of the host by their number."""
        for line in read(HOST + "/etc/passwd").splitlines():
            p = line.split(":")
            if len(p) > 2:
                self.users[p[2]] = p[0]

    def touch(self):
        """Somebody is watching: sample faster."""
        idle = time.time() - self.last_view > 20
        self.last_view = time.time()
        if idle:
            self.wake.set()

    # ---------- Docker ----------
    def _docker_loop(self):
        """Refreshes the containers every five seconds."""
        while True:
            time.sleep(5)
            self.poll_docker()

    def poll_docker(self):
        """Reads the running containers."""
        data, errors = engines.listing()
        self.docker_error = ", ".join(sorted({engines.name(url) for url in errors}))
        # What an engine that does not answer ran last stays
        out = {k: c for k, c in self.containers.items() if c["engine"] in errors}
        learn([n for c in data for n in ((c.get("NetworkSettings") or {}).get("Networks") or {}).values()])
        for c in data:
            labels = c.get("Labels") or {}
            nets = (c.get("NetworkSettings") or {}).get("Networks") or {}
            mode = (c.get("HostConfig") or {}).get("NetworkMode", "")
            out[c["Id"]] = {
                "engine": c["Engine"], "name": c["Names"][0].lstrip("/"), "image": c["Image"], "status": c["Status"],
                "hosts": sorted(rule_hosts(labels)), "stack": labels.get("com.docker.compose.project", ""),
                "netmode": mode,
                "nets": [{"name": k, "id": n.get("NetworkID", ""), "ip": n["IPAddress"]} for k, n in nets.items()
                         if n.get("IPAddress") and not mode.startswith("container:")],   # Podman repeats the network of a pod for all its containers
                "ips": [n.get("IPAddress") for n in nets.values() if n.get("IPAddress")],
                "ports": sorted({f"{p.get('IP', '')}:{p['PublicPort']}→{p['PrivatePort']}/{p['Type']}"
                                 for p in c.get("Ports") or [] if p.get("PublicPort") and ":" not in p.get("IP", "")}),
                "mounts": [f"{m.get('Source')} → {m.get('Destination')}" for m in c.get("Mounts") or []],
            }
        self.containers = out

    # ---------- Processes ----------
    def _meta(self, pid, comm, start, ppid):
        """Facts about a process, read only once: group, command line, user."""
        m = self.meta.get(pid)
        if m and m["start"] == start and m["comm"] == comm:
            return m
        cg = engines.group(pid)
        cid = engines.container_id(cg)
        if ppid == 2 or pid == 2:
            kind, group = "kernel", "kernel"
        elif cid:
            kind, group = "container", cid
        elif comm in engines.HELPERS or comm in engines.FORWARDERS and comm != "docker-proxy":
            kind, group = "system", "podman.service"
        else:
            kind = "system"
            unit = cg.strip().split("/")[-1] if cg else ""
            if unit.startswith("session-") or "user.slice" in cg:
                # cron opens a session of its own for its jobs, they still belong to cron
                group = CRON if from_cron(ppid) else "sign-ins"
            else:
                group = unit or "init"
        cmd = read(f"/proc/{pid}/cmdline").replace("\0", " ").strip()
        uid = ""
        for line in read(f"/proc/{pid}/status").splitlines():
            if line.startswith("Uid:"):
                uid = line.split()[1]
                break
        user = uid if kind == "container" and uid != "0" else self.users.get(uid, uid)
        m = {"start": start, "comm": comm, "kind": kind, "group": group, "cmd": mask(cmd)[:600], "user": user}
        self.meta[pid] = m
        return m

    def _processes(self, dt, gprocs, btime, now):
        """All processes with their usage since the last sample."""
        rows, alive = [], {}
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            pid = int(d)
            raw = read(f"/proc/{d}/stat")
            if not raw:
                continue
            r = raw.rfind(")")
            comm = raw[raw.find("(") + 1:r]
            f = raw[r + 2:].split()
            ppid, start = int(f[1]), int(f[19])
            m = self._meta(pid, comm, start, ppid)
            cpu = int(f[11]) + int(f[12])
            rd = wr = 0
            if m["kind"] != "kernel":
                for line in read(f"/proc/{d}/io").splitlines():
                    if line.startswith("read_bytes"):
                        rd = int(line.split()[1])
                    elif line.startswith("write_bytes"):
                        wr = int(line.split()[1])
            old = self.prev.get(pid)
            alive[pid] = (start, cpu, rd, wr)
            c = r_ = w_ = 0.0
            if old and old[0] == start:
                c = max(0, cpu - old[1]) / TICK / dt / NCPU * 100
                r_, w_ = max(0, rd - old[2]) / dt, max(0, wr - old[3]) / dt
            g = gprocs.get(pid)
            rows.append({"pid": pid, "ppid": ppid, "name": comm, "state": f[0], "cpu": round(c, 2),
                         "mem": int(f[21]) * PAGE, "rd": round(r_), "wr": round(w_), "threads": int(f[17]),
                         "up": round(now - btime - start / TICK), "user": m["user"], "cmd": m["cmd"],
                         "kind": m["kind"], "group": m["group"],
                         **({"gpu": g} if g else {})})
        self.prev = alive
        for pid in [p for p in self.meta if p not in alive]:
            del self.meta[pid]
        return rows

    def _host_traffic(self, procs, dt):
        """Adds traffic and remote device to processes in the host network."""
        hostmode = {k for k, c in self.containers.items() if c["netmode"] == "host"}
        # These only pass on traffic that already counts for the container
        mine = {p["pid"]: p for p in procs if (p["kind"] == "system" or p["group"] in hostmode) and p["name"] not in engines.FORWARDERS}
        for pid, t in self.hostnet.read(dt, mine, self.prefixes).items():
            p = mine[pid]
            p.update(rx=t["rx"], tx=t["tx"], scopes=t["scopes"])
            p["peer"] = self.hostnet.device(max(t["peers"], key=t["peers"].get))
            # Samba works as the signed-in user although it was started as root
            euid = re.search(r"^Uid:\s+\d+\s+(\d+)", read(f"/proc/{pid}/status"), re.M)
            if euid and p["kind"] == "system":
                p["user"] = self.users.get(euid[1], euid[1])

    # ---------- Groups ----------
    def _groups(self, procs, dt):
        """Sums up processes per container and system service."""
        groups, conts, cur = {}, self.containers, {}
        for p in procs:
            key = p["group"]
            g = groups.get(key)
            if g is None:
                g = groups[key] = {"id": key[:12] if p["kind"] == "container" else key, "kind": p["kind"], "name": key,
                                   "cpu": 0, "mem": 0, "rd": 0, "wr": 0, "n": 0, "rx": None, "tx": None,
                                   "gpu": None, "pid": p["pid"]}
            g["pid"] = min(g["pid"], p["pid"])
            g["n"] += 1
            for k in ("cpu", "mem", "rd", "wr"):
                g[k] += p[k]
            if key in MIXED:
                load = p["cpu"] + (p["rd"] + p["wr"] + p.get("rx", 0) + p.get("tx", 0)) / 1e6
                if load > g.get("_load", 0.1):
                    g["_load"], g["main"] = load, p["name"]
            if p.get("rx") is not None:
                if p["rx"] + p["tx"] > g.get("_top", -1):
                    g["_top"], g["peer"], g["netuser"] = p["rx"] + p["tx"], p["peer"], p["user"]
                g["rx"], g["tx"] = (g["rx"] or 0) + p["rx"], (g["tx"] or 0) + p["tx"]
                g["scopes"] = {k: g.get("scopes", {}).get(k, 0) + p["scopes"].get(k, 0) for k in {*g.get("scopes", {}), *p["scopes"]}}
            if p.get("gpu"):
                g["gpu"] = graphics.add(g["gpu"], p["gpu"])
        by_id = {}
        for key, g in groups.items():
            g.pop("_top", None)
            g.pop("_load", None)
            if g["kind"] == "kernel":
                g["name"] = Text("Kernel (incl. ZFS)")
            if g["kind"] != "container":
                if key.endswith(".service"):
                    # The sum misses short-lived processes, the cgroup of the service includes them
                    use = re.search(r"usage_usec (\d+)", read(f"{HOST}/sys/fs/cgroup/system.slice/{key}/cpu.stat"))
                    if use:
                        cur[key] = (0, int(use[1]), None)
                        if key in self.prev_c:
                            g["cpu"] = max(g["cpu"], (int(use[1]) - self.prev_c[key][1]) / 1e6 / dt / NCPU * 100)
                g["cpu"] = round(g["cpu"], 2)
                g["name"] = UNITS.get(g["name"], g["name"].removesuffix(".service"))
                continue
            c = conts.get(key)
            by_id[key] = g
            g["name"] = c["name"] if c else key[:12]
            g["status"] = c["status"] if c else ""
            g["stack"] = c["stack"] if c else ""
            # The sum misses short-lived processes, so CPU and memory come from the cgroup
            cg = cgroup(key, g["pid"])
            usage = re.search(r"usage_usec (\d+)", read(cg + "cpu.stat"))
            cm = read(cg + "memory.current").strip()
            if cm:
                inactive = re.search(r"inactive_file (\d+)", read(cg + "memory.stat"))
                g["mem"] = max(0, int(cm) - int(inactive.group(1) if inactive else 0))
            mode = c["netmode"] if c else ""
            net = None
            if mode == "host":
                g["netnote"] = Text("host network")
            elif mode.startswith("container:"):
                other = conts.get(mode[10:])
                g["netnote"] = Text("network of {0}", other["name"] if other else mode[10:22])
            else:
                dev = net_dev(f"/proc/{g['pid']}/net/dev")
                net = (sum(v[0] for n, v in dev.items() if n != "lo"), sum(v[1] for n, v in dev.items() if n != "lo"))
            use = int(usage.group(1)) if usage else None
            old = self.prev_c.get(key)
            cur[key] = (g["pid"], use, net)
            if old and old[0] == g["pid"]:
                if use is not None and old[1] is not None:
                    g["cpu"] = max(0, use - old[1]) / 1e6 / dt / NCPU * 100
                if net and old[2]:
                    g["rx"], g["tx"] = (round(max(0, net[i] - old[2][i]) / dt) for i in (0, 1))
            g["cpu"] = round(g["cpu"], 2)
        self.prev_c = cur
        self._scopes(by_id)
        return sorted(groups.values(), key=lambda g: -g["cpu"])

    def _scopes(self, groups):
        """Who does a container talk to? Only for containers with traffic, at most every 6 s."""
        now = time.time()
        for key, g in groups.items():
            if g.get("netnote") or (g["rx"] or 0) + (g["tx"] or 0) < 20000:
                continue
            old = self.scopes.get(key)
            if not old or now - old[0] > 6:
                n = {}
                for c in connections(g["pid"], self.prefixes):
                    n[c["scope"]] = n.get(c["scope"], 0) + 1
                old = self.scopes[key] = (now, n)
            g["scopes"] = old[1]
        for key in [k for k in self.scopes if k not in groups]:
            del self.scopes[key]

    # ---------- Host ----------
    def _host(self, dt, now):
        """Values of the whole server and its boot time."""
        cpu = {}
        btime = now
        for line in read("/proc/stat").splitlines():
            if line.startswith("cpu"):
                n, *v = line.split()
                v = [int(x) for x in v[:8]]
                cpu[n] = (sum(v), v[3] + v[4], v[4])
            elif line.startswith("btime"):
                btime = int(line.split()[1])
        nets = net_dev("/proc/net/dev")
        self.netraw.append((now, nets))
        nics = {n: nets[n] for n in NICS if n in nets}
        disks = {}
        for line in read("/proc/diskstats").splitlines():
            f = line.split()
            if DISK.fullmatch(f[2]):
                disks[f[2]] = (int(f[5]) * 512, int(f[9]) * 512, int(f[12]))
        mem = {l.split(":")[0]: int(l.split()[1]) * 1024 for l in read("/proc/meminfo").splitlines() if len(l.split()) > 1}
        arc = re.search(r"^size\s+\d+\s+(\d+)", read("/proc/spl/kstat/zfs/arcstats"), re.M)
        arc = int(arc.group(1)) if arc else 0
        cur, old = (cpu, nics, disks), self.prev_host
        self.prev_host = cur

        def pct(n, i=1):
            """Share of one CPU column since the last sample."""
            if not old or n not in old[0]:
                return 0
            tot = cpu[n][0] - old[0][n][0]
            part = cpu[n][i] - old[0][n][i]
            return round(max(0, min(100, 100 * ((tot - part) if i == 1 else part) / tot)), 1) if tot > 0 else 0

        h = {"cpu": pct("cpu"), "iowait": pct("cpu", 2), "cores": [pct(f"cpu{i}") for i in range(NCPU)], "core_of": CORE_OF,
             "load": [float(x) for x in read("/proc/loadavg").split()[:3]], "uptime": round(now - btime)}
        freq = [int(read(f"/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq", "0") or 0) for i in range(NCPU)]
        h["mhz"] = round(sum(freq) / len(freq) / 1000)
        h["cpu_name"] = (re.search(r"model name\s*:\s*(.+)", read("/proc/cpuinfo")) or [0, ""])[1]
        # The kernel counts the ZFS cache as used although it is released on demand
        used = mem["MemTotal"] - mem["MemAvailable"]
        h["mem"] = {"total": mem["MemTotal"], "used": max(0, used - arc), "arc": arc, "cache": mem["Cached"] + mem["Buffers"],
                    "free": mem["MemFree"], "swap": mem["SwapTotal"] - mem["SwapFree"], "swap_total": mem["SwapTotal"]}
        h["nics"], h["disks"] = {}, {}
        for n, v in nics.items():
            o = old[1].get(n) if old else None
            h["nics"][n] = {"rx": round(max(0, v[0] - o[0]) / dt) if o else 0, "tx": round(max(0, v[1] - o[1]) / dt) if o else 0,
                            "rx_total": v[0], "tx_total": v[1], "speed": int(read(f"/sys/class/net/{n}/speed", "0").strip() or 0)}
        for n, v in disks.items():
            o = old[2].get(n) if old else None
            h["disks"][n] = {"rd": round((v[0] - o[0]) / dt) if o else 0, "wr": round((v[1] - o[1]) / dt) if o else 0,
                             "busy": round(min(100, (v[2] - o[2]) / dt / 10), 1) if o else 0,
                             "model": read(f"/sys/block/{n}/device/model").strip()}
        h["rx"] = sum(v["rx"] for v in h["nics"].values())
        h["tx"] = sum(v["tx"] for v in h["nics"].values())
        h["rd"] = sum(v["rd"] for v in h["disks"].values())
        h["wr"] = sum(v["wr"] for v in h["disks"].values())
        h["busy"] = max([v["busy"] for v in h["disks"].values()] or [0])
        h["fs"] = self.mounts.levels()
        h["temps"] = temperatures()
        return h, btime

    # ---------- Loop ----------
    def _loop(self):
        """Samples every 2 seconds while somebody is watching, otherwise every 10."""
        last = None
        while True:
            t0 = time.monotonic()
            try:
                self._sample(t0 - last if last else 1)
            except Exception as e:
                print("Measurement:", repr(e), flush=True)
            last = t0
            active = time.time() - self.last_view < 20
            self.wake.clear()
            self.wake.wait(max(0.3, (2 if active else 10) - (time.monotonic() - t0)))

    def _sample(self, dt):
        """One complete sample."""
        now = time.time()
        gpus, gprocs = self.gpu.read()
        gpu = max(gpus, key=graphics.load, default={})
        host, btime = self._host(dt, now)
        procs = self._processes(dt, gprocs, btime, now)
        self._host_traffic(procs, dt)
        groups = self._groups(procs, dt)
        # Nobody cares about idle kernel threads
        shown = [p for p in procs if p["kind"] != "kernel" or p["cpu"] >= 0.05]
        for p in shown:
            if p["kind"] == "container":
                p["group"] = p["group"][:12]
        point = {"t": round(now, 1), "cpu": host["cpu"], "mem": round(100 * host["mem"]["used"] / host["mem"]["total"], 1),
                 "rx": host["rx"], "tx": host["tx"], "rd": host["rd"], "wr": host["wr"], "busy": host["busy"], "cores": host["cores"],
                 **{name: max((c[k] for c in gpus), default=0) for name, k in (("gpu", "util"), ("enc", "enc"), ("dec", "dec"), ("vid", "vid"))},
                 "gpus": {c["id"]: [c[k] for k in graphics.LOADS] for c in gpus},
                 "vram": round(100 * gpu["mem"] / gpu["mem_total"], 1) if gpu.get("mem_total") else 0,
                 "disks": {n: [d["busy"], d["rd"], d["wr"]] for n, d in host["disks"].items()},
                 "nics": {n: [d["rx"], d["tx"]] for n, d in host["nics"].items()}}
        with self.lock:
            self.snap = {"t": now, "dt": round(dt, 1), "ncpu": NCPU, "host": host, "gpu": gpu, "gpus": gpus, "groups": groups,
                         "procs": shown, "nprocs": len(procs), "docker_error": self.docker_error}
            # The first sample has nothing to compare with and would be zero everywhere
            if self.started:
                self.ring.append(point)
        if not self.started:
            self.started = True
            return
        self._history(now, dt, point, groups)

    def _history(self, now, dt, point, groups):
        """Sums up one minute and hands it to the history."""
        minute = int(now // 60) * 60
        if self.minute and self.minute["t"] != minute:
            if self.on_minute:
                self.on_minute(self.minute)
            self.minute = None
        if not self.minute:
            self.minute = {"t": minute, "dt": 0, "sum": {}, "groups": {}}
        m = self.minute
        m["dt"] += dt
        for k, v in point.items():
            if isinstance(v, (int, float)) and k != "t":
                m["sum"][k] = m["sum"].get(k, 0) + v * dt
        for g in groups:
            name = f"{g['main']} · {g['name']}" if g.get("main") else g["name"]
            s = m["groups"].setdefault(name, {"cpu": 0, "rx": 0, "tx": 0, "disk": 0, "gpu": 0})
            gp = g["gpu"] or {}
            for k, v in (("cpu", g["cpu"]), ("rx", g["rx"] or 0), ("tx", g["tx"] or 0), ("disk", g["rd"] + g["wr"]),
                         ("gpu", max(gp.get(k, 0) for k in ("sm", "enc", "dec", "vid")))):
                s[k] += v * dt

    def detail(self, pid=None, group=None):
        """Everything about one process or group, including its connections."""
        snap = self.snap
        out = {}
        if pid:
            p = next((p for p in snap.get("procs", []) if p["pid"] == pid), None)
            if not p:
                return None
            out["proc"] = p
            group = p["group"] if p["kind"] == "container" else None
            inodes = sockets(pid)
            conns = [c for c in connections(pid, self.prefixes) if c["inode"] in inodes]
        if group:
            g = next((g for g in snap.get("groups", []) if g["id"] == group), None)
            if g:
                out["group"] = g
                full = next((k for k in self.containers if k.startswith(group)), None) if g["kind"] == "container" else None
                if full:
                    out["container"] = self.containers[full]
                if not pid:
                    conns = connections(g["pid"], self.prefixes)
                    if not full or self.containers[full]["netmode"] == "host":
                        # In the host network this lists the connections of the whole server, so keep only its own
                        inodes = set().union(*(sockets(p["pid"]) for p in snap.get("procs", []) if p["group"] == group))
                        conns = [c for c in conns if c["inode"] in inodes]
            elif not pid:
                return None
        by = {}
        for c in conns:
            k = (c["ip"], c["scope"])
            e = by.setdefault(k, {"ip": c["ip"], "scope": c["scope"], "n": 0, "ports": set()})
            e["n"] += 1
            e["ports"].add(c["port"] if c["port"] < 32768 or c["lport"] >= 32768 else c["lport"])
        names = {ip: c["name"] for c in self.containers.values() for ip in c["ips"]}
        out["conns"] = [{**e, "ports": sorted(e["ports"])[:6], "name": names.get(e["ip"], "")}
                        for e in sorted(by.values(), key=lambda e: -e["n"])[:40]]
        return out
