"""Routes of the wildcards library."""
from __future__ import annotations

import asyncio

from aiohttp import web

from ..core.sidecar import DetailError
from ..core.wildcardpack import MAX_PACK
from .common import success
from .detail_routes import CHUNK, invalid, json_body, posts, remove
from .library_routes import answers

MAX_FILES = 100


def register_wildcards(routes: web.RouteTableDef, context) -> None:
    service = context.wildcards

    @posts(routes, "/lm/wildcards/activate")
    async def activate(request: web.Request) -> web.Response:
        return success(**await service.activate(await json_body(request)))

    @posts(routes, "/lm/wildcards/deactivate")
    async def deactivate(request: web.Request) -> web.Response:
        return success(**await service.deactivate(await json_body(request)))

    @posts(routes, "/lm/wildcards/bulk-activate")
    async def bulk_activate(request: web.Request) -> web.Response:
        return success(**await service.bulk(await json_body(request), True))

    @posts(routes, "/lm/wildcards/bulk-deactivate")
    async def bulk_deactivate(request: web.Request) -> web.Response:
        return success(**await service.bulk(await json_body(request), False))

    @routes.get("/lm/wildcards/entries")
    @answers
    async def entries(request: web.Request) -> web.Response:
        return success(**await service.entries(request.query))

    @routes.get("/lm/wildcards/file")
    @answers
    async def read_file(request: web.Request) -> web.Response:
        return success(**await service.read_text(request.query))

    @posts(routes, "/lm/wildcards/file")
    async def write_file(request: web.Request) -> web.Response:
        return success(**await service.write_text(await json_body(request)))

    @posts(routes, "/lm/wildcards/create")
    async def create_file(request: web.Request) -> web.Response:
        return success(**await service.create_text(await json_body(request)))

    @routes.get("/lm/wildcards/active")
    @answers
    async def active(request: web.Request) -> web.Response:
        return success(**await service.active())

    @posts(routes, "/lm/wildcards/import")
    async def import_packs(request: web.Request) -> web.Response:
        if not request.content_type.startswith("multipart/"):
            raise invalid("Send the files as multipart/form-data.")
        root = await service.import_root()
        files: list[tuple[str, str]] = []
        try:
            reader = await request.multipart()
            while (part := await reader.next()) is not None:
                if part.name != "file":
                    continue
                if len(files) == MAX_FILES:
                    raise invalid(f"Send at most {MAX_FILES} files at once.")
                name = service.import_name(part.filename)
                temp = service.temp_path("wildcard")
                files.append((name, temp))
                total = 0
                with open(temp, "wb") as file:
                    while block := await part.read_chunk(CHUNK):
                        total += len(block)
                        if total > MAX_PACK:
                            raise DetailError("too_large", f"{name} is larger than 256 MiB.", 413)
                        await asyncio.to_thread(file.write, block)
            if not files:
                raise invalid("Send at least one file part named file.")
            return success(**await service.import_files(root, files))
        finally:
            for _, temp in files:
                await asyncio.to_thread(remove, temp)
