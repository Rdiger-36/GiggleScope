"""The latest lines of a container or system service with credentials hidden."""
import json
import re
import subprocess
import urllib.parse
import urllib.request

from collector import DOCKER, mask
from host import journal

ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07|[@-_])|[\x00-\x08\x0b-\x1f\x7f]")
NAME = re.compile(r"(?i)key|token|pass|secret|auth|cred|salt|cookie|webhook|dsn|private|_url$|_uri$")
EXTRA = [
    (re.compile(r"(?i)\b(bearer|basic)\s+[\w.+/=~-]{8,}"), r"\1 ***"),
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]+(?:\.[\w-]*)?"), "***"),                       # JWT
    (re.compile(r"(?i)((?:[?&]|\b)(?:sig|signature|code|sid|session(?:_?id)?|state|nonce|cookie|key|pwd|pin)=)[^\s&\"']+"), r"\1***"),
    (re.compile(r"(?i)(\"[\w-]*(?:key|token|pass|secret|auth|cookie)[\w-]*\"\s*:\s*\")[^\"]+"), r"\1***"),
    (re.compile(r"(?i)(\b(?:set-)?cookie:\s*).+"), r"\1***"),
    (re.compile(r"\b(?:gh[pousr]_|sk-|xox[abp]-|mu_|glpat-)[\w-]{10,}"), "***"),
    (re.compile(r"(?<![\w/:.-])(?=[A-Za-z0-9+_-]*\d)(?=[A-Za-z0-9+_-]*[A-Za-z])[A-Za-z0-9+_-]{32,}={0,2}(?![\w/-])"), "***"),  # long random strings
]


def hide(text, known=()):
    """Hides known values and everything that looks like a credential."""
    # First the real values from the container's environment, then the patterns
    for v in known:
        text = text.replace(v, "***")
    text = mask(text)
    for rx, to in EXTRA:
        text = rx.sub(to, text)
    return text


def clean(s, size):
    """Text from an attacker: readable, without control and direction characters, credentials hidden."""
    s = "".join(c if c.isprintable() else " " for c in urllib.parse.unquote(s, errors="replace"))
    s = hide(s)
    return s if len(s) <= size else s[:size] + " …"


def values(env):
    """Values that look like credentials, plus passwords inside addresses."""
    res = set()
    for e in env or []:
        k, _, v = e.partition("=")
        if NAME.search(k):
            if "://" in v:
                try:
                    p = urllib.parse.urlsplit(v).password
                except ValueError:
                    p = None
                res |= {p, urllib.parse.unquote(p)} if p else set()
            else:
                res.add(v)
    return sorted((v for v in res if len(v) >= 6 and v.lower() not in ("false", "enabled", "disabled")), key=len, reverse=True)


def demux(raw):
    """Docker packs output and error output into blocks with an 8 byte header."""
    out, i = [], 0
    while i + 8 <= len(raw):
        n = int.from_bytes(raw[i + 4:i + 8], "big")
        out.append(raw[i + 8:i + 8 + n])
        i += 8 + n
    return b"".join(out)


def container(cid, n):
    """(text, credentials to hide) of a container."""
    with urllib.request.urlopen(f"{DOCKER}/containers/{cid}/json", timeout=10) as r:
        cfg = json.load(r)["Config"]
    with urllib.request.urlopen(f"{DOCKER}/containers/{cid}/logs?stdout=1&stderr=1&timestamps=1&tail={n}", timeout=15) as r:
        raw = r.read(4_000_000)
    text = (raw if cfg.get("Tty") else demux(raw)).decode(errors="replace")
    return text, values(cfg.get("Env"))


def unit(name, n):
    """(text, credentials to hide) of a system service."""
    r = subprocess.run(["journalctl", "-D", journal(), "-u", name, "-n", str(n), "-o", "short-iso", "--no-hostname", "--no-pager", "-q"],
                       capture_output=True, text=True, timeout=20, errors="replace")
    return r.stdout, []


def fetch(kind, ident, n=200):
    """The latest lines as [time, text]."""
    text, known = container(ident, n) if kind == "container" else unit(ident, n)
    rows = []
    for line in text.splitlines():
        t, _, msg = line.partition(" ")
        rows.append([t[:19] + ("Z" if kind == "container" else t[19:]), hide(ANSI.sub("", msg), known)[:1500]])
    return rows
