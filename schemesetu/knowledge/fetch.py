"""Fetch an official page for ingestion.

A server that fetches addresses given to it can be turned against its own network, so this only talks HTTPS to Indian
government domains, checks that the name resolves to a public address, and re-checks after every redirect.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

ALLOWED = (".gov.in", ".nic.in")
MAX_BYTES = 15 * 1024 * 1024


class FetchError(ValueError):
    pass


def check_url(url: str, resolve: bool = True) -> None:
    parts = urlsplit(url)
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme != "https" or parts.username or parts.port not in (None, 443):
        raise FetchError("only plain https:// links are accepted")
    if not host.endswith(ALLOWED):
        raise FetchError("only official .gov.in and .nic.in sites can be fetched; upload the file instead")
    if resolve:
        try:
            addresses = {info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
        except OSError as exc:
            raise FetchError("the site could not be found") from exc
        if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
            raise FetchError("the site does not resolve to a public address")


def fetch(url: str) -> tuple[bytes, str]:
    """Download a page or PDF. Returns (content, final URL)."""
    import httpx

    with httpx.Client(timeout=30, follow_redirects=False, headers={"User-Agent": "SchemeSetu/2.0"}) as client:
        for _ in range(4):
            check_url(url)
            try:
                with client.stream("GET", url) as resp:
                    if resp.is_redirect:
                        url = urljoin(url, resp.headers.get("location", ""))
                        continue
                    if resp.status_code != 200:
                        raise FetchError(f"the site answered with status {resp.status_code}")
                    data = bytearray()
                    for block in resp.iter_bytes():
                        data += block
                        if len(data) > MAX_BYTES:
                            raise FetchError("the document is too large")
                    return bytes(data), url
            except httpx.HTTPError as exc:
                raise FetchError("the site did not respond") from exc
    raise FetchError("too many redirects")
