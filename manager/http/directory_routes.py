"""Routes: the directory picker, the path check, the settings folder and the environment."""
from __future__ import annotations

import asyncio
import os

from aiohttp import web

from ..core.directories import Directories, environment
from ..core.sidecar import DetailError
from .common import failure, success
from .detail_routes import json_body, posts
from .library_routes import answers

CODED = ("create-directory", "validate-path")


def coded(handler):
    """D2 and D3 carry `error_code` next to `code`: the picker reads that key."""
    async def wrapper(request: web.Request) -> web.StreamResponse:
        try:
            return await handler(request)
        except DetailError as error:
            return failure(str(error), error.status, error.code, {"error_code": error.code})
    wrapper.__name__ = handler.__name__
    return wrapper


def register_directories(routes: web.RouteTableDef, context) -> None:
    async def directories() -> Directories:
        settings = await context.settings.get()
        roots = [root.path for group in context.library.roots(settings).values() for root in group]
        for extra in (context.recipes.root_of(settings), settings.get("example_images_path")):
            if extra:
                roots.append(extra)
        return Directories(lambda: roots)

    @posts(routes, "/lm/browse-directory")
    async def browse(request: web.Request) -> web.Response:
        body = await json_body(request)
        service = await directories()
        return success(**await asyncio.to_thread(service.browse, body.get("path", "")))

    @posts(routes, "/lm/create-directory")
    @coded
    async def create(request: web.Request) -> web.Response:
        body = await json_body(request)
        service = await directories()
        return success(**await asyncio.to_thread(service.create, body.get("path"), body.get("name")))

    @posts(routes, "/lm/validate-path")
    @coded
    async def validate(request: web.Request) -> web.Response:
        body = await json_body(request)
        service = await directories()
        return success(**await asyncio.to_thread(service.validate, body.get("path"), body.get("expect")))

    @posts(routes, "/lm/settings/open-location")
    async def open_location(request: web.Request) -> web.Response:
        folder = os.path.dirname(context.detail.tmp_dir).replace("\\", "/")
        return success(**await asyncio.to_thread(context.detail.locations.show, folder, context.detail.peer_of(request), request.headers))

    @routes.get("/lm/environment")
    @answers
    async def get_environment(request: web.Request) -> web.Response:
        return success(environment=environment(context.library.standalone, context.library.versions))
