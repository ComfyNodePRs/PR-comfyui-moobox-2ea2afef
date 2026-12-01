"""Routes: the download queue, history, progress and model-versions-status. Every route is a GET; the state-changing ones are guarded."""
from __future__ import annotations

import functools

from aiohttp import web

from ..core.provider import ProviderError
from .common import failure
from .guard import guard
from .detail_routes import json_body, posts
from .library_routes import PREFIX, answers


def register_downloads(routes: web.RouteTableDef, context) -> None:
    service = context.downloads

    def guarded(path: str):
        """A state-changing GET: the request guard decides first, a HEAD changes nothing."""
        def decorate(handler):
            @answers
            @functools.wraps(handler)
            async def wrapper(request: web.Request) -> web.Response:
                blocked = guard(request)
                if blocked is not None:
                    return blocked
                if request.method == "HEAD":
                    return web.Response()
                return web.json_response(await handler(request))
            return routes.get(path)(wrapper)
        return decorate

    def reading(path: str):
        def decorate(handler):
            @answers
            @functools.wraps(handler)
            async def wrapper(request: web.Request) -> web.Response:
                return web.json_response(await handler(request))
            return routes.get(path)(wrapper)
        return decorate

    @reading("/lm/downloads/queue")
    async def queue(request: web.Request) -> dict:
        return await service.queue_answer()

    @reading("/lm/downloads/history")
    async def history(request: web.Request) -> dict:
        return await service.history_answer(request.query)

    @guarded("/lm/downloads/queue/add")
    async def add(request: web.Request) -> dict:
        return await service.add(request.query)

    @guarded("/lm/downloads/queue/remove")
    async def remove(request: web.Request) -> dict:
        return await service.remove(request.query)

    @guarded("/lm/downloads/queue/move-to-top")
    async def move_to_top(request: web.Request) -> dict:
        return await service.move(request.query, True)

    @guarded("/lm/downloads/queue/move-to-end")
    async def move_to_end(request: web.Request) -> dict:
        return await service.move(request.query, False)

    @guarded("/lm/downloads/queue/pause-all")
    async def pause_all(request: web.Request) -> dict:
        return await service.set_pause_all(True)

    @guarded("/lm/downloads/queue/resume-all")
    async def resume_all(request: web.Request) -> dict:
        return await service.set_pause_all(False)

    @guarded("/lm/downloads/queue/clear")
    async def clear(request: web.Request) -> dict:
        return await service.clear(request.query)

    @guarded("/lm/downloads/queue/status")
    async def set_status(request: web.Request) -> dict:
        return await service.set_status(request.query)

    @guarded("/lm/downloads/queue/complete")
    async def complete(request: web.Request) -> dict:
        return await service.complete(request.query)

    @posts(routes, "/lm/download-model-source")
    async def download_model_source(request: web.Request) -> web.Response:
        return web.json_response(await service.add_source(await json_body(request)))

    @routes.get("/lm/download-progress/{download_id}")
    @answers
    async def progress(request: web.Request) -> web.Response:
        answer = await service.progress_answer(request.match_info["download_id"])
        if answer is None:
            return web.json_response({"success": False, "error": "Download ID not found"}, status=404)
        return web.json_response(answer)

    @guarded("/lm/pause-download")
    async def pause(request: web.Request) -> dict:
        return await service.pause(request.query)

    @guarded("/lm/resume-download")
    async def resume(request: web.Request) -> dict:
        return await service.resume(request.query)

    @guarded("/lm/cancel-download-get")
    async def cancel(request: web.Request) -> dict:
        return await service.cancel(request.query)

    @guarded("/lm/downloads/history/retry")
    async def retry(request: web.Request) -> dict:
        return await service.history_retry(request.query)

    @guarded("/lm/downloads/history/retry-all")
    async def retry_all(request: web.Request) -> dict:
        return await service.history_retry_all()

    @guarded("/lm/downloads/history/delete")
    async def history_delete(request: web.Request) -> dict:
        return await service.history_delete(request.query)

    @guarded("/lm/downloads/history/clear")
    async def history_clear(request: web.Request) -> dict:
        return await service.history_clear(request.query)

    @routes.get("/lm/model-versions-status")
    @answers
    async def versions_status(request: web.Request) -> web.Response:
        try:
            answer, _ = await service.versions_status(request.query)
        except ProviderError as error:
            problem = await context.sync.convert(error)
            if problem.extra:
                problem.extra = {**problem.extra, "cached": False}
            raise problem from None
        return web.json_response(answer)

    _ = failure, PREFIX
