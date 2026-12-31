"""Setup, sign-in, second factor and sessions, through the real addresses."""
import contextlib
import io
import re
import time
import unittest
from unittest import mock

from tests import server
from tests.server import Browser
import accounts
import api_login
import config
import web

PASSWORD = "ein langer Satz"   # test value, exists only in the database of the tests


def code(seed, ahead=0):
    """A valid code for a seed as the page shows it."""
    return accounts.one_time(seed.replace(" ", ""), int(time.time() // 30) + ahead)


def admin(name="demo", factor=True, role="admin"):
    """Creates an account and returns (browser signed in, seed, recovery codes)."""
    ident, seed, codes = web.accounts.create(name, PASSWORD, role), accounts.new_seed(), []
    if factor:
        codes = web.accounts.enroll(ident, seed, code(seed, -1))
    b = Browser()
    b.cookies["gigglescope_session"] = web.accounts.open(ident, factor, "Test", "192.0.2.1")
    return b, seed, codes


class SignIn(unittest.TestCase):
    """The way in."""

    def setUp(self):
        """Starts every test without accounts."""
        server.clear()
        web.accounts.code_until = 0

    def test_own_name(self):
        ident, before = "ab" * 32, web.containers
        self.addCleanup(setattr, web, "containers", before)
        web.containers = lambda: {ident: {"name": "monitor"}}
        self.assertEqual(web.own_name(f"0::/system.slice/docker-{ident}.scope"), "monitor")
        self.assertEqual(web.own_name(f"0::/docker/{ident}"), "monitor")
        self.assertEqual(web.own_name("0::/system.slice/docker-" + "cd" * 32 + ".scope"), "gigglescope")
        self.assertEqual(web.own_name("0::/user.slice"), "gigglescope")

    def test_setup(self):
        out, b = io.StringIO(), Browser()
        with contextlib.redirect_stdout(out):
            self.assertTrue(b.ask("GET", "/api/gate")[1]["setup"])
        once = re.search(r"one-time code (\w{8})", out.getvalue())[1]
        self.assertEqual(b.ask("POST", "/api/setup/account", {"name": "demo", "password": PASSWORD})[0], 409)
        self.assertEqual(b.ask("POST", "/api/setup/code", {"code": "AAAAAAAA"})[0], 400)
        self.assertEqual(b.ask("POST", "/api/setup/code", {"code": once.lower()})[1], {"next": "account"})
        self.assertEqual(b.ask("POST", "/api/setup/account", {"name": "demo", "password": "zu kurz"})[0], 400)
        self.assertEqual(b.ask("POST", "/api/setup/account", {"name": "demo", "password": PASSWORD})[1], {"next": "enroll"})
        self.assertEqual(b.ask("GET", "/api/me")[0], 401)
        d = b.ask("POST", "/api/login/seed")[1]
        self.assertIn("<svg", d["qr"])
        self.assertEqual(b.ask("POST", "/api/login/enroll", {"code": "000"})[0], 400)
        r = b.ask("POST", "/api/login/enroll", {"code": code(d["seed"])})[1]
        self.assertEqual((len(r["recovery"]), r["setup"]), (8, True))
        self.assertTrue(b.ask("GET", "/api/me")[1]["mfa"])
        # Nobody else may set up anything now
        self.assertFalse(Browser().ask("GET", "/api/gate")[1]["setup"])
        self.assertEqual(Browser().ask("POST", "/api/setup/code", {"code": once})[0], 404)

    def test_setup_is_closed_when_a_proxy_signs_in(self):
        with mock.patch.object(config, "PROXY_CONTAINER", "proxy"):
            self.assertFalse(api_login.setup_open())
        with mock.patch.object(config, "OIDC_ISSUER", "https://auth.example.com"), mock.patch.object(config, "OIDC_CLIENT_ID", "x"):
            self.assertFalse(api_login.setup_open())

    def test_password_and_code(self):
        _, seed, codes = admin()
        b = Browser()
        self.assertEqual(b.ask("POST", "/api/login", {"name": "DEMO", "password": PASSWORD})[1], {"next": "code", "name": "demo"})
        self.assertEqual(b.ask("GET", "/api/me")[0], 401, "the password alone must not be enough")
        self.assertEqual(b.ask("POST", "/api/login/code", {"code": "000000"})[0], 400)
        self.assertEqual(b.ask("POST", "/api/login/code", {"code": code(seed)})[0], 200)
        self.assertTrue(b.ask("GET", "/api/me")[1]["mfa"])
        self.assertIn("HttpOnly", " ".join(b.last.headers.get_all("Set-Cookie") or ["HttpOnly"]))
        # The same code does not work twice, a recovery code works once
        for c, ok in ((code(seed), 400), (codes[0].lower(), 200), (codes[0], 400)):
            n = Browser()
            n.ask("POST", "/api/login", {"name": "demo", "password": PASSWORD})
            self.assertEqual(n.ask("POST", "/api/login/code", {"code": c})[0], ok)

    def test_cookie(self):
        admin(factor=False, role="read")
        b = Browser()
        b.ask("POST", "/api/login", {"name": "demo", "password": PASSWORD})
        c = next(x for x in b.last.headers.get_all("Set-Cookie") if x.startswith("gigglescope_session="))
        for word in ("HttpOnly", "SameSite=lax", "Path=/"):
            self.assertIn(word, c)
        with mock.patch.object(config, "PUBLIC_URL", server.ORIGIN.replace("http:", "https:")):
            b = Browser()
            b.ask("POST", "/api/login", {"name": "demo", "password": PASSWORD})
        c = next(x for x in b.last.headers.get_all("Set-Cookie") if "session=" in x)
        self.assertTrue(c.startswith("__Host-") and "Secure" in c)

    def test_admin_without_factor_has_to_set_one_up(self):
        admin(factor=False)
        b = Browser()
        self.assertEqual(b.ask("POST", "/api/login", {"name": "demo", "password": PASSWORD})[1]["next"], "enroll")
        self.assertEqual(b.ask("POST", "/api/login/later")[0], 403)
        self.assertEqual(b.ask("GET", "/api/me")[0], 401)

    def test_password_alone_does_not_replace_a_factor(self):
        """Somebody who only knows the password waits until the owner has set up the second factor."""
        admin(factor=False)
        thief = Browser()
        thief.ask("POST", "/api/login", {"name": "demo", "password": PASSWORD})
        seed = thief.ask("POST", "/api/login/seed")[1]["seed"]
        own = accounts.new_seed()
        web.accounts.enroll(web.store.row("SELECT id FROM accounts")[0], own, code(own))
        self.assertEqual(thief.ask("POST", "/api/login/enroll", {"code": code(seed)})[0], 409)

    def test_guessing_gets_blocked(self):
        admin()
        b = Browser()
        texts = [b.ask("POST", "/api/login", {"name": "demo", "password": "falsch"})[1]["error"] for _ in range(6)]
        self.assertIn("4 more", texts[0])
        self.assertIn("15 minutes now", texts[4])
        self.assertIn("Too many", texts[5])
        self.assertIn("Too many", b.ask("POST", "/api/login", {"name": "demo", "password": PASSWORD})[1]["error"])

    def test_code_cannot_be_guessed(self):
        admin()
        b = Browser()
        b.ask("POST", "/api/login", {"name": "demo", "password": PASSWORD})
        for _ in range(5):
            b.ask("POST", "/api/login/code", {"code": "111111"})
        self.assertIn("Too many", b.ask("POST", "/api/login/code", {"code": "111111"})[1]["error"])

    def test_unknown_name_and_blocked_account_look_the_same(self):
        _, *_ = admin()
        web.store.run("UPDATE accounts SET blocked = 1")
        a = Browser().ask("POST", "/api/login", {"name": "demo", "password": PASSWORD})
        web.limiter.failed.clear()
        self.assertEqual(a, Browser().ask("POST", "/api/login", {"name": "nobody", "password": PASSWORD}))

    def test_sessions_end(self):
        b, *_ = admin()
        self.assertEqual(b.ask("GET", "/api/me")[0], 200)
        with mock.patch.object(web.accounts, "life", -1):
            self.assertEqual(b.ask("GET", "/api/me")[0], 401)
        with mock.patch.object(config, "LOGIN_WAYS", ["proxy"]):
            self.assertEqual(b.ask("GET", "/api/me")[0], 401)
        web.store.run("UPDATE accounts SET blocked = 1")
        self.assertEqual(b.ask("GET", "/api/me")[0], 401)
        web.store.run("UPDATE accounts SET blocked = 0")
        old = dict(b.cookies)
        b.ask("POST", "/api/logout")
        self.assertEqual(b.cookies, {})
        b.cookies = old
        self.assertEqual(b.ask("GET", "/api/me")[0], 401)

    def test_new_password_signs_other_devices_out(self):
        b, *_ = admin()
        other = Browser()
        other.cookies["gigglescope_session"] = web.accounts.open(web.store.row("SELECT id FROM accounts")[0], True, "x", "x")
        self.assertEqual(b.ask("PUT", "/api/me/password", {"old": "falsch", "new": PASSWORD + "!"})[0], 400)
        self.assertEqual(b.ask("PUT", "/api/me/password", {"old": PASSWORD, "new": PASSWORD + "!"})[0], 200)
        self.assertEqual((b.ask("GET", "/api/me")[0], other.ask("GET", "/api/me")[0]), (200, 401))

    def test_new_factor_needs_the_password(self):
        b, *_ = admin(factor=False)
        d = b.ask("POST", "/api/me/factor/seed")[1]
        self.assertEqual(b.ask("POST", "/api/me/factor", {"code": code(d["seed"]), "password": "falsch"})[0], 400)
        self.assertEqual(len(b.ask("POST", "/api/me/factor", {"code": code(d["seed"]), "password": PASSWORD})[1]["recovery"]), 8)
        self.assertTrue(b.ask("GET", "/api/me")[1]["mfa"])


class Parts(unittest.TestCase):
    """The building blocks."""

    def test_one_time_codes(self):
        """Values from RFC 6238, last six digits."""
        seed = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        for t, want in ((59, "287082"), (1111111109, "081804"), (20000000000, "353130")):
            self.assertEqual(accounts.one_time(seed, t // 30), want)
        self.assertEqual(accounts.matching_step(seed, "287 082", now=80), 1)
        self.assertIsNone(accounts.matching_step(seed, "287082", now=200))
        self.assertIsNone(accounts.matching_step(seed, "287082", last=1, now=59))
        self.assertIsNone(accounts.matching_step(seed, "ä87082", now=59))

    def test_passwords(self):
        h = accounts.hash_password(PASSWORD)
        self.assertNotIn(PASSWORD, h)
        self.assertNotEqual(h, accounts.hash_password(PASSWORD))
        self.assertTrue(accounts.right_password(PASSWORD, h))
        self.assertFalse(accounts.right_password(PASSWORD + " ", h) or accounts.right_password("", ""))
        for bad in ("kurz", "a" * 20, "x" * 201, "demouser1234"):
            with self.assertRaises(accounts.Refused):
                accounts.check_password(bad, "demouser")

    def test_an_account_is_locked_later_than_an_address(self):
        """Otherwise anybody could keep the owner out."""
        limit = accounts.Limiter()
        for n in range(20):
            limit.attempt(f"192.0.2.{n}", "demo")
        limit.attempt("198.51.100.1", "demo")
        for n in range(9):
            limit.attempt(f"203.0.113.{n}", "demo")
        with self.assertRaises(accounts.Refused):
            limit.attempt("198.51.100.2", "demo")
