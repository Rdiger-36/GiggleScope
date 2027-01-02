"""Who gets in through a proxy, and what every request has to fulfil."""
import os
import re
import unittest
from unittest import mock

from tests import server
from tests.server import ADMIN, Browser
from tests.test_accounts import admin
import config
import modules
import web


class Access(unittest.TestCase):
    """Only the proxy container may vouch for a user."""

    def setUp(self):
        """Starts every test without accounts."""
        server.clear()

    def ask(self, path="/api/ring", proxy="proxy", method="GET", on=server.ON, **headers):
        """Status of a request."""
        with mock.patch.object(config, "PROXY_CONTAINER", proxy), mock.patch.object(modules, "ENABLED", on):
            self.browser = Browser()
            status, self.body = self.browser.ask(method, path, **headers)
        return status

    def test_signed_in_admin(self):
        self.assertEqual(self.ask(**ADMIN), 200)

    def test_without_sign_in(self):
        for path in ("/api/ring", "/api/now", "/api/me", "/api/settings", "/api/settings/copy", "/api/history", "/api/logs", "/api/visits", "/api/detail", "/api/tile", "/api/networks", "/api/mounts", "/api/health", "/api/security", "/terminal/"):
            self.assertEqual(self.ask(path), 401, path)

    def test_page_without_sign_in_shows_only_the_sign_in(self):
        self.assertEqual(self.ask("/"), 200)
        self.assertIn('id="gate"', self.body)
        self.assertNotIn("data-modules", self.body)

    def test_wrong_group(self):
        self.assertEqual(self.ask(Remote_User="demo", Remote_Groups="users"), 401)

    def test_headers_from_elsewhere_count_for_nothing(self):
        self.assertEqual(self.ask(proxy="other", **ADMIN), 401)

    def test_without_proxy_nobody_gets_in(self):
        self.assertEqual(self.ask(proxy="", **ADMIN), 401)

    def test_proxy_can_be_switched_off(self):
        with mock.patch.object(config, "LOGIN_WAYS", ["local"]):
            self.assertEqual(self.ask(**ADMIN), 401)

    def test_foreign_host_name(self):
        for host in ("evil.example", "", "evil.example:8420", "localhost@evil.example", "[", "localhost.evil.example"):
            self.assertIn(self.ask(Host=host, **ADMIN), (400, 403), host)
            self.assertIn(self.ask("/", Host=host), (400, 403), host)

    def test_changes_need_the_page_itself(self):
        good = {"Origin": server.ORIGIN, "X_GiggleScope": "1"}
        self.assertEqual(self.ask("/api/logout", method="POST", **ADMIN, **good), 200)
        for bad in ({"Origin": "https://evil.example"}, {"Origin": None}, {"Origin": "null"}, {"X_GiggleScope": None}, {"Sec_Fetch_Site": "cross-site"}, {"Sec_Fetch_Site": "same-site"}):
            self.assertEqual(self.ask("/api/logout", method="POST", **ADMIN, **{**good, **bad}), 403, bad)

    def test_large_requests(self):
        b = Browser()
        self.assertEqual(b.ask("POST", "/api/login", "x" * (web.LARGEST + 1000))[0], 413)
        self.assertEqual(b.ask("POST", "/api/login", "{", Content_Length="nonsense")[0], 400)

    def test_large_request_without_length(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", server.PORT, timeout=10)
        c.request("POST", "/api/login", iter([b"x" * (web.LARGEST // 2)] * 3), {"Host": "localhost", "Origin": "http://localhost", "X-GiggleScope": "1", "Content-Type": "application/json"}, encode_chunked=True)
        self.assertEqual(c.getresponse().status, 413)
        c.close()

    def test_errors_do_not_repeat_the_password(self):
        status, body = Browser().ask("POST", "/api/login", {"name": 5, "password": {"x": "geheim-geheim"}})
        self.assertEqual(status, 400)
        self.assertNotIn("geheim", str(body))

    def test_second_factor_of_the_proxy_has_to_be_trusted(self):
        self.assertEqual(self.ask("/api/logs?id=x", **ADMIN), 403)
        with mock.patch.object(config, "TRUSTED_SECOND_FACTOR", ["proxy"]):
            self.assertEqual(self.ask("/api/logs?id=x", **ADMIN), 404)

    def test_read_only_group(self):
        who = {"Remote_User": "guest", "Remote_Groups": "viewers"}
        with mock.patch.object(config, "READ_GROUP", "viewers"), mock.patch.object(config, "TRUSTED_SECOND_FACTOR", ["proxy"]):
            self.assertEqual(self.ask(**who), 200)
            for path in ("/api/visits", "/api/logs?id=x", "/terminal/", "/api/settings", "/api/settings/copy"):
                self.assertEqual(self.ask(path, **who), 403, path)
            self.ask("/", **who)
        self.assertIn('data-role="read"', self.body)
        for hidden in ("#zugriffe", "#terminal"):
            self.assertNotIn(f'href="{hidden}"', self.body)

    def test_only_the_tile_may_be_embedded(self):
        with mock.patch.object(config, "EMBED_IN", "https://dashboard.example.com"):
            self.ask("/tile", **ADMIN)
            tile = self.browser.last.headers
            self.ask("/", **ADMIN)
            page = self.browser.last.headers
        self.assertIn("https://dashboard.example.com", tile["Content-Security-Policy"])
        self.assertNotIn("dashboard", page["Content-Security-Policy"])
        self.assertEqual(page["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual((page["Cache-Control"], page["X-Content-Type-Options"]), ("no-store", "nosniff"))
        self.assertIsNone(tile["X-Embed"])

    def test_parts_that_are_off_do_not_answer(self):
        for path in ("/api/visits", "/api/logs?id=x", "/api/security", "/terminal/"):
            self.assertEqual(self.ask(path, on={"tasks"}, **ADMIN), 404, path)
            self.assertIn("switched off", str(self.body))
        self.assertEqual(self.ask("/api/security", on={"updates"}, **ADMIN), 200)

    def test_names_from_before_0_2_0(self):
        """Files are renamed at the start, the old address of the tile stays."""
        names = os.listdir(server.folder.name)
        self.assertEqual({"zustand.json", "zugriffe.db"} & set(names), set())
        self.assertIn("old", server.main.memory.d["sites"])
        self.assertEqual(server.main.visits.db.execute("SELECT ip FROM hints ORDER BY ip").fetchall(), [("192.0.2.7",), ("internal",)])
        self.assertEqual(self.ask("/kachel", **ADMIN), 200)

    def test_menu_leaves_out_parts_that_are_off(self):
        always = {"overview", "performance", "processes", "history", "health", "settings"}
        for names, more, group in ((set(), set(), False), ({"visits", "tasks"}, {"visits", "tasks"}, True), (set(config.MODULES), {"services", "tasks", "security", "visits", "terminal"}, True)):
            self.ask("/", on=names, **ADMIN)
            self.assertEqual(set(re.findall(r'<a [^>]*href="#(\w+)"', self.body)), always | more)
            self.assertEqual("Access</div>" in self.body, group)
            self.assertIn(f' data-modules="{" ".join(sorted(names))}" data-role="admin"', self.body)

    def test_no_file_outside_the_list(self):
        for path in ("/main.py", "/..%2fmain.py", "/index.html", "/docs", "/openapi.json", "/static/app.js"):
            self.assertEqual(self.ask(path, **ADMIN), 404, path)
        for path in ("/app.js", "/views/health.js", "/style.css", "/icon.svg"):
            self.assertEqual(self.ask(path), 200, path)

    def test_page_loads_every_script(self):
        """A new file is easily forgotten in index.html. app.js starts the page, so it has to come last."""
        self.ask("/", **ADMIN)
        found = re.findall(r'<script src="/([^"]+)"', self.body)
        self.assertEqual(sorted(found), sorted({n for n in server.main.FILES if n.endswith(".js")} - {"login.js", "tile.js"}))
        self.assertEqual((found[0], found[-1]), ("lang.js", "app.js"))

    def test_address_of_the_visitor(self):
        """What the visitor puts into the header himself comes first and does not count."""
        req = mock.Mock(headers={"x-forwarded-for": "6.6.6.6, 192.0.2.7"})
        req.client.host = "127.0.0.1"
        with mock.patch.object(config, "PROXY_CONTAINER", "proxy"):
            self.assertEqual(web.address(req), "192.0.2.7")
        with mock.patch.object(config, "PROXY_CONTAINER", "other"):
            self.assertEqual(web.address(req), "127.0.0.1")


class Tile(unittest.TestCase):
    """The tile takes its look from the settings and never becomes a way to smuggle something in."""

    def test_settings_reach_the_page(self):
        with mock.patch.object(config, "PROXY_CONTAINER", "proxy"), mock.patch.object(config, "TILE_TITLE", '"><script>'), mock.patch.object(config, "TILE_SHOW", ["cpu", "disks"]):
            status, body = Browser().ask("GET", "/tile", **ADMIN)
        self.assertEqual(status, 200)
        self.assertIn('data-title="&quot;&gt;&lt;script&gt;"', body)
        self.assertIn('data-show="cpu disks"', body)

    def test_colors(self):
        parse = config.SETTINGS["COLORS"][0]
        self.assertEqual(parse(" cpu=#AABBCC, tx = #001122"), {"cpu": "#aabbcc", "tx": "#001122"})
        self.assertEqual(parse(""), {})
        for bad in ("cpu=red", "cpu=#fff", "disks=#aabbcc", "cpu=#aabbcc;x", "cpu=url(x)", "cpu"):
            with self.assertRaises(ValueError, msg=bad):
                parse(bad)

    def style(self, path, colors, views=("tile", "overview"), **who):
        """The colors a page gets, as {name: value}."""
        with mock.patch.object(config, "PROXY_CONTAINER", "proxy"), mock.patch.object(config, "COLORS", colors), mock.patch.object(config, "COLORS_IN", list(views)):
            body = Browser().ask("GET", path, **who)[1]
        return dict(x.split(":") for x in re.search(r'<body style="([^"]*)"', body)[1].split(";") if x), body

    def test_colors_reach_every_page(self):
        for path, who in (("/", ADMIN), ("/", {}), ("/tile", ADMIN), ("/tile", {})):
            found, _ = self.style(path, {"accent": "#ffcc00", "disk": "#001122"}, **who)
            self.assertEqual({k: found[k] for k in ("--accent", "--c1", "--disk", "--heat", "--sel", "--on")}, {"--accent": "#ffcc00", "--c1": "#ffcc00", "--disk": "#001122", "--heat": "255 204 0", "--sel": "#ffcc0022", "--on": "#191919"}, path)
        self.assertEqual(self.style("/", {"accent": "#203080"}, **ADMIN)[0]["--on"], "#ffffff")
        self.assertEqual(self.style("/", {}, **ADMIN)[0], {})

    def test_views_without_colors_of_their_own(self):
        found, _ = self.style("/tile", {"cpu": "#aabbcc"}, ("overview",), **ADMIN)
        self.assertEqual((found["--cpu"], found["--tx"]), ("var(--c1)", "var(--c2)"))
        found, body = self.style("/", {"cpu": "#aabbcc"}, ("overview",), **ADMIN)
        self.assertEqual(found, {"--cpu": "#aabbcc"})
        self.assertIn('data-charts="overview"', body)

    def test_settings_know_the_default_colors(self):
        tile, page, js = (server.main.read(n).decode() for n in ("tile.css", "style.css", "settings/base.js"))
        rows = re.findall(r'^  (\w+): \["(#\w{6})", "(#\w{6})", say', js, re.M)
        self.assertEqual({r[0] for r in rows}, {"accent", "cpu", "mem", "gpu", "rx", "tx", "disk", "write"})
        for name, dark, light in rows:
            self.assertEqual(re.findall(rf"--{name}:(#\w{{6}})", page), [light, dark], name)
            if name not in ("accent", "disk", "write"):
                self.assertEqual(re.findall(rf"--{name}:(#\w{{6}})", tile), [dark, light, light], name)

    def test_address(self):
        self.assertEqual(config.slug(" /my-server/ "), "my-server")
        for bad in ("api", "terminal", "a/b", "app.js", "Groß", "-x", "a" * 41, ""):
            with self.assertRaises(ValueError, msg=bad):
                config.slug(bad)


class TileKey(unittest.TestCase):
    """The key opens the values of the tile and nothing else."""

    def setUp(self):
        """Starts every test with one admin and the fewest values the tile needs."""
        server.clear()
        self.b, *_ = admin()
        host = {"cpu": 5, "rx": 1, "tx": 2, "nics": {}, "temps": {}, "fs": [], "cpu_name": "CPU", "cores": [1], "mhz": 1000, "mem": {"total": 1, "swap": 0, "swap_total": 0}, "uptime": 60}
        for p in (mock.patch.dict(server.main.col.snap, {"t": 1, "host": host}), mock.patch.object(server.main.pulse, "read", lambda: []), mock.patch.object(server.main.alerts, "snapshot", lambda: {"alerts": []}),
                  mock.patch.object(config, "TILE_TITLE", "My server")):
            p.start()
            self.addCleanup(p.stop)

    def new(self):
        """Creates a key."""
        status, d = self.b.ask("POST", "/api/settings/tile-key")
        self.assertEqual(status, 200)
        return d["key"]

    def ask(self, key, path="/api/tile", way="Bearer"):
        """(status, answer) for somebody who has only the key."""
        return Browser().ask("GET", path, Authorization=f"{way} {key}")

    def test_opens_only_the_tile(self):
        key = self.new()
        status, d = self.ask(key)
        self.assertEqual((status, d["cpu"], d["title"]), (200, 5, "My server"))
        for path in ("/api/now", "/api/ring", "/api/me", "/api/settings", "/api/health", "/api/mounts", "/api/networks"):
            self.assertEqual(self.ask(key, path)[0], 401, path)
        self.assertEqual(Browser(Authorization="Bearer " + key).ask("DELETE", "/api/settings/tile-key")[0], 401)

    def test_wrong_keys(self):
        for key in ("", "x"):
            self.assertEqual(self.ask(key)[0], 401, "no key set up")
        key = self.new()
        for bad in ("", "x", key[:-1], key + "x", web.tile_key(), "\u00e4"):
            self.assertEqual(self.ask(bad)[0], 401, bad)
        self.assertEqual(self.ask(key, way="Basic")[0], 401)
        self.assertEqual(Browser().ask("GET", "/api/tile?key=" + key)[0], 401)
        self.assertEqual(self.b.ask("GET", "/api/tile", Authorization="Bearer x")[0], 200, "a sign-in still counts")

    def test_replace_and_remove(self):
        old, new = self.new(), self.new()
        self.assertEqual((self.ask(old)[0], self.ask(new)[0]), (401, 200))
        self.assertEqual(self.b.ask("DELETE", "/api/settings/tile-key")[0], 200)
        self.assertEqual(self.ask(new)[0], 401)
        self.assertFalse(self.b.ask("GET", "/api/settings")[1]["tile_key"])

    def test_never_comes_back(self):
        key = self.new()
        status, d = self.b.ask("GET", "/api/settings")
        self.assertTrue(d["tile_key"])
        text = str(d) + str(self.b.ask("GET", "/api/settings/copy")[1]) + str([dict(r) for r in web.store.rows("SELECT * FROM changes")])
        self.assertNotIn(key, text + str(web.store.settings()))
        self.assertNotIn(web.tile_key(), text)
        self.assertEqual(self.b.ask("PUT", "/api/settings", {"values": {web.TILE_KEY: "x"}})[0], 400)

    def test_needs_an_admin_with_second_factor(self):
        plain, *_ = admin("plain", factor=False)
        reader, *_ = admin("reader", role="read")
        for who, status in ((plain, 403), (reader, 403), (Browser(), 401)):
            for method in ("POST", "DELETE"):
                self.assertEqual(who.ask(method, "/api/settings/tile-key")[0], status)

    def test_page_without_sign_in(self):
        """The empty tile may be seen by everybody, so it must not tell name or target."""
        self.assertNotIn("tile.js", Browser().ask("GET", "/tile")[1])
        self.new()
        status, body = Browser().ask("GET", "/tile")
        self.assertEqual(status, 200)
        self.assertIn("tile.js", body)
        self.assertIn("data-guest", body)
        self.assertNotIn("My server", body)
        self.assertNotIn("data-guest", self.b.ask("GET", "/tile")[1])
