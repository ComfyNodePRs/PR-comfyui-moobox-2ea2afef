"""Request guard rules for state-changing GET routes (ui/README.md, "Request guard"). No ComfyUI imports."""
from __future__ import annotations

import re
from collections.abc import Mapping
from urllib.parse import urlsplit

CLIENT_HEADER = "X-LM-Client"
BLOCKED_BODY = {
    "success": False,
    "error": "Cross-site request blocked by MooBox LM: send the request from the MooBox LM page or the browser extension.",
    "code": "csrf_blocked",
}
EXTENSION_SCHEMES = ("chrome-extension", "moz-extension", "safari-web-extension")
CLIENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def is_allowed(headers: Mapping[str, str]) -> bool:
    """Apply the rules in order to the headers of a GET or HEAD request; the lookup must ignore header case."""
    fetch_site = (headers.get("Sec-Fetch-Site") or "").strip().lower()
    origin = headers.get("Origin")
    if fetch_site in ("same-origin", "none"):
        return True
    if origin and urlsplit(origin).scheme.lower() in EXTENSION_SCHEMES:
        return True
    if CLIENT_ID.match(headers.get(CLIENT_HEADER) or "") and (not origin or same_host(origin, headers.get("Host") or "")):
        return True
    return not fetch_site and not origin


def same_host(origin: str, host: str) -> bool:
    """Host and port of the origin equal the request's own Host; the scheme is ignored and `null` never matches."""
    if not host or origin.strip().lower() == "null":
        return False
    parts = urlsplit(origin)
    return bool(parts.hostname) and parts.netloc.rsplit("@", 1)[-1].lower() == host.strip().lower()
