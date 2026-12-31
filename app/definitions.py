"""Services described in a YAML file instead of code. docs/services.md explains the format for users.

A file can only read: GET requests below the address somebody entered, no code, no address of its own. Credentials are
named in the file, their values come from the settings page or the environment. A faulty file never stops GiggleScope,
it is named on the settings page.
"""
import datetime as dt
import os
import re
import time
import urllib.parse

import config
import texts
from texts import Number, Text

BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "programs")
EXAMPLES = os.path.join(os.path.dirname(BUNDLED), "examples")
FIELD = re.compile(r"\{([^{}]*)\}")
PATH = re.compile(r"[\w$@-]+(\.([\w$@-]+|\*))*")
CONDITION = re.compile(r"(.+?)\s*(==|!=|<=|>=|<|>| starts )\s*(.+)")
LISTS = {"sum": lambda v: sum(number(x) or 0 for x in v), "count": len, "max": lambda v: max((n for x in v if (n := number(x)) is not None), default=None),
         "min": lambda v: min((n for x in v if (n := number(x)) is not None), default=None), "first": lambda v: v[0] if v else None}
KEYS = {"name": str, "container": str, "every": int, "secrets": (dict, list), "login": list, "headers": dict, "requests": dict, "texts": dict, "values": list, "lists": list}
LIST_KEYS = {"from": str, "where": (str, list), "title": str, "text": str, "right": str, "percent": (str, dict), "bad": (str, list), "warn": (str, list), "bad_text": str, "key": str, "sort": str, "limit": int,
             "overview": str, "host": str, "speed": str}
MOST = 50   # entries of one list
LONGEST = 65536   # characters of a description


BAD_NAME = Text("The file name may only contain lowercase letters, digits and underscores")


class Faulty(ValueError):
    """A mistake in a file, in words for the settings page. Never contains a value a service sent."""


# ---------- Values ----------
def number(v):
    """A number, None if it is none."""
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def moment(v):
    """Seconds since 1970 from such a number, from milliseconds or from an ISO date."""
    n = number(v)
    if n is not None:
        return n / 1000 if n > 1e11 else n or None
    try:
        return dt.datetime.fromisoformat(str(v)).timestamp()
    except ValueError:
        return None


def find(node, parts):
    """The value at a path. A star stands for every entry of a list or object and gives a list."""
    for i, p in enumerate(parts):
        if p == "*":
            rows = list(node.values()) if isinstance(node, dict) else node if isinstance(node, list) else []
            found = [find(r, parts[i + 1:]) for r in rows]
            return [x for f in found for x in f] if "*" in parts[i + 1:] else [f for f in found if f is not None]
        if isinstance(node, dict):
            node = node.get(p)
        elif isinstance(node, list) and p.isdigit() and int(p) < len(node):
            node = node[int(p)]
        else:
            return None
    return node


def words(v):
    """A value as text."""
    if v is None or isinstance(v, (dict, list)):
        return ""
    if isinstance(v, bool):
        return Text("yes") if v else Text("no")
    if isinstance(v, float):
        return f"{v:.0f}" if v == int(v) else Number(v)
    return v if isinstance(v, texts.Word) else str(v)[:300]


def size(b):
    """Bytes in words."""
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(b) < 1000 or u == "TB":
            return Number(b, 0 if b >= 100 or u == "B" else 1, u)
        b /= 1000


def short(source):
    """The text of an expression, refused if nobody would write it that long."""
    if len(str(source)) > 500:
        raise Faulty(Text("A text is longer than 500 characters"))
    return str(source)


