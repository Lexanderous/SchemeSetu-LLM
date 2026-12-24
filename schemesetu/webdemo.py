"""Runs the complete FastAPI application inside a browser tab, for the static demo.

The static build (scripts/build_static_demo.py) loads this module with Pyodide. Requests from the interface go straight
to the ASGI application instead of over a network, so the demo is the real service: same routes, rules, search, accounts
and encryption, on an in-memory SQLite database that disappears with the tab. Not available there: OCR of photos and
scans, language models, and fetching web pages.
"""

from __future__ import annotations

import asyncio
import os
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import unquote

DEMO_SETTINGS = {
    "DATABASE_URL": "sqlite://",
    "SCHEMESETU_DEMO": "1",
    "SCHEMESETU_JOBS": "inline",
    "SCHEMESETU_POPULATION": "600",
    "SCHEMESETU_RATE_LIMITS": "0",  # one visitor, on their own machine
    "SCHEMESETU_STORAGE_DIR": "/tmp/schemesetu",
}


def _run_in_event_loop() -> None:
    """A browser tab has no threads. Handlers that would use one run in the event loop instead."""
    import anyio.to_thread

    async def run_sync(func: Any, *args: Any, **_options: Any) -> Any:
        return func(*args)

    anyio.to_thread.run_sync = run_sync


class LocalServer:
    """Speaks ASGI to the application and keeps the session cookie, as a browser and a server would together."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.cookies: dict[str, str] = {}
        self._lifespan: Any = None

    async def start(self) -> None:
        self._lifespan = self.app.router.lifespan_context(self.app)
        await self._lifespan.__aenter__()

    async def stop(self) -> None:
        await self._lifespan.__aexit__(None, None, None)

    def _remember(self, headers: list[tuple[bytes, bytes]]) -> None:
        for name, value in headers:
            if name.lower() == b"set-cookie":
                for key, morsel in SimpleCookie(value.decode("latin-1")).items():
                    if morsel["max-age"] == "0" or not morsel.value:
                        self.cookies.pop(key, None)
                    else:
                        self.cookies[key] = morsel.value

    async def handle(
        self, method: str, target: str, headers: dict[str, str], body: bytes = b""
    ) -> tuple[int, dict[str, str], bytes]:
        path, _, query = target.partition("?")
        raw = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]
        raw.append((b"host", b"localhost"))
        raw.append((b"content-length", str(len(body)).encode()))
        if self.cookies:
            raw.append((b"cookie", "; ".join(f"{k}={v}" for k, v in self.cookies.items()).encode("latin-1")))
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
            "path": unquote(path), "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
            "headers": raw, "client": ("127.0.0.1", 0), "server": ("localhost", 80), "state": {},
        }  # fmt: skip
        sent = False
        finished = asyncio.Event()
        status, reply_headers, chunks = 500, [], []

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            await finished.wait()  # "disconnected" would cancel a streamed answer
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            nonlocal status, reply_headers
            if message["type"] == "http.response.start":
                status, reply_headers = message["status"], message["headers"]
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if not message.get("more_body"):
                    finished.set()

        await self.app(scope, receive, send)
        self._remember(reply_headers)
        plain = {k.decode("latin-1"): v.decode("latin-1") for k, v in reply_headers if k.lower() != b"set-cookie"}
        return status, plain, b"".join(chunks)


async def start() -> LocalServer:
    """Entry point for boot.js."""
    os.environ.update(DEMO_SETTINGS)
    _run_in_event_loop()
    from schemesetu.api.app import app  # reads the settings above

    server = LocalServer(app)
    await server.start()
    return server
