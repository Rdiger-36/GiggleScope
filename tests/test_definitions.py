"""Services described in a file, and the check for any service."""
import http.server
import os
import re
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock

import yaml

from tests import ROOT
import config
import definitions
import services
from definitions import Condition, Definition, Expression, Faulty, Run, Template

BUILT = {n[:-4] for n in os.listdir(definitions.BUNDLED)}
SCOPE = {"a": {"n": 1500, "none": None, "zero": 0, "yes": True, "list": [{"x": 1}, {"x": 2.5}, {"y": 1}]}, "name": "Test", "when": "2026-01-02T12:00:00", "map": {"k1": {"v": 3}}}


def value(source, scope=SCOPE):
    """The result of an expression."""
    return Expression(source).value(scope, Run({"Test": "Probe"}, {}))


def build(text, answers=None, get=None):
    """A definition whose requests get prepared answers."""
    return Definition("probe", yaml.safe_load(text), get or (lambda url, headers, auth: answers[url.removeprefix("http://x")]), None)


class Language(unittest.TestCase):
    """Paths, formats, texts and conditions."""

    def test_values(self):
        for source, want in (("a.n", 1500), ("a.n|/1000|1", "1.5"), ("a.n|bytes", "1.5 KB"), ("a.n|*1000|bits", "12.0 Mbit/s"), ("a.list.*.x|sum", 3.5), ("a.list|count", 3), ("a.list.*.x|max", 2.5),
                             ("a.list.1.x", 2.5), ("map.*.v|first", 3), ("a.none or name", "Test"), ("name|text", "Probe"), ("a.none|else offen", "offen"), ("a.gone.deep", None), ("name|1", None), ("when|date", "02 Jan 2026"),
                             ("a.zero", 0), ("a.zero|date", None), ("a.none|count", 0), ("a.yes|raw", "true"), ("name|raw", "Test")):
            self.assertEqual(value(source), want, source)
        self.assertAlmostEqual(value("t|days", {"t": time.time() + 86400}), 1, 2)
        self.assertAlmostEqual(value("t|days", {"t": (time.time() - 86400) * 1000}), -1, 2)

    def test_texts(self):
        for source, want in (("{name}: {a.zero}", "Test: 0"), ("{a.none} x · {name}", "Test"), ("fest · {a.none}", "fest"), ("{a.yes}", "yes"), ("{a.list}", ""), ("{a.list.1.x}", "2.5")):
            self.assertEqual(Template(source).text(SCOPE, Run({}, {})), want, source)

    def test_conditions(self):
        for source, want in (("a.n > 1000", True), ("a.n|/1000 > 2", False), ("name == Test", True), ("name != 'Test'", False), ("a.none != x", False), ("a.gone < 5", False), ("a.yes == true", True), ("a.zero", False), ("name > 5", False),
                             ("a.n >= 1500 and name == Other", False), (["name == Other", "a.yes"], True), ("name starts Te", True), ("name starts st", False), ("a.gone starts x", False)):
            self.assertIs(Condition(source).holds(SCOPE, Run({}, {})), want, source)

    def test_mistakes(self):
        for source in ("", "a..b", "a|nonsense", "a|/0", "a b", "a|__class__", "a|*"):
            with self.assertRaises(Faulty, msg=source):
                Expression(source)


