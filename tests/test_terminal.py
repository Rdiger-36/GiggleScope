"""The passage to the terminal, with a pretended ttyd."""
import asyncio
import os
import tempfile
import unittest
from unittest import mock

import websockets

from tests import server
from tests.test_accounts import admin
import modules
import terminal
import web


class Terminal(unittest.TestCase):
    """Only an admin with a second factor and only from the page itself."""

    def setUp(self):
        """Starts without accounts."""
        server.clear()

    def talk(self, b, origin=server.ORIGIN, during=None):
        """Sends a word to a terminal that repeats it. Returns the answer or the kind of failure."""
        async def ttyd(ws):
            """Repeats everything."""
            async for m in ws:
                await ws.send(m)

        async def run():
            """One connection."""
            with tempfile.TemporaryDirectory(dir="/tmp") as d, mock.patch.object(terminal, "SOCK", os.path.join(d, "s")), mock.patch.object(modules, "ENABLED", {"terminal"}):
                async with websockets.unix_serve(ttyd, terminal.SOCK, subprotocols=["tty"]):
                    head = {"Cookie": "; ".join(f"{k}={v}" for k, v in b.cookies.items())}
                    try:
                        async with websockets.connect(f"ws://localhost:{server.PORT}/terminal/ws", origin=origin, additional_headers=head, subprotocols=["tty"], proxy=None) as ws:
                            await ws.send(b"hallo")
                            got = await asyncio.wait_for(ws.recv(), 5)
                            if during:
                                during()
                                await asyncio.wait_for(ws.wait_closed(), 5)
                                return "closed"
                            return got, ws.subprotocol
                    except websockets.InvalidStatus as e:
                        return e.response.status_code
        return asyncio.run(run())

    def test_passes_through(self):
        self.assertEqual(self.talk(admin()[0]), (b"hallo", "tty"))

    def test_refused(self):
        self.assertEqual(self.talk(server.Browser()), 403)
        self.assertEqual(self.talk(admin("a", factor=False)[0]), 403)
        self.assertEqual(self.talk(admin("b", role="read")[0]), 403)
        good = admin("c")[0]
        for origin in ("https://evil.example", None):
            self.assertEqual(self.talk(good, origin), 403)

    def test_ends_with_the_session(self):
        b, sleep = admin()[0], asyncio.sleep
        with mock.patch.object(terminal.asyncio, "sleep", lambda s: sleep(min(s, 0.1))):
            self.assertEqual(self.talk(b, during=lambda: web.store.run("DELETE FROM sessions")), "closed")
