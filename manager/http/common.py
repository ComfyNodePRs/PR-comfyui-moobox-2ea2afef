"""Helpers shared by the route modules."""
from __future__ import annotations

from aiohttp import web


def failure(message: str, status: int = 400, code: str | None = None, extra: dict | None = None, headers: dict | None = None) -> web.Response:
    body = {"success": False, "error": message}
    if code:
        body["code"] = code
    if extra:
        body.update(extra)
    return web.json_response(body, status=status, headers=headers)


def success(**fields) -> web.Response:
    return web.json_response({"success": True, **fields})
