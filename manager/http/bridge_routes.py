"""Routes B1-B6: the send targets of the open ComfyUI tab, the sends to it and its replies."""
from __future__ import annotations

import asyncio
import json

from aiohttp import web

from ..core.bridge import REPLY_LIMIT, REPORT_LIMIT, invalid, kind, lora_names
from ..core.genmeta import read_image
from ..core.sidecar import DetailError
from .common import success
from .detail_routes import posts
from .library_routes import answers


async def json_body(request: web.Request, limit: int):
    """The JSON body, read up to `limit` bytes (413 beyond)."""
    if request.content_length is not None and request.content_length > limit:
        raise DetailError("too_large", "The request body is too large.", 413)
    data = bytearray()
    while len(data) <= limit:
        chunk = await request.content.read(limit + 1 - len(data))
        if not chunk:
            break
        data += chunk
    if len(data) > limit:
        raise DetailError("too_large", "The request body is too large.", 413)
    try:
        return json.loads(data)
    except ValueError:
        raise invalid("The request body is not valid JSON.") from None


def media_workflow(path: str) -> dict | None:
    """The workflow a recipe's image carries, or None."""
    if not path:
        return None
    try:
        return read_image(path)["workflow"]
    except (OSError, ValueError, SyntaxError):
        return None


def register_bridge(routes: web.RouteTableDef, context) -> None:
    bridge = context.bridge

    @routes.get("/lm/get-registry")
    @answers
    async def get_registry(request: web.Request) -> web.Response:
        return success(data=bridge.registry())

    @posts(routes, "/lm/register-nodes")
    async def register_nodes(request: web.Request) -> web.Response:
        bridge.require()
        return success(node_count=bridge.register(await json_body(request, REPORT_LIMIT)))

    @posts(routes, "/lm/update-lora-code")
    async def update_lora_code(request: web.Request) -> web.Response:
        bridge.require()
        body = await json_body(request, REPORT_LIMIT)
        results = await bridge.send_lora_code(body, (await context.settings.get())["send_to_workflow_exclusions"])
        await context.usage.record_sent(lora_names(body["lora_code"]))
        return success(results=results)

    @posts(routes, "/lm/update-node-widget")
    async def update_node_widget(request: web.Request) -> web.Response:
        bridge.require()
        return success(results=await bridge.send_widget(await json_body(request, REPORT_LIMIT)))

    @posts(routes, "/lm/bridge/reply")
    async def bridge_reply(request: web.Request) -> web.Response:
        return success(**await bridge.reply(await json_body(request, REPLY_LIMIT)))

    @posts(routes, "/lm/recipe/{id}/send-workflow")
    async def send_recipe_workflow(request: web.Request) -> web.Response:
        bridge.require()
        row = await context.recipes.require(request.match_info["id"])
        workflow = await asyncio.to_thread(media_workflow, row["media_path"])
        if workflow is None:
            raise kind("no_workflow", "no_workflow", 404, "This recipe's image holds no workflow.")
        await bridge.open_workflow(workflow, "ui", row["title"], None, None)
        return success(sent=True)
