"""Routes: model detail, metadata edit, hash, trained words, previews, locations and the loader widget routes."""
from __future__ import annotations

import asyncio
import os

from aiohttp import web

from ..core.previews import limit_for
from ..core.sidecar import DetailError
from .common import success
from .guard import guard_write
from .library_routes import LIBRARY_PREFIX, PREFIX, answers

CHUNK = 1 << 20


def invalid(message: str) -> DetailError:
    return DetailError("invalid_parameter", message, 400)


async def json_body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise invalid("The request body is not valid JSON.")
    return body


def posts(routes: web.RouteTableDef, path: str):
    """A POST route that answers failures as JSON and applies the cross-site check first."""
    def decorate(handler):
        @answers
        async def wrapper(request: web.Request) -> web.StreamResponse:
            blocked = guard_write(request)
            return blocked if blocked is not None else await handler(request)
        wrapper.__name__ = handler.__name__
        return routes.post(path)(wrapper)
    return decorate


def register_detail(routes: web.RouteTableDef, context) -> None:
    service = context.detail

    @routes.get(f"/lm/{LIBRARY_PREFIX}/metadata")
    @answers
    async def metadata(request: web.Request) -> web.Response:
        return success(metadata=await service.metadata(request.match_info["prefix"], request.query.get("file_path")))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/model-description")
    @answers
    async def model_description(request: web.Request) -> web.Response:
        return success(description=await service.description(request.match_info["prefix"], request.query.get("file_path")))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/civitai-url")
    @answers
    async def civitai_url(request: web.Request) -> web.Response:
        return success(civitai_url=await service.civitai_url(request.match_info["prefix"], request.query.get("name")))

    @posts(routes, f"/lm/{LIBRARY_PREFIX}/save-metadata")
    async def save_metadata(request: web.Request) -> web.Response:
        return success(**await service.save(request.match_info["prefix"], await json_body(request)))

    @posts(routes, f"/lm/{LIBRARY_PREFIX}/bulk-save-metadata")
    async def bulk_save(request: web.Request) -> web.Response:
        return success(**await service.bulk_save(request.match_info["prefix"], await json_body(request)))

    @posts(routes, f"/lm/{PREFIX}/calculate-hash")
    async def calculate_hash(request: web.Request) -> web.Response:
        body = await json_body(request)
        return success(sha256=await service.calculate_hash(request.match_info["prefix"], body.get("file_path")), hash_status="completed")

    @routes.get(f"/lm/{PREFIX}/hash-progress")
    @answers
    async def hash_progress(request: web.Request) -> web.Response:
        return success(**await service.progress(request.match_info["prefix"], request.query.get("file_path")))

    @routes.get("/lm/trained-words")
    @answers
    async def trained_words(request: web.Request) -> web.Response:
        return success(**await service.trained_words(request.query.get("file_path")))

    @posts(routes, "/lm/open-file-location")
    async def open_file_location(request: web.Request) -> web.Response:
        return success(**await service.open_location("file", await json_body(request), request))

    @posts(routes, "/lm/models/open-sidecar-location")
    async def open_sidecar_location(request: web.Request) -> web.Response:
        return success(**await service.open_location("sidecar", await json_body(request), request))

    @posts(routes, f"/lm/{LIBRARY_PREFIX}/replace-preview")
    async def replace_preview(request: web.Request) -> web.Response:
        if not request.content_type.startswith("multipart/"):
            raise invalid("Send the preview as multipart/form-data.")
        temp = service.temp_path()
        try:
            uploaded, model_path, level = await read_upload(request, temp)
            if not uploaded:
                raise invalid("preview_file is required.")
            if model_path is None:
                raise invalid("model_path is required.")
            return success(**await service.replace_preview(request.match_info["prefix"], temp, model_path, level))
        finally:
            await asyncio.to_thread(remove, temp)

    @posts(routes, f"/lm/{LIBRARY_PREFIX}/set-preview-from-url")
    async def set_preview_from_url(request: web.Request) -> web.Response:
        return success(**await service.preview_from_url(request.match_info["prefix"], await json_body(request)))

    @routes.get("/lm/loras/details")
    @answers
    async def details(request: web.Request) -> web.Response:
        return success(**await service.details(request.query.get("name")))

    @routes.get("/lm/loras/get-trigger-words")
    @answers
    async def get_trigger_words(request: web.Request) -> web.Response:
        return success(trigger_words=await service.trigger_words(request.query.get("name")))

    @routes.get("/lm/loras/get-notes")
    @answers
    async def get_notes(request: web.Request) -> web.Response:
        return success(notes=await service.notes(request.query.get("name")))

    @routes.get("/lm/loras/block-weight-schema")
    @answers
    async def block_weight_schema(request: web.Request) -> web.Response:
        return success(schema={"kind": "none", "groups": [], "blocks": []})


async def read_upload(request: web.Request, temp: str) -> tuple[bool, str | None, str | None]:
    """Stream the multipart parts: preview_file goes to `temp` while its size is counted; stops with 413 at the limit of its kind."""
    reader = await request.multipart()
    uploaded, model_path, level = False, None, None
    while True:
        part = await reader.next()
        if part is None:
            return uploaded, model_path, level
        if part.name == "preview_file":
            uploaded = True
            total, limit, head = 0, None, b""
            with open(temp, "wb") as file:
                while True:
                    block = await part.read_chunk(CHUNK)
                    if not block:
                        break
                    total += len(block)
                    if limit is None:
                        head += block
                        limit = limit_for(head) if len(head) >= 16 else None
                    if limit is not None and total > limit:
                        raise DetailError("too_large", "The file is too large.", 413)
                    await asyncio.to_thread(file.write, block)
            if total and limit is None and total > limit_for(head):
                raise DetailError("too_large", "The file is too large.", 413)
        elif part.name == "model_path":
            model_path = await part.text()
        elif part.name == "nsfw_level":
            level = await part.text()


def remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass
