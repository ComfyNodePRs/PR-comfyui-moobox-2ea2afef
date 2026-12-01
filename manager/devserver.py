"""Plain aiohttp server with the MooBox LM routes, for `LM_BACKEND=http://127.0.0.1:8189 bun run dev`.

    python -m manager.devserver --port 8189 --user-dir <dir> --models-dir <dir>

Routes are served under /lm/... and /api/lm/..., like ComfyUI does. Sidecars and previews are written below the models directory; point it at a copy.
"""
from __future__ import annotations

import argparse
import os

from aiohttp import web

from . import attach, make_context
from .core import sources
from .fakes import FakeTransport
from .http.routes import Context, register

CONTEXT = web.AppKey("context", Context)

# ComfyUI folder name -> sub folders of the models directory.
MODEL_FOLDERS = {"diffusion_models": ("unet", "diffusion_models"), "text_encoders": ("text_encoders", "clip")}


def models_provider(models_dir: str | None):
    def folders(name: str) -> list[str]:
        return [os.path.join(models_dir, sub) for sub in MODEL_FOLDERS.get(name, (name,))] if models_dir else []
    return folders


def make_app(user_dir: str, models_dir: str | None = None, folders=None, transport=None) -> web.Application:
    context = make_context(user_dir, folders or models_provider(models_dir), standalone=True, transport=transport)
    routes = web.RouteTableDef()
    register(routes, context)
    app = web.Application(client_max_size=101 * 1024 * 1024)
    prefixed = web.RouteTableDef()
    for route in routes:
        prefixed.route(route.method, "/api" + route.path)(route.handler)
    app.add_routes(prefixed)
    app.add_routes(routes)
    app[CONTEXT] = context
    attach(app, context)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8189)
    parser.add_argument("--user-dir", required=True, help="Folder that takes the moobox/ settings folder; use a scratch folder, not ComfyUI's user folder.")
    parser.add_argument("--models-dir", help="A ComfyUI models folder to list, read only.")
    parser.add_argument("--enable-sources", default="", help="Comma separated platforms (huggingface, modelscope, modelscope-ai, openmodeldb) to switch on for this run; the shipped switch in manager/core/sources.py stays off.")
    parser.add_argument("--fake-source", help="A JSON file of Civitai exchanges (the format of tests/manager/fixtures/civitai/civitai_api_responses.json); no request leaves the machine.")
    args = parser.parse_args()
    sources.ENABLED_PLATFORMS = frozenset(name for name in args.enable_sources.split(",") if name)
    web.run_app(make_app(args.user_dir, args.models_dir, transport=FakeTransport.from_file(args.fake_source) if args.fake_source else None), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
