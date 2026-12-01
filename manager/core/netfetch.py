"""Fetching one preview image from a URL the user typed, with SSRF protection. No ComfyUI imports.

Any http(s) host is allowed because the user starts the action (AGENTS.md), but every address it resolves to must be
public and the connection goes to an address that was checked, also after each redirect. No cookies, credentials or
API keys are sent, and the content type is decided from the bytes.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from .previews import limit_for
from .sidecar import DetailError

MAX_URL = 2000
MAX_REDIRECTS = 3
CONNECT_TIMEOUT = 10
TOTAL_TIMEOUT = 60
USER_AGENT = "MooBox-LM"


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    chunks: Iterator[bytes]
    close: Callable[[], None] = lambda: None


def forbidden(message: str) -> DetailError:
    return DetailError("forbidden_url", message, 400)


def check_url(url: str) -> tuple[str, str, str]:
    """(scheme, host, path with query) of an acceptable URL; raises forbidden_url."""
    if not isinstance(url, str) or not url or len(url) > MAX_URL:
        raise forbidden("The image address is empty or too long.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise forbidden("The image address is not valid.") from None
    default = {"http": 80, "https": 443}.get(parts.scheme)
    if default is None or parts.username or parts.password or port not in (None, default) or not parts.hostname:
        raise forbidden("Only plain http or https addresses on the default port, without credentials, are accepted.")
    return parts.scheme, parts.hostname.lower().rstrip("."), (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


def check_addresses(addresses: Iterable[str]) -> list[str]:
    """Every address must be public; an IPv4-mapped IPv6 address is judged by its IPv4 address."""
    checked = []
    for text in addresses:
        try:
            address = ipaddress.ip_address(text)
        except ValueError:
            raise forbidden("The host resolves to an invalid address.") from None
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global or address.is_multicast:
            raise forbidden("The host resolves to a private or reserved address.")
        checked.append(str(address))
    if not checked:
        raise forbidden("The host does not resolve.")
    return checked


def system_resolver(host: str) -> list[str]:
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})
    except OSError:
        return []


def connector(scheme: str, host: str, address: str, path: str, headers: dict, timeout: float) -> Response:
    """GET to an address that was checked; over TLS the certificate is verified against the host name."""
    context = ssl.create_default_context()
    port = 443 if scheme == "https" else 80

    class Pinned(http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection):
        def connect(self):
            sock = socket.create_connection((address, port), timeout=CONNECT_TIMEOUT)
            self.sock = context.wrap_socket(sock, server_hostname=host) if scheme == "https" else sock

    connection = Pinned(host, port, timeout=timeout)
    try:
        connection.request("GET", path, headers={"Host": host, "User-Agent": USER_AGENT, "Accept": "image/*,video/*", **headers})
        reply = connection.getresponse()
    except (OSError, http.client.HTTPException) as error:
        connection.close()
        raise DetailError("download_failed", f"The download failed: {error}", 502) from None

    def chunks():
        while block := reply.read(1 << 16):
            yield block
    return Response(reply.status, {key.lower(): value for key, value in reply.getheaders()}, chunks(), connection.close)


def download(url: str, destination: str, resolver: Callable = system_resolver, connect: Callable = connector,
             clock: Callable[[], float] = time.monotonic) -> int:
    """Download a URL into `destination` and return its size. Nothing is written before every check passed."""
    deadline = clock() + TOTAL_TIMEOUT
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        scheme, host, path = check_url(current)
        address = check_addresses(resolver(host))[0]
        remaining = max(1.0, deadline - clock())
        try:
            reply = connect(scheme, host, address, path, {}, remaining)
        except DetailError:
            raise
        except Exception as error:
            raise DetailError("download_failed", f"The download failed: {error}", 502) from None
        try:
            if reply.status in (301, 302, 303, 307, 308):
                location = reply.headers.get("location")
                if not location:
                    raise DetailError("download_failed", f"The download failed: status {reply.status} without a location.", 502)
                current = urljoin(current, location)
                continue
            if reply.status != 200:
                raise DetailError("download_failed", f"The download failed: status {reply.status}.", 502)
            return _store(reply, destination, deadline, clock)
        finally:
            reply.close()
    raise DetailError("download_failed", "The download failed: too many redirects.", 502)


def _store(reply: Response, destination: str, deadline: float, clock: Callable[[], float]) -> int:
    total = 0
    limit = None
    head = b""
    try:
        with open(destination, "wb") as file:
            for block in reply.chunks:
                if clock() > deadline:
                    raise DetailError("download_failed", "The download failed: timeout.", 502)
                total += len(block)
                if limit is None:
                    head += block
                    if len(head) >= 16:
                        limit = limit_for(head)
                if limit is not None and total > limit:
                    raise DetailError("too_large", "The file is too large.", 413)
                file.write(block)
            if limit is None and total > limit_for(head):
                raise DetailError("too_large", "The file is too large.", 413)
    except DetailError:
        raise
    except OSError as error:
        raise DetailError("download_failed", f"The download failed: {error}", 502) from None
    return total
