"""Helpers tests (layer A): roots, the fake transport with generated file contents, a fake clock and the app."""
import asyncio
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from library_support import fixture  # noqa: E402
from manager.devserver import CONTEXT, make_app  # noqa: E402
from manager.fakes import FakeTransport, pattern_bytes  # noqa: E402
from sync_support import Clock  # noqa: E402
from wait_support import until  # noqa: E402

PROVIDER = fixture("provider.json", "downloads")
CONTENTS = {name: pattern_bytes(item["size"], item["seed"]) for name, item in PROVIDER["contents"].items() if not name.startswith("_")}
DIGESTS = {name: hashlib.sha256(data).hexdigest() for name, data in CONTENTS.items()}
API = "https://civitai.com/api/v1"
NOW = 1796040000.0


def provider_exchanges() -> dict:
    table = {}
    for key, item in PROVIDER["lookups"].items():
        if key.startswith("_"):
            continue
        method, path = key.split(" ", 1)
        table[key] = {"request": {"method": method, "url": API + path}, "status": item["status"], "body": item["body"]}
    return table


class DownloadCase(unittest.IsolatedAsyncioTestCase):
    """Loras roots L and L2, checkpoints C, diffusion models U, embeddings E, vae V. The worker is held until a test lets it run."""

    hold = True
    free = 10 * 1024 ** 3

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.T = str(self.tmp).replace("\\", "/")
        names = {"L": "loras", "L2": "loras2", "C": "checkpoints", "U": "unet", "E": "embeddings", "V": "vae"}
        for key, folder in names.items():
            (self.tmp / folder).mkdir()
            setattr(self, key, f"{self.T}/{folder}")
        self.folders = {"loras": [self.L, self.L2], "checkpoints": [self.C], "diffusion_models": [self.U], "embeddings": [self.E], "vae": [self.V]}
        self.fake = FakeTransport(provider_exchanges(), loose=True)
        for version, files in PROVIDER["downloads"].items():
            if not version.startswith("_"):
                for file_id, name in files.items():
                    self.fake.files.contents[(int(version), int(file_id))] = CONTENTS[name]
        self.fake.files.contents[(7701, 9701)] = CONTENTS["file_small"]  # provider.json lists the VAE version but not its download
        self.clock = Clock()
        user = str(self.tmp) + "_user"
        self.addCleanup(lambda: shutil.rmtree(user, ignore_errors=True))
        self.app = make_app(user, folders=lambda name: list(self.folders.get(name, [])), transport=self.fake)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.context = self.app[CONTEXT]
        self.sync, self.dl = self.context.sync, self.context.downloads
        self.sync.requester.clock, self.sync.requester.sleep, self.sync.civitai.cache.clock, self.sync.now = self.clock, self.clock.sleep, self.clock, self.clock.wall
        # A gate made while the app started (the download loop asks for one) kept the real clock.
        self.sync.requester.gates.clear()
        self.dl.sleep, self.dl.now, self.dl.free_space, self.dl.held = self.clock.sleep, lambda: NOW + self.clock.t, lambda path: self.free, self.hold
        self.dl.wall = self.dl.now
        await self.context.library.ensure()
        await self.call("POST", "/api/lm/settings", json={"default_lora_root": self.L})

    def api(self, path, **query):
        from urllib.parse import urlencode
        return path + ("?" + urlencode(query) if query else "")

    async def call(self, method, path, **kwargs):
        headers = {"Sec-Fetch-Site": "same-origin", **kwargs.pop("headers", {})}
        response = await self.client.request(method, path, headers=headers, **kwargs)
        try:
            return response, await response.json(content_type=None)
        except ValueError:
            return response, None

    async def get(self, path, **query):
        return (await self.call("GET", self.api(path, **query)))[1]

    async def add(self, **query):
        return await self.get("/api/lm/downloads/queue/add", **query)

    async def settings(self, **values):
        await self.call("POST", "/api/lm/settings", json=values)

    async def queue(self):
        return (await self.get("/api/lm/downloads/queue"))["queue"]

    async def history(self, **query):
        return (await self.get("/api/lm/downloads/history", limit=100, **query))["items"]

    async def run_worker(self, *, until_idle=True, wait=60.0):
        """Let the worker run and wait until nothing is queued or downloading (or `wait` seconds pass)."""
        self.dl.held = False
        self.dl.poke()
        deadline = asyncio.get_running_loop().time() + wait
        while asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(0.02)
            rows = await self.queue()
            if not self.dl.live and not any(row["status"] in ("queued", "downloading") for row in rows):
                return
        raise AssertionError("the worker did not finish")

    async def eventually(self, check):
        return await until(check)

    def final(self, rows, status=None):
        assert len(rows) == 1, rows
        if status:
            assert rows[0]["status"] == status, rows[0]
        return rows[0]
