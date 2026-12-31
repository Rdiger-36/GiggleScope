"""The history: one row per minute with its main causes."""
import json
import sqlite3
import threading
import time

import config
import texts

DAYS = config.HISTORY_DAYS


class History:
    """One row per minute in SQLite."""
    def __init__(self, path):
        """Opens the database and creates it if needed."""
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS minutes (t INTEGER PRIMARY KEY, data TEXT NOT NULL, top TEXT NOT NULL)")
        self.db.commit()
        self.services = None

    def add(self, m):
        """Stores a minute with the main causes and removes old rows."""
        dt = m["dt"] or 1
        data = {k: round(v / dt, 1) for k, v in m["sum"].items()}
        if self.services:
            s = self.services.snapshot()["streams"]
            data["streams"], data["transcodes"] = len(s), sum(x["transcode"] for x in s)
        avg = {n: {k: v / dt for k, v in g.items()} for n, g in m["groups"].items()}
        keep = set()
        for k in ("cpu", "rx", "tx", "disk", "gpu"):
            keep |= {n for n in sorted(avg, key=lambda n: -avg[n][k])[:5] if avg[n][k] > 0}
        top = {n: [round(avg[n][k], 1) for k in ("cpu", "rx", "tx", "disk", "gpu")] for n in keep}
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO minutes VALUES (?,?,?)", (m["t"], json.dumps(data), json.dumps(top)))
            if m["t"] % 3600 == 0:
                self.db.execute("DELETE FROM minutes WHERE t < ?", (m["t"] - DAYS * 86400,))
            self.db.commit()

    def range(self, hours):
        """At most 360 points: the average per section and the causes in the same section."""
        step = max(60, -(-hours * 3600 // 360 // 60) * 60)
        start = int(time.time() - hours * 3600) // step * step
        with self.lock:
            rows = self.db.execute("SELECT t, data, top FROM minutes WHERE t >= ? ORDER BY t", (start,)).fetchall()
        buckets = {}
        for t, data, top in rows:
            b = buckets.setdefault(t // step * step, {"n": 0, "d": {}, "top": {}})
            b["n"] += 1
            for k, v in json.loads(data).items():
                b["d"][k] = max(b["d"].get(k, 0), v) if k in ("streams", "transcodes") else b["d"].get(k, 0) + v
            for n, v in json.loads(top).items():
                n = texts.recall(n) if n.endswith(")") else n   # only the names GiggleScope gives itself look like that
                o = b["top"].setdefault(n, [0] * 5)
                b["top"][n] = [x + y for x, y in zip(o, v)]
        out = []
        for t, b in sorted(buckets.items()):
            d = {k: v if k in ("streams", "transcodes") else round(v / b["n"], 1) for k, v in b["d"].items()}
            out.append({"t": t, **d, "top": {n: [round(x / b["n"], 1) for x in v] for n, v in b["top"].items()}})
        return {"step": step, "from": start, "points": out}
