"""Helpers tests: the library and the example images root of tree.json, placeholders, a matcher for the fixture bodies and a fake clock. No test opens a socket."""
import asyncio
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager.core.provider import ConnectionFailure, Stream  # noqa: E402
from manager.devserver import CONTEXT, make_app  # noqa: E402
from manager.fakes import FakeTransport  # noqa: E402
from sync_support import Clock  # noqa: E402
from wait_support import until  # noqa: E402

FIXTURES = Path(__file__).parent / "manager" / "fixtures" / "images_stats"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


TREE = fixture("tree.json")
MP4 = bytes.fromhex("000000186674797069736F6D0000000069736F6D6D703431")
HASH_CHARS = re.compile(r"\{([0-9a-fA-F])64\}")


def media(kind, w=8, h=8, pad=0, text=""):
    if kind in ("jpeg", "png", "webp"):
        buffer = io.BytesIO()
        Image.new("RGB", (w, h), (200, 30, 30)).save(buffer, {"jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}[kind])
        return buffer.getvalue()
    if kind == "mp4":
        return MP4 + bytes(pad)
    if kind == "webm":
        return bytes.fromhex("1A45DFA3") + bytes(12)
    if kind == "html":
        return b"<!doctype html><html><body>blocked</body></html>"
    return text.encode()


IMAGE_HOST = fixture("image_host.json")


async def noop():
    pass


async def chunks(data):
    for start in range(0, len(data), 65536):
        yield data[start:start + 65536]


class ImageHost(FakeTransport):
    """The image host of image_host.json: answers the queued exchanges in order and fails the test on any other request. `gate` holds an answer until the test sets it."""

    def __init__(self, clock):
        super().__init__({}, loose=False)
        self.clock = clock
        self.items = []
        self.gates = {}
        self.starts = []
        self.sent = []
        self.in_flight = self.peak = 0

    def queue(self, *items):
        self.items.extend(items)

    def gate(self, name):
        return self.gates.setdefault(name, asyncio.Event())

    async def stream(self, method, url, headers, proxy, header_timeout=30):
        self.sent.append({"url": url, "headers": dict(headers), "proxy": proxy})
        self.starts.append(self.clock.t)
        assert self.items, f"unexpected request: {url}"
        item = self.items.pop(0)
        name, gate = (item, None) if isinstance(item, str) else item
        exchange = IMAGE_HOST["exchanges"][name]
        assert exchange["request"]["url"] == url, f"{name}: expected {exchange['request']['url']}, got {url}"
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            if gate:
                await self.gate(gate).wait()
            if exchange.get("error"):
                raise ConnectionFailure("connection")
        finally:
            self.in_flight -= 1
        body = media(exchange["media"], exchange.get("w", 8), exchange.get("h", 8)) if "media" in exchange else exchange.get("text", "").encode()
        if exchange.get("pad_to_bytes"):
            body = body.ljust(exchange["pad_to_bytes"], bytes(1))
        return Stream(exchange["status"], {key.lower(): value for key, value in exchange.get("headers", {}).items()}, chunks(body), noop)


def local_epoch(text):
    return datetime.fromisoformat(text).timestamp()


def matches(expected, actual, bound, path="", exact=False):
    """None when `actual` holds `expected` (extra keys allowed unless exact); `<id8>`, `<text>`, `<number>` are wildcards; else the first difference."""
    if isinstance(expected, str):
        if expected == "<id8>":
            if isinstance(actual, str) and re.fullmatch(r"[0-9a-f]{8}", actual):
                return None
            return f"{path}: {actual!r} is not the id8"
        if len(expected) > 10 and expected.startswith("<") and expected.endswith(">") and " " in expected:
            return None
        if expected == "<text>":
            return None if isinstance(actual, str) and actual else f"{path}: {actual!r} is not text"
        if expected == "<number>":
            return None if isinstance(actual, (int, float)) and not isinstance(actual, bool) and actual >= 0 else f"{path}: {actual!r} is not a number"
        if "<id8>" in expected or "<text>" in expected:
            pattern = re.escape(expected).replace(re.escape("<id8>"), "[0-9a-f]{8}").replace(re.escape("<text>"), ".+")
            return None if isinstance(actual, str) and re.fullmatch(pattern, actual) else f"{path}: {actual!r} !~ {expected!r}"
        return None if expected == actual else f"{path}: {actual!r} != {expected!r}"
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f"{path}: {actual!r} is not an object"
        if exact and set(expected) != set(actual):
            return f"{path}: keys {sorted(actual)} != {sorted(expected)}"
        for key, value in expected.items():
            if key not in actual:
                return f"{path}.{key}: missing"
            problem = matches(value, actual[key], bound, f"{path}.{key}", exact)
            if problem:
                return problem
        return None
    if isinstance(expected, list):
        if not isinstance(actual, list) or (len(expected) != len(actual) and not (bound.get("prefix") and len(expected) < len(actual))):
            return f"{path}: {actual!r} != {expected!r}"
        for index, (one, two) in enumerate(zip(expected, actual)):
            problem = matches(one, two, bound, f"{path}[{index}]", exact)
            if problem:
                return problem
        return None
    return None if expected == actual else f"{path}: {actual!r} != {expected!r}"


class ExamplesCase(unittest.IsolatedAsyncioTestCase):
    optional = ()
    settings = None
    root_setting = True

    def transport(self):
        return ImageHost(self.clock)

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.T = str(Path(directory.name)).replace("\\", "/")
        self.L, self.C, self.D, self.E, self.X = (f"{self.T}/{name}" for name in ("loras", "checkpoints", "diffusion_models", "embeddings", "examples"))
        entries = list(TREE["files"]) + [entry for group in self.optional for entry in TREE["optional"][group]]
        for entry in entries:
            self.write_entry(entry)
        for entry in TREE["dirs"]:
            Path(self.sub(entry["in"]), self.sub(entry["path"])).mkdir(parents=True, exist_ok=True)
        for folder in (self.L, self.C, self.D, self.E):
            Path(folder).mkdir(parents=True, exist_ok=True)
        user = self.T + "_user"
        self.addCleanup(lambda: shutil.rmtree(user, ignore_errors=True))
        self.clock = Clock()
        self.fake = self.transport()
        folders = {"loras": [self.L], "checkpoints": [self.C], "diffusion_models": [self.D], "embeddings": [self.E]}
        self.app = make_app(user, folders=lambda name: folders.get(name, []), transport=self.fake)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.context = self.app[CONTEXT]
        self.now = local_epoch("2026-11-30T12:00:00")
        self.context.usage.now = lambda: self.now
        sync = self.context.sync
        sync.requester.clock, sync.requester.sleep, sync.now = self.clock, self.clock.sleep, self.clock.wall
        # A gate made while the app started (the download loop asks for one) kept the real clock.
        sync.requester.gates.clear()
        self.context.example_downloads.resolver = lambda host: ["127.0.0.1"] if host == "internal.example" else ["93.184.216.34"]
        patch = dict(self.settings or {})
        if self.root_setting:
            patch["example_images_path"] = self.X
        if patch:
            response, body = await self.call("POST", "/api/lm/settings", json=patch)
            self.assertEqual(response.status, 200, body)
        await self.call("POST", "/api/lm/first-scan/start", json={})
        await self.wait_idle()

    def write_entry(self, entry):
        path = Path(self.sub(entry["in"]), self.sub(entry["path"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        if "json" in entry:
            path.write_text(json.dumps(self.sub(entry["json"]), indent=2), encoding="utf-8")
        elif "media" in entry:
            path.write_bytes(media(entry["media"], entry.get("w", 8), entry.get("h", 8), entry.get("pad", 0), entry.get("text", "")))
        elif "text" in entry:
            path.write_text(entry["text"], encoding="utf-8")
        else:
            path.write_bytes(bytes(entry["size"]))

    def sub(self, value):
        """The fixture value with the placeholders of tree.json replaced."""
        def text(item):
            item = HASH_CHARS.sub(lambda match: match.group(1) * 64, item)
            for key in ("T", "L", "C", "D", "E", "X"):
                item = item.replace("{%s}" % key, getattr(self, key))
            return item
        if isinstance(value, str):
            return text(value)
        if isinstance(value, list):
            return [self.sub(item) for item in value]
        if isinstance(value, dict):
            return {text(key): self.sub(item) for key, item in value.items()}
        return value

    async def call(self, method, path, **kwargs):
        headers = {"X-LM-Client": "lm-ui", **kwargs.pop("headers", {})}
        response = await self.client.request(method, path, headers=headers, **kwargs)
        try:
            return response, await response.json(content_type=None)
        except ValueError:
            return response, None

    async def wait_idle(self):
        await asyncio.sleep(0.05)
        async def idle():
            return (await self.call("GET", "/api/lm/init-status"))[1]["status"] != "initializing"
        await until(idle)

    def db(self):
        return sqlite3.connect(self.context.library.database.path)

    def check(self, expected, actual, exact=False, bound=None):
        problem = matches(self.sub(expected), actual, {} if bound is None else bound, exact=exact)
        self.assertIsNone(problem, f"{problem}\nactual: {json.dumps(actual)[:1500]}")

    def tree_files(self, root=None):
        base = Path(root or self.X)
        return sorted(str(path.relative_to(base)).replace("\\", "/") for path in base.rglob("*") if path.is_file())
