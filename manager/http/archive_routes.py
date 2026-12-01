"""Routes: the metadata archive status, its download from the configured address and its removal."""
from __future__ import annotations

from aiohttp import web

from .common import success
from .detail_routes import posts
from .library_routes import answers


def register_archive(routes: web.RouteTableDef, context) -> None:
    service = context.sync.archive

    @routes.get("/lm/metadata-archive-status")
    @answers
    async def status(request: web.Request) -> web.Response:
        return success(**await service.status())

    @posts(routes, "/lm/download-metadata-archive")
    async def download(request: web.Request) -> web.Response:
        return success(**await service.download(context.downloads, request.query.get("download_id")))

    @posts(routes, "/lm/remove-metadata-archive")
    async def remove(request: web.Request) -> web.Response:
        return success(**await service.remove())
