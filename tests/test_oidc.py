"""Sign-in through a pretended login service that can also misbehave."""
import base64
import hashlib
import json
import threading
import time
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from tests import server
from tests.server import Browser
import config
import oidc
import web

KEY, OTHER = (rsa.generate_private_key(65537, 2048) for _ in range(2))


class Provider(BaseHTTPRequestHandler):
    """The login service. Class variables change its answers."""
    claims, info, key, alg, seen = {}, {}, KEY, "RS256", {}

    def do_GET(self):
        """Description, keys and details about the user."""
        me = f"http://127.0.0.1:{self.server.server_port}"
        if self.path.startswith("/.well-known"):
            return self.reply({"issuer": me, "authorization_endpoint": me + "/auth", "token_endpoint": me + "/token", "jwks_uri": me + "/keys", "userinfo_endpoint": me + "/info"})
        if self.path == "/keys":
            return self.reply({"keys": [{**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())), "kid": "1", "use": "sig"}]})
        self.reply(self.info)

    def do_POST(self):
        """Exchanges a code for a token, as strict about PKCE as a real one."""
        q = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        Provider.seen = {**q, "auth": self.headers.get("Authorization")}
        if base64.urlsafe_b64encode(hashlib.sha256(q["code_verifier"].encode()).digest()).rstrip(b"=").decode() != self.server.challenge:
            return self.reply({"error": "invalid_grant"}, 400)
        key = self.key if self.alg != "HS256" else "x" * 32
        self.reply({"access_token": "a", "id_token": jwt.encode(self.claims, key, self.alg, headers={"kid": "1"})})

    def reply(self, d, code=200):
        """Sends JSON."""
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(d).encode())

    def log_message(self, *a):
        """Stays quiet."""


class Oidc(unittest.TestCase):
    """From the button to the session."""

    def setUp(self):
        """Starts the login service and points GiggleScope to it."""
        server.clear()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.iss = f"http://127.0.0.1:{self.srv.server_port}"
        for name, value in {"OIDC_ISSUER": self.iss, "OIDC_CLIENT_ID": "scope", "READ_GROUP": "viewers"}.items():
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)
        Provider.info, Provider.key, Provider.alg = {"sub": "u1", "groups": ["admins"], "name": "Demo"}, KEY, "RS256"

    def go(self, b=None, state=None, **claims):
        """Runs through a sign-in. Claims replace those of a good token, None removes one."""
        b = b or Browser()
        self.assertEqual(b.ask("GET", "/oidc/start")[0], 303)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(b.last.headers["Location"]).query))
        self.assertEqual((q["code_challenge_method"], q["redirect_uri"]), ("S256", server.ORIGIN + "/oidc/callback"))
        self.srv.challenge, now = q["code_challenge"], int(time.time())
        c = {"iss": self.iss, "aud": "scope", "sub": "u1", "iat": now, "exp": now + 300, "nonce": q["nonce"], **claims}
        Provider.claims = {k: v for k, v in c.items() if v is not None}
        b.ask("GET", f"/oidc/callback?code=abc&state={state or q['state']}")
        return b

    def me(self, b):
        """Role and second factor, None without a session."""
        status, d = b.ask("GET", "/api/me")
        return (d["role"], d["mfa"]) if status == 200 else None

    def test_good(self):
        with mock.patch.dict(config.STORED, {"OIDC_CLIENT_SECRET": "a b"}):
            b = self.go()
        self.assertEqual(self.me(b), ("admin", False))
        self.assertEqual(base64.b64decode(Provider.seen["auth"].split()[1]), b"scope:a+b")
        self.assertEqual(self.me(self.go(amr=["pwd", "mfa"])), ("admin", True))
        with mock.patch.object(config, "TRUSTED_SECOND_FACTOR", ["oidc"]):
            self.assertEqual(self.me(self.go()), ("admin", True))
        self.assertEqual(len(web.store.rows("SELECT * FROM accounts")), 1)

    def test_groups(self):
        for groups, want in ((["viewers"], ("read", False)), (["users"], None), ("admins", ("admin", False)), (None, None)):
            Provider.info = {"sub": "u1", "groups": groups}
            self.assertEqual(self.me(self.go()), want, groups)

    def test_blocked_account(self):
        self.go()
        web.store.run("UPDATE accounts SET blocked = 1")
        self.assertIsNone(self.me(self.go()))

    def test_bad_tokens(self):
        now = int(time.time())
        for bad in ({"iss": "https://evil.example"}, {"aud": "other"}, {"exp": now - 600}, {"nonce": "x"}, {"nonce": None}, {"exp": None}, {"azp": "other"}):
            b = self.go(**bad)
            self.assertEqual((self.me(b), b.last.status), (None, 401), bad)
        Provider.key = OTHER
        self.assertIsNone(self.me(self.go()))
        Provider.key, Provider.alg = KEY, "HS256"
        self.assertIsNone(self.me(self.go()))

    def test_details_of_somebody_else(self):
        Provider.info = {"sub": "u2", "groups": ["admins"]}
        self.assertIsNone(self.me(self.go()))

    def test_answer_for_another_browser(self):
        victim = Browser()
        self.go(victim, state="made-up")
        self.assertIsNone(self.me(victim))
        a = Browser()
        a.ask("GET", "/oidc/start")
        state = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(a.last.headers["Location"]).query))["state"]
        victim.ask("GET", f"/oidc/callback?code=abc&state={state}")
        self.assertEqual(victim.last.headers["Location"], "/#oidc-failed")
        self.assertIsNone(self.me(victim))

    def test_provider_names_another_issuer(self):
        with self.assertRaises(oidc.Unreachable):
            oidc.provider(self.iss.replace("127.0.0.1", "localhost"))

    def test_switched_off(self):
        with mock.patch.object(config, "LOGIN_WAYS", ["local"]):
            self.assertEqual(Browser().ask("GET", "/oidc/start")[0], 404)