class Files(unittest.TestCase):
    """Reading files."""

    def load(self, **files):
        """Loads files from a folder of the user."""
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for n, text in files.items():
            with open(f"{d.name}/{n}.yml", "w") as f:
                f.write(text)
        with mock.patch.object(config, "SERVICES_DIR", d.name):
            return definitions.load({"sonarr"}, None, None)

    def test_bundled_files_and_the_example_are_valid(self):
        with open(os.path.join(ROOT, "docs", "services.md")) as f:
            example = re.search(r"```yaml\n(.*?)```", f.read(), re.S)[1]
        found, faults = self.load(lidarr=example)
        self.assertEqual((sorted(found), faults), (sorted(BUILT), []))
        with open(os.path.join(definitions.BUNDLED, "lidarr.yml")) as f:
            self.assertEqual(f.read(), example)
        with open(os.path.join(definitions.EXAMPLES, "start.yml")) as f:
            text = f.read()
        # The commented parts have to be right as well
        for t in (text, re.sub(r"(?m)^#(?! \S)", "", text)):
            self.assertIsInstance(definitions.build("start", t, set(), None, None), Definition)
        for n in os.listdir(definitions.EXAMPLES):
            with open(os.path.join(definitions.EXAMPLES, n)) as f:
                self.assertIsInstance(definitions.build(n[:-4], f.read(), set(), None, None), Definition, n)
        self.assertEqual(found["lidarr"].labels, {"LIDARR_API_KEY": "API key"})

    def test_mistakes_are_named_and_stop_nothing(self):
        ok = "name: X\nrequests: {a: /a}\n"
        cases = {"sonarr": ("name: X", "built in"), "docker": ("name: X", "DOCKER_URL"), "webhook": ("name: X", "WEBHOOK_URL"), "Upper": ("name: X", "file name"), "broken": ("name: [", "line 1"), "empty": ("", "name: value"), "noname": ("every: 5", "“name”"),
                 "typo": ("name: X\nvalus: []", "“valus”"), "fast": ("name: X\nevery: 0", "every"), "host": ("name: X\nrequests: {a: 'http://192.0.2.1/'}", "begins"), "host2": ("name: X\nrequests: {a: //192.0.2.1/}", "begins"),
                 "host3": ("name: X\nrequests: {a: '@192.0.2.1/'}", "begins"), "up": ("name: X\nrequests: {a: /a/../b}", "begins"), "secret": ("name: X\nrequests: {a: '/a?k={key}'}", "{key}"), "root": (ok + "values: [{name: N, value: '{b.c}'}]", "“b”"),
                 "form": (ok + "lists: [{from: a, title: '{x|bad}'}]", "entry 1"), "two": (ok + "values: [{name: N, count: a, value: x}]", "needs"), "percent": (ok + "lists: [{from: a, title: x, percent: {done: x}}]", "total"),
                 "alias": ("name: &a X\ncontainer: *a", "References"), "nest": ("name: X\nlogin: [[a], b]", "plain"), "long": (ok + "lists: [{from: a, title: '" + "x" * 501 + "'}]", "500"),
                 "code": ("name: !!python/object/apply:os.system [id]", "YAML"), "header": ("name: X\nheaders: {'A b': x}", "headers"), "big": ("name: X\n" + "#" * 70000, "64 KB")}
        found, faults = self.load(fine="name: Fine", **{k: v[0] for k, v in cases.items()})
        self.assertEqual(sorted(found), sorted(["fine", *BUILT]))
        texts = {f["file"][:-4]: f["text"] for f in faults}
        self.assertEqual(set(texts), set(cases))
        for name, (_, want) in cases.items():
            self.assertIn(want, texts[name], name)

    def test_own_file_replaces_a_bundled_one(self):
        self.assertEqual(self.load(scrutiny="name: Meine")[0]["scrutiny"].name, "Meine")

    def test_changed_file_is_read_again(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "SERVICES_DIR", d):
            for name in ("Eins", "Zwei zwei"):
                with open(f"{d}/own.yml", "w") as f:
                    f.write(f"name: {name}")
                self.assertEqual(definitions.load(set(), None, None)[0]["own"].name, name)


