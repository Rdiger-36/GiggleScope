"""Measures graphics cards: NVIDIA through nvidia-smi, Intel and AMD through what the Linux kernel counts itself.

For Intel and AMD every open graphics device has counters in /proc/PID/fdinfo, described in the documentation of the kernel
under "DRM client usage stats". That covers integrated graphics as well as cards and needs neither a program nor access to
the device. The kernel has them since 5.19 for the drivers i915 and amdgpu and since 6.11 for xe.
"""
import os
import re
import shutil
import subprocess
import threading
import time

DRIVERS = {"i915": "Intel", "xe": "Intel", "amdgpu": "AMD"}
DEVICE = re.compile(r"(?:^|/)(?:card|renderD)\d+$")
PCI_IDS = "/usr/share/misc/pci.ids"
LOADS = ("util", "enc", "dec", "vid")
# What an engine works on. Copying and scaling are left out, they run along with the others
ENGINES = {"render": "sm", "compute": "sm", "rcs": "sm", "ccs": "sm", "gfx": "sm", "video": "vid", "vcs": "vid",
           "enc": "enc", "enc_1": "enc", "dec": "dec", "jpeg": "dec"}
# Looking through all open files of all processes takes a moment, so only this often. New processes are looked at right away
RESCAN = 10


def read(path):
    """Content of a file, empty if it cannot be read."""
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except (OSError, ValueError):
        return ""


def number(path, scale=1.0):
    """The number in a file, None if there is none."""
    try:
        return float(read(path)) / scale
    except ValueError:
        return None


def load(card):
    """How busy a card is: compute, encoder, decoder or video, whichever has the most to do."""
    return max(card.get(k) or 0 for k in LOADS)


def add(total, part):
    """Adds the usage of a process to that of its group, also per card."""
    total = total or {}
    out = {k: total.get(k, 0) + v for k, v in part.items() if k != "cards"}
    if "cards" in part or "cards" in total:
        cards = dict(total.get("cards", {}))
        for name, use in part.get("cards", {}).items():
            cards[name] = add(cards.get(name), use)
        out["cards"] = cards
    return out


def model(vendor, device, brand, path=PCI_IDS):
    """The name of a card from the list of PCI devices, for example "Intel UHD Graphics 630"."""
    inside = False
    try:
        with open(path, errors="replace") as f:
            for line in f:
                if line[0] not in "\t#\n":
                    if inside:
                        break
                    inside = line.startswith(vendor + " ")
                elif inside and line.startswith(f"\t{device} "):
                    name = line.split(None, 1)[1].strip()
                    # The chip comes first, what is printed on the box is in brackets
                    name = re.sub(r".*\[(.+)\].*", r"\1", name)
                    return name if name.startswith(brand) else f"{brand} {name}"
    except OSError:
        pass
    return f"{brand} graphics {device}"


def cards(root="/sys/class/drm"):
    """The cards of Intel and AMD: PCI address, driver and folder."""
    out = []
    try:
        names = sorted((n for n in os.listdir(root) if re.fullmatch(r"card\d+", n)), key=lambda n: int(n[4:]))
    except OSError:
        return out
    for name in names:
        folder = os.path.realpath(f"{root}/{name}/device")
        driver = os.path.basename(os.path.realpath(folder + "/driver"))
        if driver in DRIVERS:
            out.append((os.path.basename(folder), driver, folder))
    return out


def present():
    """Whether there is a card that can be measured."""
    return bool(shutil.which("nvidia-smi") or cards())


def counters(text):
    """The counters of one open device: card, client, busy time per kind of work, memory in MiB. None if it is something else."""
    f = dict(re.findall(r"^([\w-]+):[ \t]*(.*?)[ \t]*$", text, re.M))
    if f.get("drm-driver") not in DRIVERS or "drm-client-id" not in f:
        return None
    busy, memory, legacy = {}, {}, {}
    for key, value in f.items():
        kind, _, name = key.removeprefix("drm-").partition("-")
        m = re.match(r"(\d+)\s*(KiB|MiB)?", value)
        if not key.startswith("drm-") or not m:
            continue
        n = int(m[1])
        if kind == "engine" and name in ENGINES:      # nanoseconds
            busy[name] = (n, None, int(f.get("drm-engine-capacity-" + name) or 1))
        elif kind == "cycles" and name in ENGINES and "drm-total-cycles-" + name in f:   # xe counts in its own clock
            busy[name] = (n, int(f["drm-total-cycles-" + name]), int(f.get("drm-engine-capacity-" + name) or 1))
        elif kind in ("resident", "memory"):
            (memory if kind == "resident" else legacy)[name] = n * {"KiB": 1 / 1024, "MiB": 1}.get(m[2], 1 / 1048576)
    memory = memory or legacy     # amdgpu before 6.13
    own = sum(v for k, v in memory.items() if re.match(r"vram|local", k))
    shared = sum(v for k, v in memory.items() if re.match(r"gtt|system", k))
    return {"card": f.get("drm-pdev", ""), "client": f["drm-client-id"], "busy": busy, "own": own, "shared": shared}


