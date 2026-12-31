"""Settings: defaults, parsing, errors, secrets and documentation."""
import os
import re
import unittest
from unittest import mock

from tests import ROOT
import config


class Load(unittest.TestCase):
    """load() turns the environment into checked values."""

    def test_defaults_are_valid_and_closed(self):
        values, problems = config.load({})
        self.assertEqual(problems, [])
        self.assertEqual(values["BIND"], "127.0.0.1")
        self.assertEqual(values["PROXY_CONTAINER"], "")

    def test_empty_counts_as_not_set(self):
        self.assertEqual(config.load({"PORT": " "})[0]["PORT"], 8420)

    def test_lists_and_pairs(self):
        v, _ = config.load({"NICS": "eth0, eth1,", "MOUNTS": "System=/,Data=/mnt/data", "PORT_NAMES": "22=SSH,8080=Admin", "TERMINAL_NET": "172.30.242.0/24"})
        self.assertEqual(v["NICS"], ["eth0", "eth1"])
        self.assertEqual(v["MOUNTS"], [["System", "/"], ["Data", "/mnt/data"]])
        self.assertEqual(v["PORT_NAMES"], {22: "SSH", 8080: "Admin"})
        self.assertEqual(str(v["TERMINAL_NET"][0]), "172.30.242.0/24")

    def test_every_mistake_is_named(self):
        bad = {"PORT": "70000", "HISTORY_DAYS": "0", "MOUNTS": "/", "DOCKER_NETS": "10.0.0.1/8", "GOTIFY_URL": "gotify", "HOST_IPS": "x"}
        _, problems = config.load(bad)
        self.assertEqual({p.split(":")[0] for p in problems}, set(bad))


class Secrets(unittest.TestCase):
    """Credentials stay out of values and child processes."""

    def test_unknown_names_are_refused(self):
        with self.assertRaises(KeyError):
            config.secret("PATH")

    def test_not_part_of_the_settings(self):
        self.assertFalse(set(config.SECRETS) & set(config.SETTINGS))

    def test_child_processes_get_none(self):
        with mock.patch.dict(os.environ, {"SONARR_API_KEY": "not-for-children"}):
            env = config.child_env(LC_ALL="C")
        self.assertNotIn("SONARR_API_KEY", env)
        self.assertEqual(env["LC_ALL"], "C")


class Documentation(unittest.TestCase):
    """docs/configuration.md and the code have to agree."""

    def test_settings_are_documented_with_their_default(self):
        with open(os.path.join(ROOT, "docs", "configuration.md")) as f:
            rows = dict(re.findall(r"^\| `([A-Z][A-Z0-9_]*)` \| (.+?) \|", f.read(), re.M))
        self.assertEqual(set(rows) - set(config.SECRETS), set(config.SETTINGS))
        for name, (_, default) in config.SETTINGS.items():
            if default:
                self.assertEqual(rows[name], f"`{default}`", name)

    def test_example_uses_known_names(self):
        import services
        known = {*config.SETTINGS, *config.SECRETS, "COMPOSE_FILE", "DOCKER_SOCKET", "GIGGLESCOPE_VERSION", "TERMINAL_PORT", "TERMINAL_USER", "TZ"} | {f"{s[0].upper()}_URL" for s in services.kinds()}
        with open(os.path.join(ROOT, "docker", ".env.example")) as f:
            names = set(re.findall(r"^#?([A-Z][A-Z0-9_]*)=", f.read(), re.M))
        self.assertEqual(names - known, set())