class Queries(unittest.TestCase):
    """What a definition makes of the answers."""

    def test_credentials_go_where_they_belong(self):
        seen = []
        d = build("name: X\nsecrets: [api_key, user, pw]\nlogin: [user, pw]\nheaders: {X-Key: 'K {api_key}'}\nrequests: {a: '/a?key={api_key}'}", get=lambda *a: seen.append(a))
        d.query("http://x", {"PROBE_API_KEY": "a&b c", "PROBE_USER": "u", "PROBE_PW": "p"}.get)
        self.assertEqual(seen, [("http://x/a?key=a%26b%20c", {"X-Key": "K a&b c"}, ("u", "p"))])

    def test_lists(self):
        d = build("""
name: X
requests: {q: /q}
values: [{name: Alle, count: q.rows}, {name: Laufend, count: q.rows, where: run}, {name: Rot, marked: bad}, {name: Fehlt, value: "{q.gone}"}]
lists: [{from: q.rows, where: run, sort: n, title: "{n}", text: gut, bad: e > 0, bad_text: "{e} Fehler", percent: {left: l, total: t}, limit: 2}]""",
                  {"/q": {"rows": [{"n": 10, "run": 1, "e": 2, "l": 25, "t": 100}, {"n": 9, "run": True, "l": 0, "t": 0}, {"n": 1}, {"n": 11, "run": 1, "e": 1}]}})
        r = d.query("http://x", None)
        self.assertEqual(r["kpis"], [["Alle", 4], ["Laufend", 3], ["Rot", 2], ["Fehlt", "?"]])
        self.assertEqual([(i["title"], i["sub"], i["pct"], i["tone"]) for i in r["items"]], [("9", "gut", None, ""), ("10", "2 Fehler", 75.0, "bad")])

    def test_unexpected_answers(self):
        text = "name: X\nrequests: {q: /q}\nvalues: [{name: N, count: q.rows}]\nlists: [{from: q.rows, title: '{a.b}', percent: p}]"
        for answer in (None, [], "text", 5, {"rows": None}, {"rows": "abc"}, {"rows": [None, 5, "x", [1], {"a": 1, "p": "x"}]}):
            self.assertEqual(len(build(text, {"/q": answer}).query("http://x", None)["kpis"]), 1)

    def test_counter_dates_and_marks(self):
        now = time.time()
        rows = [{"n": n, "s": s, "end": e, "why": w} for n, s, e, w in (("a", "Active", now + 5 * 86400, None), ("b", "Expired", now - 5, None), ("c", "Active", None, "gesperrt"), ("d", "Active", now + 90 * 86400, ""))]
        q = {"busy": [{"id": 1, "name": "Kanal", "bytes": 0}], "rows": rows}
        d = build("""
name: X
requests: {q: /q}
values: [{name: Aktiv, count: q.rows, where: s == Active, of: q.rows}]
lists:
  - {from: q.busy, key: "{id}", title: "{name}", right: "{bytes|rate|bits}", overview: live, host: name, speed: bytes}
  - {from: q.rows, title: "{n}", text: "bis {end|date|else offen}", bad: [why, s != Active], bad_text: "{why or s}", warn: end|days > 0 and end|days < 14}""", {"/q": q})
        with mock.patch.object(definitions.time, "time", side_effect=lambda: now):
            d.query("http://x", None)
        q["busy"][0]["bytes"] = 2_500_000
        with mock.patch.object(definitions.time, "time", side_effect=lambda: now + 10):
            r = d.query("http://x", None)
        self.assertEqual((r["kpis"], r["live"]), ([["Aktiv", "3 of 4"]], [{"host": "Kanal", "channel": "Kanal", "kbps": 20000}]))
        self.assertEqual([(i["right"], i["tone"]) for i in r["items"]], [("2.0 Mbit/s", ""), ("", "warn"), ("", "bad"), ("", "bad"), ("", "")])
        self.assertEqual([r["items"][n]["sub"] for n in (2, 3)], ["Expired", "gesperrt"])

    def test_downloads_reach_the_overview(self):
        d = build("name: X\nrequests: {q: /q}\nlists: [{from: q, title: '{t}', percent: p, overview: downloads, speed: s}, {from: q.0.err, title: Fehler, text: '{_}'}]", {"/q": [{"t": "A", "p": 50, "s": 1000, "err": "kaputt"}, {"t": "B"}]})
        r = d.query("http://x", None)
        self.assertEqual(r["downloads"], [{"app": "X", "title": "A", "pct": 50, "sub": "", "bps": 1000}, {"app": "X", "title": "B", "pct": None, "sub": "", "bps": 0}])
        self.assertEqual((r["items"][-1]["title"], r["items"][-1]["sub"]), ("Fehler", "kaputt"))


