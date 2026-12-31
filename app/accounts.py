"""Local accounts, second factor and sessions.

Passwords are stored as scrypt hashes, session and recovery codes as SHA-256 of long random values, the seed of the
second factor encrypted. Nothing here knows about HTTP.
"""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import threading
import time

from texts import Text

ROLES = {"admin": Text("Admin"), "read": Text("View only")}
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # without 0, O, 1 and I, which look alike
SHORTEST = 12
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 3, "maxmem": 64 * 1024 * 1024}
# Every hash takes 32 MB, so a flood of sign-ins must not run them all at once
BUSY = threading.BoundedSemaphore(2)


class Refused(Exception):
    """A request that is turned down. The text is meant for the user."""


def derive(password, salt):
    """The slow hash itself. Refuses instead of piling up requests when too many wait."""
    if not BUSY.acquire(timeout=5):
        raise Refused(Text("Too many people are signing in at the same time. Please try again in a moment."))
    try:
        return hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    finally:
        BUSY.release()


def hash_password(password):
    """The salted hash of a password."""
    salt = os.urandom(16)
    h = derive(password, salt)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


NOBODY = "scrypt$" + base64.b64encode(bytes(16)).decode() + "$" + base64.b64encode(bytes(64)).decode()


def right_password(password, stored):
    """Does the password fit? An unknown account takes just as long, so that names cannot be guessed by time."""
    _, salt, h = (stored or NOBODY).split("$")
    found = derive(password, base64.b64decode(salt))
    return hmac.compare_digest(found, base64.b64decode(h)) and bool(stored)


def check_password(password, name=""):
    """Refuses passwords that are too short, too long or just the name."""
    if len(password) < SHORTEST:
        raise Refused(Text("The password needs at least {0} characters.", SHORTEST))
    if len(password) > 200:
        raise Refused(Text("The password may have at most 200 characters."))
    if len(set(password)) < 5 or name and name.lower() in password.lower() and len(password) < len(name) + 8:
        raise Refused(Text("The password is too easy to guess."))


def check_name(name):
    """The trimmed name, if it is usable."""
    name = name.strip()
    if not 1 <= len(name) <= 60 or not name.isprintable():
        raise Refused(Text("The name needs 1 to 60 visible characters."))
    return name


def new_seed():
    """A new seed for an authenticator app."""
    return base64.b32encode(os.urandom(20)).decode()


def one_time(seed, step):
    """The six digits for a time step (RFC 6238)."""
    h = hmac.new(base64.b32decode(seed), struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(int.from_bytes(h[o:o + 4], 'big') & 0x7fffffff) % 1_000_000:06d}"


