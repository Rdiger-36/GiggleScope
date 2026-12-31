"""The settings page: what it stores, what it refuses and what it never gives away."""
import unittest
from unittest import mock

from tests import server
from tests.server import Browser
from tests.test_accounts import PASSWORD, admin
import config
import modules
import services
import web


class Settings(unittest.TestCase):
    """Changes through the real addresses."""

    def setUp(self):
        """Starts every test with one admin."""
        server.clear()
        self.b, *_ = admin()

    def put(self, values, b=None, **more):
        """Saves settings and returns (status, answer)."""
        return (b or self.b).ask("PUT", "/api/settings", {"values": values, **more})

    def stored(self):
        """What the database contains."""
        return web.store.settings()

    def test_save_and_reset(self):
        self.assertEqual(self.put({"LIMIT_DISK": "80"}), (200, {"restart": True}))
        self.assertEqual((self.stored(), server.restarts), ({"LIMIT_DISK": "80"}, [1]))
        with mock.patch.dict(config.STORED, {"LIMIT_DISK": "80"}):
            self.assertEqual(self.put({"LIMIT_DISK": "80"})[1], {"restart": False})
            self.put({"LIMIT_DISK": None})
        self.assertEqual(self.stored(), {})

    def test_all_or_nothing(self):
        status, d = self.put({"LIMIT_CPU": "80", "LIMIT_DISK": "800"})
        self.assertEqual((status, d["field"], self.stored()), (400, "LIMIT_DISK", {}))

    def test_what_the_page_may_not_change(self):
        for name in ("PORT", "DATA_DIR", "DOCKER_URL", "ALLOWED_HOSTS", "CROWDSEC_DB", "SECRET_KEY", "MODULES_ON", "SONARR_API_KEY", "PATH"):
            self.assertEqual(self.put({name: "x"})[0], 400, name)
        self.assertEqual(self.put({"SITE_DOMAIN": "a\u0000b"})[0], 400)
        with mock.patch.dict("os.environ", {"LIMIT_DISK": "70"}):
            self.assertIn("environment", self.put({"LIMIT_DISK": "80"})[1]["error"])
        self.assertEqual(self.stored(), {})

    def test_credentials_never_come_back(self):
        self.put({"GOTIFY_URL": "https://push.example.com", "GOTIFY_TOKEN": "ganz-geheim"})
        self.b.ask("POST", "/api/settings/services", {"kind": "sonarr", "name": "Sonarr", "url": "http://192.0.2.1", "secrets": {"SONARR_API_KEY": "auch-geheim"}})
        with mock.patch.dict(config.STORED, self.stored()), mock.patch.object(config, "SERVICES", [{**dict(web.store.row("SELECT * FROM services")), "secrets": {"SONARR_API_KEY": "auch-geheim"}}]):
            text = str(self.b.ask("GET", "/api/settings")[1]) + str(self.b.ask("GET", "/api/settings/copy")[1])
        self.assertIn("push.example.com", text)
        self.assertNotIn("geheim", text)
        self.assertNotIn("geheim", str([dict(r) for r in web.store.rows("SELECT * FROM changes")]))

    def test_new_address_needs_new_credentials(self):
        with mock.patch.dict(config.STORED, {"GOTIFY_URL": "https://push.example.com", "GOTIFY_TOKEN": "x", "SMTP_SERVER": "smtp.example.com:587", "SMTP_PASSWORD": "x"}):
            self.assertEqual(self.put({"GOTIFY_URL": "https://evil.example"})[1]["field"], "GOTIFY_TOKEN")
            self.assertEqual(self.put({"SMTP_SERVER": "evil.example:587"})[1]["field"], "SMTP_PASSWORD")
            self.assertEqual(self.put({"GOTIFY_URL": "https://push.example.com/gotify"})[0], 200)
            self.assertEqual(self.put({"GOTIFY_URL": "https://new.example.com", "GOTIFY_TOKEN": "y"})[0], 200)

    def test_removing_the_address_does_not_free_the_credentials(self):
        """In two steps the address could otherwise be changed after all."""
        with mock.patch.dict(config.STORED, {"GOTIFY_URL": "https://push.example.com", "GOTIFY_TOKEN": "x"}):
            web.store.save({"GOTIFY_URL": "https://push.example.com", "GOTIFY_TOKEN": "x"}, ("GOTIFY_TOKEN",))
            self.put({"GOTIFY_URL": None})
        self.assertEqual(self.stored(), {})

    def test_service_keeps_its_key_only_at_its_address(self):
        old = {"id": "sonarr", "kind": "sonarr", "name": "Sonarr", "url": "http://192.0.2.1:8989", "container": "", "secrets": {"SONARR_API_KEY": "alt"}}
        d, seen = {"kind": "sonarr", "name": "Sonarr", "url": old["url"] + "/base"}, []
        known = [k if k[0] != "sonarr" else (*k[:5], lambda u, key: seen.append((u, key("SONARR_API_KEY")))) for k in services.KNOWN]
        with mock.patch.object(config, "SERVICES", [old]), mock.patch.object(services, "KNOWN", known):
            self.assertTrue(self.b.ask("POST", "/api/settings/services/test?ident=sonarr", d)[1]["ok"])
            self.assertEqual(seen, [(old["url"] + "/base", "alt")])
            for method, path in (("POST", "/api/settings/services/test?ident=sonarr"), ("PUT", "/api/settings/services/sonarr")):
                self.assertEqual(self.b.ask(method, path, {**d, "url": "http://evil.example"})[1]["field"], "SONARR_API_KEY")
        self.assertEqual(len(seen), 1)

    def test_second_of_a_kind(self):
        d = {"kind": "sonarr", "name": "Sonarr", "url": "http://192.0.2.1", "secrets": {"SONARR_API_KEY": "x", "PLEX_TOKEN": "y"}}
        self.b.ask("POST", "/api/settings/services", d)
        self.b.ask("POST", "/api/settings/services", {**d, "name": "Sonarr 4K"})
        self.assertEqual([r["id"] for r in web.store.rows("SELECT id FROM services ORDER BY id")], ["sonarr", "sonarr-2"])
        self.assertEqual(self.b.ask("POST", "/api/settings/services", {**d, "kind": "nonsense"})[0], 400)
        self.assertEqual(self.b.ask("POST", "/api/settings/services", {**d, "url": "file:///etc/passwd"})[1]["field"], "url")

    def test_sign_in_settings_need_a_second_factor(self):
        b, *_ = admin("other", factor=False)
        for name, value in (("TRUSTED_SECOND_FACTOR", "proxy"), ("LOGIN_WAYS", "local"), ("ALLOWED_GROUP", "users"), ("OIDC_ISSUER", "https://evil.example"), ("PROXY_CONTAINER", "x")):
            self.assertEqual(self.put({name: value}, b)[0], 403, name)
        self.assertEqual(b.ask("POST", "/api/settings/accounts", {"name": "x", "password": PASSWORD, "role": "admin"})[0], 403)
        self.assertEqual(self.put({"LIMIT_DISK": "80"}, b)[0], 200)
        self.assertEqual(self.stored(), {"LIMIT_DISK": "80"})

    def test_nobody_locks_himself_out(self):
        self.assertIn("not get in any more", self.put({"LOGIN_WAYS": "oidc"})[1]["error"])
        self.assertEqual(self.put({"LOGIN_WAYS": "local"})[0], 200)
        proxy = Browser(**{"Remote-User": "demo", "Remote-Groups": "admins"})
        web.store.run("DELETE FROM accounts")
        with mock.patch.object(config, "PROXY_CONTAINER", "proxy"), mock.patch.object(config, "TRUSTED_SECOND_FACTOR", ["proxy"]):
            for bad in ({"LOGIN_WAYS": "local"}, {"ALLOWED_GROUP": "typo"}, {"USER_HEADER": "X-Typo"}):
                self.assertIn("not get in any more", self.put(bad, proxy)[1]["error"], bad)
            self.assertEqual(self.put({"LOGIN_WAYS": "proxy"}, proxy)[0], 200)

    def test_accounts(self):
        ask = lambda *a: self.b.ask(*a)
        own = web.store.row("SELECT id FROM accounts")[0]
        self.assertEqual(ask("POST", "/api/settings/accounts", {"name": "Demo", "password": PASSWORD})[0], 400, "the name exists")
        self.assertEqual(ask("POST", "/api/settings/accounts", {"name": "guest", "password": PASSWORD, "role": "read"})[0], 200)
        ident = web.store.row("SELECT id FROM accounts WHERE name = 'guest'")[0]
        guest = Browser()
        guest.ask("POST", "/api/login", {"name": "guest", "password": PASSWORD})
        self.assertEqual((guest.ask("GET", "/api/ring")[0], guest.ask("GET", "/api/settings")[0], self.put({"LIMIT_DISK": "80"}, guest)[0]), (200, 403, 403))
        self.assertEqual(ask("PUT", f"/api/settings/accounts/{ident}", {"role": "read", "blocked": True})[0], 200)
        self.assertEqual(guest.ask("GET", "/api/ring")[0], 401)
        for method, body in (("PUT", {"role": "read"}), ("DELETE", None)):
            self.assertEqual(ask(method, f"/api/settings/accounts/{own}", body)[0], 400)
        self.assertEqual(ask("DELETE", f"/api/settings/accounts/{ident}")[0], 200)
        self.assertEqual(ask("DELETE", f"/api/settings/accounts/{ident}")[0], 404)

    def test_last_local_admin_stays(self):
        with mock.patch.object(config, "PROXY_CONTAINER", "proxy"), mock.patch.object(config, "TRUSTED_SECOND_FACTOR", ["proxy"]):
            proxy, own = Browser(**{"Remote-User": "x", "Remote-Groups": "admins"}), web.store.row("SELECT id FROM accounts")[0]
            for method, body in (("DELETE", None), ("PUT", {"role": "read"}), ("PUT", {"role": "admin", "blocked": True})):
                self.assertIn("last local admin", proxy.ask(method, f"/api/settings/accounts/{own}", body)[1]["error"])

    def test_parts(self):
        found = {"alerts", "logs", "tasks", "storage", "storage.zfs", "storage.btrfs"}
        with mock.patch.object(modules, "FOUND", found), mock.patch.object(modules, "ENABLED", modules.resolve([], [], found)):
            for want in ({"alerts", "logs"}, {"alerts", "tasks", "storage", "storage.zfs"}, set(), found, {"storage", "storage.btrfs", "logs"}):
                web.store.run("DELETE FROM settings")
                self.assertEqual(self.put({}, modules=sorted(want))[0], 200)
                s = self.stored()
                self.assertEqual(modules.resolve(config.modules(s.get("MODULES_ON", "")), config.modules_off(s.get("MODULES_OFF", "")), found), want)

    def test_parts_from_the_environment_stay(self):
        found = {"alerts", "logs", "tasks"}
        for off, want, result in (("logs", {"logs"}, {"alerts", "tasks"}), ("all", {"alerts"}, {"alerts"}), ("all", {"alerts", "logs"}, {"alerts", "logs"})):
            with mock.patch.dict("os.environ", {"MODULES_OFF": off}), mock.patch.object(config, "MODULES_OFF", off.split(",")), mock.patch.object(modules, "FOUND", found), \
                 mock.patch.object(modules, "ENABLED", modules.resolve([], [off], found)):
                web.store.run("DELETE FROM settings")
                self.assertEqual(self.put({}, modules=sorted(want))[0], 200)
                self.assertEqual(modules.resolve(config.modules(self.stored().get("MODULES_ON", "")), [off], found), result)

    def test_open_steps(self):
        steps = lambda: [s["id"] for s in self.b.ask("GET", "/api/settings/todo")[1]]
        with mock.patch.object(modules, "ENABLED", {"alerts"}), mock.patch.object(config, "PUBLIC_URL", "https://gigglescope.example.com"):
            self.assertEqual(steps(), ["messages", "services", "websites", "proxy"])
            self.assertEqual([s["id"] for s in self.b.ask("DELETE", "/api/settings/todo/services")[1]], ["messages", "websites", "proxy"])
            self.assertEqual(self.b.ask("DELETE", "/api/settings/todo/services")[0], 404)
            with mock.patch.object(config, "PROXY_CONTAINER", "proxy"), mock.patch.object(modules, "ENABLED", {"alerts", "websites"}), mock.patch.object(config, "GOTIFY_URL", "https://push.example.com"), mock.patch.dict(config.STORED, {"GOTIFY_TOKEN": "x"}):
                self.assertEqual(steps(), [])
        self.assertEqual((server.restarts, Browser().ask("GET", "/api/settings/todo")[0]), ([], 401))

    def test_hints(self):
        """Names the missing Compose file only if the server has something to show."""
        with mock.patch.object(modules, "FOUND", {"gpu"}), mock.patch.object(modules, "find", lambda *p: "/dev/zfs" in p and "x"), mock.patch.object(modules, "program", lambda n: n == "dnf"):
            self.assertIn("compose.zfs.yml", modules.hint("storage.zfs"))
            self.assertIn("updates-report.sh", modules.hint("updates.report"))
            self.assertEqual((modules.hint("gpu"), modules.hint("storage.btrfs"), modules.hint("protection.crowdsec", ["nginx"])), ("", "", ""))
            self.assertIn("compose.crowdsec.yml", modules.hint("protection.crowdsec", ["crowdsecurity/crowdsec:latest"]))

    def test_mute(self):
        with mock.patch.object(modules, "ENABLED", {"alerts"}):
            for hours, status in ((4, 200), (0, 200), (-1, 422), (999, 422)):
                self.assertIn(self.b.ask("POST", "/api/alerts/mute", {"hours": hours})[0], {status, 400} if status == 422 else {status})
            self.assertEqual(Browser().ask("POST", "/api/alerts/mute", {"hours": 1})[0], 401)

    def test_copy(self):
        self.put({"LIMIT_DISK": "80", "GOTIFY_URL": "https://name:wort@push.example.com", "GOTIFY_TOKEN": "geheim"})
        d = self.b.ask("GET", "/api/settings/copy")[1]
        self.assertEqual(d["settings"], {"LIMIT_DISK": "80", "GOTIFY_URL": "https://push.example.com"})
        web.store.run("DELETE FROM settings")
        self.assertEqual(self.b.ask("POST", "/api/settings/copy", {"settings": {**d["settings"], "PORT": "1", "OLD": "x"}})[0], 200)
        self.assertEqual(self.stored(), d["settings"])
