"""Routes: reconnect, re-match, re-import, duplicates and batch import of recipes."""
from __future__ import annotations

import json

from aiohttp import web

from ..core.recipes import invalid
from .common import success
from .detail_routes import posts
from .library_routes import answers


async def optional_body(request: web.Request):
    """An absent or empty body equals `{}` (C7); a body that is not JSON stays an error."""
    text = (await request.text()).strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except ValueError:
        raise invalid("The request body is not valid JSON.") from None


async def required_body(request: web.Request):
    try:
        return await request.json()
    except ValueError:
        raise invalid("The request body is not valid JSON.") from None


def register_recipe_secondary(routes: web.RouteTableDef, context) -> None:
    service = context.recipes_secondary

    def reading(path: str):
        def decorate(handler):
            return routes.get(path)(answers(handler))
        return decorate

    @reading("/lm/recipe/{id}/lora/{index}/reconnect-suggestions")
    async def lora_suggestions(request: web.Request) -> web.Response:
        text = request.match_info["index"]
        if not text.isdigit():
            raise invalid("index must be a whole number of 0 or more.")
        return success(**await service.suggestions("lora", request.match_info["id"], int(text), request.query.get("query")))

    @reading("/lm/recipe/{id}/checkpoint/reconnect-suggestions")
    async def checkpoint_suggestions(request: web.Request) -> web.Response:
        return success(**await service.suggestions("checkpoint", request.match_info["id"], None, request.query.get("query")))

    @posts(routes, "/lm/recipe/lora/reconnect")
    async def lora_reconnect(request: web.Request) -> web.Response:
        return success(**await service.reconnect("lora", await required_body(request)))

    @posts(routes, "/lm/recipe/lora/restore")
    async def lora_restore(request: web.Request) -> web.Response:
        return success(**await service.restore("lora", await required_body(request)))

    @posts(routes, "/lm/recipe/checkpoint/reconnect")
    async def checkpoint_reconnect(request: web.Request) -> web.Response:
        return success(**await service.reconnect("checkpoint", await required_body(request)))

    @posts(routes, "/lm/recipe/checkpoint/restore")
    async def checkpoint_restore(request: web.Request) -> web.Response:
        return success(**await service.restore("checkpoint", await required_body(request)))

    @posts(routes, "/lm/recipe/{id}/rematch")
    async def rematch_one(request: web.Request) -> web.Response:
        return success(**await service.rematch_single(request.match_info["id"], await optional_body(request)))

    @posts(routes, "/lm/recipes/rematch")
    async def rematch_start(request: web.Request) -> web.Response:
        return success(**await service.rematch_start(await optional_body(request)))

    @reading("/lm/recipes/rematch-progress")
    async def rematch_progress(request: web.Request) -> web.Response:
        return success(**service.rematch_progress())

    @posts(routes, "/lm/recipes/cancel-rematch")
    async def rematch_cancel(request: web.Request) -> web.Response:
        return success(**service.rematch_cancel())

    @posts(routes, "/lm/recipes/rematch-bulk")
    async def rematch_bulk(request: web.Request) -> web.Response:
        return success(**await service.rematch_bulk(await required_body(request)))

    @posts(routes, "/lm/recipe/{id}/reimport")
    async def reimport(request: web.Request) -> web.Response:
        return success(**await service.reimport(request.match_info["id"]))

    @reading("/lm/recipes/find-duplicates")
    async def duplicates(request: web.Request) -> web.Response:
        return success(**await service.duplicates(request.query.get("include_prompt", "").lower() in ("1", "true")))

    @posts(routes, "/lm/recipes/batch-import/start")
    async def batch_start(request: web.Request) -> web.Response:
        return success(**await service.batch_start(await required_body(request)))

    @posts(routes, "/lm/recipes/batch-import/directory")
    async def batch_directory(request: web.Request) -> web.Response:
        return success(**await service.batch_directory(await required_body(request)))

    @reading("/lm/recipes/batch-import/progress")
    async def batch_progress(request: web.Request) -> web.Response:
        return success(**service.batch_progress(request.query.get("operation_id")))

    @posts(routes, "/lm/recipes/batch-import/cancel")
    async def batch_cancel(request: web.Request) -> web.Response:
        return success(**service.batch_cancel(await required_body(request)))
