"""Passes the terminal on to the container gigglescope-terminal.

GiggleScope itself runs nothing: it checks the sign-in and connects the browser with the socket file
of ttyd. Signing in to the server is done over there by ssh with a key and its passphrase.
"""
import asyncio
import socket
import time

from starlette.websockets import WebSocketDisconnect
from websockets.asyncio.client import unix_connect
from websockets.exceptions import ConnectionClosed, WebSocketException

import config

SOCK = config.TERMINAL_SOCKET
IDLE = config.TERMINAL_IDLE
PATHS = {"/terminal/": "text/html", "/terminal/token": "application/json"}
# ttyd ships scripts and styles inside the page itself
CSP = "default-src 'none'; script-src 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"


def fetch(path):
    """Fetches a page from ttyd."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(8)
        s.connect(SOCK)
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode())
        raw = b""
        while part := s.recv(65536):
            raw += part
            head, sep, body = raw.partition(b"\r\n\r\n")
            size = [int(x.split(b":")[1]) for x in head.split(b"\r\n") if x.lower().startswith(b"content-length:")]
            if sep and size and len(body) >= size[0]:
                break
    if not sep or b" 200 " not in head.split(b"\r\n")[0]:
        raise OSError("ttyd does not answer")
    return body


async def bridge(ws, who, allowed):
    """Connects browser and ttyd until one side hangs up, nothing happens for long or the sign-in is no longer valid."""
    protocols = [p for p in ws.scope.get("subprotocols", []) if p == "tty"]
    try:
        up = await unix_connect(SOCK, f"ws://{ws.headers['host']}/terminal/ws", origin=ws.headers.get("origin"), subprotocols=protocols or None, compression=None, max_size=None, open_timeout=8)
    except (OSError, TimeoutError, WebSocketException):
        return await ws.close(1011)
    start = last = time.time()

    async def down():
        """From the server to the browser."""
        nonlocal last
        async for m in up:
            last = time.time()
            await (ws.send_text(m) if isinstance(m, str) else ws.send_bytes(m))

    async def keys():
        """From the browser to the server."""
        nonlocal last
        while True:
            m = await ws.receive()
            if m["type"] == "websocket.disconnect":
                return
            last = time.time()
            await up.send(m["bytes"] if m.get("bytes") is not None else m["text"])

    async def watch():
        """Ends an idle terminal and one whose user was signed out."""
        while time.time() - last < IDLE and await asyncio.to_thread(allowed):
            await asyncio.sleep(10)

    print(f"Terminal opened: {who}", flush=True)
    jobs = []
    try:
        await ws.accept(protocols[0] if protocols else None)
        jobs = [asyncio.create_task(f()) for f in (down, keys, watch)]
        await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for j in jobs:
            j.cancel()
        # Broken connections are the normal end here
        for r in await asyncio.gather(*jobs, return_exceptions=True):
            if isinstance(r, Exception) and not isinstance(r, (ConnectionClosed, WebSocketDisconnect, RuntimeError)):
                print(f"Terminal: {type(r).__name__}", flush=True)
        await up.close()
        try:
            await ws.close(1000)   # close cleanly so that the browser does not reconnect on its own
        except RuntimeError:
            pass   # the browser was faster
        print(f"Terminal closed: {who}, {int(time.time() - start) // 60} min", flush=True)
