"""Database, encryption and the order of the sources of a setting."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from tests import ROOT
from store import MIGRATIONS, Store


class Database(unittest.TestCase):
    """gigglescope.db."""

    def setUp(self):
        """An empty data folder."""
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def open(self, key=""):
        """Opens the database of this test."""
        s = Store(self.dir.name, key)
        self.addCleanup(s.db.close)
        return s

    def start(self, code, **env):
        """Runs code in a fresh process with this data folder."""
        r = subprocess.run([sys.executable, "-c", code], cwd=os.path.join(ROOT, "app"), env={"PATH": os.environ["PATH"], "DATA_DIR": self.dir.name, **env}, capture_output=True, text=True)
        return r.stdout.strip() + r.stderr.strip()

    def test_credentials_are_not_readable(self):
        s = self.open()
        s.save({"GOTIFY_TOKEN": "sehr-geheim", "LIMIT_DISK": "80"}, ("GOTIFY_TOKEN",))
        self.assertEqual(s.settings(), {"GOTIFY_TOKEN": "sehr-geheim", "LIMIT_DISK": "80"})
        s.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        for n in os.listdir(self.dir.name):
            path = os.path.join(self.dir.name, n)
            with open(path, "rb") as f:
                self.assertNotIn(b"sehr-geheim", f.read(), n)
            self.assertEqual(os.stat(path).st_mode & 0o077, 0, n)

    def test_values_cannot_be_swapped(self):
        v = self.open().vault
        box = v.close("x", "setting:A")
        self.assertEqual(v.open(box, "setting:A"), "x")
        for data, use in ((box, "setting:B"), (box[:-1] + bytes([box[-1] ^ 1]), "setting:A"), (b"", "setting:A")):
            with self.assertRaises(ValueError):
                v.open(data, use)

    def test_other_key(self):
        self.open("k" * 32).save({"NTFY_TOKEN": "x", "LIMIT_DISK": "80"}, ("NTFY_TOKEN",))
        self.assertEqual(self.open("j" * 32).settings(), {"LIMIT_DISK": "80"})
        self.assertFalse(os.path.exists(os.path.join(self.dir.name, "secret.key")))

    def test_migrations(self):
        s = self.open()
        self.assertEqual(s.db.execute("PRAGMA user_version").fetchone()[0], len(MIGRATIONS))
        s.db.execute(f"PRAGMA user_version={len(MIGRATIONS) + 1}")
        s.db.commit()
        with self.assertRaises(RuntimeError):
            Store(self.dir.name)

    def test_colors_of_the_tile_are_taken_over(self):
        s = self.open()
        s.save({"TILE_COLORS": "cpu=#aabbcc"}, ())
        s.run("PRAGMA user_version=2")
        self.assertEqual(self.open().settings(), {"COLORS": "cpu=#aabbcc"})

    def test_broken_migration_changes_nothing(self):
        from unittest import mock
        import store
        self.open()
        with mock.patch.object(store, "MIGRATIONS", [*MIGRATIONS, "CREATE TABLE extra (x); CREATE TABLE accounts (y);"]), self.assertRaises(sqlite3.Error):
            Store(self.dir.name)
        self.assertIsNone(self.open().row("SELECT 1 FROM sqlite_master WHERE name = 'extra'"))

    def test_environment_before_page_before_default(self):
        self.open().save({"LIMIT_DISK": "80", "LIMIT_CPU": "nonsense", "PORT": "1", "GOTIFY_TOKEN": "db"}, ("GOTIFY_TOKEN",))
        ask = "import config; print(config.LIMIT_DISK, config.LIMIT_CPU, config.PORT, config.secret('GOTIFY_TOKEN'))"
        out = self.start(ask).splitlines()
        self.assertIn("LIMIT_CPU", out[0])
        self.assertEqual(out[-1], "80 90 8420 db")
        self.assertEqual(self.start(ask, LIMIT_DISK="70", LIMIT_CPU="60", GOTIFY_TOKEN="env"), "70 60 8420 env")

    def test_start_survives_a_choice_that_contradicts_the_environment(self):
        self.open().save({"MODULES_ON": "logs"}, ())
        out = self.start("import modules; print('logs' in modules.ENABLED)", MODULES_OFF="logs")
        self.assertTrue(out.endswith("False"), out)

    def test_services(self):
        s = self.open()
        for ident, name in (("sonarr", "Sonarr"), ("sonarr-2", "Sonarr 4K")):
            s.run("INSERT INTO services VALUES (?, 'sonarr', ?, 'http://192.0.2.10:8990', '', ?)", ident, name, s.vault.close(json.dumps({"SONARR_API_KEY": ident}), "service:" + ident))
        ask = "import services; print([(s['id'], s['url'], s['key']('SONARR_API_KEY'), s['locked']) for s in services.configured()])"
        self.assertEqual(self.start(ask), "[('sonarr', 'http://192.0.2.10:8990', 'sonarr', False), ('sonarr-2', 'http://192.0.2.10:8990', 'sonarr-2', False)]")
        self.assertIn("('sonarr', 'http://192.0.2.9', 'env', True)", self.start(ask, SONARR_URL="http://192.0.2.9", SONARR_API_KEY="env"))

    def test_command_line(self):
        run = "import sys, getpass; getpass.getpass = lambda p: 'ein langer Satz'; sys.path.insert(0, '.'); import manage; "
        self.assertIn("Done", self.start(run + "manage.main(['admin', 'demo'])"))
        self.assertIn("demo\tlocal\tadmin", self.start(run + "manage.main(['accounts'])"))
        self.assertIn("Done", self.start(run + "manage.main(['admin', 'demo'])"))
        self.open().save({"LOGIN_WAYS": "oidc"}, ())
        self.assertIn("LOGIN_WAYS", self.start(run + "manage.main(['settings'])"))
        self.assertIn("Done", self.start(run + "manage.main(['unset', 'LOGIN_WAYS'])"))
        self.assertIn("Usage", self.start(run + "manage.main([])"))
