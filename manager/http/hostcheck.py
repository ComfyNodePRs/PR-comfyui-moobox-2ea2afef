"""The Host check: a request whose Host is a domain name that is neither loopback nor listed in `allowed_hosts` answers 403 host_not_allowed (anti DNS rebinding)."""
from __future__ import annotations

import ipaddress
import os
import re

from aiohttp import web

from .common import failure

ENV_NAME = "MOOBOX_ALLOWED_HOSTS"
SAFE = re.compile(r"[^A-Za-z0-9.\-_:\[\]]")


def host_of(header: str) -> str:
    """The host name of a Host header without its port, lower case; IPv6 literals lose their brackets."""
    value = header.strip().lower()
    if value.startswith("["):
        return value[1:value.find("]")] if "]" in value else value[1:]
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def is_allowed(header: str | None, extra: set[str]) -> bool:
    if not header:
        return True
    host = host_of(header)
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    return host == "localhost" or host.endswith(".localhost") or host in extra


def configured(settings: dict) -> set[str]:
    listed = [*(settings.get("allowed_hosts") or []), *os.environ.get(ENV_NAME, "").split(",")]
    return {host_of(entry) for entry in listed if entry.strip()}


def checked(handler, context):
    """The handler behind the Host check; it runs on every route of the manager, reads included."""
    async def wrapper(request: web.Request) -> web.StreamResponse:
        if not is_allowed(request.headers.get("Host"), configured(await context.settings.get())):
            host = SAFE.sub("", host_of(request.headers.get("Host", "")))
            return failure(f"Host not allowed: {host}. Add it to the MooBox LM setting allowed_hosts if you access ComfyUI through this hostname.", 403, "host_not_allowed")
        return await handler(request)
    return wrapper
