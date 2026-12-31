"""Fast sampling for the tile: only CPU, memory, network and GPU, every 2 seconds and only while somebody is looking."""
import collections
import re
import threading
import time

from collector import NICS, net_dev, read
from graphics import load

EVERY, WATCHED = 2, 12


def raw():
    """Counters as they are right now."""
    v = [int(x) for x in read("/proc/stat").split("\n", 1)[0].split()[1:9]]
    nets = net_dev("/proc/net/dev")
    return time.time(), sum(v), v[3] + v[4], sum(nets[n][0] for n in NICS if n in nets), sum(nets[n][1] for n in NICS if n in nets)


def mem_pct():
    """Used memory without the ZFS cache."""
    m = {l.split(":")[0]: int(l.split()[1]) * 1024 for l in read("/proc/meminfo").splitlines() if len(l.split()) > 1}
    arc = re.search(r"^size\s+\d+\s+(\d+)", read("/proc/spl/kstat/zfs/arcstats"), re.M)
    return round(100 * max(0, m["MemTotal"] - m["MemAvailable"] - (int(arc[1]) if arc else 0)) / m["MemTotal"], 1)


def point(old, new, gpu):
    """One point from two counter readings."""
    dt, total = new[0] - old[0], new[1] - old[1]
    return [round(new[0], 1), round(max(0, 100 * (total - new[2] + old[2]) / total), 1) if total > 0 else 0, mem_pct(),
            round(max(0, new[3] - old[3]) / dt), round(max(0, new[4] - old[4]) / dt), load(gpu)]


class Pulse:
    """The points of the last five minutes."""
    def __init__(self, collector):
        """Starts asleep."""
        self.col, self.points = collector, collections.deque(maxlen=150)
        self.seen, self.wake = 0, threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        """Samples while somebody is looking and sleeps otherwise."""
        old = None
        while True:
            if time.time() - self.seen > WATCHED:
                old = None
                self.wake.clear()
                self.wake.wait()
            try:
                new = raw()
                if old:
                    self.points.append(point(old, new, self.col.gpu.busiest()))
                old = new
            except (OSError, ValueError, KeyError, IndexError) as e:
                print(f"Tile: {type(e).__name__}: {e}", flush=True)
            time.sleep(EVERY)

    def read(self):
        """The last 5 minutes. The normal sampling fills the time nobody was looking."""
        self.seen = time.time()
        self.wake.set()
        since, fast = self.seen - 300, list(self.points)
        times = [p[0] for p in fast]
        slow = [[p[k] for k in ("t", "cpu", "mem", "rx", "tx")] + [max(p["gpu"], p["enc"], p["dec"], p["vid"])] for p in list(self.col.ring)]
        slow = [p for p in slow if not any(abs(p[0] - t) < 5 for t in times)]
        return sorted(p for p in slow + fast if p[0] >= since)