class Kernel:
    """Cards of Intel and AMD. Measures only when somebody asks, at most every two seconds."""
    def __init__(self, proc="/proc", drm="/sys/class/drm", names=PCI_IDS):
        """Looks up the cards once."""
        self.proc, self.lock = proc, threading.Lock()
        self.cards = {}
        for pci, driver, folder in cards(drm):
            brand = DRIVERS[driver]
            ids = [read(f"{folder}/{k}").strip().removeprefix("0x") for k in ("vendor", "device")]
            self.cards[pci] = {"name": model(*ids, brand, names), "driver": driver, "folder": folder, "video": brand == "Intel" or self._unified(folder)}
        self.last, self.scanned, self.known, self.users = 0, 0, set(), set()
        self.prev, self.energy = {}, {}
        self.result = [], {}
        m = re.match(r"(\d+)\.(\d+)", os.uname().release)
        self.linux, self.counted = (int(m[1]), int(m[2])) if m else (99, 0), False

    @staticmethod
    def _unified(folder):
        """Radeon cards since VCN 4 (RX 7000) encode and decode on the same engine and count both as encoding."""
        return any((number(f"{folder}/ip_discovery/die/0/{name}/0/major") or 0) >= 4 for name in ("UVD", "VCN", "12"))

    def _devices(self, pid):
        """The numbers of the open files of a process that are graphics devices."""
        out = []
        try:
            for fd in os.listdir(f"{self.proc}/{pid}/fd"):
                try:
                    if DEVICE.search(os.readlink(f"{self.proc}/{pid}/fd/{fd}")):
                        out.append(fd)
                except OSError:
                    continue   # closed in the meantime
        except OSError:
            pass
        return out

    def _clients(self, now):
        """{(card, client): (PID, counters)}. Processes can share a device, which counts once."""
        pids = {p for p in os.listdir(self.proc) if p.isdigit()}
        full = now - self.scanned >= RESCAN
        if full:
            self.scanned = now
        out, users = {}, set()
        for pid in sorted(pids if full else self.users & pids | pids - self.known, key=int):
            for fd in self._devices(pid):
                c = counters(read(f"{self.proc}/{pid}/fdinfo/{fd}"))
                if not c:
                    continue
                users.add(pid)
                if not c["card"] and len(self.cards) == 1:
                    c["card"] = next(iter(self.cards))
                if c["card"] in self.cards:
                    out.setdefault((c["card"], c["client"]), (int(pid), c))
        self.known, self.users = pids, users
        return out

    def _usage(self, clients, dt):
        """{card: {PID: usage in percent}}"""
        prev, self.prev, out = self.prev, {}, {}
        for key, (pid, c) in clients.items():
            use = {"sm": 0.0, "enc": 0.0, "dec": 0.0, "vid": 0.0}
            self.prev[key] = {}
            self.counted = self.counted or bool(c["busy"])
            for name, (busy, total, capacity) in c["busy"].items():
                old = prev.get(key, {}).get(name)
                # The kernel allows a counter to fall back for a moment
                self.prev[key][name] = (max(busy, old[0]) if old else busy, total)
                if old:
                    span = total - old[1] if total is not None else dt * 1e9
                    if span > 0:
                        kind = ENGINES[name]
                        kind = "vid" if self.cards[key[0]]["video"] and kind != "sm" else kind
                        use[kind] = max(use[kind], min(100, 100 * max(0, busy - old[0]) / span / capacity))
            own = c["own"] + (c["shared"] if self.cards[key[0]]["driver"] == "amdgpu" or not c["own"] else 0)
            mine = out.setdefault(key[0], {}).setdefault(pid, {"sm": 0, "enc": 0, "dec": 0, "vid": 0, "mem": 0})
            for k, v in {**use, "mem": own}.items():
                mine[k] = round(mine[k] + v, 1)
        return out

    def _card(self, pci, used, now):
        """The values of a whole card. What the driver does not tell is None."""
        c, folder = self.cards[pci], self.cards[pci]["folder"]
        def total(key):
            """All processes together."""
            return round(min(100, sum(p[key] for p in used.values())), 1)
        out = {"id": pci, "name": c["name"], "video": c["video"], "util": total("sm"), "enc": total("enc"), "dec": total("dec"), "vid": total("vid"),
               "mem": round(sum(p["mem"] for p in used.values()), 1) if used else 0, "mem_total": None, "shared": None, "temp": None, "power": None, "sessions": None,
               # Some distributions bring the counters to older kernels, so only if none was ever seen
               "old": not self.counted and self.linux < ((6, 11) if c["driver"] == "xe" else (5, 19))}
        # Reading would wake up a card that sleeps
        if read(folder + "/power/runtime_status").strip() == "suspended":
            self.energy.pop(pci, None)
            return out
        busy = number(folder + "/gpu_busy_percent")
        if busy is not None:
            out["util"] = busy
        vram = number(folder + "/mem_info_vram_total", 1048576)
        if vram:
            out["mem"], out["mem_total"] = number(folder + "/mem_info_vram_used", 1048576) or 0, vram
            out["shared"] = number(folder + "/mem_info_gtt_used", 1048576)
        try:
            sensors = sorted(os.listdir(folder + "/hwmon"))
        except OSError:
            sensors = []
        for h in (f"{folder}/hwmon/{n}" for n in sensors):
            # xe has the temperature of the chip at the second place
            temp = next((t for t in (number(f"{h}/temp{i}_input", 1000) for i in (1, 2)) if t is not None), None)
            out["temp"] = round(temp) if temp is not None else out["temp"]
            power = next((p for p in (number(f"{h}/power1_{k}", 1e6) for k in ("average", "input")) if p is not None), None)
            joule = next((e for e in (number(f"{h}/energy{i}_input", 1e6) for i in (1, 2)) if e is not None), None)
            if power is None and joule is not None:
                old, self.energy[pci] = self.energy.get(pci), (now, joule)
                power = (joule - old[1]) / (now - old[0]) if old and now > old[0] and joule >= old[1] else None
            out["power"] = round(power, 1) if power is not None else out["power"]
        return out

    def read(self, now=None):
        """(cards, {card: {PID: usage}})"""
        now = now or time.monotonic()
        if not self.cards:
            return self.result
        with self.lock:
            if now - self.last >= 1.8:
                used = self._usage(self._clients(now), now - self.last)
                self.last = now
                self.result = [self._card(pci, used.get(pci, {}), now) for pci in self.cards], used
            return self.result


