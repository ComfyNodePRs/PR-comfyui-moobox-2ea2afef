"""Routes: the seven statistics answers (read only) and the usage collector."""
from __future__ import annotations

from aiohttp import web

from ..core import stats
from ..core.usage import day_of
from .detail_routes import posts
from .library_routes import answers


def register_stats(routes: web.RouteTableDef, context) -> None:
    usage = context.usage

    async def answer(compute) -> web.Response:
        settings = await context.settings.get()
        today = day_of(usage.now())
        return web.json_response({"success": True, "data": await context.library.read(lambda connection: compute(connection, settings, today))})

    @routes.get("/lm/stats/collection-overview")
    @answers
    async def collection_overview(request: web.Request) -> web.Response:
        return await answer(lambda connection, settings, today: stats.overview(connection, settings))

    @routes.get("/lm/stats/usage-analytics")
    @answers
    async def usage_analytics(request: web.Request) -> web.Response:
        return await answer(lambda connection, settings, today: stats.usage_analytics(connection, settings, today))

    @routes.get("/lm/stats/model-usage-list")
    @answers
    async def model_usage_list(request: web.Request) -> web.Response:
        return await answer(lambda connection, settings, today: stats.model_usage_list(connection, settings, request.query))

    @routes.get("/lm/stats/base-model-distribution")
    @answers
    async def base_model_distribution(request: web.Request) -> web.Response:
        return await answer(lambda connection, settings, today: stats.base_model_distribution(connection, settings))

    @routes.get("/lm/stats/tag-analytics")
    @answers
    async def tag_analytics(request: web.Request) -> web.Response:
        return await answer(lambda connection, settings, today: stats.tag_analytics(connection, settings))

    @routes.get("/lm/stats/storage-analytics")
    @answers
    async def storage_analytics(request: web.Request) -> web.Response:
        return await answer(lambda connection, settings, today: stats.storage_analytics(connection, settings))

    @routes.get("/lm/stats/insights")
    @answers
    async def insights(request: web.Request) -> web.Response:
        return await answer(lambda connection, settings, today: {"insights": stats.insights(stats.overview(connection, settings))})

    @posts(routes, "/lm/usage/record")
    async def record(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            body = None
        return web.json_response(await usage.record(body))
