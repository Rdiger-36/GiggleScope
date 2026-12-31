"""Programs that want a sign-in before they answer."""
import errno
import http.server
import json
import threading
import time
import types
import unittest
from unittest import mock
import urllib.error

from tests import ROOT  # noqa: F401  sets the import path
import alerts
import collector
import services
from definitions import Faulty

T = {"hash": "a", "name": "Linux", "state": "downloading", "progress": 0.5, "dlspeed": 2_500_000, "upspeed": 0}


class Program(http.server.BaseHTTPRequestHandler):
    """Pretends to be qBittorrent, Transmission and Pi-hole."""

    def answer(self, code, d=None, **headers):
        """Sends JSON or plain text."""
        body = d.encode() if isinstance(d, str) else json.dumps(d).encode()
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        """The sign-in, and every question to Transmission."""
        s, body = self.server, self.rfile.read(int(self.headers["Content-Length"])).decode()
        s.posts.append(self.path)
        good = "richtig" in body
        if self.path == "/transmission/rpc":
            if self.headers.get("X-Transmission-Session-Id") != s.sid:
                return self.answer(409, {}, X_Transmission_Session_Id=s.sid)
            t = {"name": "Linux", "status": 4, "percentDone": 0.25, "rateDownload": 1_250_000, "rateUpload": 0, "errorString": ""}
            return self.answer(200, {"arguments": {"torrents": [t, {**t, "status": 6, "rateDownload": 0}, {**t, "status": 0, "rateDownload": 0, "errorString": "Platte voll"}]}})
        if self.path == "/api/auth":
            return self.answer(200, {"session": {"valid": True, "sid": s.sid}}) if good else self.answer(401, {})
        return self.answer(200, "Ok.", Set_Cookie=f"SID={s.sid}; HttpOnly") if good else self.answer(s.refusal, "Fails.")

    def do_GET(self):
        """Everything that needs the session."""
        if self.path.startswith("/digest"):
            sent = self.headers.get("Authorization")
            self.server.posts += [sent] if sent else []
            return self.answer(200, {}) if sent and "ok" in self.path else self.answer(401, {}, WWW_Authenticate=f'Digest realm="x", nonce="{time.time_ns()}", qop="auth"')
        if self.path == "/silent":
            self.server.posts.append(self.headers.get("Authorization"))
            return self.answer(200 if self.server.posts[-1] else 401, {})
        if self.server.sid not in (self.headers.get("X-FTL-SID"), (self.headers.get("Cookie") or "").removeprefix("SID=")):
            return self.answer(403 if "/v2/" in self.path else 401, {})
        self.answer(200, {"/api/v2/transfer/info": {"dl_info_speed": 2_500_000, "up_info_speed": 0}, "/api/dns/blocking": {"blocking": "disabled"},
                          "/api/stats/summary": {"queries": {"total": 100, "percent_blocked": 12.34}, "clients": {"active": 3}, "gravity": {"domains_being_blocked": 5}}}.get(self.path.split("?")[0], [T] if "errored" not in self.path else []))

    def log_message(self, *args):
        """Stays quiet."""


