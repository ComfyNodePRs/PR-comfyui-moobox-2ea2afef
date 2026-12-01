"""aiohttp adapter of the request guard."""
from __future__ import annotations

from aiohttp import web

from ..core.guard import BLOCKED_BODY, is_allowed


def guard_write(request: web.Request) -> web.Response | None:
    """The cross-site check for state-changing POST routes: the same rules as for guarded GET routes, whatever the method."""
    return None if is_allowed(request.headers) else web.json_response(BLOCKED_BODY, status=403)


def guard(request: web.Request) -> web.Response | None:
    """None when the request may proceed, else the 403 answer. Call it at the top of a guarded GET handler."""
    if request.method in ("GET", "HEAD") and not is_allowed(request.headers):
        return web.json_response(BLOCKED_BODY, status=403)
    return None
