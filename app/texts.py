"""The languages. The English text in the code is the key, a file in lang/ holds the translations of one language.

A Text is an ordinary string with the English words that still knows how it was made. It can be passed around, printed and
compared like any other string, and turns into another language only when it leaves GiggleScope: in web.py for the page,
in alerts.py for messages. Whatever goes to a terminal or a log stays English that way.

Where one English word needs two translations, a hint after a bar tells them apart: "Memory|short". It is never shown.
"""
import contextvars
import json
import os
import re
import time

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lang")
HINT = re.compile(r"\|[a-z]+$")
HOLE = re.compile(r"\{(\d)\}")


def load():
    """{language: {name, locale, comma, date, texts}}. English needs no file."""
    out = {"en": {"name": "English", "locale": "en-GB", "comma": ".", "date": "%d %b %Y", "texts": {}}}
    for n in sorted(os.listdir(FOLDER)):
        if n.endswith(".json") and not n.startswith("."):
            with open(os.path.join(FOLDER, n), encoding="utf-8") as f:
                out[n[:-5]] = json.load(f)
    return out


LANGUAGES = load()
GERMAN = LANGUAGES["de"]["texts"]   # complete, a test makes sure of that. So it also tells which hints and strings are ours
current = contextvars.ContextVar("language", default="en")   # of the request that is being answered


def pattern(key, lang):
    """The words for a key in one language, the English ones if nobody translated them."""
    return LANGUAGES[lang]["texts"].get(key) or (HINT.sub("", key) if key in GERMAN else key)


class Word(str):
    """A string that looks different in another language."""

    def to(self, lang):
        """The string in this language."""
        raise NotImplementedError

    def packed(self):
        """The same as JSON, unpack() makes it a string again."""
        raise NotImplementedError


class Text(Word):
    """A sentence with places for values: Text("{0} of {1}", 3, 5)"""

    def __new__(cls, key, *values):
        """Puts the values into the English sentence."""
        s = super().__new__(cls, fill(key, values, "en"))
        s.key, s.values = key, values
        return s

    def to(self, lang):
        """The sentence in this language, its values as well."""
        return fill(self.key, self.values, lang)

    def packed(self):
        """Key and values."""
        return {"text": self.key, "values": [pack(v) for v in self.values]}


class Number(Word):
    """A number with a fixed number of decimal places, or as many as it needs."""

    def __new__(cls, value, digits=None, unit=""):
        """unit is appended after a space."""
        s = super().__new__(cls, cls.write(value, digits, unit, "."))
        s.number, s.digits, s.unit = value, digits, unit
        return s

    @staticmethod
    def write(value, digits, unit, comma):
        """The number with this decimal sign."""
        return (f"{value:g}" if digits is None else f"{value:.{digits}f}").replace(".", comma) + (" " + unit if unit else "")

    def to(self, lang):
        """The number in the notation of this language."""
        return self.write(self.number, self.digits, self.unit, LANGUAGES[lang]["comma"])

    def packed(self):
        """The number itself."""
        return {"number": self.number, "digits": self.digits, "unit": self.unit}


class Day(Word):
    """A date."""

    def __new__(cls, t):
        """t: seconds since 1970."""
        s = super().__new__(cls, time.strftime(LANGUAGES["en"]["date"], time.localtime(t)))
        s.t = t
        return s

    def to(self, lang):
        """The date as this language writes it."""
        return time.strftime(LANGUAGES[lang]["date"], time.localtime(self.t))

    def packed(self):
        """The point in time."""
        return {"day": self.t}


class Joined(Word):
    """Several strings with the same sign between them."""

    def __new__(cls, sign, parts):
        """Joins the parts."""
        s = super().__new__(cls, sign.join(parts))
        s.sign, s.parts = sign, list(parts)
        return s

    def to(self, lang):
        """Every part in this language."""
        return self.sign.join(translate(p, lang) for p in self.parts)

    def packed(self):
        """Sign and parts."""
        return {"sign": self.sign, "parts": [pack(p) for p in self.parts]}


def fill(key, values, lang):
    """The words for a key with the values in place. A value that looks like a place is not filled again."""
    return HOLE.sub(lambda m: str(translate(values[int(m[1])], lang)) if int(m[1]) < len(values) else m[0], pattern(key, lang))


def join(sign, parts):
    """Like sign.join(parts), but the parts can still be translated."""
    parts = list(parts)
    return Joined(sign, parts) if any(isinstance(p, Word) for p in parts) else sign.join(parts)


def split(text, sign):
    """The parts of a joined string, without losing their translations."""
    return text.parts if isinstance(text, Joined) and text.sign == sign else [text] if isinstance(text, Word) else text.split(sign)


def translate(x, lang):
    """The same data with every Word in this language."""
    if isinstance(x, Word):
        return x.to(lang)
    if isinstance(x, dict):
        return {translate(k, lang) if isinstance(k, Word) else k: translate(v, lang) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [translate(v, lang) for v in x]
    return x


def reason(e):
    """The text of an exception. str() would forget the translation."""
    return e.args[0] if e.args and isinstance(e.args[0], Word) else str(e)


def pack(x):
    """Something JSON can store, for a string that has to survive a restart."""
    return x.packed() if isinstance(x, Word) else x


def unpack(x):
    """The string behind pack(). Everything else comes back unchanged."""
    if not isinstance(x, dict):
        return x
    if "text" in x:
        return Text(x["text"], *map(unpack, x["values"]))
    if "number" in x:
        return Number(x["number"], x["digits"], x["unit"])
    if "day" in x:
        return Day(x["day"])
    return join(x["sign"], map(unpack, x["parts"])) if "sign" in x else x


def remember(text):
    """A string for a column of a database."""
    return json.dumps(pack(text), ensure_ascii=False) if isinstance(text, Word) else text


def recall(text):
    """The string behind remember(). Rows from before there were languages are plain German, the short ones are recognized."""
    if text.startswith('{"'):
        try:
            return unpack(json.loads(text))
        except (ValueError, KeyError, TypeError):
            return text
    return Text(BACK[text]) if text in BACK else Text(text) if text in KNOWN else text


BACK = {de: en for en, de in GERMAN.items() if "{" not in en}
KNOWN = {k for k in GERMAN if "{" not in k}


def wanted(chosen, accept):
    """The language for a visitor: the one chosen on the page, otherwise the first one of the browser that exists."""
    if chosen in LANGUAGES:
        return chosen
    ranked = []
    for n, part in enumerate(accept.split(",")[:20]):
        name, _, q = part.strip().partition(";q=")
        try:
            ranked.append((-float(q or 1), n, name.split("-")[0].lower()))
        except ValueError:
            continue
    return next((name for q, _, name in sorted(ranked) if q and name in LANGUAGES), "en")
