"""Routes: first run, roots, scans, list, trees, relative paths, folder resolution and previews."""
from __future__ import annotations

import functools
import json
import mimetypes
import os
import sqlite3

from aiohttp import web

from ..core.library import normalise_path, path_key
from ..core.listing import MAX_PAGE_SIZE, ParamError, Query, valid_folder
from ..core.service import LibraryError
from ..core.sidecar import DetailError
from .common import failure, success
from .guard import guard

PREFIX = "{prefix:loras|checkpoints|embeddings|other}"
# Routes that also serve the workflow and wildcard libraries.
LIBRARY_PREFIX = "{prefix:loras|checkpoints|embeddings|other|workflows|wildcards}"
PREVIEW_TYPES = {".jpeg": "image/jpeg", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4", ".webm": "video/webm"}


def answers(handler):
    """Turn the errors of a handler into the JSON failure answers; nothing is raised to ComfyUI."""
    @functools.wraps(handler)
    async def wrapper(request: web.Request) -> web.StreamResponse:
        try:
            return await handler(request)
        except (LibraryError, ParamError, DetailError) as error:
            return failure(str(error), getattr(error, "status", 400), error.code, getattr(error, "extra", None), getattr(error, "headers", None))
        except sqlite3.Error as error:
            return failure(f"The library cache failed: {error}", 500, "storage_error")
    return wrapper


def register_library(routes: web.RouteTableDef, context) -> None:
    service = context.library

    async def settings() -> dict:
        return await context.settings.get()

    @routes.get("/lm/init-status")
    @answers
    async def init_status(request: web.Request) -> web.Response:
        return success(**await service.init_status(request.query.get("page") or None))

    @routes.get("/lm/first-run-info")
    @answers
    async def first_run_info(request: web.Request) -> web.Response:
        return success(**await service.first_run_info())

    @routes.post("/lm/first-scan/start")
    @answers
    async def first_scan_start(request: web.Request) -> web.Response:
        text = (await request.text()).strip()
        try:
            body = json.loads(text) if text else {}
        except ValueError:
            raise LibraryError("invalid_parameter", "The request body is not valid JSON.") from None
        return success(**await service.first_scan_start(body))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/roots")
    @answers
    async def roots(request: web.Request) -> web.Response:
        return success(roots=service.root_paths(await settings(), request.match_info["prefix"]))

    @routes.get("/lm/checkpoints/checkpoints_roots")
    @answers
    async def checkpoint_roots(request: web.Request) -> web.Response:
        return success(roots=[root.path for root in service.roots(await settings())["checkpoints"] if root.sub_type == "checkpoint"])

    @routes.get("/lm/checkpoints/unet_roots")
    @answers
    async def unet_roots(request: web.Request) -> web.Response:
        return success(roots=[root.path for root in service.roots(await settings())["checkpoints"] if root.sub_type == "diffusion_model"])

    @routes.get("/lm/other/roots_by_subtype")
    @answers
    async def roots_by_subtype(request: web.Request) -> web.Response:
        current = await settings()
        result = {name: [] for name in current["enabled_other_sub_types"]}
        for root in service.roots(current)["other"]:
            result.setdefault(root.sub_type, []).append(root.path)
        return success(roots_by_subtype=result)

    @routes.get(f"/lm/{LIBRARY_PREFIX}/scan")
    @answers
    async def scan(request: web.Request) -> web.Response:
        blocked = guard(request)
        if blocked is not None:
            return blocked
        query = Query(request.query)
        full = query.boolean("full_rebuild", False)
        folder = query.text("folder")
        if folder is not None:
            folder = valid_folder(folder)
        result = await service.scan(request.match_info["prefix"], query.values("roots"), folder, full)
        return success(**result)

    @routes.post(f"/lm/{LIBRARY_PREFIX}/cancel-task")
    @answers
    async def cancel(request: web.Request) -> web.Response:
        service.cancel(request.match_info["prefix"])
        context.detail.cancel_bulk(request.match_info["prefix"])
        context.fileops.cancel_organize(request.match_info["prefix"])
        context.sync.cancel(request.match_info["prefix"])
        context.updates.cancel(request.match_info["prefix"])
        return web.json_response({"success": True, "status": "success", "message": "Cancel requested."})

    @routes.get(f"/lm/{LIBRARY_PREFIX}/list")
    @answers
    async def list_models(request: web.Request) -> web.Response:
        return success(**await service.list(request.match_info["prefix"], request.query))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/unified-folder-tree")
    @answers
    async def unified_tree(request: web.Request) -> web.Response:
        include = Query(request.query).boolean("include_empty", False)
        return success(tree=await service.tree(request.match_info["prefix"], None, include))

    @routes.get(f"/lm/{LIBRARY_PREFIX}/folder-tree")
    @answers
    async def root_tree(request: web.Request) -> web.Response:
        prefix = request.match_info["prefix"]
        query = Query(request.query)
        model_root = query.text("model_root")
        known = {path_key(path) for path in service.root_paths(await settings(), prefix)}
        if model_root is None or path_key(normalise_path(model_root)) not in known:
            raise LibraryError("unknown_root", "model_root is not a root of this library.")
        return success(tree=await service.tree(prefix, model_root, query.boolean("include_empty", False)))

    @routes.get(f"/lm/{PREFIX}/relative-paths")
    @answers
    async def relative_paths(request: web.Request) -> web.Response:
        query = Query(request.query)
        limit = min(max(query.integer("limit", 15), 1), MAX_PAGE_SIZE)
        match_name = query.boolean("match_model_name", False)
        items = await service.relative_paths(request.match_info["prefix"], query.text("search", ""), limit, match_name)
        answer = {"relative_paths": [item["relative_path"] for item in items]}
        if query.boolean("include_model_name", False):
            answer["items"] = items
        return success(**answer)

    @routes.get(f"/lm/{LIBRARY_PREFIX}/resolve-folder")
    @answers
    async def resolve_folder(request: web.Request) -> web.Response:
        value = Query(request.query).text("folder")
        folder = valid_folder(value or "")
        return success(folder=folder, candidates=await service.resolve_folder(request.match_info["prefix"], folder))

    @routes.get("/lm/loras/folder-index")
    @answers
    async def folder_index(request: web.Request) -> web.Response:
        return success(root=await service.folder_index())

    @routes.get("/lm/previews")
    @answers
    async def previews(request: web.Request) -> web.StreamResponse:
        path = request.query.get("path", "")
        if not path or not await service.preview_known(path):
            return failure("Preview not found.", 404, "not_found")
        path = path.replace("\\", "/")
        if not os.path.isfile(path):
            return failure("Preview not found.", 404, "not_found")
        content_type = PREVIEW_TYPES.get(os.path.splitext(path)[1].lower()) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        cache = "private, max-age=31536000, immutable" if request.query.get("v") else "no-cache"
        return web.FileResponse(path, headers={"Content-Type": content_type, "Cache-Control": cache})
