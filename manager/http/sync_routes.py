"""Routes: Civitai fetch, relink, bulk fetch and its progress, the metadata refresh and its progress, version lookups, the source registry and the source link."""
from __future__ import annotations

from aiohttp import web

from .common import success
from .detail_routes import json_body, posts
from .library_routes import LIBRARY_PREFIX, PREFIX, answers


def register_sync(routes: web.RouteTableDef, context) -> None:
    service = context.sync

    @posts(routes, f"/lm/{LIBRARY_PREFIX}/fetch-civitai")
    async def fetch(request: web.Request) -> web.Response:
        return web.json_response(await service.fetch(request.match_info["prefix"], await json_body(request)))

    @posts(routes, f"/lm/{LIBRARY_PREFIX}/relink-civitai")
    async def relink(request: web.Request) -> web.Response:
        return web.json_response(await service.relink(request.match_info["prefix"], await json_body(request)))

    @posts(routes, f"/lm/{PREFIX}/fetch-all-civitai")
    async def fetch_all(request: web.Request) -> web.Response:
        return web.json_response(await service.fetch_all(request.match_info["prefix"], await json_body(request)))

    @posts(routes, f"/lm/{PREFIX}/fetch-missing-previews")
    async def fetch_previews(request: web.Request) -> web.Response:
        return web.json_response(await service.fetch_previews(request.match_info["prefix"], await json_body(request)))

    @posts(routes, f"/lm/{PREFIX}/refresh-civitai-metadata")
    async def refresh_metadata(request: web.Request) -> web.Response:
        return web.json_response(await service.refresh_metadata(request.match_info["prefix"], await json_body(request)))

    @routes.get("/lm/refresh-civitai-metadata/progress")
    @answers
    async def refresh_progress(request: web.Request) -> web.Response:
        return web.json_response(service.refresh_progress())

    @routes.get(f"/lm/{PREFIX}/fetch-progress")
    @answers
    async def progress(request: web.Request) -> web.Response:
        return web.json_response(service.progress(request.match_info["prefix"]))

    @routes.get(f"/lm/{PREFIX}/civitai/versions/{{model_id}}")
    @answers
    async def versions(request: web.Request) -> web.Response:
        return web.json_response(await service.versions(request.match_info["prefix"], request.match_info["model_id"]))

    @routes.get(f"/lm/{PREFIX}/civitai/model/version/{{version_id}}")
    @answers
    async def version_info(request: web.Request) -> web.Response:
        return web.json_response(await service.version_info(request.match_info["prefix"], request.match_info["version_id"]))

    @posts(routes, f"/lm/{PREFIX}/updates/fetch-missing-license")
    async def licences(request: web.Request) -> web.Response:
        return web.json_response(await service.fill_licences(request.match_info["prefix"], await json_body(request)))

    @routes.get("/lm/model-sources")
    @answers
    async def model_sources(request: web.Request) -> web.Response:
        return web.json_response(service.sources())

    @routes.get("/lm/model-source-files")
    @answers
    async def model_source_files(request: web.Request) -> web.Response:
        return web.json_response(await service.source_files(request.query))

    @posts(routes, "/lm/set-hf-url")
    async def set_hf_url(request: web.Request) -> web.Response:
        return web.json_response(await service.link_source(await json_body(request)))

    @routes.get("/lm/metadata-fetch-candidates")
    @answers
    async def candidates(request: web.Request) -> web.Response:
        return web.json_response(await service.candidate_counts())