class Nvidia:
    """nvidia-smi keeps running instead of being started for every sample."""
    FIELDS = ("index,utilization.gpu,utilization.encoder,utilization.decoder,memory.used,memory.total,"
              "temperature.gpu,power.draw,encoder.stats.sessionCount,name")

    def __init__(self, active=True):
        """Starts one reader for the cards and one for their processes."""
        self.now, self.procs, self.seen = {}, {}, {}
        if active:
            for fn in (self._query, self._pmon):
                threading.Thread(target=self._loop, args=(fn,), daemon=True).start()

    @staticmethod
    def _loop(fn):
        """Restarts a reader ten seconds after it ended."""
        while True:
            try:
                fn()
            except Exception as e:
                print("gpu:", e, flush=True)
            time.sleep(10)

    @staticmethod
    def _num(s):
        """A number, or zero for values the card does not report."""
        try:
            return float(s)
        except ValueError:
            return 0.0

    def card(self, line):
        """Takes over one line with the values of a card."""
        v = [x.strip() for x in line.split(",")]
        if len(v) == 10:
            n = [self._num(x) for x in v[1:9]]
            pci = "nvidia" + v[0]
            self.now[pci] = {"id": pci, "video": False, "vid": 0, "shared": None, "old": False, "name": v[9],
                             **dict(zip(("util", "enc", "dec", "mem", "mem_total", "temp", "power", "sessions"), n))}
            self.seen[pci] = time.time()

    def _query(self):
        """Reads the values of the cards."""
        cmd = ["nvidia-smi", "--query-gpu=" + self.FIELDS, "--format=csv,noheader,nounits", "-lms", "2000"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as p:
            for line in p.stdout:
                self.card(line)

    def _pmon(self):
        """Reads the usage per process."""
        batch = {}
        with subprocess.Popen(["nvidia-smi", "pmon", "-s", "um", "-d", "2"], stdout=subprocess.PIPE, text=True) as p:
            last = 0
            for line in p.stdout:
                v = line.split()
                if not v or v[0] == "#":
                    continue
                # All lines of one sample arrive back to back
                if time.time() - last > 0.5:
                    batch = {}
                last = time.time()
                if v[1].isdigit():
                    batch.setdefault("nvidia" + v[0], {})[int(v[1])] = {
                        "sm": self._num(v[3]), "enc": self._num(v[5]), "dec": self._num(v[6]), "vid": 0, "mem": self._num(v[9])}
                self.procs = batch

    def read(self):
        """(cards, {card: {PID: usage}}), without cards that sent nothing for 15 seconds."""
        fresh = [n for n in sorted(self.now) if time.time() - self.seen[n] <= 15]
        return [self.now[n] for n in fresh], {n: self.procs[n] for n in fresh if n in self.procs}


class Graphics:
    """All cards of the server."""
    def __init__(self, active=True):
        """Starts only what this server has. nvidia-smi is also tried if nothing was found, its message explains why."""
        self.kernel = Kernel() if active else None
        self.nvidia = Nvidia(active and bool(shutil.which("nvidia-smi") or not self.kernel.cards))

    def read(self):
        """(cards, {PID: usage}). With several cards the usage also has a part per card."""
        found, used = self.nvidia.read()
        if self.kernel:
            more, other = self.kernel.read()
            found, used = found + more, {**used, **other}
        procs = {}
        for name, pids in used.items():
            for pid, use in pids.items():
                procs[pid] = add(procs.get(pid), {**use, "cards": {name: use}} if len(found) > 1 else use)
        return found, procs

    def busiest(self):
        """The card with the most to do, empty without one."""
        return max(self.read()[0], key=load, default={})