class SignIn(unittest.TestCase):
    """Sessions are kept, renewed and not forced."""

    def setUp(self):
        """A new program and no sessions."""
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Program)
        self.web.posts, self.web.sid, self.web.refusal = [], "eins", 200
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.url = f"http://127.0.0.1:{self.web.server_port}"

    def test_session_is_kept_and_renewed(self):
        for adapter in (services.qbittorrent, services.pihole):
            self.web.posts.clear()
            for sid, posts in (("eins", 1), ("eins", 1), ("zwei", 2)):
                self.web.sid = sid
                r = adapter(self.url, lambda n: "richtig")
                self.assertEqual(len(self.web.posts), posts, adapter.__name__)
        self.assertEqual((r["kpis"][:2], r["items"][0]["tone"]), ([["Queries", 100], ["Blocked queries", "12.3 %"]], "warn"))

    def test_wrong_password_is_sent_once(self):
        """Many programs lock out an address that keeps trying."""
        for adapter, code in ((services.qbittorrent, 200), (services.qbittorrent, 401), (services.qbittorrent, 403), (services.pihole, 401)):
            self.web.posts.clear()
            self.web.refusal = code
            with self.assertRaises(urllib.error.HTTPError) as e:
                adapter(self.url, lambda n: f"falsch {code}")
            self.assertEqual((services.problem(e.exception), len(self.web.posts)), ("credentials rejected", 1))

    def test_digest_sends_a_wrong_password_once(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            services.get(f"{self.url}/digest", auth=("a", "b"))
        self.assertEqual((e.exception.code, len(self.web.posts)), (401, 1))
        self.web.posts.clear()
        self.assertEqual(services.get(f"{self.url}/digest?ok", auth=("a", "b")), {})

    def test_basic_without_being_asked(self):
        """AdGuard Home refuses without naming a way to sign in."""
        self.assertEqual(services.get(f"{self.url}/silent", auth=("a", "b")), {})
        self.assertEqual(self.web.posts, [None, "Basic YTpi"])
        with self.assertRaises(urllib.error.HTTPError):
            services.get(f"{self.url}/silent")

    def test_pihole_without_password(self):
        self.web.sid = None
        self.assertEqual(services.pihole(self.url, lambda n: "")["kpis"][2], ["Devices", 3])
        self.web.sid = "eins"
        with self.assertRaisesRegex(Faulty, "IP address"):
            services.pihole(self.url, lambda n: "")
        self.assertEqual(self.web.posts, [])

    def test_qbittorrent(self):
        r = services.qbittorrent(self.url, lambda n: "richtig")
        self.assertEqual(r["kpis"], [["Receive", "20.0 Mbit/s"], ["Send", "0.0 Mbit/s"], ["Downloading", 1], ["Waiting", 0]])
        self.assertEqual(r["downloads"], [{"app": "qBittorrent", "title": "Linux", "pct": 50.0, "sub": "downloading", "bps": 2_500_000}])

    def test_transmission(self):
        for sid in ("eins", "zwei"):
            self.web.sid = sid
            r = services.transmission(self.url, lambda n: "")
        self.assertEqual([(i["title"], i["sub"], i["tone"]) for i in r["items"]], [("Linux", "Platte voll", "bad"), ("Linux", "downloading", "")])
        self.assertEqual((r["kpis"][0], len(r["downloads"])), (["Receive", "10.0 Mbit/s"], 1))


class Attempts(unittest.TestCase):
    """What happens after a failure."""

    def run_loop(self, answers, events=()):
        """Runs the loop of one service over the answers. Returns [(pause, state)] and the number of questions."""
        answers, seen, events = list(answers), [], list(events)

        class Over(BaseException):
            """Ends the loop."""

        def ask(u, key):
            """The next answer."""
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return {"kpis": [], "items": []}

        def wait(pause):
            """Notes the break instead of taking it."""
            seen.append((pause, dict(svc.state["x"])))
            if not answers:
                raise Over
            return events.pop(0) if events else False
        s = {"id": "x", "kind": "x", "name": "X", "container": "", "usual": "", "url": "http://x", "need": [], "every": 5, "fn": ask, "key": lambda n: ""}
        with mock.patch.object(services, "configured", lambda: [s]), mock.patch.object(services.threading, "Thread"), mock.patch.object(services.socket, "getaddrinfo", lambda *a, **k: []):
            svc = services.Services(types.SimpleNamespace(last_view=time.time() + 1000))
        svc.wake["x"] = types.SimpleNamespace(wait=wait, clear=lambda: None, set=lambda: None)
        with self.assertRaises(Over):
            svc._loop(s)
        return seen

    def test_offline_comes_back_by_itself(self):
        seen = self.run_loop([OSError()] * 8 + [None, OSError()])
        self.assertEqual([p for p, _ in seen], [10, 30, 60, 120, 300, 600, 600, 600, 5, 10])
        self.assertEqual([s.get("lost") for _, s in seen], [False] * 5 + [True] * 3 + [None, False])
        self.assertEqual([s.get("tries") for _, s in seen], [1, 2, 3, 4, 5, 5, 5, 5, None, 1])

    def test_refused_credentials_stop(self):
        no = urllib.error.HTTPError("http://x", 401, "", None, None)
        seen = self.run_loop([no] * 6)
        self.assertEqual([p for p, _ in seen], [60, 300, 900, 1800, 3600, None])
        self.assertEqual((seen[-1][1]["lost"], seen[-1][1]["refused"], seen[-1][1]["next"]), (True, True, 0))
        # Being offline in between does not allow more attempts, asking again does
        self.assertEqual([p for p, _ in self.run_loop([no, no, OSError(), no])], [60, 300, 10, 900])
        self.assertEqual([p for p, _ in self.run_loop([no, no, no], [False, True])], [60, 300, 60])

    def test_alert(self):
        def found(state, cont="running", active=()):
            """The alert for a service in this state."""
            a = alerts.Alerts.__new__(alerts.Alerts)
            a.col = types.SimpleNamespace(snap={}, docker_error="")
            a.health = types.SimpleNamespace(errors={}, pools=[], snaps=[], failed_units=[], ooms=[], sites={}, net=None,
                                             conts=[{"name": "c", "loop": False, "state": cont, "policy": "no", "end": 0, "unhealthy": False}])
            a.tasks, a.sec, a.minutes = types.SimpleNamespace(timers=[]), None, []
            a.mem = types.SimpleNamespace(d={"ran": {}, "alerts": {k: {"sev": "warn", "title": "alt", "text": "t"} for k in active}})
            a.services = types.SimpleNamespace(place=lambda s: ("container", "c"), state={"x": {"id": "x", "name": "X", "container": "c", **state}})
            return a.rules().get("service:x", ("", ""))[1]
        lost = {"state": "error", "error": "keine Antwort", "since": time.time() - 600, "lost": True, "refused": False}
        self.assertEqual(found(lost), "X is not reachable")
        self.assertEqual(found({**lost, "refused": True}), "X rejects the credentials")
        self.assertEqual((found(lost, "exited"), found({**lost, "lost": False}), found({"state": "ok"}, active=["service:x"])), ("", "", ""))
        # A restart is no repair
        self.assertEqual((found({"state": "wait"}, active=["service:x"]), found({**lost, "lost": False}, active=["service:x"])), ("alt", "alt"))


class Place(unittest.TestCase):
    """Where a service runs."""

    def setUp(self):
        """A server with the address 192.0.2.1 and two containers, one of them with an address of its own in the LAN."""
        with mock.patch.object(services, "configured", list):
            self.svc = services.Services(types.SimpleNamespace(last_view=0, containers={
                "1": {"name": "sonarr-tv", "ips": ["172.18.0.5"], "ports": ["0.0.0.0:8989→80/tcp", "0.0.0.0:53→53/udp"]}, "2": {"name": "media", "ips": ["192.0.2.9"], "ports": []}}))
        p = mock.patch.object(collector, "HOST_IPS", {"192.0.2.1"})
        p.start()
        self.addCleanup(p.stop)

    def place(self, url, ip="", container="", usual=""):
        """The place of a service at this address."""
        self.svc.ips = {"x": {ip} if ip else set()}
        return self.svc.place({"id": "x", "url": url, "container": container, "usual": usual})

    def test_detection(self):
        for want, args in ((("container", "sonarr-tv"), ("http://192.0.2.1:8989", "192.0.2.1")), (("container", "sonarr-tv"), ("http://sonarr-tv", "")),
                           (("container", "media"), ("http://192.0.2.9:32400", "192.0.2.9")), (("server", ""), ("http://192.0.2.1:53", "192.0.2.1")),
                           (("other", ""), ("http://192.0.2.2:8989", "192.0.2.2")), (("", ""), ("https://app.example.com", "1.1.1.1")), (("", ""), ("http://nowhere", ""))):
            self.svc.found.clear()
            self.assertEqual(self.place(*args), want, args)

    def test_device_that_is_off(self):
        self.assertEqual(services.problem(urllib.error.URLError(OSError(errno.EHOSTUNREACH, "No route to host"))), "device not reachable")

    def test_usual_name(self):
        """It counts only if the address does not point at another device."""
        self.assertEqual(self.place("http://192.0.2.1:1", "192.0.2.1", usual="media"), ("container", "media"))
        self.assertEqual(self.place("http://192.0.2.2", "192.0.2.2", usual="media"), ("other", ""))
        self.assertEqual(self.place("http://192.0.2.2", "192.0.2.2", container="pihole", usual="pihole"), ("other", ""), "filled in by older versions")

    def test_choice(self):
        here = ("http://192.0.2.1:8989", "192.0.2.1")
        self.assertEqual([self.place(*here, container=c) for c in ("@other", "@server", "media")], [("other", ""), ("server", ""), ("container", "media")])

    def test_stopped_container(self):
        self.assertEqual(self.place("http://192.0.2.9", "192.0.2.9"), ("container", "media"))
        self.svc.col.containers = {}
        self.assertEqual(self.place("http://192.0.2.9", "192.0.2.9"), ("container", "media"), "it was there before")
        self.svc.ran = lambda n: n == "web"
        self.assertEqual(self.place("http://192.0.2.7", "192.0.2.7", container="web"), ("container", "web"))
