"""Routes: facets, option lists, excluded, priority tags, presence check and tool lists. All read-only."""
from __future__ import annotations

import asyncio

from aiohttp import web

from .common import success
from .library_routes import LIBRARY_PREFIX, PREFIX, answers


def register_filters(routes: web.RouteTableDef, context) -> None:
    service = context.library

    @routes.get(f"/lm/{LIBRARY_PREFIX}/facets")
    @answers
    async def facets(request: web.Request) -> web.Response:
        return success(**await service.facets(request.match_info["prefix"], request.query))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/base-models")
    @answers
    async def base_models(request: web.Request) -> web.Response:
        return success(base_models=await service.options(request.match_info["prefix"], "base-models", request.query))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/top-tags")
    @answers
    async def top_tags(request: web.Request) -> web.Response:
        return success(tags=await service.options(request.match_info["prefix"], "top-tags", request.query))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/model-types")
    @answers
    async def model_types(request: web.Request) -> web.Response:
        return success(model_types=await service.options(request.match_info["prefix"], "model-types", request.query))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/search-tags")
    @answers
    async def search_tags(request: web.Request) -> web.Response:
        return success(tags=await service.options(request.match_info["prefix"], "search-tags", request.query))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/excluded")
    @answers
    async def excluded(request: web.Request) -> web.Response:
        return success(**await service.excluded(request.match_info["prefix"], request.query))

    @routes.get("/lm/priority-tags")
    @answers
    async def priority_tags(request: web.Request) -> web.Response:
        return success(tags=await service.priority_tags())

    @routes.get("/lm/check-models-exist")
    @answers
    async def check_models_exist(request: web.Request) -> web.Response:
        results = await service.check_models_exist(request.query.get("modelIds"))
        downloaded = await asyncio.to_thread(context.downloads.store.downloaded_versions, [item["modelId"] for item in results if not item["versions"]])
        for item in results:
            item["downloadedVersionIds"] = downloaded.get(item["modelId"], [])
        return success(results=results)

    @routes.get("/lm/loras/active-filters")
    @answers
    async def active_filters(request: web.Request) -> web.Response:
        return success(filters={})

    @routes.get(f"/lm/{PREFIX}/find-duplicates")
    @answers
    async def find_duplicates(request: web.Request) -> web.Response:
        groups = await service.tool_list(request.match_info["prefix"], "duplicates")
        return success(duplicates=groups, count=len(groups))

    @routes.get(f"/lm/{PREFIX}/find-filename-conflicts")
    @answers
    async def find_filename_conflicts(request: web.Request) -> web.Response:
        groups = await service.tool_list(request.match_info["prefix"], "conflicts")
        return success(conflicts=groups, count=len(groups))
