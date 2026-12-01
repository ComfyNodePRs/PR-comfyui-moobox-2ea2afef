"""Routes: the sidecar migration, its progress and the central folder's location."""
from __future__ import annotations

from aiohttp import web

from .common import success
from .detail_routes import json_body, posts
from .library_routes import answers


def register_sidecars(routes: web.RouteTableDef, context) -> None:
    service = context.sidecars

    @posts(routes, "/lm/sidecars/migrate")
    async def migrate(request: web.Request) -> web.Response:
        """A finished run with problems is 400 with the full result and no `error` key; a refusal is 400 with `error` and `code`."""
        result = await service.migrate(await json_body(request))
        return web.json_response(result, status=200 if result["success"] else 400)

    @routes.get("/lm/sidecars/migrate/status")
    @answers
    async def status(request: web.Request) -> web.Response:
        return success(**service.status())

    @posts(routes, "/lm/sidecars/open-location")
    async def open_location(request: web.Request) -> web.Response:
        return success(**await service.open_location(request))
