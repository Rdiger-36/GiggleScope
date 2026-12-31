"""The info area: comparing versions, asking GitHub and what the diagnostics leave out."""
import json
import unittest
import urllib.error
from unittest import mock

from tests import server
from tests.test_accounts import PASSWORD, admin
import about
import config
import texts
import web


class About(unittest.TestCase):
    """app/about.py and its addresses."""

    def setUp(self):
        """Starts without a remembered answer."""
        server.clear()
        about._last.clear()

    def check(self, answer, force=False, version="1.2.0"):
        """The result for an answer of GitHub, an exception stands for a failure."""
        with mock.patch.object(config, "VERSION", version), mock.patch.object(about, "fetch", side_effect=[answer]) as self.asked:
            return about.update(force)

    def test_order(self):
        right = ["0.9.9", "1.0.0-dev", "1.0.0-dev.2", "1.0.0-dev.10", "1.0.0-rc.1", "1.0.0", "1.0.1", "1.10.0"]
        self.assertEqual(sorted(reversed(right), key=about.order), right)
        self.assertEqual(about.order("v1.2.0"), about.order("1.2.0"))

    def test_states(self):
        page = about.PROJECT + "/releases/tag/v1.3.0"
        for tag, version, state in (("v1.3.0", "1.2.0", "new"), ("v1.3.0", "1.3.0-dev.4", "new"), ("v1.3.0", "1.3.0", "current"), ("v1.3.0", "1.4.0-dev.1", "ahead"), ("v1.3.0", "1.4.0", "ahead")):
            about._last.clear()
            row = {"tag_name": tag, "html_url": page}
            r = self.check([row] if about.early(version) else row, version=version)
            self.assertEqual((r["state"], r["latest"], r["url"]), (state, "1.3.0", page))

    def test_pre_releases(self):
        """Every 0.x version is one, and GitHub's "latest" does not know them."""
        rows = [{"tag_name": t} for t in ("v0.1.0", "v0.10.0", "v0.9.0", "v0.11.0-dev.1", "nonsense")] + [{"tag_name": "v0.12.0", "draft": True}]
        for own, latest, state in (("0.1.0", "0.10.0", "new"), ("0.10.0", "0.10.0", "current"), ("0.10.0-dev.3", "0.11.0-dev.1", "new"), ("0.11.0", "0.10.0", "ahead")):
            about._last.clear()
            r = self.check(rows, version=own)
            self.assertEqual((r["latest"], r["state"], self.asked.call_args[0]), (latest, state, ("?per_page=30",)))
        about._last.clear()
        self.assertEqual(self.check([], version="0.1.0")["state"], "none")
        about._last.clear()
        self.check({"tag_name": "v1.0.0"}, version="1.0.0")
        self.assertEqual(self.asked.call_args[0], ("/latest",))

    def test_strange_answers(self):
        gone = urllib.error.HTTPError("x", 404, "", {}, None)
        self.addCleanup(gone.close)
        for answer, state in ((gone, "none"), (urllib.error.URLError(TimeoutError()), "error"), ({}, "error"), ([], "error"), ({"tag_name": "<b>1</b>"}, "none")):
            about._last.clear()
            self.assertEqual(self.check(answer)["state"], state)
        about._last.clear()
        self.assertEqual(self.check({"tag_name": "v9.0.0", "html_url": "javascript:alert(1)"})["url"], "")

    def test_asks_rarely(self):
        new = {"tag_name": "v1.3.0"}
        self.check(new)
        self.check(new)
        self.assertFalse(self.asked.called)
        self.check(new, force=True)
        self.assertFalse(self.asked.called, "the button waits a minute too")
        about._last["checked"] -= 61
        self.check(new)
        self.assertFalse(self.asked.called)
        self.check(new, force=True)
        self.assertTrue(self.asked.called)

    def test_off_never_asks(self):
        with mock.patch.object(config, "UPDATE_CHECK", "off"):
            self.assertEqual(self.check({"tag_name": "v1.3.0"}, force=True), {"state": "off"})
        self.assertFalse(self.asked.called)

    def test_only_admins(self):
        b, *_ = admin("guest", role="read")
        for method, path in (("GET", "info"), ("GET", "update"), ("GET", "diagnostics"), ("POST", "restart")):
            self.assertEqual(b.ask(method, "/api/settings/" + path)[0], 403, path)
            self.assertEqual(server.Browser().ask(method, "/api/settings/" + path)[0], 401, path)
        self.assertEqual(server.restarts, [])
        b, *_ = admin()
        self.assertEqual(b.ask("GET", "/api/settings/info")[1]["version"], config.VERSION)
        self.assertEqual(b.ask("POST", "/api/settings/restart")[1], {"restart": True})
        self.assertEqual((server.restarts, str(texts.recall(web.store.row("SELECT what FROM changes")[0]))), ([1], "Restart of GiggleScope"))

    def test_diagnostics_contain_no_values(self):
        b, *_ = admin("somebody")
        service = {"id": "sonarr-2", "kind": "sonarr", "name": "Geheimname", "url": "http://192.0.2.77", "container": "kiste", "secrets": {"SONARR_API_KEY": "schluessel"}}
        with mock.patch.object(config, "SERVICES", [service]), mock.patch.dict(config.STORED, {"SITE_DOMAIN": "privat.example", "GOTIFY_TOKEN": "schluessel"}), mock.patch.dict("os.environ", {"ROUTER_IP": "192.0.2.1"}):
            d = b.ask("GET", "/api/settings/diagnostics")[1]
        self.assertEqual((d["services"], d["settings"]["page"]), ([{"kind": "sonarr", "state": "off"}], ["SITE_DOMAIN"]))
        self.assertIn("ROUTER_IP", d["settings"]["environment"])
        for private in ("Geheimname", "192.0.2", "kiste", "schluessel", "privat", "somebody", PASSWORD):
            self.assertNotIn(private, json.dumps(d))
