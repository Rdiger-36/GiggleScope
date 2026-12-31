"""Security: attack protection, pending updates and certificates. Only reads, blocks and installs nothing."""
import threading
import time

import attacks
import modules
import updates
from tasks import show


class Security:
    """Collects attack protection, updates and certificates."""
    def __init__(self, health, memory):
        """Starts one background loop per source."""
        self.health, self.mem = health, memory
        self.guards, self.up, self.errors = {}, None, {}
        jobs = [(key, lambda key=key: self._guard(key), 60) for key in modules.sources("protection")]
        # Two package managers on one server are an exception, the first one counts
        jobs += [("updates", lambda source=source: self._updates(source), 1800) for source in modules.sources("updates")[:1]]
        for job in jobs:
            threading.Thread(target=self._loop, args=job, daemon=True).start()

    def _loop(self, name, fn, every):
        """Repeats a query and notes when it fails."""
        while True:
            try:
                fn()
                self.errors.pop(name, None)
            except Exception as e:
                if name not in self.errors:
                    print(f"Security ({name}): {type(e).__name__}: {e}", flush=True)
                self.errors[name] = True
            time.sleep(60 if name in self.errors else every)

    def _guard(self, key):
        """State of the services and content of the database of one source."""
        name, units, _ = attacks.KNOWN[key]
        g = self.guards.setdefault(key, {"id": key, "name": name, "units": [], "data": None})
        g["data"] = attacks.READ[key](time.time())
        # A unit that does not exist belongs to a source that runs in a container
        found = {u: d["ActiveState"] for u, d in show(units, "LoadState,ActiveState").items() if d.get("LoadState") != "not-found"}
        g["units"] = [[u, units[u], found[u]] for u in units if u in found]

    def _updates(self, source):
        """Pending updates and since when they have been waiting."""
        up = updates.updates(source)
        self.mem.pending([p["name"] for p in up["list"] if p["sec"]])
        for p in up["list"]:
            p["since"] = self.mem.d["pending"].get(p["name"])
        self.up = up
        updates.vulnerabilities(source, up)
        up["looked"] = True

    def certs(self):
        """Equal certificates merged, the one expiring first on top."""
        out = {}
        for s in list(self.health.sites.values()):
            if s.get("cert"):
                out.setdefault(tuple(s["cert"]), []).append(s["name"])
        return [{"name": n, "until": t, "sites": len(names), "example": sorted(names)[0]} for (n, t), names in sorted(out.items(), key=lambda c: c[0][1])]

    def snapshot(self):
        """The state for the page."""
        return {"guards": list(self.guards.values()), "updates": self.up, "certs": self.certs(), "errors": sorted(self.errors)}
