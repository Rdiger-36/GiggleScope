"""Parts that can be switched off: the choice, the page, the addresses, the loops and the alerts."""
import os
import re
import tempfile
import threading
import types
import unittest
from unittest import mock

from tests import ROOT
import alerts
import config
import health
import modules
import security
import visits

FOUND = {"gpu", "storage", "storage.zfs", "storage.btrfs", "alerts", "logs", "visits", "visits.ssh", "visits.samba"}


def only(*names):
    """Pretends that exactly these parts are on."""
    return mock.patch.object(modules, "ENABLED", set(names))


def loops(make):
    """Names of the background loops an object starts."""
    seen = []

    def start(thread):
        """Notes the query instead of starting the thread."""
        args = thread._args
        seen.append(args[0].__name__ if args and callable(args[0]) else thread._target.__name__)
    with mock.patch.object(threading.Thread, "start", start):
        obj = make()
    return obj, set(seen)


class Choice(unittest.TestCase):
    """resolve() combines wishes with what is there."""

    def test_same_names_everywhere(self):
        self.assertEqual(set(config.MODULES), set(modules.FIND) | set(modules.SOURCES))
        with open(os.path.join(ROOT, "docs", "configuration.md")) as f:
            part = f.read().split("## Parts")[1].split("\n## ")[0]
        self.assertEqual(set(re.findall(r"^\| `([a-z0-9.]+)` \|", part, re.M)), set(config.MODULES))

    def test_found_parts_are_on_but_sensitive_ones_wait(self):
        self.assertEqual(modules.resolve([], [], FOUND), {"gpu", "storage", "storage.zfs", "storage.btrfs", "alerts"})

    def test_wishes(self):
        self.assertEqual(modules.resolve(["visits"], ["gpu", "storage.btrfs", "visits.samba"], FOUND), {"storage", "storage.zfs", "alerts", "visits", "visits.ssh"})

    def test_all_off_leaves_only_what_is_named(self):
        self.assertEqual(modules.resolve(["storage.zfs"], ["all"], FOUND), {"storage", "storage.zfs"})
        self.assertEqual(modules.resolve(["storage"], ["all"], FOUND), {"storage", "storage.zfs", "storage.btrfs"})

    def test_part_without_a_source_left_disappears(self):
        self.assertNotIn("storage", modules.resolve([], ["storage.zfs", "storage.btrfs"], FOUND))

    def test_missing_part_stays_on_if_named(self):
        self.assertLessEqual({"protection", "protection.crowdsec"}, modules.resolve(["protection.crowdsec"], [], FOUND))

    def test_fail2ban_that_was_switched_off_is_not_found(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(modules, "ROOT", root), mock.patch("host.ROOT", root):
            os.makedirs(root + os.path.dirname(config.FAIL2BAN_DB))
            open(root + config.FAIL2BAN_DB, "w").close()
            self.assertFalse(modules.SOURCES["protection.fail2ban"]())
            os.makedirs(root + "/run/fail2ban")
            self.assertTrue(modules.SOURCES["protection.fail2ban"]())

    def test_contradictions(self):
        for on, off in ((["storage"], ["storage"]), (["storage.zfs"], ["storage"])):
            with self.assertRaises(ValueError):
                modules.resolve(on, off, FOUND)

    def test_unknown_names_are_refused(self):
        problems = config.load({"MODULES_ON": "zsf", "MODULES_OFF": "gpu,all"})[1]
        self.assertEqual([p.split(":")[0] for p in problems], ["MODULES_ON", "MODULES_OFF"])
        with self.assertRaises(KeyError):
            modules.on("zsf")


class Loops(unittest.TestCase):
    """What is off is not queried."""

    def test_health(self):
        make = lambda: health.Health(None, None, None)
        with only():
            self.assertEqual(loops(make)[1], {"_containers", "_units", "_events"})
        with only("storage", "storage.zfs", "storage.btrfs", "backups", "websites"):
            self.assertEqual(loops(make)[1], {"_containers", "_units", "_events", "_zfs", "_btrfs", "_backup", "_sites"})
        with only("visits"):
            self.assertIn("_known", loops(make)[1])

    def test_security(self):
        with only("updates", "updates.apt", "protection", "protection.fail2ban"):
            names = []
            with mock.patch.object(threading.Thread, "start", lambda t: names.append(t._args[0])):
                security.Security(None, None)
            self.assertEqual(names, ["fail2ban", "updates"])

    def test_visits_only_tidy_up_while_off(self):
        col = types.SimpleNamespace(users={}, containers={}, prefixes=[], snap={})
        with tempfile.TemporaryDirectory() as tmp:
            make = lambda: visits.Visits(os.path.join(tmp, "v.db"), col, None, None)
            for names, want in (((), {"_tidy"}), (("visits", "visits.ssh", "visits.direct"), {"_tidy", "_ssh", "_direct", "_people"})):
                with only(*names):
                    obj, seen = loops(make)
                obj.db.close()
                self.assertEqual(seen, want)


class Warnings(unittest.TestCase):
    """Switching a part off must not look like a repair."""

    def test_no_all_clear_for_a_part_that_is_off(self):
        memory = types.SimpleNamespace(d={"alerts": {"pool:tank": {"sent": True}, "pool:btrfs:1": {"sent": True}, "attack:fail2ban": {"sent": True}, "loop:web": {"sent": True}}}, dirty=False)
        with only("alerts", "protection.fail2ban"):
            loops(lambda: alerts.Alerts(None, None, None, memory))
        self.assertEqual(set(memory.d["alerts"]), {"loop:web", "attack:fail2ban"})

    def test_every_rule_with_a_source_that_can_be_off_is_known(self):
        with open(os.path.join(ROOT, "app", "alerts.py")) as f:
            keys = set(re.findall(r'out\[f?"(!?\w+)', f.read()))
        always = {"blind", "fs", "unit", "loop", "down", "health", "!oom", "docker", "load"}
        with only("alerts"):
            self.assertEqual({k for k in keys if not alerts.gone(k + ":")} - always, set())
            self.assertFalse(any(alerts.gone(k + ":") for k in always))
