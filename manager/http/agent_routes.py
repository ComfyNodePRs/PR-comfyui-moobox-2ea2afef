"""Routes: the LLM model lists, the enrichment skill with its status, and the chat assistant's event streams."""
from __future__ import annotations

import asyncio
import functools
import json

from aiohttp import web

from ..core import agent_tools
from ..core.agent import Turn
from ..core.llm import AgentError
from .common import failure, success
from .guard import guard, guard_write

PING_SECONDS = 15
POLL_SECONDS = 1
STREAM_HEADERS = {"Content-Type": "text/event-stream", "Cache-Control": "no-store", "X-Accel-Buffering": "no"}


def answering(handler):
    @functools.wraps(handler)
    async def wrapper(request: web.Request) -> web.StreamResponse:
        try:
            return await handler(request)
        except AgentError as error:
            return failure(str(error), error.status, error.code)
    return wrapper


async def body_of(request: web.Request):
    try:
        return await request.json()
    except ValueError:
        raise AgentError("invalid_parameter", "The request body is not valid JSON.") from None


async def stream(request: web.Request, turn: Turn) -> web.StreamResponse:
    """Write the events of a turn until `done`; a closed connection stops the turn within a poll."""
    response = web.StreamResponse(headers=STREAM_HEADERS)
    await response.prepare(request)
    silent = 0.0
    try:
        while True:
            try:
                name, data = await asyncio.wait_for(turn.events.get(), POLL_SECONDS)
            except asyncio.TimeoutError:
                if request.transport is None or request.transport.is_closing():
                    return response
                if turn.task is not None and turn.task.done() and turn.events.empty():
                    await response.write_eof()
                    return response
                silent += POLL_SECONDS
                if silent >= PING_SECONDS:
                    await response.write(b": ping\n\n")
                    silent = 0
                continue
            silent = 0
            await response.write(f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8"))
            if name == "done":
                await response.write_eof()
                return response
    except ConnectionError:
        return response
    finally:
        if turn.task is not None and not turn.task.done():
            turn.task.cancel()


def register_agent(routes: web.RouteTableDef, context) -> None:
    service = context.agent

    def post(path: str):
        def decorate(handler):
            @answering
            @functools.wraps(handler)
            async def wrapper(request: web.Request) -> web.StreamResponse:
                blocked = guard_write(request)
                return blocked if blocked is not None else await handler(request)
            return routes.post(path)(wrapper)
        return decorate

    @routes.get("/lm/llm/provider-models")
    @answering
    async def provider_models(request: web.Request) -> web.Response:
        return success(**await service.provider_models())

    @routes.get("/lm/llm/models")
    @answering
    async def server_models(request: web.Request) -> web.Response:
        blocked = guard(request)
        if blocked is not None:
            return blocked
        return success(**await service.server_models(request.query.get("provider", ""), request.query.get("api_base", "")))

    @routes.get("/lm/agent/status")
    async def status(request: web.Request) -> web.Response:
        return web.json_response(await service.status())

    @post("/lm/agent/execute/{skill}")
    async def execute(request: web.Request) -> web.Response:
        return success(**await service.execute(request.match_info["skill"], await body_of(request)))

    @post("/lm/agent/cancel")
    async def cancel(request: web.Request) -> web.Response:
        service.cancel()
        return web.json_response({})

    @routes.get("/lm/agent/tools")
    async def tools(request: web.Request) -> web.Response:
        return success(tools=agent_tools.listing())

    @post("/lm/agent/chat")
    async def chat(request: web.Request) -> web.StreamResponse:
        return await stream(request, await service.chat(await body_of(request)))

    @post("/lm/agent/chat/confirm")
    async def confirm(request: web.Request) -> web.StreamResponse:
        return await stream(request, await service.confirm(await body_of(request)))

    @post("/lm/agent/chat/stop")
    async def stop(request: web.Request) -> web.Response:
        service.stop(await body_of(request))
        return web.json_response({})

    @post("/lm/agent/chat/reset")
    async def reset(request: web.Request) -> web.Response:
        service.reset(await body_of(request))
        return web.json_response({})
