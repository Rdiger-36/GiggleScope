"""Pure functions: masking, addresses, schedules, ZFS, Samba and services."""
import os
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import collector
import config
import health
import logs
import services
import smb
import storage
import tasks
import updates
import visits


class Masking(unittest.TestCase):
    """Credentials disappear from command lines and logs."""

    def test_command_line(self):
        for cmd in ("tool --api-key=abc123", "tool --password abc123", "curl https://user:abc123@example.com", "mysql -pabc123"):
            self.assertNotIn("abc123", collector.mask(cmd), cmd)

    def test_harmless_options_stay(self):
        self.assertIn("-pix_fmt", collector.mask("ffmpeg -pix_fmt yuv420p"))

    def test_log_lines(self):
        self.assertNotIn("abcdefgh12", logs.hide("Authorization: Bearer abcdefgh12"))
        self.assertNotIn("hunter22", logs.hide("login with hunter22", ["hunter22"]))

    def test_values_from_the_environment(self):
        self.assertEqual(sorted(logs.values(["DB_PASSWORD=secret-one", "DSN=postgres://u:secret-two@db/x", "MODE=production"])), ["secret-one", "secret-two"])


class Addresses(unittest.TestCase):
    """Where an address belongs."""

    def test_scope(self):
        with mock.patch.object(collector, "HOST_IPS", {"192.0.2.10"}):
            ip = collector.ipaddress.ip_address
            self.assertEqual([collector.scope_of(ip(x)) for x in ("192.0.2.10", "172.17.0.2", "10.1.2.3", "8.8.8.8")], ["internal", "internal", "LAN", "Internet"])

    def test_terminal_without_network_matches_nothing(self):
        self.assertFalse(visits.from_terminal("203.0.113.5"))

    def test_terminal_network(self):
        with mock.patch.object(config, "TERMINAL_NET", config.networks("172.30.242.0/24")):
            self.assertTrue(visits.from_terminal("172.30.242.2"))
            self.assertFalse(visits.from_terminal("172.30.24.2"))
            self.assertFalse(visits.from_terminal("internal"))


class Schedules(unittest.TestCase):
    """Cron expressions."""

    def test_words(self):
        self.assertEqual(tasks.describe("*/15 * * * *"), "every 15 minutes")
        self.assertEqual(tasks.describe("30 5 * * *"), "daily 05:30")
        self.assertEqual(tasks.describe("0 3 * * 0"), "Sundays 03:00")

    def test_next_run(self):
        now = tasks.dt.datetime(2026, 1, 1, 12, 0).timestamp()
        self.assertEqual(tasks.next_run("0 12 * * *", now), tasks.dt.datetime(2026, 1, 2, 12, 0).timestamp())
        self.assertIsNone(tasks.next_run("0 0 31 2 *", now))


class Health(unittest.TestCase):
    """State of pools and list of websites."""

    def test_pool(self):
        p = storage.parse_pool("  pool: demo\n state: DEGRADED\n  scan: scrub repaired 0B in 01:00:00 with 0 errors on Sun Jan  4 01:24:01 2026\nconfig:\n\n"
                              "\tNAME  STATE READ WRITE CKSUM\n\tdemo  DEGRADED 0 0 0\n\t  disk1  FAULTED 3 0 1\n\nerrors: No known data errors\n")
        self.assertEqual((p["name"], p["state"], p["data_errors"], p["scrub"]["errors"]), ("demo", "DEGRADED", "", 0))
        self.assertEqual(p["devs"][1]["err"], [3, 0, 1])

    def test_sites_without_proxy(self):
        with mock.patch.object(config, "SITES", ["b.example.com", "a.example.com"]):
            self.assertEqual(health.Health._site_names(None), ["a.example.com", "b.example.com"])


class Security(unittest.TestCase):
    """Updates and text from attackers."""

    def test_updates(self):
        up = updates.parse_updates("Inst demo [1.0] (1.1 Ubuntu:24.04/noble-security [amd64])\nInst other (2.0 Ubuntu:24.04/noble [amd64])\n")
        self.assertEqual([(p["name"], p["sec"]) for p in up], [("demo", True), ("other", False)])

    def test_attacker_text(self):
        self.assertEqual(logs.clean("/a%0Ab\u202e", 50), "/a b ")


class Samba(unittest.TestCase):
    """Shares from smb.conf."""

    def test_shares(self):
        conf = "[global]\npath = /no\n[Media]\n  path = /srv/media/\n  force user = demo\n"
        self.assertEqual(smb.shares(conf), {"Media": ("/srv/media", "demo")})

    def test_time_machine_counts_as_a_whole(self):
        self.assertEqual(smb.place("mac.sparsebundle/bands/1a", False), ("mac.sparsebundle", True))


class Services(unittest.TestCase):
    """Services appear once they have an address."""

    def test_none_by_default(self):
        with mock.patch.dict(os.environ, clear=True):
            self.assertEqual(services.configured(), [])

    def test_address_and_container(self):
        with mock.patch.dict(os.environ, {"SONARR_URL": "http://192.0.2.10:8989/", "SONARR_CONTAINER": "sonarr-tv"}, clear=True):
            self.assertEqual([(s["id"], s["name"], s["container"], s["url"]) for s in services.configured()], [("sonarr", "Sonarr", "sonarr-tv", "http://192.0.2.10:8989")])

    def test_page_without_services(self):
        col = type("C", (), {"containers": {}, "last_view": 0})()
        with mock.patch.dict(os.environ, clear=True):
            self.assertEqual(services.Services(col).snapshot(), {"services": [], "streams": [], "downloads": [], "jobs": []})
