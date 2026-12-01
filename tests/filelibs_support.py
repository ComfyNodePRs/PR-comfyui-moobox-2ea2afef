"""Helpers for the workflow and wildcard library tests: the tree of tests/manager/fixtures/bridge/tree.json, placeholders and calls."""
import asyncio
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from library_support import fixture, matches  # noqa: E402
from manager.devserver import CONTEXT, make_app  # noqa: E402
from wait_support import until  # noqa: E402

TREE = fixture("tree.json", "bridge")
DOCUMENTS = TREE["documents"]
HEADERS = {"X-LM-Client": "lm-ui"}


def zip_bytes(members: list[dict]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for member in members:
            content = json.dumps(DOCUMENTS[member["json_of"].split(".", 1)[1]], indent=2) if "json_of" in member else member["text"]
            archive.writestr(member["name"], content.encode("utf-8"))
    return buffer.getvalue()


def file_bytes(entry: dict) -> bytes:
    if "json_of" in entry:
        return json.dumps(DOCUMENTS[entry["json_of"].split(".", 1)[1]], indent=2, ensure_ascii=False).encode("utf-8")
    if "json" in entry:
        return json.dumps(entry["json"], indent=2, ensure_ascii=False).encode("utf-8")
    if "text" in entry:
        return entry["text"].encode("utf-8")
    if "zip" in entry:
        return zip_bytes(entry["zip"])
    return bytes(entry["size"])


class FileLibraryCase(unittest.IsolatedAsyncioTestCase):
    """The tree of tree.json below a temporary folder T with both libraries switched on and scanned once."""

    settings = {"enable_workflows": True, "enable_wildcards": True}
    scan = True

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.T = str(self.tmp).replace("\\", "/")
        self.L, self.W, self.C = f"{self.T}/loras", f"{self.T}/workflows", f"{self.T}/wildcards"
        places = {"{L}": self.L, "{W}": self.W, "{C}": self.C}
        for entry in TREE["files"]:
            path = Path(places[entry["in"]]) / entry["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(file_bytes(entry))
        user = str(self.tmp) + "_user"
        self.addCleanup(lambda: shutil.rmtree(user, ignore_errors=True))
        self.app = make_app(user, folders=lambda name: [self.L] if name == "loras" else [], transport=getattr(self, "transport", None))
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.context = self.app[CONTEXT]
        await self.call("POST", "/api/lm/settings", json={"workflow_path": self.W, "wildcard_path": self.C, **self.settings})
        if self.scan:
            await self.call("POST", "/api/lm/first-scan/start", json={})
            await self.wait_idle()

    def fill(self, value):
        """Replace the placeholders {T} {L} {W} {C} {a64} {b64} {c64} in every string of a fixture value."""
        if isinstance(value, str):
            for name, text in (("{T}", self.T), ("{L}", self.L), ("{W}", self.W), ("{C}", self.C), ("{a64}", "a" * 64), ("{b64}", "b" * 64), ("{c64}", "c" * 64)):
                value = value.replace(name, text)
            return value
        if isinstance(value, list):
            return [self.fill(item) for item in value]
        if isinstance(value, dict):
            return {key: self.fill(item) for key, item in value.items()}
        return value

    def sha(self, path: str) -> str:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    async def call(self, method, path, headers=None, **kwargs):
        response = await self.client.request(method, path, headers={**HEADERS, **(headers or {})}, **kwargs)
        try:
            return response, await response.json(content_type=None)
        except ValueError:
            return response, None

    async def get(self, path):
        return await self.call("GET", "/api/lm/" + self.fill(path))

    async def post(self, path, body):
        return await self.call("POST", "/api/lm/" + self.fill(path), json=self.fill(body))

    async def request(self, request: dict):
        """A fixture request {get: path} or {post: path, json: body}."""
        if "get" in request:
            return await self.get(request["get"])
        return await self.post(request["post"], request.get("json", {}))

    async def wait_idle(self):
        await asyncio.sleep(0.02)
        async def idle():
            return (await self.call("GET", "/api/lm/init-status"))[1]["status"] != "initializing"
        await until(idle)

    def contains(self, expected, actual, label="", exact=False):
        problem = matches(self.fill(expected), actual, exact=exact)
        self.assertIsNone(problem, f"{label}: {problem}\n{json.dumps(actual, indent=1)[:3000]}")

    async def items(self, library: str) -> list[dict]:
        _, body = await self.get(f"{library}/list?page_size=100")
        return body["items"]

    async def item(self, library: str, path: str) -> dict:
        return next(item for item in await self.items(library) if item["file_path"] == self.fill(path))