class Fields(unittest.TestCase):
    """The overview of an answer."""

    def test_fields(self):
        data = {"q": {"rows": [{"a": 1, "b": None}, {"a": 2}], "map": {"x y": {"v": 1}, "k2": {"v": 2}}, "odd key": 1, "none": []}}
        self.assertEqual(definitions.fields(data), [["q", "object, size 4"], ["q.rows", "list, length 2"], ["q.rows.0", "object, size 2"], ["q.rows.0.a", "1"], ["q.rows.0.b", "empty"],
                                                    ["q.map", "object, size 2"], ["q.map.*", "object, size 1"], ["q.map.*.v", "1"], ["q.none", "list, length 0"]])
        for path, _ in definitions.fields(data):
            Expression(path)
        self.assertEqual(len(definitions.fields({"q": list(range(9)), **{f"k{i}": i for i in range(500)}})), 200)

    def test_names(self):
        for name, want in (("Mein Dienst", "mein_dienst"), ("Tür & Tor 2", "tuer_tor_2"), ("Scrutiny!", "scrutiny")):
            self.assertEqual(definitions.ident_of(name), want)


class Web(http.server.BaseHTTPRequestHandler):
    """Answers with the status in the path."""

    def do_GET(self):
        """Sends a status, or a redirect to another host."""
        self.server.seen.append((self.path, self.headers.get("X-Key")))
        if self.path.startswith("/to"):
            self.send_response(302)
            self.send_header("Location", {"/to-other": f"http://localhost:{self.server.server_port}/200", "/to-same": "/200"}[self.path])
        else:
            self.send_response(int(self.path.strip("/") or 200))
        body = b"{}"
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """Stays quiet."""


class AnyService(unittest.TestCase):
    """The check without a description, and redirects."""

    def setUp(self):
        """A small web server."""
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
        self.web.seen = []
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.url = f"http://127.0.0.1:{self.web.server_port}"

    def test_reachable(self):
        for path in ("", "/200", "/401", "/404", "/to-other"):
            r = services.reachable(self.url + path, None)
            self.assertEqual(r["kpis"][0], ["State", "reachable"], path)
        self.assertEqual(len(self.web.seen), 5, "redirects are not followed")
        with self.assertRaisesRegex(Faulty, "HTTP 503"):
            services.reachable(self.url + "/503", None)
        with self.assertRaises(urllib.error.URLError) as e:
            services.reachable("http://127.0.0.1:1", None)
        self.assertEqual(services.problem(e.exception), "not reachable, connection refused")

    def test_key_stays_on_its_host(self):
        self.assertEqual(services.get(self.url + "/to-same", {"X-Key": "k"}), {})
        self.web.seen.clear()
        with self.assertRaisesRegex(Faulty, "another address"):
            services.get(self.url + "/to-other", {"X-Key": "k"})
        self.assertEqual(self.web.seen, [("/to-other", "k")])


class Connected(unittest.TestCase):
    """Services from files among the others."""

    def test_from_the_environment(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "SERVICES_DIR", d):
            with open(f"{d}/lidarr.yml", "w") as f:
                f.write("name: Lidarr\nsecrets: [api_key]")
            with mock.patch.dict(os.environ, {"LIDARR_URL": "http://192.0.2.1", "LIDARR_API_KEY": "k", "GENERIC_URL": "http://192.0.2.2"}, clear=True):
                s = services.configured()
                self.assertEqual([(x["id"], x["usual"], x["need"], x["key"]("LIDARR_API_KEY")) for x in s], [("lidarr", "lidarr", ["LIDARR_API_KEY"], "k")])

    def test_missing_file_is_visible(self):
        row = {"id": "gone", "kind": "gone", "name": "Weg", "container": "", "url": "http://192.0.2.1", "secrets": {}}
        with mock.patch.object(config, "SERVICES", [row]), mock.patch.dict(os.environ, clear=True):
            s = services.configured()[0]
        with self.assertRaises(Faulty) as e:
            s["fn"](s["url"], s["key"])
        self.assertIn("missing", services.problem(e.exception))
