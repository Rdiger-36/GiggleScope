"""One real server for all tests that need one, on a free port and with a data folder of its own."""
import atexit
import http.client
import json
import os
import sqlite3
import tempfile
import threading
import time
import types
from unittest import mock

import uvicorn

from tests import ROOT  # noqa: F401  sets the import path
import config
import modules

folder = tempfile.TemporaryDirectory()
atexit.register(folder.cleanup)
# Files from before 0.2.0, which the start has to rename
with open(os.path.join(folder.name, "zustand.json"), "w") as f:
    json.dump({"sites": {"old": 1}}, f)
db = sqlite3.connect(os.path.join(folder.name, "zugriffe.db"))
db.executescript("""CREATE TABLE hints (h INTEGER, ip TEXT, site TEXT, PRIMARY KEY (h, ip, site)) WITHOUT ROWID;
    INSERT INTO hints VALUES (1, 'intern', 'a'), (1, '192.0.2.7', 'a');""")
db.commit()
db.close()
ON = {"logs", "visits", "terminal", "updates"}
# The background threads need a Linux host
with mock.patch.object(config, "DATA_DIR", folder.name), mock.patch.object(threading.Thread, "start"), mock.patch.object(modules, "ENABLED", ON):
    import main
import api_settings
import web

config.LOGIN_WAYS = ["local", "oidc", "proxy"]   # the proxy is off by default
main.col = types.SimpleNamespace(containers={"a": {"name": "proxy", "ips": ["127.0.0.1"]}}, snap={}, ring=[1, 2])
restarts = []
api_settings.restart = lambda: restarts.append(1)
server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=0, proxy_headers=False, access_log=False, log_level="critical", lifespan="off"))
threading.Thread(target=server.run, daemon=True).start()
while not server.started:
    time.sleep(0.01)
PORT = server.servers[0].sockets[0].getsockname()[1]
ORIGIN = f"http://localhost:{PORT}"
ADMIN = {"Remote-User": "demo", "Remote-Groups": "users, admins"}


def clear():
    """Removes accounts, settings and failed tries of the test before."""
    for t in ("accounts", "sessions", "recovery", "settings", "services", "changes"):
        web.store.run(f"DELETE FROM {t}")
    web.limiter.failed.clear()
    restarts.clear()


class Browser:
    """Keeps cookies and sends the headers of the page."""

    def __init__(self, **headers):
        """headers are sent with every request."""
        self.cookies, self.headers, self.last = {}, {k.replace("_", "-"): v for k, v in headers.items()}, None

    def ask(self, method, path, body=None, **headers):
        """(status, answer). JSON is decoded. A header set to None is left out."""
        h = {"Host": f"localhost:{PORT}", **self.headers}
        if self.cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if method != "GET":
            h.update({"Origin": ORIGIN, "X-GiggleScope": "1", "Content-Type": "application/json"})
        h.update({k.replace("_", "-"): v for k, v in headers.items()})
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
        try:
            c.request(method, path, None if body is None else body if isinstance(body, (str, bytes)) else json.dumps(body), {k: v for k, v in h.items() if v is not None})
            r = self.last = c.getresponse()
            try:
                text = r.read().decode()
            except ConnectionResetError:
                text = ""   # refused before the body was read, Linux may then reset the connection
        finally:
            c.close()
        for v in r.headers.get_all("Set-Cookie") or []:
            name, _, value = v.partition(";")[0].partition("=")
            value = value.strip('"')
            self.cookies.pop(name, None)
            if value:
                self.cookies[name] = value
        return r.status, json.loads(text) if "json" in r.headers.get("Content-Type", "") else text
