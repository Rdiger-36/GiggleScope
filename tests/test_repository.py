"""Nothing from a real installation may end up in the repository."""
import ipaddress
import os
import re
import subprocess
import unittest

from tests import ROOT

# Address ranges that would point to somebody's home. Defaults and tests use a few general ones.
PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "192.168.0.0/16")]
ALLOWED = {"10.0.0.0", "192.168.0.0", "10.0.0.1", "10.1.2.3"}


class Repository(unittest.TestCase):
    """Checks every file Git would take."""

    def files(self):
        """Path and text of all files that are tracked or could be added."""
        out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        for name in out.splitlines():
            path = os.path.join(ROOT, name)
            if os.path.isfile(path) and not name.endswith(".png"):
                with open(path, encoding="utf-8") as f:
                    yield name, f.read()

    def test_no_private_addresses(self):
        for name, text in self.files():
            for ip in set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])", text)) - ALLOWED:
                try:
                    a = ipaddress.ip_address(ip)
                except ValueError:
                    continue
                self.assertFalse(any(a in n for n in PRIVATE), f"{name}: {ip}")

    def test_no_secrets_are_tracked(self):
        for name, text in self.files():
            self.assertFalse(re.search(r"(^|/)\.env$|(^|/)terminal/key/|\.db$", name), name)
            self.assertNotRegex(text, r"-----BEGIN [A-Z ]*PRIVATE KEY", name)
