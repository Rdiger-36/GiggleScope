"""Known vulnerabilities behind pending security updates. Only what the updates themselves name, no scan.

apt: the changelogs of the pending packages, from the server of the distribution. It learns no more than from the update.
report: scripts/updates-report.sh already writes the numbers, nothing is asked.
Which of them are being exploited says the catalog of CISA, downloaded as a whole, so nobody learns what is installed.
"""
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request

import config

KNOWN = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NUMBER = re.compile(r"CVE-\d{4}-\d{4,7}")
MOST = 60   # changelogs in one pass
cache = {}   # address of a changelog and installed version: numbers
known = {"t": 0.0, "ids": set()}


def fetch(url, limit):
    """The beginning of a file, only through HTTPS."""
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("only https is allowed")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "GiggleScope"}), timeout=15) as r:
        return r.read(limit).decode(errors="replace")


def newer(a, b):
    """Is version a newer than b, in the order of Debian?"""
    return subprocess.run(["dpkg", "--compare-versions", a, "gt", b], timeout=10, env=config.child_env()).returncode == 0


def fixed(changelog, old, later=newer):
    """The numbers in all entries of a changelog that are newer than the installed version, in order of appearance."""
    out = {}
    for entry in re.split(r"(?m)^(?=\S+ \([^)\s]+\) )", changelog):
        if m := re.match(r"\S+ \(([^)\s]+)\) ", entry):
            # A package may carry an epoch that its source does not have, such as 1:2.39 from util-linux 2.39
            if not later(m[1], old if ":" in m[1] else old.split(":")[-1]):
                break
            out.update(dict.fromkeys(NUMBER.findall(entry)))
    return list(out)


def places(options, packages):
    """{package: address of its changelog}. apt knows them from the package lists and asks nobody."""
    out = {}
    for p in packages:
        r = subprocess.run(["apt-get", *options, "-o", "APT::Sandbox::User=root", "changelog", "--print-uris", f"{p['name']}={p['new']}"], capture_output=True, text=True, timeout=30, env=config.child_env(LC_ALL="C"))
        if m := re.search(r"^'(https?://[^']+)'", r.stdout, re.M):
            out[p["name"]] = re.sub(r"^http:", "https:", m[1])
    return out


def exploited():
    """The numbers of vulnerabilities that are being exploited. Fetched once a day, an old list is better than none."""
    if time.time() - known["t"] > 86400:
        try:
            found = {v["cveID"] for v in json.loads(fetch(KNOWN, 20_000_000))["vulnerabilities"]}
            known.update(t=time.time(), ids=found)
        except (OSError, ValueError, KeyError) as e:
            print(f"Security (exploited vulnerabilities): {type(e).__name__}", flush=True)
            known["t"] = time.time() - 82800   # again in an hour
    return known["ids"]


def add(packages, options=None):
    """Adds the numbers to pending security updates. options are those of apt, without them the report has named them."""
    if config.CVE_LOOKUP != "on":
        return
    packages = [p for p in packages if p["sec"]]
    if options:
        same = lambda p: (p["name"], p["old"], p["new"])
        for p in packages:
            p["cves"] = cache.get(same(p), [])
        # Many packages come from one source and share its changelog
        asked, read = places(options, [p for p in packages if p["old"] and same(p) not in cache][:MOST]), {}
        for p in packages:
            if url := asked.get(p["name"]):
                try:
                    if url not in read:
                        read[url] = None   # stays if it is not published yet, the next pass tries again
                        read[url] = fetch(url, 400_000)
                    if read[url] is not None:
                        p["cves"] = cache[same(p)] = fixed(read[url], p["old"])
                except (OSError, ValueError):
                    pass
    if any(p["cves"] for p in packages):
        bad = exploited()
        for p in packages:
            p["exploited"] = [n for n in p["cves"] if n in bad]