class Expression:
    """Paths and formats, for example: speed or rate|/1000|1"""

    def __init__(self, source):
        """Reads the expression and names what is wrong with it."""
        self.source = source
        short(source)
        first, *self.formats = [p.strip() for p in str(source).split("|")]
        self.paths = [p.strip() for p in first.split(" or ")]
        for p in self.paths:
            if not PATH.fullmatch(p):
                raise Faulty(Text("“{0}” is not a valid path", p))
        self.paths = [p.split(".") for p in self.paths]
        for f in self.formats:
            if not (f in LISTS or f in ("bytes", "bits", "date", "days", "rate", "text", "raw") or re.fullmatch(r"\d|[*/+-] ?\d+(\.\d+)?|else .+", f)) or re.fullmatch(r"/ ?0+(\.0+)?", f):
                raise Faulty(Text("There is no format “{0}”", f))

    def value(self, scope, run):
        """The value for one entry. run keeps texts and counters."""
        v = next((x for x in (find(scope, p) for p in self.paths) if x not in (None, "", [], {})), None)
        if v is None and len(self.paths) == 1:
            v = find(scope, self.paths[0])   # keeps an empty list, whose count is 0
        for f in self.formats:
            if f.startswith("else "):
                v = Text(f[5:]) if v in (None, "") else v
            elif f in LISTS:
                v = LISTS[f](list(v.values()) if isinstance(v, dict) else v if isinstance(v, list) else [] if v is None else [v])
            elif f == "text":
                v = run.texts.get(words(v), v)
            elif f == "raw":
                v = str(v).lower() if isinstance(v, bool) else v
            elif f == "date":
                v = texts.Day(m) if (m := moment(v)) else None
            elif f == "days":
                v = (m - time.time()) / 86400 if (m := moment(v)) else None
            elif (n := number(v)) is None:
                v = None
            elif f == "rate":
                v = run.rate(self.source, n)
            elif f == "bytes":
                v = size(n)
            elif f == "bits":
                v = Number(n * 8 / 1e6, 1, "Mbit/s")
            elif f.isdigit():
                v = Number(n, int(f))
            else:
                x = float(f[1:])
                v = n * x if f[0] == "*" else n / x if f[0] == "/" else n + x if f[0] == "+" else n - x
        return v


class Template:
    """Text with expressions in braces. Parts between middle dots disappear if nothing is left of them."""

    def __init__(self, source):
        """Reads the text."""
        short(source)
        self.parts = [self.part(part) for part in str(source).split(" · ")]

    @staticmethod
    def part(source):
        """(words with numbered places, expressions). The words are what a language file translates: "{0} left"."""
        pieces = FIELD.split(source)
        return "".join(f"{{{i // 2}}}" if i % 2 else p for i, p in enumerate(pieces)).strip(), [Expression(p) for p in pieces[1::2]]

    def text(self, scope, run):
        """The text for one entry."""
        out = []
        for key, expressions in self.parts:
            values = [words(e.value(scope, run)) for e in expressions]
            if key == "{0}":
                out.append(values[0])
            elif not values or any(values):
                out.append(Text(key, *values))
        return texts.join(" · ", [o for o in out if o])