def matching_step(seed, code, last=0, now=None):
    """The time step a code belongs to, None if it is wrong. A code works once and up to 30 seconds early or late."""
    step, code = int((now or time.time()) // 30), "".join(code.split())
    for s in (step - 1, step, step + 1):
        if s > last and hmac.compare_digest(one_time(seed, s).encode(), code.encode()):
            return s
    return None


def digest(token):
    """What is stored of a long random value."""
    return hashlib.sha256(token.encode()).hexdigest()


class Limiter:
    """Slows down guessing: after a few failures from one address or for one account nothing is checked any more for a while."""
    WAIT = 900

    def __init__(self):
        """Starts without any failures."""
        self.lock, self.failed = threading.Lock(), {}

    def _recent(self, key):
        """The failures of the last 15 minutes."""
        rows = [t for t in self.failed.get(key, []) if time.time() - t < self.WAIT]
        if rows:
            self.failed[key] = rows
        else:
            self.failed.pop(key, None)
        return rows

    @staticmethod
    def keys(ip, name):
        """One address gets few tries. An account gets more, otherwise anybody could lock its owner out."""
        return ((("ip", ip), 5), (("name", name.lower()[:60]), 30))

    def attempt(self, ip, name=""):
        """Counts a try before it is checked, so that many at the same time cannot slip through. Returns how many are left."""
        with self.lock:
            for key, most in self.keys(ip, name):
                rows = self._recent(key)
                if len(rows) >= most:
                    raise Refused(Text("Too many failed attempts. Next attempt in {0} minutes.", max(1, round((self.WAIT - time.time() + rows[-most]) / 60))))
            if len(self.failed) > 10_000:
                for key in list(self.failed):
                    self._recent(key)
            for key, _ in self.keys(ip, name):
                self.failed.setdefault(key, []).append(time.time())
            return 5 - len(self.failed["ip", ip])

    def worked(self, ip, name=""):
        """Takes the try back after it succeeded and forgets earlier failures of the address."""
        with self.lock:
            self.failed.pop(("ip", ip), None)
            if rows := self.failed.get(("name", name.lower()[:60])):
                rows.pop()


class Accounts:
    """Accounts and sessions in the database."""

    def __init__(self, store, hours):
        """hours: how long a session lasts after signing in."""
        self.db, self.life = store, hours * 3600
        self.code, self.code_until = "", 0

    # ---------- First account ----------
    def setup_code(self):
        """The code for the first account. A new one appears in the log as soon as the old one has expired."""
        if time.time() > self.code_until:
            self.code, self.code_until = "".join(secrets.choice(LETTERS) for _ in range(8)), time.time() + 1800
            print(f"Set up GiggleScope: one-time code {self.code}, valid for 30 minutes", flush=True)
        return self.code

    def right_setup_code(self, code):
        """Is this the code from the log?"""
        return time.time() < self.code_until and hmac.compare_digest(self.code.encode(), "".join(code.split()).upper().encode())

    def empty(self):
        """Is there no account at all?"""
        return not self.db.row("SELECT 1 FROM accounts LIMIT 1")

    # ---------- Accounts ----------
    def get(self, ident):
        """An account by its number."""
        return self.db.row("SELECT * FROM accounts WHERE id = ?", ident)

    def create(self, name, password, role):
        """Creates a local account and returns its number."""
        name = check_name(name)
        check_password(password, name)
        if role not in ROLES:
            raise Refused(Text("Unknown role."))
        if self.db.row("SELECT 1 FROM accounts WHERE way = 'local' AND name = ? COLLATE NOCASE", name):
            raise Refused(Text("This name already exists."))
        return self.db.run("INSERT INTO accounts (way, name, role, password) VALUES ('local', ?, ?, ?)", name, role, hash_password(password)).lastrowid

    def by_password(self, name, password):
        """The local account for name and password, None if one of them is wrong."""
        a = self.db.row("SELECT * FROM accounts WHERE way = 'local' AND name = ? COLLATE NOCASE", name.strip())
        ok = right_password(password[:200], a["password"] if a else "")
        return a if ok and not a["blocked"] else None

    def set_password(self, ident, password, keep=""):
        """Changes a password and ends all other sessions of the account."""
        check_password(password, self.get(ident)["name"])
        self.db.run("UPDATE accounts SET password = ? WHERE id = ?", hash_password(password), ident)
        self.end_all(ident, keep)

    def from_oidc(self, subject, name, role):
        """Notes who signed in through OIDC. Returns the account, refuses it if it was blocked."""
        a = self.db.row("SELECT * FROM accounts WHERE way = 'oidc' AND subject = ?", subject)
        if a and a["blocked"]:
            raise Refused(Text("This account is blocked."))
        if a:
            self.db.run("UPDATE accounts SET name = ?, role = ? WHERE id = ?", name, role, a["id"])
            return self.get(a["id"])
        return self.get(self.db.run("INSERT INTO accounts (way, name, subject, role) VALUES ('oidc', ?, ?, ?)", name, subject, role).lastrowid)

    def admins(self, without=None):
        """How many local admins can sign in, optionally without one of them."""
        return self.db.row("SELECT COUNT(*) FROM accounts WHERE way = 'local' AND role = 'admin' AND NOT blocked AND id IS NOT ?", without)[0]

    # ---------- Second factor ----------
    def seed(self, a):
        """The seed of the second factor, empty if there is none."""
        return self.db.vault.open(a["totp"], f"totp:{a['id']}") if a["totp"] else ""

    def enroll(self, ident, seed, code):
        """Switches the second factor on after a first correct code. Returns recovery codes, they are shown only now."""
        step = matching_step(seed, code)
        if not step:
            return None
        codes = ["-".join("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(3)) for _ in range(8)]
        self.db.run("UPDATE accounts SET totp = ?, step = ? WHERE id = ?", self.db.vault.close(seed, f"totp:{ident}"), step, ident)
        self.db.run("DELETE FROM recovery WHERE account = ?", ident)
        for c in codes:
            self.db.run("INSERT INTO recovery VALUES (?, ?)", ident, digest(c))
        return codes

    def right_code(self, ident, code):
        """Checks a code from the app or a recovery code. Each works once, even if two requests arrive together."""
        a = self.get(ident)
        if len("".join(code.split())) == 6:
            step = matching_step(self.seed(a), code, a["step"])
            return bool(step) and self.db.run("UPDATE accounts SET step = ? WHERE id = ? AND step < ?", step, ident, step).rowcount == 1
        return self.db.run("DELETE FROM recovery WHERE account = ? AND hash = ?", ident, digest(code.strip().upper())).rowcount == 1

    def drop_factor(self, ident):
        """Removes the second factor."""
        self.db.run("UPDATE accounts SET totp = NULL, step = 0 WHERE id = ?", ident)
        self.db.run("DELETE FROM recovery WHERE account = ?", ident)

    # ---------- Sessions ----------
    def open(self, ident, mfa, agent, ip):
        """Starts a session and returns its secret token."""
        now, token = time.time(), secrets.token_urlsafe(32)
        self.db.run("DELETE FROM sessions WHERE created < ?", now - self.life)
        self.db.run("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?)", digest(token), ident, int(mfa), now, now, agent[:300], ip)
        self.db.run("UPDATE accounts SET seen = ? WHERE id = ?", now, ident)
        return token

    def session(self, token):
        """Session and account of a token, None if it is unknown, expired or the account is blocked."""
        if not token:
            return None
        s = self.db.row("SELECT s.hash, s.mfa, s.seen AS last, a.* FROM sessions s JOIN accounts a ON a.id = s.account WHERE s.hash = ? AND s.created > ? AND NOT a.blocked", digest(token), time.time() - self.life)
        if s and time.time() - s["last"] > 60:
            self.db.run("UPDATE sessions SET seen = ? WHERE hash = ?", time.time(), s["hash"])
        return s

    def sessions(self, ident):
        """The devices an account is signed in on."""
        return self.db.rows("SELECT * FROM sessions WHERE account = ? AND created > ? ORDER BY seen DESC", ident, time.time() - self.life)

    def end(self, hashed, ident):
        """Ends one session of an account."""
        self.db.run("DELETE FROM sessions WHERE hash = ? AND account = ?", hashed, ident)

    def end_all(self, ident, keep=""):
        """Ends all sessions of an account except one."""
        self.db.run("DELETE FROM sessions WHERE account = ? AND hash <> ?", ident, keep)
