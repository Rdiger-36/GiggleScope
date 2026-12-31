"""The language files are complete, and every way out of GiggleScope speaks the right one."""
import ast
import glob
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

from tests import ROOT, server
import alerts
import config
import definitions
import tasks
import texts
from texts import Day, Number, Text

APP = os.path.join(ROOT, "app")
SAY = re.compile(r'\bsay\(\s*"((?:[^"\\]|\\.)*)"')
# Put together while running: name of a login service and the way to sign in, see visits.py and access.py
BUILT = {"Authelia: password", "Authelia: one-time code", "Authelia: security key", "Keycloak: sign-in", "authentik: sign-in"}
GERMAN = re.compile(r"[äöüßÄÖÜ„]|\b(?:nicht|wird|keine?|oder|eine?[mnrs]?|aus dem|Einstellungen|Fehler|Dienste?|Zugriffe?|Warnung(?:en)?)\b")


def read(path):
    """The text of a file."""
    with open(path, encoding="utf-8") as f:
        return f.read()


def strings(path):
    """(texts given to Text(), all other strings) of a Python file."""
    tree = ast.parse(read(path))
    calls = {n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "Text" and n.args and isinstance(n.args[0], ast.Constant)}
    return calls, {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def described():
    """Every text of the included descriptions."""
    out = set()
    for path in glob.glob(definitions.BUNDLED + "/*.yml"):
        d = definitions.build(os.path.basename(path)[:-4], read(path), set(), None, None)
        out |= {str(t) for t in (*d.labels.values(), *d.texts.values())} | {v[0] for v in d.values}
        templates = [v[2] for v in d.values if v[1] == "value"] + [x for spec in d.lists for x in spec.values() if isinstance(x, definitions.Template)]
        out |= {key for t in templates for key, _ in t.parts if re.search(r"[A-Za-z]{3}", re.sub(r"\{\d\}|Mbit/s", "", key))}
    return out


class Catalogue(unittest.TestCase):
    """The files in app/lang against everything that is asked for."""

    def setUp(self):
        """Collects the texts in use."""
        self.used, self.seen = set(tasks.DAYS) | BUILT | described(), set()
        for path in glob.glob(APP + "/*.py"):
            calls, every = strings(path)
            self.used |= calls
            self.seen |= every
        for path in glob.glob(APP + "/static/**/*.js", recursive=True):
            self.used |= {m.replace('\\"', '"') for m in SAY.findall(read(path))}
        for path in [*glob.glob(APP + "/static/*.html"), APP + "/main.py"]:
            self.used |= set(re.findall(r"\[\[([^\[\]]+)\]\]", read(path))) - {"lang"}

    def test_nothing_is_missing_or_left_over(self):
        for lang, found in texts.LANGUAGES.items():
            if lang != "en":
                self.assertEqual(self.used - set(found["texts"]), set(), f"{lang}: not translated")
                self.assertEqual(set(found["texts"]) - self.used - self.seen, set(), f"{lang}: not used any more")

    def test_places_for_values_stay(self):
        for lang, found in texts.LANGUAGES.items():
            for key, text in found["texts"].items():
                self.assertEqual(sorted(re.findall(r"\{\d\}", key)), sorted(re.findall(r"\{\d\}", text)), f"{lang}: {key}")
                self.assertTrue(text.strip(), f"{lang}: {key}")

    def test_sources_are_english(self):
        listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
        for name in listed:
            if name.startswith(("app/", "docker/", "scripts/", ".github/")) and name.endswith((".py", ".js", ".html", ".yml", ".sh", ".example")) and os.path.isfile(os.path.join(ROOT, name)):
                for n, line in enumerate(read(os.path.join(ROOT, name)).splitlines(), 1):
                    # Names from before 0.2.0 that still have to be recognized, and letters in a table
                    if not re.search(r"up to 0\.1\.3|\(\"ä\", \"ae\"\)|Befehl", line):
                        self.assertNotRegex(line, GERMAN, f"{name}:{n}")


class Documents(unittest.TestCase):
    """README and docs in both languages."""

    def test_both_say_the_same(self):
        """Same headings, code and table rows, and links to each other."""
        for name in ["README", *(p[len(ROOT) + 1:-3] for p in glob.glob(ROOT + "/docs/*.md") if not p.endswith(".de.md"))]:
            both = [read(os.path.join(ROOT, name + end)) for end in (".md", ".de.md")]
            for what in (r"(?m)^#+ ", r"(?s)```.*?```", r"(?m)^\| *(`[^|`]*`)", r"(?m)^- "):
                self.assertEqual(*(re.findall(what, text) for text in both), f"{name}: {what}")
            base = os.path.basename(name)
            # The README is centered with HTML at the top
            self.assertRegex(both[0], rf'\[Deutsch\]\({base}\.de\.md\)|href="{base}\.de\.md"')
            self.assertRegex(both[1], rf'\[English\]\({base}\.md\)|href="{base}\.md"')
            for end, text in zip((".md", ".de.md"), both):
                for link in re.findall(r"""(?:\]\(|(?:src|href|srcset)=")(?!http)([^)#"]+)""", text):
                    self.assertTrue(os.path.exists(os.path.join(ROOT, os.path.dirname(name), link)), f"{name}{end}: {link}")


class Leftovers(unittest.TestCase):
    """German words without umlauts that a pattern does not catch."""

    def test_no_german_values_in_the_code(self):
        """A string equal to a translation was probably forgotten."""
        german = {v for k, v in texts.GERMAN.items() if v != k} - set(texts.GERMAN)
        for path in glob.glob(APP + "/*.py"):
            self.assertEqual(strings(path)[1] & german, set(), path)
        for path in glob.glob(APP + "/static/**/*.js", recursive=True):
            self.assertEqual(set(re.findall(r'"([^"\\\n]+)"', read(path))) & german, set(), path)


class Words(unittest.TestCase):
    """Strings that know their translation."""

    def test_they_are_strings(self):
        t = Text("{0} of {1}", 3, Number(1.5, 1, "GB"))
        self.assertEqual((t, t.to("de")), ("3 of 1.5 GB", "3 von 1,5 GB"))
        self.assertEqual((Text("Memory|short"), Text("Memory|short").to("de"), Text("mine|yours")), ("Memory", "Speicher", "mine|yours"))
        self.assertEqual(Text("{0} is not reachable", "{1}").to("de"), "{1} ist nicht erreichbar")
        self.assertEqual((Day(86400 * 3), Day(86400 * 3).to("de")), ("04 Jan 1970", "04.01.1970"))

    def test_translate_reaches_everything(self):
        data = {"a": [Text("yes"), 1, None], Text("Status"): (texts.join(" · ", ["x", Text("paused")]),)}
        self.assertEqual(texts.translate(data, "de"), {"a": ["ja", 1, None], "Status": ["x · pausiert"]})

    def test_they_survive_storing(self):
        t = Text("{0}, for {1}.", texts.join(", ", [Text("no answer"), "b"]), Text("{0} days", 3))
        self.assertEqual(texts.unpack(texts.pack(t)).to("de"), "keine Antwort, b, seit 3 Tagen.")
        self.assertEqual(texts.recall(texts.remember(t)).to("de"), t.to("de"))
        db = sqlite3.connect(":memory:")
        self.assertEqual(db.execute("SELECT ?", (Text("yes"),)).fetchone()[0], "yes")

    def test_rows_from_before(self):
        self.assertEqual((texts.recall("SSH: Schlüssel"), texts.recall("SSH: key").to("de"), texts.recall("nginx")), ("SSH: key", "SSH: Schlüssel", "nginx"))
        self.assertEqual(texts.recall('{"broken'), '{"broken')

    def test_language_of_a_visitor(self):
        for chosen, accept, want in (("", "de-AT,de;q=0.9,en;q=0.8", "de"), ("en", "de", "en"), ("xx", "fr,de;q=0.5", "de"), ("", "fr", "en"), ("", "", "en"), ("", "de;q=0,en", "en"), ("", "en;q=0.5,de;q=x", "en")):
            self.assertEqual(texts.wanted(chosen, accept), want, (chosen, accept))


class Pages(unittest.TestCase):
    """The same address in two languages."""

    def ask(self, path, **headers):
        """The answer of the server as text."""
        c = server.http.client.HTTPConnection("127.0.0.1", server.PORT)
        c.request("GET", path, headers={"Host": "localhost", **headers})
        try:
            return c.getresponse().read().decode()
        finally:
            c.close()

    def test_page_and_words(self):
        german, english = self.ask("/", **{"Accept-Language": "de"}), self.ask("/", **{"Accept-Language": "fr"})
        self.assertIn('<html lang="de">', german)
        self.assertIn("GiggleScope: Anmelden", german)
        self.assertIn('<html lang="en">', english)
        self.assertIn("GiggleScope: Sign in", english)
        self.assertNotIn("[[", german + english + self.ask("/tile"))
        self.assertIn('const LOCALE = "de-DE"', self.ask("/lang.js", Cookie="a=b; gigglescope_lang=de"))
        self.assertIn("const WORDS = {};", self.ask("/lang.js", Cookie="gigglescope_lang=en", **{"Accept-Language": "de"}))

    def test_errors(self):
        self.assertIn("Nicht angemeldet", self.ask("/api/now", **{"Accept-Language": "de"}))
        self.assertIn("Not signed in", self.ask("/api/now"))

    def test_muted_messages_come_later(self):
        """Nothing leaves while messages are muted, neither an alert nor its all-clear. Both follow when it is over."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(alerts.notify, "channels", lambda: ["ntfy"]), mock.patch.object(threading.Thread, "start"), \
                mock.patch.object(alerts.modules, "on", lambda name: True), mock.patch.object(alerts.notify, "send", side_effect=lambda *x: sent.append(x[0]) or {}):
            sent, bad = [], lambda n: {n: ("bad", n, "", 0)}
            a = alerts.Alerts(None, None, None, alerts.Memory(os.path.join(d, "memory.json")))
            for now, rules, mute in ((1000, bad("a"), None), (1100, {**bad("a"), **bad("b")}, 2000), (1500, bad("b"), None), (2001, bad("b"), None)):
                if mute:
                    a.mem.d["mute"] = mute
                with mock.patch.object(a, "rules", lambda rules=rules: rules):
                    a.step(now)
                self.assertEqual(sent, ["a"] if now < 2000 else ["a", "b", "Resolved: a"])
            a.mute(2)
            self.assertAlmostEqual(a.snapshot()["muted"], alerts.time.time() + 7200, delta=5)
            a.mute(0)
            self.assertEqual(a.snapshot()["muted"], 0)

    def test_messages(self):
        """A problem and its all-clear, with a restart of GiggleScope in between."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(alerts.notify, "channels", lambda: ["Gotify"]), mock.patch.object(config, "ALERT_LANGUAGE", "de"), mock.patch.object(threading.Thread, "start"), \
                mock.patch.object(alerts.modules, "on", lambda name: True), mock.patch.object(alerts.notify, "send", side_effect=lambda *a: sent.append(a) or {}):
            sent, path = [], os.path.join(d, "memory.json")
            found = {"docker": ("bad", Text("{0} does not answer", "Docker"), Text("The list of containers may be out of date."), 0)}
            for now, rules in ((1000, found), (1015, found), (5000, {})):
                memory = alerts.Memory(path)
                a = alerts.Alerts(None, None, None, memory)
                with mock.patch.object(a, "rules", lambda rules=rules: rules):
                    a.step(now)
                memory.save()
        self.assertEqual(sent, [("Docker antwortet nicht", "Die Containerliste ist möglicherweise veraltet.", 8), ("Behoben: Docker antwortet nicht", "Dauer: 1 Minute", 3)])
