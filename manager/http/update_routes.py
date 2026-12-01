"""Routes: the update overview, old versions, the stored versions of a model, the check and the ignore lists. None needs the request guard."""
from __future__ import annotations

from aiohttp import web

from .common import success
from .detail_routes import json_body
from .library_routes import PREFIX, answers


def register_updates(routes: web.RouteTableDef, context) -> None:
    service = context.updates

    @routes.get(f"/lm/{PREFIX}/updates/overview")
    @answers
    async def overview(request: web.Request) -> web.Response:
        return success(**await service.overview(request.match_info["prefix"]))

    @routes.get(f"/lm/{PREFIX}/updates/old-versions")
    @answers
    async def old_versions(request: web.Request) -> web.Response:
        return success(**await service.old_versions(request.match_info["prefix"]))

    @routes.get(f"/lm/{PREFIX}/updates/versions/{{model_id}}")
    @answers
    async def versions(request: web.Request) -> web.Response:
        return success(**await service.versions(request.match_info["prefix"], request.match_info["model_id"]))

    @routes.post(f"/lm/{PREFIX}/updates/refresh")
    @answers
    async def refresh(request: web.Request) -> web.Response:
        answer = await service.refresh(request.match_info["prefix"], await json_body(request), context.sync.requester, context.sync.civitai, context.sync.convert)
        return web.json_response(answer)

    @routes.post(f"/lm/{PREFIX}/updates/ignore-version")
    @answers
    async def ignore_version(request: web.Request) -> web.Response:
        return success(**await service.ignore_version(request.match_info["prefix"], await json_body(request)))

    @routes.post(f"/lm/{PREFIX}/updates/ignore")
    @answers
    async def ignore(request: web.Request) -> web.Response:
        return success(**await service.ignore_model(request.match_info["prefix"], await json_body(request)))
