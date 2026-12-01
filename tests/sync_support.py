"""Helpers tests: a small loras library, the fake transport, a fake clock and the recorded exchanges. No test opens a socket."""
import asyncio
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from library_support import fixture  # noqa: E402
from manager.devserver import CONTEXT, make_app  # noqa: E402
from manager.fakes import FakeTransport, resolve  # noqa: E402
from wait_support import until  # noqa: E402

A, B, C = "a" * 64, "b" * 64, "c" * 64
EPOCH = 1_800_000_000.0


def exchanges() -> dict:
    table = resolve(fixture("civitai_api_responses.json", "civitai")["exchanges"])
    table.update({f"civarchive:{name}": exchange for name, exchange in resolve(fixture("civarchive_api_responses.json", "civitai")["exchanges"]).items()})
    return table


class TimedFake(FakeTransport):
    """The fake transport that also notes the fake time of every request start."""

    clock = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.times = []

    async def __call__(self, *args, **kwargs):
        self.times.append(self.clock.t)
        return await super().__call__(*args, **kwargs)


class Clock:
    """Fake time: sleeping advances it, so cooldowns and pacing cost nothing."""

    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    async def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += seconds
        await asyncio.sleep(0)

    def wall(self):
        return EPOCH + self.t


class SyncCase(unittest.IsolatedAsyncioTestCase):
    """loras root with fennec_style_v2 (sidecar, linked to version 2002), fennec_style_v1 and homemade (no sidecar; hashes b.. and c.. from the hash table)."""

    linked = True
    extra_sidecars = {}

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.L = str(self.tmp).replace("\\", "/") + "/loras"
        self.lib = self.tmp / "loras"
        self.lib.mkdir()
        for stem in ("fennec_style_v2", "fennec_style_v1", "homemade"):
            (self.lib / f"{stem}.safetensors").write_bytes(bytes(1000))
            (self.lib / f"{stem}.jpeg").write_bytes(b"old preview")
        if self.linked:
            self.write_sidecar("fennec_style_v2", {"file_name": "fennec_style_v2", "sha256": A, "model_name": "Fennec Style", "civitai": {"id": 2002, "modelId": 1001}, "from_civitai": True})
        for stem, data in self.extra_sidecars.items():
            self.write_sidecar(stem, data)
        self.clock = Clock()
        self.fake = TimedFake(exchanges())
        self.fake.clock = self.clock
        user = str(self.tmp) + "_user"
        self.addCleanup(lambda: shutil.rmtree(user, ignore_errors=True))
        self.app = make_app(user, folders=lambda name: [str(self.lib)] if name == "loras" else [], transport=self.fake)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.context = self.app[CONTEXT]
        self.sync = self.context.sync
        self.sync.requester.clock, self.sync.requester.sleep, self.sync.civitai.cache.clock, self.sync.now = self.clock, self.clock.sleep, self.clock, self.clock.wall
        # A gate made while the app started (the download loop asks for one) kept the real clock.
        self.sync.requester.gates.clear()
        await self.context.library.ensure()
        self.remember("fennec_style_v1", B)
        self.remember("homemade", C)
        await self.call("POST", "/api/lm/first-scan/start", json={})
        await self.wait_idle()

    async def rescan(self):
        await self.call("GET", "/api/lm/loras/scan?full_rebuild=true")
        await self.wait_idle()

    async def no_preview(self, stem):
        (self.lib / f"{stem}.jpeg").unlink()
        await self.rescan()

    def path(self, stem):
        return f"{self.L}/{stem}.safetensors"

    def sidecar_file(self, stem):
        return self.lib / f"{stem}.metadata.json"

    def write_sidecar(self, stem, data):
        self.sidecar_file(stem).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def sidecar(self, stem):
        return json.loads(self.sidecar_file(stem).read_text(encoding="utf-8"))

    def remember(self, stem, sha):
        stat = (self.lib / f"{stem}.safetensors").stat()
        connection = sqlite3.connect(self.context.library.database.path)
        connection.execute("INSERT OR REPLACE INTO hashes (path, size, mtime_ns, sha256) VALUES (?, ?, ?, ?)", (self.path(stem), stat.st_size, stat.st_mtime_ns, sha))
        connection.commit()
        connection.close()

    async def call(self, method, path, **kwargs):
        response = await self.client.request(method, path, headers={"X-LM-Client": "lm-ui"}, **kwargs)
        try:
            return response, await response.json(content_type=None)
        except ValueError:
            return response, None

    async def wait_idle(self):
        await asyncio.sleep(0.05)
        async def idle():
            return (await self.call("GET", "/api/lm/init-status"))[1]["status"] != "initializing"
        await until(idle)

    async def post(self, route, body):
        return await self.call("POST", f"/api/lm/{route}", json=body)

    async def settings(self, **values):
        await self.call("POST", "/api/lm/settings", json=values)

    async def listed(self, stem):
        items = (await self.call("GET", "/api/lm/loras/list?page_size=50"))[1]["items"]
        return next(item for item in items if item["file_name"] == stem)

    def urls(self):
        return [f"{request['method']} {request['url']}" for request in self.fake.requests]
