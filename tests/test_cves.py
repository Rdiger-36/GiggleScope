"""Vulnerabilities behind pending updates, without asking anybody."""
import json
import types
import unittest
from unittest import mock

from tests import ROOT  # noqa: F401  sets the import path
import alerts
import config
import cves
import updates

LOG = """demo (2.0-3) noble-security; urgency=medium

  * SECURITY UPDATE: overflow
    - CVE-2026-1111
    - CVE-2026-2222, CVE-2026-1111

 -- Somebody <a@example.com>  Mon, 01 Jun 2026 10:00:00 +0000

demo (2.0-2) noble-security; urgency=medium

  * CVE-2026-3333

demo (2.0-1) noble; urgency=medium

  * CVE-2020-9999
"""


def later(a, b):
    """Stands in for dpkg, enough for these versions. An epoch counts more than everything else."""
    split = lambda v: (int(v.split(":")[0]) if ":" in v else 0, v.split(":")[-1])
    return split(a) > split(b)


class Vulnerabilities(unittest.TestCase):
    """Reading changelogs and marking what is being exploited."""

    def setUp(self):
        """Starts without anything remembered."""
        cves.cache.clear()
        cves.known.update(t=0.0, ids=set())

    def test_only_what_is_new(self):
        self.assertEqual(cves.fixed(LOG, "2.0-1", later), ["CVE-2026-1111", "CVE-2026-2222", "CVE-2026-3333"])
        self.assertEqual(cves.fixed(LOG, "1:2.0-2", later), ["CVE-2026-1111", "CVE-2026-2222"])
        self.assertEqual((cves.fixed(LOG, "2.0-3", later), cves.fixed("<html>", "1", later)), ([], []))

    def test_only_https(self):
        for url in ("http://example.com/x", "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                cves.fetch(url, 10)

    def test_lookup(self):
        pack = lambda name, sec=True: {"name": name, "old": "2.0-1", "new": "2.0-3", "sec": sec, "cves": [], "exploited": []}
        asked = []

        def fetch(url, limit):
            """Answers like the servers."""
            asked.append(url)
            if "gone" in url:
                raise OSError
            return json.dumps({"vulnerabilities": [{"cveID": "CVE-2026-2222"}]}) if url == cves.KNOWN else LOG
        found = lambda options, ps: {p["name"]: "https://example.com/" + ("gone" if "gone" in p["name"] else "log") for p in ps}
        with mock.patch.object(cves, "fetch", fetch), mock.patch.object(cves, "places", found), mock.patch.object(cves, "newer", later), mock.patch.object(cves.fixed, "__defaults__", (later,)):
            ps = [pack("a"), pack("b"), pack("gone1"), pack("gone2"), pack("c", False)]
            cves.add(ps, ["-x"])
            self.assertEqual((asked, ps[0]["cves"]), ([], []))   # off by default
            with mock.patch.object(config, "CVE_LOOKUP", "on"):
                cves.add(ps, ["-x"])
                self.assertEqual(asked, ["https://example.com/log", "https://example.com/gone", cves.KNOWN])
                self.assertEqual((ps[1]["cves"], ps[1]["exploited"], ps[2]["cves"], ps[4]["cves"]), (["CVE-2026-1111", "CVE-2026-2222", "CVE-2026-3333"], ["CVE-2026-2222"], [], []))
                cves.add(ps, ["-x"])
                self.assertEqual(asked[3:], ["https://example.com/gone"])   # the rest is remembered

    def test_report(self):
        r = updates.parse_report("# security yes\na\t1\t2\t1\tCVE-2026-1,CVE-2026-12345\nb\t1\t2\t0\t\nc\t1\t2\t1\n")["list"]
        self.assertEqual([(p["name"], p["cves"]) for p in r], [("a", ["CVE-2026-12345"]), ("c", []), ("b", [])])

    def test_alert_survives_a_restart(self):
        """The list of updates is there before the numbers. A known alert has to wait for them."""
        a = alerts.Alerts.__new__(alerts.Alerts)
        a.mem = types.SimpleNamespace(d={"alerts": {"updates:exploited": {"sev": "bad", "title": "known", "text": "x"}}})
        row = {"name": "a", "sec": True, "since": None, "exploited": []}
        with mock.patch.object(config, "CVE_LOOKUP", "on"):
            for up, want in ((None, "known"), ({"list": [row]}, "known"), ({"list": [row], "looked": True}, None), ({"list": [{**row, "exploited": ["CVE-2026-2222"]}], "looked": True}, "Vulnerability is being exploited, an update is ready")):
                a.sec = types.SimpleNamespace(errors={}, guards={}, up=up and {**up, "checked": 0, "reboot": None}, certs=lambda: [])
                self.assertEqual(a.security(1.0).get("updates:exploited", (0, None))[1], want)