class Condition:
    """One or several conditions. Of a list one has to hold, parts joined with "and" all have to."""

    def __init__(self, source):
        """Reads the conditions."""
        self.any = []
        for s in source if isinstance(source, list) else [source]:
            row = []
            for part in short(s).split(" and "):
                m = CONDITION.fullmatch(part.strip())
                row.append((Expression(m[1]), m[2].strip(), m[3].strip("\"'")) if m else (Expression(part.strip()), "", ""))
            self.any.append(row)

    def holds(self, scope, run):
        """Does it apply to this entry? A comparison with a missing value never does."""
        return any(all(self.one(e.value(scope, run), op, want) for e, op, want in row) for row in self.any)

    @staticmethod
    def one(v, op, want):
        """A single comparison, as numbers where both are."""
        if not op:
            return bool(v)
        if v is None:
            return False
        if op == "starts":
            return str(v).startswith(want)
        a, b = number(v), number(want)
        if a is None or b is None:
            if op not in ("==", "!="):
                return False
            a, b = str(v).lower() if isinstance(v, bool) else str(v), want
        return {"==": a == b, "!=": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


# ---------- Files ----------
def check(d, keys, where):
    """Refuses unknown names and wrong kinds of values, so that a typo does not go unnoticed."""
    if not isinstance(d, dict):
        raise Faulty(Text("{0}: entries of the form “name: value” are missing here", where))
    for k, v in d.items():
        if k not in keys:
            raise Faulty(Text("{0}: “{1}” is unknown", where, k))
        if not isinstance(v, keys[k]) or isinstance(v, bool):
            raise Faulty(Text("{0}: “{1}” has the wrong form", where, k))
        if k in ("login", "headers", "texts", "secrets", "where", "bad", "warn") and not isinstance(v, str) and any(isinstance(x, (dict, list, tuple)) for x in (v.values() if isinstance(v, dict) else v)):
            raise Faulty(Text("{0}: “{1}” may only contain plain values", where, k))


class Run:
    """What one query needs besides the answer: the translations and the counters of the last query."""

    def __init__(self, texts, before):
        """Keeps the former counters to compare with."""
        self.texts, self.before, self.now, self.key = texts, before, {}, ""
        self.downloads, self.live = [], []   # for the overview

    def rate(self, source, n):
        """How much a counter grew per second since the last query, 0 at first."""
        key, now = (self.key, source), time.time()
        self.now[key] = (now, n)
        t, old = self.before.get(key, (now, n))
        return max(0, n - old) / (now - t) if now > t else 0


class Definition:
    """One file, checked."""

    def __init__(self, ident, d, get, reachable):
        """Reads a file. get fetches JSON, reachable is the check for services without requests."""
        check(d, KEYS, Text("File"))
        self.id, self.get, self.reachable = ident, get, reachable
        self.name = str(d.get("name") or "").strip()[:60]
        if not self.name:
            raise Faulty(Text("File: “name” is missing"))
        self.container, self.every = d.get("container", ident), d.get("every", 30)
        if not 2 <= self.every <= 86400:
            raise Faulty(Text("File: “every” has to be between 2 and 86400 seconds"))
        secrets = d.get("secrets", {})
        secrets = secrets if isinstance(secrets, dict) else {s: "" for s in secrets}
        if len(secrets) > 5 or any(not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", str(s)) for s in secrets):
            raise Faulty(Text("secrets: at most five names of lowercase letters, digits and underscores"))
        self.secrets = {s: f"{ident}_{s}".upper() for s in secrets}
        self.labels = {self.secrets[s]: Text(str(t or s)) for s, t in secrets.items()}
        self.login = d.get("login")
        if self.login and (len(self.login) != 2 or any(s not in secrets for s in self.login)):
            raise Faulty(Text("login: expects two names from “secrets”, user and password"))
        self.headers = {str(k): str(v) for k, v in d.get("headers", {}).items()}
        self.requests = d.get("requests", {})
        for k, v in self.headers.items():
            if not re.fullmatch(r"[A-Za-z0-9-]+", k) or not v.isprintable():
                raise Faulty(Text("headers: “{0}” is not allowed", k))
        for k, v in self.requests.items():
            if not re.fullmatch(r"\w+", str(k)) or not isinstance(v, str) or not re.fullmatch(r"/(?!/)[^\s\\#]*", v) or "/../" in v + "/":
                raise Faulty(Text("requests: “{0}” needs a path that begins with /", k))
        if len(self.requests) > 8:
            raise Faulty(Text("requests: at most eight queries"))
        for text in (*self.headers.values(), *self.requests.values()):
            for name in FIELD.findall(text):
                if name not in self.secrets:
                    raise Faulty(Text("“{0}” is not listed below “secrets”", "{" + name + "}"))
        self.texts = {words(k): Text(words(v)) for k, v in d.get("texts", {}).items()}
        self.values = [self._value(v, Text("values, entry {0}", n)) for n, v in enumerate(d.get("values", []), 1)]
        self.lists = [self._list(v, Text("lists, entry {0}", n)) for n, v in enumerate(d.get("lists", []), 1)]
        if (self.values or self.lists) and not self.requests:
            raise Faulty(Text("File: “requests” is missing"))
        self.before = {}

    @staticmethod
    def _read(where, kind, source):
        """An expression, text or condition, with its place in the error."""
        try:
            return kind(source)
        except Faulty as e:
            raise Faulty(texts.join(": ", (where, texts.reason(e)))) from None

    def _root(self, where, e):
        """Outside of a list every path begins with the name of a request."""
        for p in e.paths:
            if p[0] not in self.requests:
                raise Faulty(Text("{0}: “{1}” is not listed below “requests”", where, p[0]))

    def _value(self, v, where):
        """A key figure: a text, the number of matching entries or the number of marked ones."""
        check(v, {"name": str, "value": (str, int, float), "count": str, "where": (str, list), "of": str, "marked": str}, where)
        if not v.get("name") or sum(k in v for k in ("value", "count", "marked")) != 1:
            raise Faulty(Text("{0}: needs “name” and one of “value”, “count” and “marked”", where))
        if "value" in v:
            t = self._read(where, Template, v["value"])
            for e in (e for _, expressions in t.parts for e in expressions):
                self._root(where, e)
            return v["name"], "value", t, None, None
        if "marked" in v:
            if v["marked"] not in ("bad", "warn", "all"):
                raise Faulty(Text("{0}: “marked” knows bad, warn and all", where))
            return v["name"], "marked", v["marked"], None, None
        e = self._read(where, Expression, v["count"])
        self._root(where, e)
        of = self._read(where, Expression, v["of"]) if "of" in v else None
        if of:
            self._root(where, of)
        return v["name"], "count", e, self._read(where, Condition, v["where"]) if "where" in v else None, of

    def _list(self, v, where):
        """A list of entries."""
        check(v, LIST_KEYS, where)
        if not v.get("from") or not v.get("title"):
            raise Faulty(Text("{0}: needs “from” and “title”", where))
        out = {k: self._read(where, Template, v[k]) for k in ("title", "text", "right", "bad_text", "key") if k in v}
        out.update({k: self._read(where, Condition, v[k]) for k in ("where", "bad", "warn") if k in v})
        out["from"] = self._read(where, Expression, v["from"])
        self._root(where, out["from"])
        if v.get("overview", "live") not in ("downloads", "live"):
            raise Faulty(Text("{0}: “overview” knows downloads and live", where))
        out.update({k: self._read(where, Expression, v[k]) for k in ("sort", "host", "speed") if k in v})
        out["overview"] = v.get("overview", "")
        if isinstance(p := v.get("percent"), dict):
            check(p, {"done": str, "left": str, "total": str}, texts.join(", ", (where, "percent")))
            if "total" not in p or len(p) != 2:
                raise Faulty(Text("{0}: “percent” needs “total” and one of “done” and “left”", where))
            out["percent"] = {k: self._read(where, Expression, x) for k, x in p.items()}
        elif p:
            out["percent"] = self._read(where, Expression, p)
        out["limit"] = min(max(v.get("limit", MOST), 1), MOST)
        return out

    @staticmethod
    def rows(v):
        """[scope] for the entries of a list or object, a single value counts as one. The entry itself is _, its name in an object _key."""
        pairs = v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else [] if v in (None, "", False) else [("", v)]
        return [{**(x if isinstance(x, dict) else {}), "_": x, "_key": k} for k, x in pairs]

    @staticmethod
    def percent(p, row, run):
        """Progress between 0 and 100, None if unknown."""
        if isinstance(p, dict):
            total, part = number(p["total"].value(row, run)), number(p["done" if "done" in p else "left"].value(row, run))
            if not total or part is None:
                return None
            n = 100 * (part / total if "done" in p else 1 - part / total)
        elif (n := number(p.value(row, run))) is None:
            return None
        return round(min(max(n, 0), 100), 1)

    def entries(self, n, spec, data, run):
        """The entries of one list in the common form."""
        found = [r for r in self.rows(spec["from"].value(data, run)) if "where" not in spec or spec["where"].holds(r, run)]
        if "sort" in spec:
            rank = lambda v: (v is None, number(v) is None, number(v) or 0, words(v).lower())
            found.sort(key=lambda r: rank(spec["sort"].value(r, run)))
        out = []
        for r in found:
            title = spec["title"].text(r, run) or "?"
            run.key = (n, spec["key"].text(r, run) if "key" in spec else title)
            tone = "bad" if "bad" in spec and spec["bad"].holds(r, run) else "warn" if "warn" in spec and spec["warn"].holds(r, run) else ""
            text = "bad_text" if tone == "bad" and "bad_text" in spec else "text"
            out.append({"title": title, "sub": spec[text].text(r, run) if text in spec else "", "pct": self.percent(spec["percent"], r, run) if "percent" in spec else None,
                        "right": spec["right"].text(r, run) if "right" in spec else "", "tone": tone})
            if spec["overview"]:
                speed = number(spec["speed"].value(r, run)) or 0 if "speed" in spec else 0
                if spec["overview"] == "downloads":
                    run.downloads.append({"app": self.name, **{k: out[-1][k] for k in ("title", "pct", "sub")}, "bps": speed})
                else:
                    run.live.append({"host": words(spec["host"].value(r, run)) if "host" in spec else "", "channel": title, "kbps": speed * 8 / 1000})
        return out

    def query(self, url, key):
        """Asks the service. key returns a credential by the name of its variable."""
        return self.result(url, self.answers(url, key)) if self.requests else self.reachable(url, key)

    def answers(self, url, key):
        """{name of the request: what the service sent}."""
        secret = lambda quote: lambda m: quote(key(self.secrets[m[1]]))
        headers = {k: FIELD.sub(secret(str), v) for k, v in self.headers.items()}
        auth = tuple(key(self.secrets[s]) for s in self.login) if self.login else None
        return {name: self.get(url + FIELD.sub(secret(lambda s: urllib.parse.quote(s, safe="")), path), headers, auth) for name, path in self.requests.items()}

    def result(self, url, data):
        """Key figures and entries from the answers."""
        run = Run(self.texts, self.before.get(url, {}))
        lists = [self.entries(n, spec, data, run) for n, spec in enumerate(self.lists)]
        tones = [i["tone"] for rows in lists for i in rows if i["tone"]]
        run.key, kpis = "", []
        for name, kind, what, where, of in self.values:
            if kind == "value":
                v = what.text(data, run) or "?"
            elif kind == "marked":
                v = len(tones) if what == "all" else tones.count(what)
            else:
                v = sum(1 for r in self.rows(what.value(data, run)) if not where or where.holds(r, run))
                if of:
                    v = Text("{0} of {1}", v, len(self.rows(of.value(data, run))))
            kpis.append([Text(name), v])
        self.before[url] = run.now
        return {"kpis": kpis, "items": [i for spec, rows in zip(self.lists, lists) for i in rows[:spec["limit"]]],
                "downloads": run.downloads[:5], "live": run.live}


def fields(data, most=200):
    """[path, example] for everything in the answers, so that nobody has to look up the interface. Of a list the first entry counts."""
    out = []

    def walk(node, path):
        """Collects one part of the answer."""
        if len(out) >= most or len(path) > 10:
            return
        if isinstance(node, (dict, list)) and path:
            out.append([".".join(path), Text("list, length {0}", len(node)) if isinstance(node, list) else Text("object, size {0}", len(node))])
        if isinstance(node, list):
            pairs = [("0", node[0])] if node else []
        elif isinstance(node, dict):
            pairs = list(node.items())
            # Many entries of the same form are a list in disguise
            if len(pairs) > 1 and all(isinstance(v, dict) and v.keys() == pairs[0][1].keys() for _, v in pairs):
                pairs = [("*", pairs[0][1])]
        else:
            return out.append([".".join(path), (words(node) if isinstance(node, (bool, float)) else words(node)[:80]) if node is not None else Text("empty")])
        for k, v in pairs:
            if k == "*" or re.fullmatch(r"[\w$@-]+", str(k)):
                walk(v, [*path, str(k)])

    walk(data, [])
    return out[:most]


_known = {}   # path: (time and size of the file, definition or error)


def load(taken, get, reachable):
    """({id: definition}, [{file, text}]): the bundled files, then those from the settings page, then the folder of the user. The last one wins.

    Files are read again once they have changed. taken are the services that are built in as code.
    """
    out, faults = {}, []

    def add(place, name, ident, mark, read):
        """Takes over one description, or notes what is wrong with it."""
        try:
            if _known.get(place, (None,))[0] != mark:
                _known[place] = (mark, build(ident, read(), taken, get, reachable))
            d = _known[place][1]
        except OSError:
            d = Faulty(Text("The file cannot be read"))
        if isinstance(d, Faulty):
            faults.append({"file": name, "text": texts.reason(d)})
            out.pop(ident, None)
        else:
            out[ident] = d

    def folder(path):
        """Takes over the files of a folder."""
        try:
            names = sorted(n for n in os.listdir(path) if n.endswith((".yml", ".yaml")) and not n.startswith("."))
        except OSError:
            return
        for n in names:
            p = os.path.join(path, n)
            try:
                st = os.stat(p)
            except OSError:
                continue
            add(p, n, n.rsplit(".", 1)[0], (st.st_mtime_ns, st.st_size), lambda: content(p))

    folder(BUNDLED)
    for ident, text in config.PROGRAMS.items():
        add(("page", ident), ident, ident, text, lambda: text)
    folder(config.SERVICES_DIR)
    return out, faults


def content(path):
    """The text of a file, bytes that are not UTF-8 are refused in build()."""
    with open(path, "rb") as f:
        return f.read(LONGEST + 1)


def build(ident, text, taken, get, reachable):
    """The definition in a text, or what is wrong with it."""
    try:
        import yaml
    except ImportError:   # scripts/configure.py runs on the host, where the package may be missing
        return Faulty(Text("The Python package yaml is missing"))

    class Loader(yaml.SafeLoader):
        """Plain YAML without references, a few of which could blow up to any size."""

        def compose_node(self, parent, index):
            """Refuses a reference to another part of the text."""
            if self.check_event(yaml.events.AliasEvent):
                raise Faulty(Text("References with * do not work. A text that begins with a star belongs in quotation marks"))
            return super().compose_node(parent, index)

    try:
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", ident):
            raise Faulty(BAD_NAME)
        if ident in taken:
            raise Faulty(Text("This service is already built in, please choose another name"))
        if len(text) > LONGEST:
            raise Faulty(Text("The description is larger than 64 KB"))
        try:
            d = Definition(ident, yaml.load(text.decode() if isinstance(text, bytes) else text, Loader), get, reachable)
        except yaml.YAMLError as e:
            line = getattr(getattr(e, "problem_mark", None), "line", None)
            raise Faulty(Text("Not valid YAML, line {0}", line + 1) if line is not None else Text("Not valid YAML")) from None
        except UnicodeDecodeError:
            raise Faulty(Text("The file is not stored as UTF-8")) from None
        except RecursionError:
            raise Faulty(Text("The description is nested too deeply")) from None
        # Such a name would read a setting of GiggleScope and send it to the service
        if clash := {f"{ident}_URL".upper(), f"{ident}_CONTAINER".upper(), *d.secrets.values()} & {*config.SETTINGS, *config.SECRETS}:
            raise Faulty(Text("{0} already belongs to GiggleScope, please choose another name", min(clash)))
        return d
    except Faulty as e:
        return e


def ident_of(name):
    """The id for a program entered on the page: its name in plain letters."""
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        name = name.lower().replace(a, b)
    return re.sub(r"[^a-z0-9]+", "_", name).strip("_")[:31]
