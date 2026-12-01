"""Routes: the recipes list, detail, tags, edit, delete, move, analysis and save. Fixed paths are registered before the `{id}` ones."""
from __future__ import annotations

import functools
import json

from aiohttp import web

from ..core.recipe_analysis import NO_METADATA, decode_base64
from ..core.recipes import clean_tags, invalid
from ..core.sidecar import DetailError
from .common import success
from .guard import guard, guard_write
from .library_routes import answers

TEXT_PART_LIMIT = 5_000_000


async def body_of(request: web.Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise invalid("The request body is not valid JSON.")
    return body


def register_recipes(routes: web.RouteTableDef, context) -> None:
    service, analysis = context.recipes, context.recipe_analysis

    def reading(method: str, path: str):
        def decorate(handler):
            @answers
            @functools.wraps(handler)
            async def wrapper(request: web.Request) -> web.Response:
                return await handler(request)
            return routes.route(method, path)(wrapper)
        return decorate

    def writing(method: str, path: str):
        def decorate(handler):
            @answers
            @functools.wraps(handler)
            async def wrapper(request: web.Request) -> web.Response:
                blocked = guard_write(request)
                return blocked if blocked is not None else await handler(request)
            return routes.route(method, path)(wrapper)
        return decorate

    @reading("GET", "/lm/recipes")
    async def listing(request: web.Request) -> web.Response:
        return success(**await service.list(request.query))

    @reading("GET", "/lm/recipes/top-tags")
    async def top_tags(request: web.Request) -> web.Response:
        return success(tags=await service.top_tags(request.query))

    @reading("GET", "/lm/recipes/search-tags")
    async def search_tags(request: web.Request) -> web.Response:
        return success(tags=await service.search_tags(request.query))

    @reading("GET", "/lm/recipes/base-models")
    async def base_models(request: web.Request) -> web.Response:
        return success(base_models=await service.base_models(request.query))

    @reading("GET", "/lm/recipes/roots")
    async def roots(request: web.Request) -> web.Response:
        return success(roots=await service.roots())

    @reading("GET", "/lm/recipes/unified-folder-tree")
    async def tree(request: web.Request) -> web.Response:
        return success(tree=await service.tree())

    @reading("GET", "/lm/recipes/for-lora")
    async def for_lora(request: web.Request) -> web.Response:
        return success(recipes=await service.for_lora(request.query))

    @routes.get("/lm/recipes/scan")
    @answers
    async def scan(request: web.Request) -> web.Response:
        blocked = guard(request)
        return blocked if blocked is not None else success(**await service.scan())

    @writing("POST", "/lm/recipes/bulk-delete")
    async def bulk_delete(request: web.Request) -> web.Response:
        ids = (await body_of(request)).get("recipe_ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 1000 or not all(isinstance(item, str) for item in ids):
            raise invalid("recipe_ids must be 1 to 1000 text values.")
        return success(**await service.delete(ids, False))

    @writing("POST", "/lm/recipe/move")
    async def move(request: web.Request) -> web.Response:
        body = await body_of(request)
        if not isinstance(body.get("recipe_id"), str):
            raise invalid("recipe_id is required.")
        return success(**await service.move(body["recipe_id"], body.get("target_path")))

    @writing("POST", "/lm/recipes/move-bulk")
    async def move_bulk(request: web.Request) -> web.Response:
        body = await body_of(request)
        ids = body.get("recipe_ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 1000 or not all(isinstance(item, str) for item in ids):
            raise invalid("recipe_ids must be 1 to 1000 text values.")
        return success(**await service.move_bulk(ids, body.get("target_path")))

    @reading("GET", "/lm/recipe/{id}")
    async def detail(request: web.Request) -> web.Response:
        return success(**await service.detail(request.match_info["id"]))

    @reading("GET", "/lm/recipe/{id}/syntax")
    async def syntax(request: web.Request) -> web.Response:
        return success(syntax=await service.syntax(request.match_info["id"]))

    @writing("PUT", "/lm/recipe/{id}/update")
    async def update(request: web.Request) -> web.Response:
        return success(**await service.update(request.match_info["id"], await body_of(request)))

    @writing("DELETE", "/lm/recipe/{id}")
    async def delete(request: web.Request) -> web.Response:
        return success(**await service.delete([request.match_info["id"]], True))

    @writing("POST", "/lm/recipe/{id}/opened")
    async def opened(request: web.Request) -> web.Response:
        await service.opened(request.match_info["id"])
        return success()

    def analysis_answer(answer: dict) -> web.Response:
        return web.json_response({"success": True, **answer})

    @writing("POST", "/lm/recipes/analyze-image")
    async def analyze_image(request: web.Request) -> web.Response:
        temp, meta, level = None, None, None
        try:
            if request.content_type.startswith("multipart/"):
                reader = await request.multipart()
                while (part := await reader.next()) is not None:
                    if part.name == "image":
                        temp = await analysis.temp_from_upload(part)
                        break
                if temp is None:
                    raise invalid("The request has no image part.")
                channel = "upload"
            else:
                body = await body_of(request)
                if "url" not in body:
                    raise invalid("Send an image or a url.")
                temp, meta, level = await analysis.fetch_url(body["url"])
                channel = "url"
            return analysis_answer(await analysis.analyze(temp, channel, meta, level))
        finally:
            analysis.remove(temp)

    @writing("POST", "/lm/recipes/analyze-local-image")
    async def analyze_local(request: web.Request) -> web.Response:
        body = await body_of(request)
        path = await analysis.local_path(body.get("path"))
        return analysis_answer(await analysis.analyze(path, "local"))

    @writing("POST", "/lm/recipes/save")
    async def save(request: web.Request) -> web.Response:
        if not request.content_type.startswith("multipart/"):
            raise invalid("Send multipart/form-data.")
        temp, text = None, {}
        try:
            reader = await request.multipart()
            while (part := await reader.next()) is not None:
                if part.name == "image" and temp is None:
                    temp = await analysis.temp_from_upload(part)
                elif part.name in ("name", "tags", "metadata", "image_base64"):
                    value = await part.text()
                    if part.name == "metadata" and len(value.encode("utf-8")) > TEXT_PART_LIMIT:
                        raise DetailError("too_large", "metadata is too large.", 413)
                    text[part.name] = value
            from_base64 = False
            if temp is None and "image_base64" in text:
                data = decode_base64(text["image_base64"])
                temp = analysis.detail.temp_path("recipe-save")
                with open(temp, "wb") as file:
                    file.write(data)
                from_base64 = True
            if temp is None:
                raise invalid("An image is required.")
            name = text.get("name", "").strip()
            if not 1 <= len(name) <= 500:
                raise invalid("name must be 1 to 500 characters.")
            try:
                tags = json.loads(text.get("tags", "[]"))
            except ValueError:
                tags = None
            if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
                raise invalid("tags must be a JSON list of text values.")
            try:
                metadata = json.loads(text["metadata"]) if "metadata" in text else None
            except ValueError:
                metadata = None
            if not isinstance(metadata, dict):
                raise invalid("metadata must be a JSON object.")
            return success(**await analysis.save({"name": name, "tags": clean_tags(tags), "metadata": metadata}, temp, from_base64))
        finally:
            analysis.remove(temp)

    _ = NO_METADATA
