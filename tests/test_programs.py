"""Describing programs on the settings page."""
import unittest
from unittest import mock

from tests import server
from tests.test_accounts import admin
import api_settings
import config
import services
import web

TEXT = "name: Mein Dienst\nsecrets: {key: Schlüssel}\nheaders: {X-Key: '{key}'}\nrequests: {q: /q}\nvalues: [{name: Anzahl, count: q.rows}]\nlists: [{from: q.rows, title: '{n}'}]"
URL = "http://192.0.2.1:8000"


class Programs(unittest.TestCase):
    """Through the real addresses."""

    def setUp(self):
        """One admin with a second factor and a pretended service that repeats its headers."""
        server.clear()
        web.store.run("DELETE FROM programs")
        self.b, *_ = admin()
        self.asked = []
        p = mock.patch.object(services, "get", self.answer)
        p.start()
        self.addCleanup(p.stop)

    def answer(self, url, headers=None, auth=None):
        """The pretended service."""
        self.asked.append((url, headers))
        return {"rows": [{"n": "Eins", "echo": headers.get("X-Key")}]}

    def ask(self, method, path, b=None, **d):
        """Asks below the address of the programs."""
        return (b or self.b).ask(method, "/api/settings/programs" + path, d or None)

    def saved(self):
        """The state after the restart that follows every change."""
        rows = [{**dict(r), "secrets": {"MEIN_DIENST_KEY": "ganz-geheim"}} for r in web.store.rows("SELECT * FROM services")]
        texts = {r["id"]: r["text"] for r in web.store.rows("SELECT * FROM programs")}
        for name, v in (("SERVICES", rows), ("PROGRAMS", texts)):
            p = mock.patch.object(config, name, v)
            p.start()
            self.addCleanup(p.stop)

    def test_check_and_try(self):
        self.assertEqual(self.ask("POST", "/try", text=TEXT), (200, {"name": "Mein Dienst", "need": [{"id": "MEIN_DIENST_KEY", "name": "Schlüssel"}]}))
        self.assertEqual(self.asked, [], "without an address nothing is asked")
        status, d = self.ask("POST", "/try", text=TEXT, url=URL, secrets={"MEIN_DIENST_KEY": "ganz-geheim"})
        self.assertEqual((status, d["ok"], d["kpis"], d["items"][0]["title"]), (200, True, [["Anzahl", 1]], "Eins"))
        self.assertEqual(self.asked, [(URL + "/q", {"X-Key": "ganz-geheim"})])
        self.assertIn(["q.rows.0.n", "Eins"], d["fields"])
        self.assertIn(["q.rows.0.echo", "***"], d["fields"])
        self.assertNotIn("geheim", str(d))
        self.assertEqual(web.store.rows("SELECT * FROM programs"), [])

    def test_mistakes(self):
        for text, want in (("name: [", "line 1"), ("name: Sonarr", "built in"), ("name: '!'", "letters"), ("name: X\nvalus: []", "valus"), ("name: Docker", "already belongs")):
            status, d = self.ask("POST", "/try", text=text)
            self.assertEqual((status, d["field"]), (400, "text"), text)
            self.assertIn(want, d["error"])
        self.assertEqual(self.ask("POST", "", text=TEXT, url=URL)[1]["field"], "MEIN_DIENST_KEY")
        self.assertEqual(self.ask("POST", "", text=TEXT, url="ftp://x")[1]["field"], "url")
        self.assertEqual(self.ask("POST", "", text="name: Scrutiny", url=URL)[0], 400)
        self.assertEqual((web.store.rows("SELECT * FROM programs"), web.store.rows("SELECT * FROM services")), ([], []))

    def test_whole_life(self):
        self.assertEqual(self.ask("POST", "", text=TEXT, url=URL, secrets={"MEIN_DIENST_KEY": "ganz-geheim"}), (200, {"restart": True}))
        self.saved()
        s = services.configured()[0]
        self.assertEqual((s["id"], s["name"], s["container"], s["fn"](s["url"], s["key"])["kpis"]), ("mein_dienst", "Mein Dienst", "", [["Anzahl", 1]]))
        d = self.b.ask("GET", "/api/settings")[1]
        self.assertEqual({p["id"]: p["place"] for p in d["programs"] if p["id"] in ("mein_dienst", "scrutiny")}, {"mein_dienst": "page", "scrutiny": "built"})
        self.assertNotIn("geheim", str(d))
        self.assertEqual(self.ask("POST", "", text=TEXT, url=URL, secrets={"MEIN_DIENST_KEY": "x"})[0], 400, "the name is taken")
        # The stored credential goes to its own address only
        self.asked.clear()
        self.assertTrue(self.ask("POST", "/try?program=mein_dienst", text=TEXT, url=URL, ident="mein_dienst")[1]["ok"])
        self.assertEqual(self.ask("POST", "/try?program=mein_dienst", text=TEXT, url="http://192.0.2.9", ident="mein_dienst")[0], 400)
        self.assertEqual(self.asked, [(URL + "/q", {"X-Key": "ganz-geheim"})])
        self.assertEqual(self.ask("PUT", "/mein_dienst", text=TEXT.replace("Anzahl", "Menge"))[0], 200)
        self.assertIn("Menge", web.store.row("SELECT text FROM programs")["text"])
        self.assertIn("uses this", self.ask("DELETE", "/mein_dienst")[1]["error"])
        web.store.run("DELETE FROM services")
        self.assertEqual(self.ask("DELETE", "/mein_dienst")[0], 200)
        self.assertEqual(self.ask("DELETE", "/mein_dienst")[0], 404)

    def test_adapting_a_bundled_one(self):
        self.assertEqual(self.ask("PUT", "/scrutiny", text="name: Meine Platten")[0], 200)
        self.saved()
        self.assertEqual(services.described()[0]["scrutiny"].name, "Meine Platten")
        self.assertEqual(self.ask("PUT", "/unknown", text="name: X")[0], 404)
        self.assertEqual(self.ask("DELETE", "/scrutiny")[0], 200)

    def test_needs_a_second_factor(self):
        web.store.run("UPDATE sessions SET mfa = 0")
        for method, path in (("POST", "/try"), ("POST", ""), ("PUT", "/scrutiny"), ("DELETE", "/scrutiny")):
            self.assertEqual(self.ask(method, path, text="name: X")[0], 403, method + path)

    def test_copy_contains_the_descriptions(self):
        copy = lambda b, d: b.ask("POST", "/api/settings/copy", d)
        self.ask("POST", "", text=TEXT, url=URL, secrets={"MEIN_DIENST_KEY": "ganz-geheim"})
        d = self.b.ask("GET", "/api/settings/copy")[1]
        self.assertEqual(d["programs"], {"mein_dienst": TEXT})
        self.assertNotIn("geheim", str(d))
        self.assertEqual(copy(self.b, {"settings": {}, "programs": d["programs"]}), (200, {"restart": False}))
        web.store.run("DELETE FROM programs")
        self.assertEqual(copy(self.b, {"settings": {}, "programs": {**d["programs"], "kaputt": "name: ["}})[0], 400)
        web.store.run("UPDATE sessions SET mfa = 0")
        self.assertEqual(copy(self.b, {"settings": {}, "programs": d["programs"]})[0], 403)
        self.assertEqual(copy(self.b, {"settings": {}}), (200, {"restart": False}), "copies of older versions have no descriptions")
        self.assertEqual(web.store.rows("SELECT * FROM programs"), [])
        web.store.run("UPDATE sessions SET mfa = 1")
        self.assertEqual(copy(self.b, {"settings": {}, "programs": d["programs"]})[0], 200)
        self.assertEqual([r["text"] for r in web.store.rows("SELECT * FROM programs")], [TEXT])

    def test_ask_again(self):
        asked = []
        with mock.patch.object(api_settings, "retry", lambda i: asked.append(i) or i == "sonarr"):
            self.assertEqual([self.b.ask("POST", f"/api/settings/services/{i}/retry")[0] for i in ("sonarr", "other")], [200, 404])
        self.assertEqual(asked, ["sonarr", "other"])
